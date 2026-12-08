"""MVP gate scorecard (CLAUDE.md section 6) from stored eval runs. No API calls.

For each bar it picks the newest qualifying run in evals/runs and says which run the number came from:
  extract / classify / pipeline: newest run covering the most cases (the full 50-case set);
  pipeline must have run the verifier (step 6), since the bars are about final letters;
  planted / defects: newest run.
Time to draft: a batch run cannot time the first draft per case (it waits in the Batch API queue), so the
time bar uses live (non-batch) pipeline runs where every step was timed, and reports the sample size.
"""

from __future__ import annotations

import json
import statistics
from pathlib import Path

DRAFT_LIMIT_S = 300  # < 5 minutes


def _runs(runs_dir: Path, step: str) -> list[tuple[Path, dict]]:
    out = []
    for d in sorted(runs_dir.glob(f"*-{step}")):
        f = d / "summary.json"
        if f.exists():
            out.append((d, json.loads(f.read_text(encoding="utf-8"))))
    return out


def _fullest(runs: list[tuple[Path, dict]]) -> tuple[Path, dict] | None:
    return max(runs, key=lambda r: (r[1].get("cases", 0), r[0].name)) if runs else None


def _rows(run: Path) -> list[dict]:
    f = run / "results.jsonl"
    return [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()] if f.exists() else []


def _bar(name: str, target: str, value: str, ok: bool | None, source: str, note: str = "") -> dict:
    return {"bar": name, "target": target, "value": value,
            "status": "PASS" if ok else "FAIL" if ok is not None else "NO DATA", "source": source, "note": note}


def case_seconds(row: dict) -> float:
    return round(sum(row.get("timings", {}).values()), 1)


def scorecard(runs_dir: Path) -> list[dict]:
    bars = []
    pipe = _fullest([r for r in _runs(runs_dir, "pipeline") if r[1].get("verify")])
    ext = _fullest(_runs(runs_dir, "extract"))
    cls = _fullest(_runs(runs_dir, "classify"))
    planted = _runs(runs_dir, "planted")[-1:] or [None]
    defects = _runs(runs_dir, "defects")[-1:] or [None]

    def src(r):
        return f"{r[0].name} ({r[1].get('cases', '?')} cases)" if r else "-"

    if pipe:
        s = pipe[1]
        bars.append(_bar("Fabricated citations", "0", str(s["fabricated_citations"]), s["fabricated_citations"] == 0,
                         src(pipe), f"quotes not found word for word: {s.get('unsupported_quotes', 0)} of "
                                    f"{s.get('quotes', 0)} (all flagged to the reviewer)"))
    else:
        bars.append(_bar("Fabricated citations", "0", "-", None, "-"))

    if planted[0]:
        s = planted[0][1]
        traps = {k: v for k, v in s["by_kind"].items() if k.startswith("trap_")}
        t_caught = sum(int(v.split("/")[0]) for v in traps.values())
        t_total = sum(int(v.split("/")[1]) for v in traps.values())
        bars.append(_bar("Planted errors caught", ">= 95%", f"{s['caught']}/{s['planted']} = {s['catch_rate']:.1%}",
                         s["catch_rate"] >= 0.95, src(planted[0]),
                         f"trap cases {t_caught}/{t_total}; false alarms {s['false_alarm_rate']:.1%}"))
    else:
        bars.append(_bar("Planted errors caught", ">= 95%", "-", None, "-"))

    if cls:
        a = cls[1]["denial_type_accuracy"]
        bars.append(_bar("Denial-type accuracy", ">= 90%", f"{a:.1%}", a >= 0.90, src(cls),
                         f"urgent {cls[1].get('urgent_accuracy', 0):.0%}, action {cls[1].get('action_accuracy', 0):.0%}"))
    else:
        bars.append(_bar("Denial-type accuracy", ">= 90%", "-", None, "-"))

    if ext:
        s = ext[1]
        bars.append(_bar("Paperwork fields correct or flagged", "100%, 0 silent errors",
                         f"{s['paperwork_pass_rate']:.0%}, silent errors {s['silent_errors']}",
                         s["paperwork_pass_rate"] == 1.0 and s["silent_errors"] == 0, src(ext),
                         f"exact {s['paperwork_exact_rate']:.0%}; flagged missing {s['flagged_missing']} "
                         f"(sources: {'+'.join(s.get('sources', []))})"))
    else:
        bars.append(_bar("Paperwork fields correct or flagged", "100%", "-", None, "-"))

    if pipe:
        s = pipe[1]
        bars.append(_bar("Rule coverage (>= 1 rule answering the denial)", "100% of draft_letter cases",
                         f"{s['any_rule_rate']:.0%}", s["any_rule_rate"] == 1.0, src(pipe),
                         f"share of all must_cite_rules cited: {s['rule_coverage']:.1%}"))
        bars.append(_bar("Gap flagging", "100% of weak-evidence cases", f"{s['gap_flagging']:.0%}",
                         s["gap_flagging"] == 1.0, src(pipe)))

    if defects[0]:
        s = defects[0][1]
        bars.append(_bar("Defect recall / false positives", "100% / 0",
                         f"{s['defect_recall']:.0%} / {s['false_positives']}",
                         s["defect_recall"] == 1.0 and s["false_positives"] == 0, src(defects[0]),
                         f"{s['labelled_defects']} labelled defects"))
    else:
        bars.append(_bar("Defect recall / false positives", "100% / 0", "-", None, "-"))

    # time to draft
    live = [(d, r) for d, s in _runs(runs_dir, "pipeline") if s.get("verify") and not s.get("batch")
            for r in _rows(d) if "draft" in r.get("timings", {})]
    if live:
        secs = [case_seconds(r) for _, r in live]
        med, mx = statistics.median(secs), max(secs)
        bars.append(_bar("Time to draft (upload to verified draft)", f"< {DRAFT_LIMIT_S // 60} min",
                         f"median {med:.0f}s, max {mx:.0f}s", mx < DRAFT_LIMIT_S,
                         f"{len(live)} live cases in {len({d.name for d, _ in live})} runs",
                         "small live sample; the full run used the Batch API" if len(live) < 50 else ""))
    else:
        bars.append(_bar("Time to draft", f"< {DRAFT_LIMIT_S // 60} min", "-", None, "-", "no live timed run"))
    if pipe:
        secs = [case_seconds(r) for r in _rows(pipe[0])]
        if secs and pipe[1].get("batch"):
            over = sum(1 for s in secs if s >= DRAFT_LIMIT_S)
            bars[-1]["note"] = (bars[-1]["note"] + "; " if bars[-1]["note"] else "") + (
                f"full run without the first draft: median {statistics.median(secs):.0f}s, max {max(secs):.0f}s"
                f"{f', {over} case(s) already over the limit' if over else ''}")
            if over:
                bars[-1]["status"] = "FAIL"
    return bars


def render(bars: list[dict]) -> str:
    w = max(len(b["bar"]) for b in bars)
    lines = [f"{'BAR'.ljust(w)}  STATUS   VALUE (target)", "-" * (w + 40)]
    for b in bars:
        lines.append(f"{b['bar'].ljust(w)}  {b['status'].ljust(7)}  {b['value']}  (target {b['target']})")
        lines.append(f"{''.ljust(w)}           from {b['source']}" + (f"; {b['note']}" if b["note"] else ""))
    passed = sum(b["status"] == "PASS" for b in bars)
    lines.append("-" * (w + 40))
    lines.append(f"{passed}/{len(bars)} bars pass")
    return "\n".join(lines)
