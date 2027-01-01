"""Unified search over registered stills and one representative frame per shot."""
import base64
from contextlib import closing
import hashlib
from functools import lru_cache
import io
import json
import math
import os
from pathlib import Path
import sqlite3
import uuid

import httpx
from PIL import Image, ImageOps

from .budget import BudgetLedger
from .materials import cosine
from .knowledge import tag_matches

MODEL = "qwen3-vl-embedding"
URL = "https://dashscope.aliyuncs.com/api/v1/services/embeddings/multimodal-embedding/multimodal-embedding"
PROJECT = Path(__file__).resolve().parents[1]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sync_images(root, project=PROJECT):
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    db = project / "data/materials.db"
    if not db.is_file():
        return dict(imported=0, skipped=0, duplicates=0, missing=True)
    with closing(sqlite3.connect(db.resolve().as_uri()+"?mode=ro", uri=True)) as conn:
        rows = conn.execute("SELECT path,description,tags FROM materials WHERE kind='image'").fetchall()
    manifest = root / "active-images.json"
    active = {}
    count = 0
    for path, description, tags in rows:
        try:
            src = (project / path).resolve()
            if not src.is_relative_to(project.resolve()) or src.suffix.lower() not in {".jpg",".jpeg",".png",".webp"}:
                continue
            with Image.open(src) as im:
                im.thumbnail((1280, 720))
                thumb = ImageOps.pad(ImageOps.exif_transpose(im).convert("RGB"), (960,540))
                buf = io.BytesIO()
                thumb.save(buf, "JPEG", quality=90)
            raw = buf.getvalue()
            folder = root / digest(raw)[:32]
            folder.mkdir(exist_ok=True)
            key = folder.name + "-00"
            labels = list(dict.fromkeys([*json.loads(tags), description]))
            if key in active:
                labels = list(dict.fromkeys(active[key]["tags"] + labels))
            item = dict(id=key, kind="image", tags=labels, auto=[])
            tmp = folder / uuid.uuid4().hex
            target = folder / (key+".jpg")
            if not target.exists() or digest(target.read_bytes()) != digest(raw):
                tmp.write_bytes(raw)
                tmp.replace(target)
            tmp.write_text(json.dumps(dict(kind="asset",shots=[item]),ensure_ascii=False),encoding="utf8")
            tmp.replace(folder / "meta.json")
            active[key] = item
            count += 1
        except (OSError, ValueError, Image.DecompressionBombError):
            continue
    # Publish one coherent snapshot. Prior media files remain valid for historical jobs.
    tmp = root / (uuid.uuid4().hex + ".tmp")
    tmp.write_text(json.dumps(active, ensure_ascii=False), encoding="utf8")
    tmp.replace(manifest)
    return dict(imported=len(active), skipped=len(rows)-count, duplicates=count-len(active))


def encode(kind, raw, ledger):
    token = os.getenv("BAILIAN_API_KEY") or os.getenv("DASHSCOPE_API_KEY")
    if not token:
        raise ValueError("未配置百炼密钥")
    value = ("data:image/jpeg;base64,"+base64.b64encode(raw).decode()
             if kind=="image" else raw.decode())
    limit = .004 if kind=="image" else .002
    ticket = ledger.reserve(limit, "multimodal")
    # Ambiguous transport failures stay pending for manual reconciliation.
    response = httpx.post(URL, headers={"Authorization":"Bearer "+token},
                          json={"model":MODEL,"input":{"contents":[{kind:value}]}},
                          timeout=35, trust_env=False)
    response.raise_for_status()
    data = response.json()
    usage = data.get("usage") or {}
    if "input_tokens" in usage and (kind=="text" or "image_tokens" in usage):
        cost = (int(usage["input_tokens"])*.7 + int(usage.get("image_tokens",0))*1.8)/1e6
        ledger.record(ticket, "multimodal", MODEL, cost, modality=kind,
                      prompt_tokens=int(usage["input_tokens"])+int(usage.get("image_tokens",0)))
    elif data.get("output", {}).get("embeddings"):
        ledger.record(ticket, "multimodal", MODEL, limit, modality=kind, fallback_estimate=True)
    vector = data["output"]["embeddings"][0]["embedding"]
    if (len(vector)!=2560 or not any(vector) or
            not all(type(x) in (float,int) and math.isfinite(x) for x in vector)):
        raise ValueError("向量格式异常")
    return vector


@lru_cache(maxsize=4096)
def frame_digest(path, size, modified_ns):
    return digest(path.read_bytes())


@lru_cache(maxsize=256)
def decode_vector(payload):
    return tuple(json.loads(payload))


class Index:
    def __init__(self, root, ledger_path):
        self.root = root
        self.ledger = BudgetLedger(ledger_path)
        self.db = root / "multimodal.sqlite3"
        with closing(sqlite3.connect(self.db)) as db:
            db.execute("CREATE TABLE IF NOT EXISTS vectors (key TEXT PRIMARY KEY, vec TEXT NOT NULL)")

    def vector(self, kind, raw, create=False):
        key = MODEL + ":" + kind + ":" + digest(raw)
        with closing(sqlite3.connect(self.db)) as db:
            row = db.execute("SELECT vec FROM vectors WHERE key=?", (key,)).fetchone()
            if row:
                return json.loads(row[0])
            if create:
                v = encode(kind, raw, self.ledger)
                db.execute("INSERT OR IGNORE INTO vectors VALUES (?,?)", (key,json.dumps(v)))
                db.commit()
                return v

    def load(self, items, create=False):
        self.entries = []
        pending = {}
        records = []
        for item in items:
            key = item["id"]
            path = self.root / key[:32] / (key+".jpg")
            try:
                stat = path.stat()
            except FileNotFoundError:
                continue
            visual = MODEL + ":image:" + frame_digest(path, stat.st_size, stat.st_mtime_ns)
            caption = " ".join(item["tags"])[:500].encode()
            text = MODEL + ":text:" + digest(caption) if caption else None
            pending[visual] = ("image", path)
            if text:
                pending[text] = ("text", caption)
            records.append((item, visual, text))
        keys = list(pending)
        vectors = {}
        with closing(sqlite3.connect(self.db)) as db:
            for i in range(0, len(keys), 400):
                batch = keys[i:i+400]
                placeholders = ",".join("?" for _ in batch)
                sql = f"SELECT key,vec FROM vectors WHERE key IN ({placeholders})"
                for key, payload in db.execute(sql, batch):
                    vectors[key] = decode_vector(payload)
            if create:
                for key, (kind, source) in pending.items():
                    if key in vectors:
                        continue
                    raw = source.read_bytes() if kind == "image" else source
                    if not key.endswith(":" + digest(raw)):
                        raise ValueError("素材已变更，请重新建立索引")
                    vector = encode(kind, raw, self.ledger)
                    with db:
                        db.execute("INSERT OR IGNORE INTO vectors VALUES (?,?)", (key,json.dumps(vector)))
                    vectors[key] = vector
        self.entries = [(item, vectors.get(v), vectors.get(t)) for item,v,t in records]
        return sum(v is not None for _,v,_ in self.entries)

    def search(self, query):
        if not query.strip() or len(query)>500:
            raise ValueError("查询须为 1 至 500 字")
        if not any(v is not None for _,v,_ in self.entries):
            raise ValueError("请先为素材建立多模态索引")
        q = self.vector("text", query.encode(), True)
        hits = []
        for item, visual, text in self.entries:
            if visual is None or len(visual) != len(q):
                continue
            labels = [t for t in item["tags"] if tag_matches(t,query)]
            v = cosine(q,visual) if visual else 0
            t = cosine(q,text) if text else 0
            if not labels and max(v,t)<.35:
                continue
            score = .55*v + .30*t + .15*min(1,sum(map(len,labels))/4)
            reasons = labels + [f"视觉 {v:.3f}",f"描述 {t:.3f}"]
            hits.append(dict(item, score=round(score,5), matches=reasons))
        return sorted(hits,key=lambda x:(-x["score"],x["id"]))[:5]
