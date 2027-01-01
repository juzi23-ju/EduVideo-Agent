"""Shared cumulative budget ledger (output/tts-usage.json).

TTS/scriptgen already write this ledger with a "kind" field; batch3
providers (VLM review, ASR) reuse the same file and the same hard cap
(configured limit: 1 CNY cumulative). Old entries without "kind" still count.
"""
from __future__ import annotations

from contextvars import ContextVar
import json
import time
import math
import os
import sqlite3
import uuid
from contextlib import contextmanager, closing
from pathlib import Path


_job = ContextVar("billing_job", default=None)
_run = ContextVar("billing_run", default=None)


@contextmanager
def billing_scope(job_id, run_id=None):
    job_token = _job.set(job_id)
    run_token = _run.set(run_id)
    try:
        yield
    finally:
        _run.reset(run_token)
        _job.reset(job_token)


def billing_summary(data, job_id, run_id=None):
    def belongs(entry):
        return entry.get("job_id") == job_id and (run_id is None or entry.get("run_id") == run_id)
    totals = {}
    alerts = 0
    for entry in data.get("entries", []):
        if belongs(entry):
            key = entry["kind"]
            totals[key] = round(totals.get(key, 0) + entry["estimated_cny"], 6)
            alerts += int(entry.get("over_reservation", False))
    pending = sum(h["amount"] for h in data.get("pending", {}).values() if belongs(h))
    return dict(by_kind=totals, estimated_cny=round(sum(totals.values()), 6),
                pending_cny=round(pending, 6), over_reservations=alerts)


def ledger_file(default):
    return Path(os.environ.get("EDU_LEDGER_PATH") or default)


def attribution(hold, amount):
    return dict(job_id=hold.get("job_id"), run_id=hold.get("run_id"), started_at=hold["time"],
                elapsed_seconds=round(time.time()-hold["time"],3),
                reserved_cny=hold["amount"], over_reservation=amount > hold["amount"] + 1e-12)


class BudgetExceeded(RuntimeError):
    pass


class BudgetLedger:
    def __init__(self, ledger_path: str | Path, budget_cny: float = 1.0):
        self.ledger_path = Path(ledger_path)
        self.budget_cny = float(budget_cny)

    def _load(self) -> dict:
        if self.ledger_path.exists():
            return json.loads(self.ledger_path.read_text(encoding="utf-8"))
        return {"budget_cny": self.budget_cny, "total_estimated_cny": 0.0,
                "entries": []}

    def snapshot(self):
        db_path = Path(str(self.ledger_path) + ".sqlite3")
        if db_path.exists():
            with closing(sqlite3.connect(db_path, timeout=15)) as db:
                if db.execute("SELECT 1 FROM sqlite_master WHERE name='snapshot'").fetchone():
                    row = db.execute("SELECT data FROM snapshot WHERE id=1").fetchone()
                    if row:
                        return json.loads(row[0])
        return self._load()

    def reconcile(self, key, amount, note):
        if not note.strip() or not math.isfinite(amount) or amount < 0:
            raise ValueError("Provide a billing reference and a nonnegative amount")
        with self._transaction() as data:
            if key not in data["pending"]:
                raise ValueError("Unknown or previously settled reservation")
            hold = data["pending"][key]
            if time.time() - hold["time"] < 1800:
                raise ValueError("Reservation is less than 30 minutes old")
            data["pending"].pop(key)
            data["entries"].append(dict(
                time=time.strftime("%Y-%m-%d %H:%M:%S"), kind=hold["kind"],
                reservation=key, model="manual", billing_reference=note.strip(),
                estimated_cny=round(amount, 6), **attribution(hold, amount)))
            data["total_estimated_cny"] = round(data["total_estimated_cny"] + amount, 6)

    def total_estimated_cny(self) -> float:
        return float(self.snapshot().get("total_estimated_cny", 0.0))

    @contextmanager
    def _transaction(self):
        path = self.ledger_path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(str(path) + ".sqlite3", timeout=15)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS snapshot (id INTEGER PRIMARY KEY, data TEXT)")
            row = db.execute("SELECT data FROM snapshot WHERE id=1").fetchone()
            data = json.loads(row[0]) if row else self._load()
            data.setdefault("pending", {})
            yield data
            payload = json.dumps(data, ensure_ascii=False, indent=2)
            db.execute("INSERT OR REPLACE INTO snapshot VALUES (1,?)", (payload,))
            # Serialize exports under the same writer lock. SQLite is authoritative.
            tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
            tmp.write_text(payload, encoding="utf-8")
            os.replace(tmp, path)

    def reserve(self, amount: float, kind: str, *, requires_key=False) -> str:
        if not math.isfinite(amount) or amount < 0 or not 0 <= self.budget_cny <= 1:
            raise ValueError("Invalid amount or budget (maximum 1 CNY)")
        key = uuid.uuid4().hex
        with self._transaction() as data:
            pending = data["pending"]
            spent = float(data["total_estimated_cny"])
            held = sum(item["amount"] for item in pending.values())
            if not spent + held + amount <= self.budget_cny:
                raise BudgetExceeded(
                    f"{kind} budget gate: cumulative estimated {spent:.6f} + "
                    f"pending {held:.6f} + {amount:.6f} CNY would exceed cap "
                    f"{self.budget_cny:.2f} CNY; refusing to call API")
            if requires_key and not (os.getenv("BAILIAN_API_KEY") or os.getenv("DASHSCOPE_API_KEY")):
                raise RuntimeError("未配置模型密钥，未发起调用或占用预算")
            data["budget_cny"] = self.budget_cny
            pending[key] = {"job_id": _job.get() or os.getenv("EDU_JOB_ID"), "run_id": _run.get(), "kind": kind, "amount": amount, "time": time.time()}
        return key

    def record(self, key: str, kind: str, model: str, cost_cny: float, **extra):
        if not math.isfinite(cost_cny) or cost_cny < 0:
            raise ValueError("Invalid cost")
        with self._transaction() as data:
            hold = data["pending"].pop(key)
            if hold["kind"] != kind:
                raise ValueError("Wrong reservation type")
            data["entries"].append(dict(
                time=time.strftime("%Y-%m-%d %H:%M:%S"), kind=kind, model=model,
                estimated_cny=round(cost_cny, 6), reservation=key, **attribution(hold, cost_cny), **extra))
            data["total_estimated_cny"] = round(
                data["total_estimated_cny"] + cost_cny, 6)
