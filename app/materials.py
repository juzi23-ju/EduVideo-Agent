"""Vector material library (batch4).

Register local material files (image/video/audio/doc) with a text
description, embed the description, and retrieve by semantic similarity
(cosine over stored vectors in SQLite). This batch builds the library
and retrieval only; storyboard scenes referencing materials come later.

Providers follow the batch3 pattern: Bailian implementation with
injectable call for tests, shared cumulative budget ledger
(kind="embedding"), content-hash cache; Fake provider is deterministic
and zero-cost for tests/offline use. API key only from env vars.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import sqlite3
import time
from pathlib import Path
from typing import Protocol

from .budget import BudgetExceeded, BudgetLedger  # noqa: F401  (re-export)

BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
DEFAULT_EMBEDDING_MODEL = "qwen3.7-text-embedding-flash"
# Conservative estimate: design doc text ~0.7 CNY/M tokens; bill at 2x
# and assume up to 2 tokens per character. Actual per bill.
PRICE_CNY_PER_M_TOKENS = 1.4
FAKE_DIM = 64

KIND_BY_EXT = {
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image",
    ".gif": "image", ".bmp": "image",
    ".mp4": "video", ".mov": "video", ".webm": "video", ".mkv": "video",
    ".mp3": "audio", ".wav": "audio", ".m4a": "audio", ".aac": "audio",
    ".pdf": "doc", ".md": "doc", ".txt": "doc", ".docx": "doc",
}
KINDS = {"image", "video", "audio", "doc", "other"}


class MaterialError(RuntimeError):
    pass


def infer_kind(path: str | Path) -> str:
    return KIND_BY_EXT.get(Path(path).suffix.lower(), "other")


def estimate_embedding_cost_cny(texts: list[str]) -> float:
    tokens = sum(max(10, len(t) * 2) for t in texts)
    return tokens * PRICE_CNY_PER_M_TOKENS / 1_000_000


def cosine(a: list[float], b: list[float]) -> float:
    if len(a) != len(b) or not a:
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


class EmbeddingProvider(Protocol):
    def embed_texts(self, texts: list[str]) -> list[list[float]]: ...


class FakeEmbeddingProvider:
    """Deterministic character-hash bag-of-chars vectors (zero cost).

    Similar texts share characters, so cosine ranking is meaningful
    enough for tests and offline smoke use; not a semantic model.
    """

    model = "fake-embedding"

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * FAKE_DIM
            for ch in text:
                if ch.isspace():
                    continue
                digest = hashlib.sha256(ch.encode("utf-8")).digest()
                vec[digest[0] % FAKE_DIM] += 1.0
                vec[digest[1] % FAKE_DIM] += 0.5
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / norm for v in vec])
        return out


class BailianEmbeddingProvider:
    def __init__(self, cache_dir: str | Path, budget_cny: float = 1.0,
                 model: str = DEFAULT_EMBEDDING_MODEL,
                 ledger_path: str | Path | None = None,
                 embed_fn=None):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.model = model
        self.ledger = BudgetLedger(
            ledger_path or self.cache_dir.parent / "tts-usage.json",
            budget_cny)
        self._embed_fn = embed_fn  # injectable: (texts)->(vectors, usage)

    def _cache_path(self, text: str) -> Path:
        key = hashlib.sha256(
            f"{self.model}\n{text}".encode("utf-8")).hexdigest()
        return self.cache_dir / f"{key}.json"

    def _call_api(self, texts: list[str]) -> tuple[list[list[float]], dict]:
        if self._embed_fn is not None:
            return self._embed_fn(texts)
        api_key = (os.environ.get("BAILIAN_API_KEY")
                   or os.environ.get("DASHSCOPE_API_KEY"))
        if not api_key:
            raise MaterialError(
                "BAILIAN_API_KEY / DASHSCOPE_API_KEY env var not set")
        import httpx
        resp = httpx.post(
            f"{BASE_URL}/embeddings",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": self.model, "input": texts},
            timeout=60, trust_env=False)
        resp.raise_for_status()
        data = resp.json()
        items = sorted(data["data"], key=lambda d: d["index"])
        return [d["embedding"] for d in items], data.get("usage") or {}

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        results: list[list[float] | None] = [None] * len(texts)
        missing_idx, missing_texts = [], []
        for i, text in enumerate(texts):
            cache = self._cache_path(text)
            if cache.exists():
                results[i] = json.loads(
                    cache.read_text(encoding="utf-8"))["embedding"]
            else:
                missing_idx.append(i)
                missing_texts.append(text)
        if missing_texts:
            cost = estimate_embedding_cost_cny(missing_texts)
            self.ledger.check(cost, "embedding")
            vectors, usage = self._call_api(missing_texts)
            if len(vectors) != len(missing_texts):
                raise MaterialError(
                    f"embedding count mismatch: {len(vectors)} vs "
                    f"{len(missing_texts)}")
            self.ledger.record("embedding", self.model, cost,
                               texts=len(missing_texts), usage=usage)
            for i, text, vec in zip(missing_idx, missing_texts, vectors):
                self._cache_path(text).write_text(
                    json.dumps({"model": self.model, "embedding": vec}),
                    encoding="utf-8")
                results[i] = vec
        return [r for r in results if r is not None]


class MaterialLibrary:
    """SQLite-backed material registry + cosine retrieval."""

    def __init__(self, db_path: str | Path, provider: EmbeddingProvider):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.provider = provider
        self._conn = sqlite3.connect(self.db_path)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute(
            """CREATE TABLE IF NOT EXISTS materials (
                   id INTEGER PRIMARY KEY AUTOINCREMENT,
                   path TEXT NOT NULL UNIQUE,
                   kind TEXT NOT NULL,
                   description TEXT NOT NULL,
                   tags TEXT NOT NULL DEFAULT '[]',
                   embedding TEXT NOT NULL,
                   model TEXT NOT NULL,
                   created_at TEXT NOT NULL)""")
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    def add(self, path: str | Path, description: str,
            tags: list[str] | None = None,
            kind: str | None = None) -> dict:
        path_str = str(Path(path))
        description = (description or "").strip()
        if not description:
            raise MaterialError("description required for material")
        kind = kind or infer_kind(path_str)
        if kind not in KINDS:
            raise MaterialError(f"kind must be one of {sorted(KINDS)}")
        embed_text = description + (
            " " + " ".join(tags) if tags else "")
        vector = self.provider.embed_texts([embed_text])[0]
        model = getattr(self.provider, "model", "unknown")
        self._conn.execute(
            """INSERT INTO materials
                   (path, kind, description, tags, embedding, model,
                    created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(path) DO UPDATE SET
                   kind=excluded.kind, description=excluded.description,
                   tags=excluded.tags, embedding=excluded.embedding,
                   model=excluded.model, created_at=excluded.created_at""",
            (path_str, kind, description, json.dumps(tags or [],
             ensure_ascii=False), json.dumps(vector), model,
             time.strftime("%Y-%m-%d %H:%M:%S")))
        self._conn.commit()
        return self._get(path_str)

    def _get(self, path_str: str) -> dict:
        row = self._conn.execute(
            "SELECT * FROM materials WHERE path = ?",
            (path_str,)).fetchone()
        return self._row_dict(row)

    @staticmethod
    def _row_dict(row: sqlite3.Row, score: float | None = None) -> dict:
        out = {"id": row["id"], "path": row["path"], "kind": row["kind"],
               "description": row["description"],
               "tags": json.loads(row["tags"]), "model": row["model"],
               "created_at": row["created_at"]}
        if score is not None:
            out["score"] = round(score, 4)
        return out

    def list(self, kind: str | None = None) -> list[dict]:
        if kind:
            rows = self._conn.execute(
                "SELECT * FROM materials WHERE kind = ? ORDER BY id",
                (kind,)).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM materials ORDER BY id").fetchall()
        return [self._row_dict(r) for r in rows]

    def search(self, query: str, top_k: int = 5,
               kind: str | None = None) -> list[dict]:
        query = (query or "").strip()
        if not query:
            raise MaterialError("search query required")
        if top_k < 1:
            raise MaterialError("top_k must be >= 1")
        qvec = self.provider.embed_texts([query])[0]
        if kind:
            rows = self._conn.execute(
                "SELECT * FROM materials WHERE kind = ?",
                (kind,)).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM materials").fetchall()
        scored = [(cosine(qvec, json.loads(r["embedding"])), r)
                  for r in rows]
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [self._row_dict(r, score) for score, r in scored[:top_k]]
