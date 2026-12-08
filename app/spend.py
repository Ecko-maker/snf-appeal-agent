"""API spend cap for live runs started from the app (CLAUDE.md section 9: total in evals/cost_log.csv, cap $30).

Before a live pipeline run: refuse when the logged total plus a worst-case run estimate would pass the cap.
After the run (finished or failed): append one row with what the run's model calls cost, read from the case's own
step logs, so app runs count toward the same total as eval runs.

COST_LOG (env) points somewhere else, e.g. tests; SPEND_CAP_USD (env) overrides the cap (Noah decides, not code).
"""

from __future__ import annotations

import csv
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Iterable

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_COST_LOG = ROOT / "evals" / "cost_log.csv"
DEFAULT_CAP_USD = 30.0
RUN_ESTIMATE_USD = 0.40  # a live run costs about $0.17; a run with two redraft rounds can reach about $0.35
COLUMNS = ["timestamp", "step", "model", "effort", "sources", "cases", "calls", "errors", "input_tokens",
           "output_tokens", "cache_read_tokens", "cost_usd", "mean_latency_s"]


class SpendCapReached(RuntimeError):
    """Starting another live run could push the logged API spend past the cap."""


def cost_log() -> Path:
    return Path(os.environ.get("COST_LOG") or DEFAULT_COST_LOG)


def cap() -> float:
    try:
        return float(os.environ.get("SPEND_CAP_USD") or DEFAULT_CAP_USD)
    except ValueError:
        return DEFAULT_CAP_USD


def spent(path: Path | None = None) -> float:
    path = path or cost_log()
    if not path.exists():
        return 0.0
    with path.open(newline="", encoding="utf-8") as f:
        return round(sum(float(r.get("cost_usd") or 0) for r in csv.DictReader(f)), 6)


def check(estimate: float = RUN_ESTIMATE_USD, path: Path | None = None) -> None:
    total, limit = spent(path), cap()
    if total + estimate > limit:
        raise SpendCapReached(
            f"Spend cap reached: ${total:.2f} of the ${limit:.2f} API budget is used, and a run can cost up to "
            f"${estimate:.2f}. No model call was made. Ask the project owner before raising the cap.")


# ------------------------------------------------------------------ what one run cost
def _records(obj: Any) -> Iterable[dict]:
    """Every CallRecord (dict with step, model, cost_usd and token counts) anywhere in a step log."""
    if isinstance(obj, dict):
        if {"step", "model", "input_tokens", "output_tokens", "cost_usd"} <= obj.keys():
            yield obj
            return
        for v in obj.values():
            yield from _records(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _records(v)


def _load(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def run_calls(case_dir: Path, since: float = 0.0) -> list[dict]:
    """The model calls of the run that started at `since` (epoch seconds), from the step logs it wrote.
    06_verify holds every draft and verify call of the final result, so 05_draft is counted only without it
    (a run that failed during verification: its verify calls are unknown and not counted)."""
    def fresh(name: str) -> Any:
        p = case_dir / name
        return _load(p) if p.exists() and p.stat().st_mtime >= since - 1 else None

    calls: list[dict] = []
    for name in ("02_extract.json", "03_classify.json", "04_defects.json"):
        calls += list(_records(fresh(name)))
    verified = fresh("06_verify.json")
    if isinstance(verified, dict):  # "verification" repeats history[-1]: count draft, earlier drafts and history only
        calls += list(_records([verified.get("draft"), verified.get("earlier_draft_calls"), verified.get("history")]))
    else:
        calls += list(_records(fresh("05_draft.json")))
    return calls


def record(calls: list[dict], *, ok: bool, path: Path | None = None, note: str = "app") -> dict:
    """Append one row for a live app run. Returns the row."""
    path = path or cost_log()
    models = sorted({c["model"] for c in calls})
    row = {"timestamp": datetime.now().isoformat(timespec="seconds"), "step": "app_run",
           "model": "+".join(models) or "-", "effort": "", "sources": note, "cases": 1, "calls": len(calls),
           "errors": 0 if ok else 1, "input_tokens": sum(c.get("input_tokens") or 0 for c in calls),
           "output_tokens": sum(c.get("output_tokens") or 0 for c in calls),
           "cache_read_tokens": sum(c.get("cache_read_input_tokens") or 0 for c in calls),
           "cost_usd": round(sum(c.get("cost_usd") or 0 for c in calls), 6),
           "mean_latency_s": round(sum(c.get("latency_s") or 0 for c in calls) / len(calls), 3) if calls else 0}
    new = not path.exists()
    header = COLUMNS
    if not new:
        with path.open(newline="", encoding="utf-8") as f:
            header = next(csv.reader(f), None) or COLUMNS
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=header, extrasaction="ignore")
        if new:
            w.writeheader()
        w.writerow(row)
    return row
