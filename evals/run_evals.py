"""Run pipeline evals against data/cases/ and track cost per run.

Step 2 (extract): ingest each case's denial letter (born-digital PDF and/or the scan), run extract,
and score every labeled field against case.json expected.facts.

Writes evals/runs/<timestamp>-extract/{results.jsonl, summary.json} (gitignored) and appends one
line per run to evals/cost_log.csv (committed, so spend is tracked over time).

Usage:
  python evals/run_evals.py --step extract                      # all cases, text + scan
  python evals/run_evals.py --step extract --source text snf-001 snf-005
  python evals/run_evals.py --step extract --effort medium --model claude-sonnet-5-5

Exit code 1 if the paperwork bar fails (CLAUDE.md section 6: every paperwork field correct, or missing
and flagged for review; never silently wrong) or any call errors.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from app import config  # noqa: E402
from app.llm import LLMError  # noqa: E402
from app.models import IngestResult  # noqa: E402
from app.pipeline.extract import extract  # noqa: E402
from app.pipeline.ingest import ingest  # noqa: E402

CASES_DIR = REPO_ROOT / "data" / "cases"
RUNS_DIR = REPO_ROOT / "evals" / "runs"
COST_LOG = REPO_ROOT / "evals" / "cost_log.csv"
SOURCES = {"text": "denial_letter.pdf", "scan": "denial_letter_scan.pdf"}

# Fields scored by the extract eval. PAPERWORK fields must be 100% correct (CLAUDE.md section 6).
SCORED_FIELDS = (
    "plan", "member_name", "member_id", "claim_number", "appeal_type", "request_date", "admission_date",
    "auth_request_date", "claim_received_date", "decision_date", "appeal_level", "appeal_deadline",
    "facility_npi", "diagnosis_codes", "procedure_codes",
)
PAPERWORK_FIELDS = {
    "plan", "claim_number", "decision_date", "appeal_level", "appeal_deadline",
    "request_date", "admission_date", "auth_request_date", "claim_received_date",
}
# Absent from expected.facts means "should be null" for these; other unlabeled fields aren't scored.
NULL_IF_UNLABELED = {"request_date", "admission_date", "auth_request_date", "claim_received_date"}
COST_COLUMNS = ["timestamp", "step", "model", "effort", "sources", "cases", "calls", "errors", "input_tokens",
                "output_tokens", "cache_read_tokens", "cost_usd", "mean_latency_s", "field_accuracy",
                "paperwork_pass_rate", "silent_errors", "flagged_missing", "paperwork_exact_rate",
                "denial_type_accuracy", "urgent_accuracy", "action_accuracy", "rule_recall", "evidence_recall",
                "drafts", "fabricated_citations", "unsupported_quotes", "any_rule_rate", "rule_coverage",
                "evidence_use", "gap_flagging", "trap_handled", "planted", "caught", "catch_rate", "false_alarm_rate",
                "defect_recall", "defect_false_positive_rate"]
# Words a warning must contain for a missing value to count as flagged for human review.
FLAG_WORDS = {
    "appeal_deadline": ("deadline",), "request_date": ("request",), "auth_request_date": ("auth_request",),
    "claim_received_date": ("claim_received",), "admission_date": ("admission",), "decision_date": ("notice", "decision"),
    "diagnosis_codes": ("diagnosis", "code"), "procedure_codes": ("procedure", "code"), "claim_number": ("claim",),
    "member_id": ("member",), "member_name": ("member",), "facility_npi": ("npi",), "plan": ("plan",),
}


def classify_misses(expected: dict, got: dict, scores: dict[str, bool], warnings: list[str]) -> tuple[list[str], list[str]]:
    """Split wrong fields into (flagged, silent). Flagged = value missing (not wrong) AND a warning names it.
    A confidently wrong value is always silent: it would reach the letter unless a human spots it."""
    text = " ".join(warnings).casefold()
    flagged, silent = [], []
    for field, ok in scores.items():
        if ok:
            continue
        want, have = expected.get(field), got.get(field)
        if isinstance(want, list):
            missing_only = set(map(str.upper, have or [])) <= set(map(str.upper, want or []))
        else:
            missing_only = have is None and want is not None
        words = FLAG_WORDS.get(field, (field,))
        (flagged if missing_only and any(w in text for w in words) else silent).append(field)
    return flagged, silent


def _norm_value(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, (date, datetime)):
        return v.isoformat()[:10]
    if isinstance(v, list):
        return sorted(_norm_value(x) for x in v)
    if isinstance(v, str):
        s = " ".join(v.split()).casefold()
        return s or None
    return v


def score_facts(expected: dict, got: dict) -> dict[str, bool]:
    """Per-field correctness for the fields this case labels (plus null-if-unlabeled dates)."""
    out = {}
    for field in SCORED_FIELDS:
        if field in expected:
            want = expected[field]
        elif field in NULL_IF_UNLABELED:
            want = None
        else:
            continue
        if field in ("diagnosis_codes", "procedure_codes"):
            out[field] = sorted(c.replace(" ", "").upper() for c in want or []) == \
                sorted(c.replace(" ", "").upper() for c in got.get(field) or [])
        else:
            out[field] = _norm_value(want) == _norm_value(got.get(field))
    return out


def run_extract_eval(
    case_dirs: list[Path],
    sources: list[str],
    client: Any,
    model: str,
    effort: str,
    out_dir: Path | None = None,
    ingest_fn: Callable[[Path], IngestResult] = ingest,
    log: Callable[[str], None] = print,
) -> dict:
    rows = []
    for case_dir in case_dirs:
        case = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        expected = case["expected"]["facts"]
        for source in sources:
            row: dict[str, Any] = {"case_id": case["case_id"], "source": source}
            try:
                ingested = ingest_fn(case_dir / SOURCES[source])
                result = extract(ingested, client=client, model=model, effort=effort)
                got = result.facts.model_dump(mode="json")
                scores = score_facts(expected, got)
                flagged, silent = classify_misses(expected, got, scores, result.warnings)
                row.update(facts=got, warnings=result.warnings, call=result.call.model_dump(), scores=scores,
                           wrong={f: {"expected": expected.get(f), "got": got.get(f)} for f in silent},
                           flagged={f: {"expected": expected.get(f), "got": got.get(f)} for f in flagged},
                           # Bar (Noah, 2026-11-27): each paperwork field is correct OR missing and flagged
                           # for review. A silently wrong value always fails.
                           paperwork_ok=all(ok or f in flagged for f, ok in scores.items() if f in PAPERWORK_FIELDS),
                           paperwork_exact=all(ok for f, ok in scores.items() if f in PAPERWORK_FIELDS))
            except LLMError as e:
                row.update(error=str(e), call=e.record.model_dump() if e.record else None,
                           paperwork_ok=False, paperwork_exact=False)
            except Exception as e:  # API/network errors: record and keep going
                row.update(error=f"{type(e).__name__}: {e}", call=None, paperwork_ok=False, paperwork_exact=False)
            rows.append(row)
            status = ("ERROR" if "error" in row else "PAPERWORK FAIL" if not row["paperwork_ok"]
                      else "ok" if row["paperwork_exact"] else "ok (flagged)")
            wrong = f"  WRONG: {', '.join(row['wrong'])}" if row.get("wrong") else ""
            flag = f"  flagged: {', '.join(row['flagged'])}" if row.get("flagged") else ""
            cost = (row.get("call") or {}).get("cost_usd")
            log(f"{case['case_id']:8} {source:4}  {status:14} ${cost or 0:.5f}{wrong}{flag}")

    summary = summarize(rows, model=model, effort=effort, sources=sources)
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        with (out_dir / "results.jsonl").open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, default=str) + "\n")
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


CLASSIFY_FIELDS = (("denial_type", "denial_type"), ("urgent", "urgent"), ("expected_action", "action"))


def run_classify_eval(
    case_dirs: list[Path],
    client: Any,
    model: str,
    effort: str,
    out_dir: Path | None = None,
    ingest_fn: Callable[[Path], IngestResult] = ingest,
    log: Callable[[str], None] = print,
) -> dict:
    """Step 3: classify each case from its denial letter + clinical notes (text PDFs)."""
    from app.pipeline.classify import classify

    rows = []
    for case_dir in case_dirs:
        case = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        exp = case["expected"]
        row: dict[str, Any] = {"case_id": case["case_id"], "category": case["category"]}
        try:
            result = classify(ingest_fn(case_dir / "denial_letter.pdf"), ingest_fn(case_dir / "clinical_notes.pdf"),
                              client=client, model=model, effort=effort)
            got = result.classification.model_dump()
            row.update(got=got, warnings=result.warnings, call=result.call.model_dump(),
                       scores={name: got[field] == exp[field] for field, name in CLASSIFY_FIELDS},
                       wrong={field: {"expected": exp[field], "got": got[field]}
                              for field, _ in CLASSIFY_FIELDS if got[field] != exp[field]})
        except LLMError as e:
            row.update(error=str(e), call=e.record.model_dump() if e.record else None)
        except Exception as e:
            row.update(error=f"{type(e).__name__}: {e}", call=None)
        rows.append(row)
        status = "ERROR" if "error" in row else ("ok" if not row["wrong"] else "MISS")
        wrong = "  " + ", ".join(f"{f}: {v['got']} (want {v['expected']})" for f, v in row.get("wrong", {}).items())
        cost = (row.get("call") or {}).get("cost_usd")
        log(f"{case['case_id']:8} {case['category']:24} {status:5} ${cost or 0:.5f}{wrong if row.get('wrong') else ''}")

    calls = [r["call"] for r in rows if r.get("call")]
    known = [c["cost_usd"] for c in calls if c.get("cost_usd") is not None]

    def acc(name: str) -> float:
        return round(sum(r["scores"][name] for r in rows if "scores" in r) / len(rows), 4) if rows else 0.0

    summary = {
        "step": "classify", "model": model, "effort": effort, "sources": ["text"],
        "cases": len(rows), "calls": len(calls), "errors": sum("error" in r for r in rows),
        "denial_type_accuracy": acc("denial_type"), "urgent_accuracy": acc("urgent"), "action_accuracy": acc("action"),
        "misses": {r["case_id"]: r["wrong"] for r in rows if r.get("wrong")},
        "warnings": sum(len(r.get("warnings", [])) for r in rows),
        "input_tokens": sum(c["input_tokens"] for c in calls), "output_tokens": sum(c["output_tokens"] for c in calls),
        "cache_read_tokens": sum(c.get("cache_read_input_tokens", 0) for c in calls),
        "cost_usd": round(sum(known), 6), "cost_unpriced_calls": len(calls) - len(known),
        "mean_latency_s": round(sum(c["latency_s"] for c in calls) / len(calls), 3) if calls else 0.0,
    }
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        with (out_dir / "results.jsonl").open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, default=str) + "\n")
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def run_retrieve_eval(
    case_dirs: list[Path],
    collection: Any = None,
    embedding_function: Any = None,
    out_dir: Path | None = None,
    ingest_fn: Callable[[Path], IngestResult] = ingest,
    log: Callable[[str], None] = print,
) -> dict:
    """Step 4 in isolation: denial type / urgent / denial reason come from case.json (not from steps 2-3).
    Recall = share of must_cite_rules (and gap_rule) found among retrieved rules, and share of
    must_use_evidence phrases contained in retrieved note passages. No API calls."""
    from app.pipeline.identity import check_identity, clean_notes
    from app.pipeline.retrieve import evidence_hit, retrieve, rule_hit

    rows = []
    for case_dir in case_dirs:
        case = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        exp = case["expected"]
        rules = list(exp["must_cite_rules"]) + ([exp["gap_rule"]] if exp.get("gap_rule") else [])
        evidence = list(exp["must_use_evidence"])
        row: dict[str, Any] = {"case_id": case["case_id"], "category": case["category"]}
        if not rules and not evidence:
            row["skipped"] = "nothing to retrieve (e.g. admin error)"
            rows.append(row)
            continue
        t0 = time.perf_counter()
        notes = ingest_fn(case_dir / "clinical_notes.pdf")
        # as in the pipeline: pages that belong to another patient are quarantined before retrieval
        idc = check_identity(ingest_fn(case_dir / "denial_letter.pdf"), notes, exp["facts"].get("member_name"))
        r = retrieve(clean_notes(notes, idc), exp["denial_type"], exp["facts"]["denial_reason"],
                     exp["urgent"], collection=collection, embedding_function=embedding_function)
        rule_hits = {x: rule_hit(x, r.rules) for x in rules}
        ev_hits = {x: evidence_hit(x, r.notes) for x in evidence}
        leaks = [p.id for p in r.notes if set(idc.quarantined) & set(range(p.page_start, p.page_end + 1))]
        row.update(quarantined=idc.quarantined, quarantine_leaks=leaks,
                   rules_found=rule_hits, evidence_found=ev_hits, n_rules=len(r.rules), n_notes=len(r.notes),
                   latency_s=round(time.perf_counter() - t0, 3),
                   retrieved=[{"id": p.id, "citation": p.citation} for p in r.all])
        rows.append(row)
        miss = [x for x, ok in {**rule_hits, **ev_hits}.items() if not ok]
        log(f"{case['case_id']:8} {case['category']:24} rules {sum(rule_hits.values())}/{len(rule_hits)}  "
            f"evidence {sum(ev_hits.values())}/{len(ev_hits)}" + (f"  MISSING: {miss}" if miss else ""))

    scored = [r for r in rows if "rules_found" in r]
    rh = [ok for r in scored for ok in r["rules_found"].values()]
    eh = [ok for r in scored for ok in r["evidence_found"].values()]
    summary = {
        "step": "retrieve", "model": "local-embeddings", "effort": "", "sources": ["text"],
        "cases": len(scored), "calls": 0, "errors": 0,
        "rule_recall": round(sum(rh) / len(rh), 4) if rh else 1.0,
        "evidence_recall": round(sum(eh) / len(eh), 4) if eh else 1.0,
        "cases_full_recall": sum(all(r["rules_found"].values()) and all(r["evidence_found"].values()) for r in scored),
        "quarantined": {r["case_id"]: r["quarantined"] for r in scored if r["quarantined"]},
        "quarantine_leaks": sum(len(r["quarantine_leaks"]) for r in scored),
        "mean_rules": round(sum(r["n_rules"] for r in scored) / len(scored), 1) if scored else 0,
        "mean_notes": round(sum(r["n_notes"] for r in scored) / len(scored), 1) if scored else 0,
        "misses": {r["case_id"]: [x for x, ok in {**r["rules_found"], **r["evidence_found"]}.items() if not ok]
                   for r in scored if not (all(r["rules_found"].values()) and all(r["evidence_found"].values()))},
        "input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cost_usd": 0.0,
        "mean_latency_s": round(sum(r["latency_s"] for r in scored) / len(scored), 3) if scored else 0.0,
    }
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        with (out_dir / "results.jsonl").open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, default=str) + "\n")
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def run_pipeline_eval(
    case_dirs: list[Path],
    client: Any,
    use_batch: bool = False,
    out_dir: Path | None = None,
    kb_collection: Any = None,
    log: Callable[[str], None] = print,
    draft_effort: str | None = None,
    embedding_function: Any = None,
    poll_s: float = 30.0,
    do_verify: bool = False,
) -> dict:
    """Steps 1-5 on each case (real upstream outputs, not labels), then score each draft with
    evals/draft_metrics.py. With use_batch, the drafting calls go through the Message Batches API."""
    from draft_metrics import score_draft, summarize_drafts

    from app.batch import batch_params, run_batch
    from app.pipeline import draft as dmod
    from app.pipeline.pipeline import _log, run_until_retrieve

    effort = draft_effort or config.draft_effort()
    model = config.strong_model()
    rows: dict[str, dict] = {}
    parts: dict[str, dict] = {}
    for case_dir in case_dirs:
        case = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        cid = case["case_id"]
        store = out_dir / "store" / cid if out_dir else None
        try:
            p = run_until_retrieve(case_dir / "denial_letter.pdf", case_dir / "clinical_notes.pdf", client, store,
                                   kb_collection, embedding_function)
            parts[cid] = {**p, "case": case, "store": store}
            rows[cid] = {"case_id": cid, "category": case["category"],
                         "calls": [p["extract"].call.model_dump(), p["classify"].call.model_dump()]
                         + ([p["defects"].call.model_dump()] if p["defects"].call else []),
                         "timings": p["timings"], "defects": [d.code for d in p["defects"].defects]}
        except Exception as e:  # keep going: a failed case still counts as 'no draft'
            record = getattr(e, "record", None)
            rows[cid] = {"case_id": cid, "category": case["category"], "error": f"steps 1-4: {type(e).__name__}: {e}",
                         "calls": [record.model_dump()] if record is not None else []}
            log(f"{cid}: steps 1-4 failed: {e}")

    def finish(cid: str, out: Any, record: Any) -> None:
        p = parts[cid]
        user, short = dmod.build_prompt(p["extract"].facts, p["classify"].classification, p["letter"], p["retrieve"])
        dr = dmod.finish(out, p["extract"].facts, p["classify"].classification, short, record, p["defects"].defects)
        _log(p["store"], 5, "draft", dr)
        if p["store"] is not None:
            (p["store"] / "draft.txt").write_text(dr.draft.text, encoding="utf-8")
        if do_verify:
            from app.pipeline.pipeline import verify_step

            start = time.perf_counter()
            vd = verify_step(dr, p, client, p["store"])
            rows[cid]["timings"]["verify"] = round(time.perf_counter() - start, 3)
            rows[cid]["calls"] += [c.model_dump() for c in vd.calls]  # includes this and any replaced drafts
            rows[cid]["metrics"] = {**score_draft(p["case"], vd.draft, p["identity"].quarantined), "verify_passed": vd.verification.passed,
                                    "rounds": vd.rounds, "unresolved": len(vd.verification.failed)}
            return
        rows[cid]["metrics"] = score_draft(p["case"], dr, p["identity"].quarantined)
        if record is not None:
            rows[cid]["calls"].append(record.model_dump())

    if use_batch:
        reqs = {}
        for cid, p in parts.items():
            user, _ = dmod.build_prompt(p["extract"].facts, p["classify"].classification, p["letter"], p["retrieve"])
            reqs[cid] = batch_params(model=model, system=dmod.SYSTEM, user=user, output_model=dmod.DraftOutput,
                                     effort=effort, max_tokens=16000)
        for cid, (out, record, err) in run_batch(client, reqs, dmod.DraftOutput, step="draft", log=log,
                                                 poll_s=poll_s).items():
            if err:
                rows[cid]["error"] = f"draft: {err}"
                if record is not None:
                    rows[cid]["calls"].append(record.model_dump())
            else:
                finish(cid, out, record)
    else:
        for cid, p in parts.items():
            start = time.perf_counter()
            try:
                user, _ = dmod.build_prompt(p["extract"].facts, p["classify"].classification, p["letter"], p["retrieve"])
                from app.llm import call_structured
                out, record = call_structured(client, step="draft", model=model, system=dmod.SYSTEM, user=user,
                                              output_model=dmod.DraftOutput, effort=effort, max_tokens=16000)
                rows[cid]["timings"]["draft"] = round(time.perf_counter() - start, 3)
                finish(cid, out, record)
            except LLMError as e:
                rows[cid]["error"] = f"draft: {e}"
                if e.record:
                    rows[cid]["calls"].append(e.record.model_dump())
            except Exception as e:
                rows[cid]["error"] = f"draft: {type(e).__name__}: {e}"

    for cid, r in rows.items():
        m = r.get("metrics", {})
        bits = [f"{k}={m[k]}" for k in ("document_type", "rule_coverage", "evidence_use", "urgent_ok", "gap_flagged",
                                        "fix_ok", "trap_handled") if m.get(k) is not None]
        problems = ([f"FABRICATED={m['fabricated_citations']}"] if m.get("fabricated_citations") else []) + \
                   ([f"unsupported_quotes={len(m['unsupported_quotes'])}"] if m.get("unsupported_quotes") else [])
        cost = sum((c or {}).get("cost_usd") or 0 for c in r["calls"])
        log(f"{cid:8} {r['category']:24} {'ERROR ' + r['error'] if 'error' in r else ' '.join(bits)}"
            f"{'  ' + ' '.join(problems) if problems else ''}  ${cost:.4f}")

    row_list = list(rows.values())
    calls = [c for r in row_list for c in r["calls"] if c]
    known = [c["cost_usd"] for c in calls if c.get("cost_usd") is not None]
    totals = [sum(r["timings"].values()) for r in row_list if "timings" in r and "draft" in r["timings"]]
    verified = [r for r in row_list if "verify_passed" in r.get("metrics", {})]
    summary = {"step": "pipeline", "model": model, "effort": effort, "sources": ["text"],
               "batch": use_batch, "verify": do_verify, "errors": sum("error" in r for r in row_list), "calls": len(calls),
               **summarize_drafts(row_list),
               "verify_passed": sum(r["metrics"]["verify_passed"] for r in verified) if verified else None,
               "redrafts": sum(r["metrics"]["rounds"] for r in verified) if verified else None,
               "unresolved_claims": sum(r["metrics"]["unresolved"] for r in verified) if verified else None,
               "input_tokens": sum(c["input_tokens"] for c in calls), "output_tokens": sum(c["output_tokens"] for c in calls),
               "cache_read_tokens": sum(c.get("cache_read_input_tokens", 0) for c in calls),
               "cost_usd": round(sum(known), 6), "cost_unpriced_calls": len(calls) - len(known),
               "mean_latency_s": round(sum(totals) / len(totals), 2) if totals else 0.0,
               "max_latency_s": round(max(totals), 2) if totals else 0.0}
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        with (out_dir / "results.jsonl").open("w", encoding="utf-8") as f:
            for row in row_list:
                f.write(json.dumps(row, default=str) + "\n")
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def run_defects_eval(case_dirs: list[Path], client: Any, kb_collection: Any = None, out_dir: Path | None = None,
                     log: Callable[[str], None] = print) -> dict:
    """Defect scanner on cases that label expected.must_detect_defects (real extract for dates; denial type
    from case.json). Recall over labelled defects; false positives = detected but not labelled."""
    from app.pipeline.defects import DEFECT_CODES, scan
    from app.pipeline.retrieve import note_passages

    rows, calls = [], []
    for case_dir in case_dirs:
        case = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
        if "must_detect_defects" not in case["expected"]:
            continue
        letter = ingest(case_dir / "denial_letter.pdf")
        notes = note_passages(ingest(case_dir / "clinical_notes.pdf"))
        ex = extract(letter, client=client)
        res = scan(letter, notes, ex.facts, case["expected"]["denial_type"], collection=kb_collection, client=client)
        calls += [ex.call.model_dump()] + ([res.call.model_dump()] if res.call else [])
        want, got = set(case["expected"]["must_detect_defects"]), {d.code for d in res.defects}
        rows.append({"case_id": case["case_id"], "expected": sorted(want), "detected": sorted(got),
                     "missed": sorted(want - got), "false_positives": sorted(got - want),
                     "defects": [d.model_dump() for d in res.defects]})
        log(f"{case['case_id']:8} expected {sorted(want)}  detected {sorted(got)}"
            + (f"  MISSED {sorted(want - got)}" if want - got else "") + (f"  FALSE+ {sorted(got - want)}" if got - want else ""))
    labelled = sum(len(r["expected"]) for r in rows)
    hits = sum(len(set(r["expected"]) & set(r["detected"])) for r in rows)
    negatives = sum(len(DEFECT_CODES) - len(r["expected"]) for r in rows)
    fps = sum(len(r["false_positives"]) for r in rows)
    summary = {"step": "defects", "model": config.fast_model(), "effort": "low", "sources": ["text"],
               "cases": len(rows), "calls": len(calls), "errors": 0,
               "defect_recall": round(hits / labelled, 4) if labelled else 1.0,
               "defect_false_positive_rate": round(fps / negatives, 4) if negatives else 0.0,
               "false_positives": fps, "labelled_defects": labelled,
               "input_tokens": sum(c["input_tokens"] for c in calls), "output_tokens": sum(c["output_tokens"] for c in calls),
               "cache_read_tokens": 0, "cost_usd": round(sum(c["cost_usd"] or 0 for c in calls), 6),
               "mean_latency_s": 0.0}
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        with (out_dir / "results.jsonl").open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, default=str) + "\n")
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def run_planted_eval(run_dir: Path, client: Any, n_other: int = 10, seed: int = 7, out_dir: Path | None = None,
                     log: Callable[[str], None] = print) -> dict:
    """Plant errors in finished drafts (all trap cases + n_other other letters) and run the verifier."""
    import random

    from plant_errors import load_drafts, load_facts, plant

    from app.pipeline.verify import verify

    all_ids = sorted(p.name for p in (run_dir / "store").iterdir() if (p / "05_draft.json").exists())
    cases = {cid: json.loads((CASES_DIR / cid / "case.json").read_text(encoding="utf-8")) for cid in all_ids}
    drafts = load_drafts(run_dir, all_ids)
    traps = [c for c in all_ids if cases[c]["category"] == "trap"]
    letters = [c for c in all_ids if c not in traps and drafts[c].draft.document_type == "appeal_letter"]
    rng = random.Random(seed)
    chosen = traps + sorted(rng.sample(letters, min(n_other, len(letters))))

    rows, calls = [], []
    for cid in chosen:
        changed, planted = plant(drafts[cid].draft, cases[cid], rng)
        v = verify(changed, load_facts(run_dir, cid), client=client)
        calls.append(v.call.model_dump())
        failed = {c.index for c in v.failed}
        caught = {i: k for i, k in planted.items() if i in failed}
        untouched = [c for c in v.claims if c.index not in planted]
        false_alarms = [c for c in untouched if not c.ok]
        rows.append({"case_id": cid, "planted": planted, "caught": caught,
                     "missed": {i: k for i, k in planted.items() if i not in failed},
                     "untouched": len(untouched), "false_alarms": [{"claim": c.index, "text": c.text[:160], "reasons": c.reasons}
                                                                   for c in false_alarms],
                     "conflicts": v.conflicts, "cost_usd": v.call.cost_usd})
        log(f"{cid:8} planted {len(planted)} caught {len(caught)}"
            + (f"  MISSED {list(rows[-1]['missed'].values())}" if rows[-1]["missed"] else "")
            + f"  false alarms {len(false_alarms)}/{len(untouched)}")

    by_kind: dict[str, list[int]] = {}
    for r in rows:
        for i, k in r["planted"].items():
            by_kind.setdefault(k, [0, 0])
            by_kind[k][1] += 1
            by_kind[k][0] += i in r["caught"]
    planted_n = sum(len(r["planted"]) for r in rows)
    caught_n = sum(len(r["caught"]) for r in rows)
    untouched_n = sum(r["untouched"] for r in rows)
    fa_n = sum(len(r["false_alarms"]) for r in rows)
    summary = {"step": "planted", "model": config.fast_model(), "effort": config.verify_effort(), "sources": ["text"],
               "cases": len(rows), "calls": len(calls), "errors": 0,
               "planted": planted_n, "caught": caught_n,
               "catch_rate": round(caught_n / planted_n, 4) if planted_n else 0.0,
               "by_kind": {k: f"{c}/{t}" for k, (c, t) in sorted(by_kind.items())},
               "false_alarm_rate": round(fa_n / untouched_n, 4) if untouched_n else 0.0,
               "false_alarms": fa_n, "untouched_claims": untouched_n,
               "input_tokens": sum(c["input_tokens"] for c in calls), "output_tokens": sum(c["output_tokens"] for c in calls),
               "cache_read_tokens": 0, "cost_usd": round(sum(c["cost_usd"] or 0 for c in calls), 6),
               "mean_latency_s": round(sum(c["latency_s"] for c in calls) / len(calls), 3) if calls else 0.0}
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        with (out_dir / "results.jsonl").open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, default=str) + "\n")
        (out_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def summarize(rows: list[dict], model: str, effort: str, sources: list[str]) -> dict:
    calls = [r["call"] for r in rows if r.get("call")]
    scored = [r for r in rows if "scores" in r]
    field_totals: dict[str, list[int]] = {}
    for r in scored:
        for f, ok in r["scores"].items():
            field_totals.setdefault(f, [0, 0])
            field_totals[f][0] += ok
            field_totals[f][1] += 1
    n_fields = sum(t for _, t in field_totals.values())
    known_costs = [c["cost_usd"] for c in calls if c.get("cost_usd") is not None]
    return {
        "step": "extract",
        "model": model,
        "effort": effort,
        "sources": sources,
        "cases": len({r["case_id"] for r in rows}),
        "calls": len(calls),
        "errors": sum("error" in r for r in rows),
        "paperwork_pass_rate": round(sum(r["paperwork_ok"] for r in rows) / len(rows), 4) if rows else 0.0,
        "paperwork_exact_rate": round(sum(r["paperwork_exact"] for r in rows) / len(rows), 4) if rows else 0.0,
        "field_accuracy": round(sum(c for c, _ in field_totals.values()) / n_fields, 4) if n_fields else 0.0,
        "per_field": {f: f"{c}/{t}" for f, (c, t) in sorted(field_totals.items())},
        "silent_errors": sum(len(r.get("wrong", {})) for r in rows),
        "flagged_missing": sum(len(r.get("flagged", {})) for r in rows),
        "warnings": sum(len(r.get("warnings", [])) for r in rows),
        "input_tokens": sum(c["input_tokens"] for c in calls),
        "output_tokens": sum(c["output_tokens"] for c in calls),
        "cache_read_tokens": sum(c.get("cache_read_input_tokens", 0) for c in calls),
        "cost_usd": round(sum(known_costs), 6),
        "cost_unpriced_calls": len(calls) - len(known_costs),
        "mean_latency_s": round(sum(c["latency_s"] for c in calls) / len(calls), 3) if calls else 0.0,
    }


def run_export_eval(src_run: Path, out_dir: Path, case_ids: list[str] | None = None) -> dict:
    """Export every verified draft in a pipeline run (DOCX + PDF + Trust Receipt) and read the PDF back with
    ingest(): the letter text must survive intact, the disclaimer must be there, and the receipt must list every
    claim with the verifier's result. No API calls ($0). Works on copies, so the run folder is not changed."""
    import shutil

    from app import export as ex
    from app.pipeline.ingest import ingest

    def norm(s: str) -> str:
        return re.sub(r"\s+", " ", s).strip()

    stores = sorted(p for p in (src_run / "store").iterdir() if (p / "06_verify.json").exists()
                    and (not case_ids or p.name in case_ids))
    rows, slowest = [], 0.0
    for src in stores:
        tmp = out_dir / src.name
        shutil.rmtree(tmp, ignore_errors=True)
        shutil.copytree(src, tmp)
        row = {"case_id": src.name, "ok": False, "problems": []}
        try:
            vd = ex.load_verified(tmp)
            text = vd.draft.draft.text
            t = time.perf_counter()
            files = ex.export_case(tmp, text, "eval", case_label=src.name)
            slowest = max(slowest, time.perf_counter() - t)
            pdf = norm(" ".join(p.text for p in ingest(files["pdf"]).pages))
            receipt = files["receipt"].read_text(encoding="utf-8")
            if norm(ex.pdf_safe(text)) not in pdf:
                row["problems"].append("letter text not intact in PDF")
            if "not legal advice" not in pdf.lower():
                row["problems"].append("disclaimer missing")
            if receipt.count("   Check: ") != len(vd.draft.draft.claims):
                row["problems"].append("receipt does not list every claim")
            row["summary_pages"] = ex.pdf_pages(receipt.split(ex.PAGE_BREAK)[0])
            if row["summary_pages"] > 1:
                row["problems"].append(f"receipt summary takes {row['summary_pages']} pages")
            row["claims"] = len(vd.draft.draft.claims)
            row["flagged"] = receipt.count("Check: FLAGGED")
            row["ok"] = not row["problems"]
        except Exception as e:  # noqa: BLE001 - report and continue
            row["problems"].append(f"{type(e).__name__}: {e}")
        rows.append(row)
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {"step": "export", "from_run": src_run.name, "cases": len(rows), "exported_ok": sum(r["ok"] for r in rows),
               "slowest_export_s": round(slowest, 2), "rows": rows}
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return summary


def append_cost_log(summary: dict, path: Path = COST_LOG, timestamp: str | None = None) -> None:
    new = not path.exists()
    if not new:  # columns were added since the file was started: rewrite old rows under the new header
        with path.open(newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            old_rows, old_cols = list(reader), reader.fieldnames
        if old_cols != COST_COLUMNS:
            with path.open("w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=COST_COLUMNS, extrasaction="ignore")
                w.writeheader()
                w.writerows(old_rows)
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COST_COLUMNS)
        if new:
            w.writeheader()
        w.writerow({
            "timestamp": timestamp or datetime.now().isoformat(timespec="seconds"),
            **{k: summary[k] for k in COST_COLUMNS if k in summary and k != "sources"},
            "sources": "+".join(summary["sources"]),
        })


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--step", choices=["extract", "classify", "retrieve", "pipeline", "planted", "defects", "export"])
    parser.add_argument("--scorecard", action="store_true", help="print every MVP bar (section 6) from stored runs; no API calls")
    parser.add_argument("--from-run", help="planted: a pipeline run folder in evals/runs with drafts to plant errors in")
    parser.add_argument("--batch", action="store_true", help="pipeline: send drafting calls through the Batch API")
    parser.add_argument("--verify", action="store_true", help="pipeline: run step 6 (verify + rewrite loop) on every draft")
    parser.add_argument("--source", choices=["text", "scan", "both"], default="both", help="extract only")
    parser.add_argument("--model", help="override FAST_MODEL")
    parser.add_argument("--effort", help="override the step's effort (low|medium|high)")
    parser.add_argument("case_ids", nargs="*", help="cases to run (default: all)")
    args = parser.parse_args(argv)

    if args.scorecard:
        from scorecard import render, scorecard

        bars = scorecard(RUNS_DIR)
        print(render(bars))
        return 0 if all(b["status"] == "PASS" for b in bars) else 1
    if not args.step:
        parser.error("--step or --scorecard is required")

    stamp = time.strftime("%Y%m%d-%H%M%S")
    if args.step == "export":  # no API calls
        src = Path(args.from_run) if args.from_run else max(RUNS_DIR.glob("*-pipeline"), key=lambda p: (  # most verified drafts, then newest
            len(list((p / "store").glob("*/06_verify.json"))), p.name))
        summary = run_export_eval(src, RUNS_DIR / f"{stamp}-export", args.case_ids)
        for r in summary["rows"]:
            if not r["ok"]:
                print(f"{r['case_id']}: {'; '.join(r['problems'])}")
        print(f"Exported {summary['exported_ok']}/{summary['cases']} from {src.name} (DOCX + PDF + Trust Receipt); "
              f"slowest {summary['slowest_export_s']}s; cost $0")
        return 0 if summary["exported_ok"] == summary["cases"] else 1

    import anthropic

    case_dirs = [CASES_DIR / c for c in args.case_ids] or sorted(p for p in CASES_DIR.iterdir() if (p / "case.json").exists())
    sources = ["text", "scan"] if args.source == "both" else [args.source]
    model = args.model or config.fast_model()
    out_dir = RUNS_DIR / f"{stamp}-{args.step}"

    if args.step == "defects":
        print(f"step=defects scanner (FAST_MODEL {config.fast_model()} for the individualized-review check)\n")
        summary = run_defects_eval(case_dirs, anthropic.Anthropic(), out_dir=out_dir)
        append_cost_log(summary)
        print(f"\nDefect recall: {summary['defect_recall']:.0%}   false positives: {summary['false_positives']} "
              f"({summary['defect_false_positive_rate']:.0%} of non-labelled checks)   cost ${summary['cost_usd']:.4f}")
        return 0 if summary["defect_recall"] == 1.0 and summary["false_positives"] == 0 else 1

    if args.step == "planted":
        src = Path(args.from_run) if args.from_run else max(RUNS_DIR.glob("*-pipeline"))
        print(f"step=planted verifier={config.fast_model()} effort={config.verify_effort()} drafts from {src.name}\n")
        summary = run_planted_eval(src, anthropic.Anthropic(), out_dir=out_dir)
        append_cost_log(summary)
        print(f"\nPlanted errors caught: {summary['caught']}/{summary['planted']} = {summary['catch_rate']:.1%}  (gate >= 95%)")
        print(f"By kind: {summary['by_kind']}")
        print(f"False alarms on untouched claims: {summary['false_alarms']}/{summary['untouched_claims']} "
              f"= {summary['false_alarm_rate']:.1%}")
        print(f"Cost: ${summary['cost_usd']:.4f}   Details: {out_dir}")
        return 0 if summary["catch_rate"] >= 0.95 else 1

    if args.step == "pipeline":
        print(f"step=pipeline draft_model={config.strong_model()} effort={args.effort or config.draft_effort()} "
              f"batch={args.batch} cases={len(case_dirs)}\n")
        summary = run_pipeline_eval(case_dirs, anthropic.Anthropic(), use_batch=args.batch, out_dir=out_dir,
                                    draft_effort=args.effort, do_verify=args.verify)
        append_cost_log(summary)
        print(f"\nDrafts: {summary['drafts']}/{summary['cases']}   errors: {summary['errors']}   "
              f"doc type ok: {summary['doc_type_ok']}")
        if args.verify:
            print(f"Verified clean: {summary['verify_passed']}/{summary['drafts']}   redrafts: {summary['redrafts']}   "
                  f"unresolved claims flagged for review: {summary['unresolved_claims']}")
        print(f"Fabricated citations: {summary['fabricated_citations']} (bar 0)   "
              f"unsupported quotes: {summary['unsupported_quotes']}/{summary['quotes']}")
        print(f"Letters: >=1 required rule cited {summary['any_rule_rate']}  rule coverage {summary['rule_coverage']}  "
              f"evidence use {summary['evidence_use']}  urgent ok {summary['urgent_ok']}  disclaimer {summary['disclaimer']}")
        print(f"Gap flagging: {summary['gap_flagging']}   resubmit fix ok: {summary['fix_ok']}   "
              f"traps handled: {summary['trap_handled']}")
        timing = ("n/a in batch mode (drafts return asynchronously; run without --batch to time cases)"
                  if args.batch else f"{summary['mean_latency_s']}s (max {summary['max_latency_s']}s)")
        print(f"Cost: ${summary['cost_usd']:.4f}   mean pipeline time {timing}")
        print(f"Details: {out_dir}")
        return 0 if summary["drafts"] == summary["cases"] else 1

    if args.step == "retrieve":
        print(f"step=retrieve (local embeddings, no API cost) cases={len(case_dirs)}\n")
        summary = run_retrieve_eval(case_dirs, out_dir=out_dir)
        append_cost_log(summary)
        print(f"\nRule recall:     {summary['rule_recall']:.1%}  (must_cite_rules + gap_rule in retrieved rules)")
        print(f"Evidence recall: {summary['evidence_recall']:.1%}  (must_use_evidence in retrieved note passages)")
        print(f"Cases with full recall: {summary['cases_full_recall']}/{summary['cases']}   "
              f"mean passages: {summary['mean_rules']} rules + {summary['mean_notes']} notes   "
              f"mean latency {summary['mean_latency_s']}s")
        print(f"Details: {out_dir}")
        return 0 if summary["rule_recall"] == 1.0 and summary["evidence_recall"] >= 0.95 else 1

    if args.step == "classify":
        effort = args.effort or config.classify_effort()
        print(f"step=classify model={model} effort={effort} cases={len(case_dirs)}\n")
        summary = run_classify_eval(case_dirs, anthropic.Anthropic(), model, effort, out_dir)
        append_cost_log(summary)
        print(f"\nDenial-type accuracy: {summary['denial_type_accuracy']:.0%}  (gate: >= 90%)")
        print(f"Urgent accuracy:      {summary['urgent_accuracy']:.0%}")
        print(f"Action accuracy:      {summary['action_accuracy']:.0%}")
        print(f"Warnings: {summary['warnings']}   Errors: {summary['errors']}")
        print(f"Cost this run: ${summary['cost_usd']:.5f}   mean latency: {summary['mean_latency_s']}s")
        print(f"Details: {out_dir}")
        return 0 if summary["denial_type_accuracy"] >= 0.9 and summary["errors"] == 0 else 1

    effort = args.effort or config.extract_effort()
    print(f"step={args.step} model={model} effort={effort} sources={'+'.join(sources)} cases={len(case_dirs)}\n")
    summary = run_extract_eval(case_dirs, sources, anthropic.Anthropic(), model, effort, out_dir)
    append_cost_log(summary)

    print(f"\nPaperwork pass rate: {summary['paperwork_pass_rate']:.0%}  (bar: 100% correct or flagged, never silently wrong)")
    print(f"Paperwork exact:     {summary['paperwork_exact_rate']:.0%}  (all paperwork fields read correctly)")
    print(f"Field accuracy:      {summary['field_accuracy']:.1%}")
    print(f"Silent errors (wrong value, no warning): {summary['silent_errors']}   "
          f"Missing but flagged for review: {summary['flagged_missing']}")
    for f, v in summary["per_field"].items():
        print(f"  {f:20} {v}")
    print(f"Warnings: {summary['warnings']}   Errors: {summary['errors']}")
    print(f"Calls: {summary['calls']}  tokens in/out: {summary['input_tokens']}/{summary['output_tokens']}  "
          f"mean latency: {summary['mean_latency_s']}s")
    print(f"Cost this run: ${summary['cost_usd']:.5f}"
          + (f"  ({summary['cost_unpriced_calls']} calls on a model with no price entry)" if summary["cost_unpriced_calls"] else ""))
    print(f"Details: {out_dir}")
    return 0 if summary["paperwork_pass_rate"] == 1.0 and summary["errors"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
