"""Shared cumulative budget ledger (output/tts-usage.json).

TTS/scriptgen already write this ledger with a "kind" field; batch3
providers (VLM review, ASR) reuse the same file and the same hard cap
(tony approved 1 CNY cumulative). Old entries without "kind" still count.
"""
from __future__ import annotations

import json
import time
from pathlib import Path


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

    def total_estimated_cny(self) -> float:
        return float(self._load().get("total_estimated_cny", 0.0))

    def check(self, upper_bound_cny: float, what: str) -> None:
        total = self.total_estimated_cny()
        if total + upper_bound_cny > self.budget_cny:
            raise BudgetExceeded(
                f"{what} budget gate: cumulative estimated {total:.4f} + "
                f"upper bound {upper_bound_cny:.4f} CNY would exceed cap "
                f"{self.budget_cny:.2f} CNY; refusing to call API")

    def record(self, kind: str, model: str, cost_cny: float,
               **extra) -> None:
        ledger = self._load()
        ledger["budget_cny"] = self.budget_cny
        entry = {"time": time.strftime("%Y-%m-%d %H:%M:%S"),
                 "kind": kind, "model": model,
                 "estimated_cny": round(float(cost_cny), 6)}
        entry.update(extra)
        ledger["entries"].append(entry)
        ledger["total_estimated_cny"] = round(
            sum(e["estimated_cny"] for e in ledger["entries"]), 6)
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self.ledger_path.write_text(
            json.dumps(ledger, ensure_ascii=False, indent=2),
            encoding="utf-8")
