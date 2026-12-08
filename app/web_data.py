"""Read-only views for the web UI (app/web/), served by the read-only endpoints in app/api.py.

Everything here only reads what the pipeline, the case store and the audit log already wrote: nothing changes
a case, and nothing touches the pipeline or the export logic. Member IDs leave this module masked (last 3
characters only) in every list view.
"""

from __future__ import annotations

import importlib.util
import json
import re
from datetime import date
from pathlib import Path

from app import config
from app import export as ex
from app.cases import CaseStore, TriageRow, _read

ROOT = Path(__file__).resolve().parents[1]
SOURCES_JSON = ROOT / "data" / "kb" / "sources.json"
RUNS_DIR = ROOT / "evals" / "runs"
EVAL_REPORT = ROOT / "evals" / "REPORT.md"
DEADLINE_SOON_DAYS = 45
VERSION = "v0.1-mvp"

# Every status a case can really have: the meta.json statuses in app/cases.py, plus "exported" (an approved
# case whose approved text was exported: CaseStore.triage's `done`). Label and tone for the badge.
STATUS = {"uploaded": ("Uploaded", "neutral"), "running": ("Drafting", "neutral"), "error": ("Run failed", "red"),
          "drafted": ("Drafted", "blue"), "edited": ("Edited", "amber"), "flagged": ("Flagged for review", "amber"),
          "approved": ("Approved", "green"), "exported": ("Exported", "violet")}

# Pipeline step logs (app/pipeline/pipeline.py), in the order they are written.
STEPS = [("01_ingest", "Reading the documents (text layer, OCR if needed)"),
         ("02_extract", "Extracting the paperwork facts"),
         ("03_classify", "Classifying the denial"),
         ("04_retrieve", "Finding the Medicare rules and matching clinical notes"),
         ("04_defects", "Scanning the notice for procedural defects"),
         ("05_draft", "Drafting the letter"),
         ("06_verify", "Checking every claim against its source")]

# The three outcomes (classify's expected_action -> the drafted document_type, app/pipeline/draft.py).
OUTCOME = {
    "appeal_letter": {"action": "draft_letter", "noun": "letter", "title": "Appeal letter",
                      "summary": "An appeal letter: every claim cites a rule or the case's own records."},
    "gap_report": {"action": "flag_gaps", "noun": "gap report", "title": "Evidence gap report",
                   "summary": "No appeal letter. The record does not yet support an appeal: the report lists what is "
                              "missing, and the Missing-Evidence Kit says what to request and gives a physician "
                              "letter template to complete."},
    "resubmit_note": {"action": "resubmit", "noun": "resubmission note", "title": "Resubmission note",
                      "summary": "No appeal letter. The denial is a paperwork error: the note says what is wrong on "
                                 "the request and the correct value from the record. Fix it and resubmit."},
}

FACT_FIELDS = [("plan", "Plan"), ("member_name", "Member"), ("member_id", "Member ID"),
               ("claim_number", "Claim number"), ("appeal_type", "Appeal type"), ("appeal_level", "Appeal level"),
               ("request_date", "Request date"), ("admission_date", "Admission date"),
               ("auth_request_date", "Auth request date"), ("claim_received_date", "Claim received"),
               ("decision_date", "Decision date"), ("appeal_deadline", "Appeal deadline"),
               ("facility_npi", "Facility NPI"), ("diagnosis_codes", "Diagnosis codes"),
               ("procedure_codes", "Procedure codes"), ("denial_reason", "Denial reason")]


# ------------------------------------------------------------------ small helpers
def mask_id(value: str | None) -> str:
    """Member ID with only its last 3 characters shown; short or missing IDs show nothing of the value."""
    if not value:
        return ""
    value = str(value).strip()
    return "•••" + value[-3:] if len(value) > 3 else "•••"


def status(meta_status: str, done: bool) -> dict:
    key = "exported" if done else meta_status if meta_status in STATUS else "uploaded"
    label, tone = STATUS[key]
    return {"key": key, "label": label, "tone": tone}


def _sources_by_file() -> dict[str, dict]:
    if not SOURCES_JSON.exists():
        return {}
    return {s["file"]: s for s in json.loads(SOURCES_JSON.read_text(encoding="utf-8"))}


def _norm_map(text: str) -> tuple[str, list[int]]:
    """Text with whitespace collapsed and quotes/dashes made plain, plus each character's index in `text`."""
    trans = {"“": '"', "”": '"', "‘": "'", "’": "'", "–": "-", "—": "-"}
    out, idx, prev_space = [], [], False
    for i, ch in enumerate(text):
        if ch.isspace():
            if not prev_space and out:
                out.append(" ")
                idx.append(i)
            prev_space = True
            continue
        out.append(trans.get(ch, ch).lower())
        idx.append(i)
        prev_space = False
    return "".join(out), idx


def find_span(haystack: str, needle: str, start: int = 0) -> tuple[int, int] | None:
    """(start, end) of `needle` in `haystack`, ignoring whitespace, case and curly quotes; None if absent."""
    hn, hi = _norm_map(haystack)
    nn, _ = _norm_map(needle)
    nn = nn.strip()
    if not nn:
        return None
    s0 = next((k for k, i in enumerate(hi) if i >= start), len(hn))
    k = hn.find(nn, s0)
    if k < 0:
        return None
    return hi[k], hi[k + len(nn) - 1] + 1


QUOTE = re.compile(r"[\"“]([^\"“”]{12,}?)[\"”]")


def quotes_in(text: str) -> list[str]:
    """Phrases a claim quotes (in double quotes), at least 12 characters long."""
    return [q.strip(" .,;") for q in QUOTE.findall(text or "")]


# ------------------------------------------------------------------ case pieces
def facts(store: CaseStore, case_id: str) -> dict:
    """Step 2 output: each labeled fact with the letter page and line it was read from, plus warnings."""
    d = _read(store.dir(case_id) / "02_extract.json", {})
    f = d.get("facts") or {}
    quotes = {q["field"]: q for q in f.get("quotes") or []}
    rows = []
    for key, label in FACT_FIELDS:
        v = f.get(key)
        if v in (None, "", []):
            continue
        q = quotes.get(key)
        rows.append({"field": key, "label": label, "value": ", ".join(v) if isinstance(v, list) else v,
                     "page": q["page_number"] if q else None, "quote": q["quote"] if q else None})
    return {"facts": rows, "warnings": d.get("warnings") or [], "unclear": f.get("unclear") or [],
            "member_id_masked": mask_id(f.get("member_id"))}


def classification(store: CaseStore, case_id: str) -> dict:
    return _read(store.dir(case_id) / "03_classify.json", {}).get("classification") or {}


def defects(store: CaseStore, case_id: str) -> list[dict]:
    out = []
    for x in _read(store.dir(case_id) / "04_defects.json", {}).get("defects", []):
        out.append({"code": x.get("code"), "description": x.get("description"),
                    "evidence": x.get("evidence") or [],
                    "rules": [{"citation": r.get("citation"), "page_start": r.get("page_start")}
                              for r in x.get("rules") or []]})
    return out


def progress(store: CaseStore, case_id: str) -> dict:
    """Which pipeline steps have written their log so far (the run writes them as it goes)."""
    d = store.dir(case_id)
    meta = store.meta(case_id)
    return {"status": meta["status"], "error": meta.get("error"),
            "steps": [{"step": s, "label": label, "done": (d / f"{s}.json").exists()} for s, label in STEPS]}


def _row(store: CaseStore, r: TriageRow) -> dict:
    f = _read(store.dir(r.case_id) / "02_extract.json", {}).get("facts") or {}
    meta = store.meta(r.case_id)
    return {"case_id": r.case_id, "member_id": mask_id(f.get("member_id")), "plan": r.plan,
            "decision_date": f.get("decision_date"), "deadline": r.deadline.isoformat() if r.deadline else None,
            "days_left": r.days_left, "urgent": r.urgent, "action": r.action, "defects": len(r.defects),
            "gaps": r.gaps, "needs_review": r.needs_review, "sample": meta.get("sample"),
            "status": status(r.status, r.done)}


def needs_attention(r: TriageRow) -> bool:
    """Open cases with a claim the verifier flagged, an evidence gap, a reviewer's flag, or a failed run."""
    return not r.done and (r.needs_review > 0 or r.gaps > 0 or r.status in ("flagged", "error"))


def ready_for_approval(r: TriageRow) -> bool:
    """Drafted or edited, not yet approved, and nothing needing attention (every claim verified, no evidence
    gaps, no reviewer flag). The two counts never overlap."""
    return not r.done and r.status in ("drafted", "edited") and not needs_attention(r)


def dashboard(store: CaseStore, today: date | None = None, deadline_days: int = DEADLINE_SOON_DAYS) -> dict:
    """The four dashboard counts and the triage queue (open cases, existing triage order). `deadline_days` is the
    reviewer's deadline warning window from Settings (default 45): open cases due within it, or overdue, count."""
    rows = store.triage(today=today, include_done=True)
    open_ = [r for r in rows if not r.done]
    return {"counts": {"open": len(open_),
                       "deadline_soon": sum(1 for r in open_ if r.days_left is not None
                                            and r.days_left <= deadline_days),
                       "ready_for_approval": sum(1 for r in rows if ready_for_approval(r)),
                       "needs_attention": sum(1 for r in rows if needs_attention(r))},
            "deadline_soon_days": deadline_days,
            "queue": [_row(store, r) for r in open_], "done": sum(1 for r in rows if r.done)}


def detail(store: CaseStore, case_id: str) -> dict:
    """Everything the Case review page shows for one case."""
    meta = store.meta(case_id)
    done = next((r.done for r in store.triage(include_done=True) if r.case_id == case_id), False)
    base = {"case_id": case_id, "meta": {k: meta.get(k) for k in ("status", "created", "sample", "seconds",
                                                                   "cost_usd", "error")}
            | {"uploads": {k: v.get("original_name") for k, v in (meta.get("uploads") or {}).items()}},
            "status": status(meta["status"], done), "synthetic": True,  # create() refuses anything else
            "facts": facts(store, case_id), "classification": classification(store, case_id),
            "defects": defects(store, case_id), "quarantine": store.quarantine(case_id)}
    if meta["status"] in ("uploaded", "running", "error"):
        return base | {"drafted": False}
    vd = store.verified(case_id)
    d = vd.draft.draft
    rows = ex.receipt_rows(d, vd.verification)
    checked = {c.index: c for c in vd.verification.claims} if vd.verification else {}
    claims = []
    for row, c in zip(rows, d.claims):
        v = checked.get(row.n)
        claims.append({"n": row.n, "paragraph": c.paragraph, "role": c.role, "text": c.text,
                       "passage_ids": c.passage_ids, "sources": row.sources,
                       "result": "verified" if v and v.ok else "flagged" if v else "not_checked",
                       "reasons": list(v.reasons) if v else [], "needs_review": ex.needs_review(row)})
    text = store.current_text(case_id)
    approved = store.approved(case_id)
    gaps = [f for f in d.flags if f.lower().startswith("evidence missing")]
    log = store.audit_log(case_id)
    decisions = [e for e in log if e["action"] in ("approve", "edit", "flag")]
    last_ok = max((i for i, e in enumerate(decisions) if e["action"] == "approve"), default=-1)
    open_flags = [{"actor": e["actor"], "ts": e["ts"], **e["details"]}
                  for e in decisions[last_ok + 1:] if e["action"] == "flag"]
    kit = _read(store.dir(case_id) / "07_evidence_kit.json", None)
    return base | {
        "drafted": True, "document_type": d.document_type, "outcome": OUTCOME.get(d.document_type, OUTCOME["appeal_letter"]),
        "evidence_kit": {"checklist": kit.get("checklist") or [], "physician_letter": kit.get("physician_letter") or "",
                         "download": f"/cases/{case_id}/evidence-kit"} if kit else None,
        "urgent": d.urgent, "subject": d.subject,
        "claims": claims, "flags": d.flags, "gaps": gaps, "conflicts": list(vd.verification.conflicts)
        if vd.verification else [], "rounds": vd.rounds, "approved": approved,
        "edited": (store.dir(case_id) / "final.txt").exists(), "exported": done,
        "text_sha256": ex.text_hash(text), "has_disclaimer": ex.has_disclaimer(text),
        "open_reviewer_flags": open_flags,
        "receipt": {"claims": len(rows), "verified": sum(c["result"] == "verified" for c in claims),
                    "flagged": sum(c["result"] == "flagged" for c in claims),
                    "not_checked": sum(c["result"] == "not_checked" for c in claims),
                    "sources": len({p for c in d.claims for p in c.passage_ids}), "rounds": vd.rounds,
                    "missing_passages": sum(1 for c in d.claims for p in c.passage_ids if p not in d.passages)}}


def source(store: CaseStore, case_id: str, pid: str, claim: int | None = None) -> dict:
    """One cited passage as the source viewer shows it: its document, page(s), the text, and the spans to
    highlight (the words the claim quotes if found, otherwise the passage itself)."""
    vd = store.verified(case_id)
    d = vd.draft.draft
    p = d.passages.get(pid)
    if p is None:
        return {"pid": pid, "missing": True}
    claim_text = d.claims[claim - 1].text if claim and 1 <= claim <= len(d.claims) else ""
    wanted = quotes_in(claim_text)
    if p.source in ("letter", "notes"):
        ingest = _read(store.dir(case_id) / "01_ingest.json", {}).get(p.source) or {}
        idc = ex.load_identity(store.dir(case_id)) if p.source == "notes" else None
        hidden = set(idc.quarantined) if idc else set()  # another patient's pages are never shown as a source
        pages = {pg["page_number"]: pg["text"] for pg in ingest.get("pages", []) if pg["page_number"] not in hidden}
        doc = {"letter": "Denial letter", "notes": "Clinical notes"}[p.source]
        out_pages = []
        for n in range(p.page_start, p.page_end + 1):
            text = pages.get(n)
            if text is None:
                continue
            spans = [s for q in wanted if (s := find_span(text, q))]
            if not spans and (s := find_span(text, p.text)):
                spans = [s]
            out_pages.append({"page": n, "text": text, "highlights": [list(s) for s in spans]})
        if not out_pages:  # no ingest log: show the passage itself
            spans = [s for q in wanted if (s := find_span(p.text, q))] or [(0, len(p.text))]
            out_pages = [{"page": p.page_start, "text": p.text, "highlights": [list(s) for s in spans]}]
        return {"pid": pid, "missing": False, "kind": p.source, "document": doc, "title": p.title,
                "citation": p.citation, "page_start": p.page_start, "page_end": p.page_end, "pages": out_pages}
    src = _sources_by_file().get(getattr(p, "source_file", None) or "", {})
    spans = [s for q in wanted if (s := find_span(p.text, q))] or [(0, len(p.text))]
    return {"pid": pid, "missing": False, "kind": "kb", "document": src.get("title") or p.title or p.citation,
            "url": src.get("url"), "downloaded_on": src.get("downloaded_on"), "title": p.title,
            "citation": p.citation, "page_start": p.page_start, "page_end": p.page_end,
            "pages": [{"page": p.page_start, "text": p.text, "highlights": [list(s) for s in spans]}]}


def letter(store: CaseStore, case_id: str) -> dict:
    """The current letter split into segments, each drafted claim followed by numbered markers for the sources
    it cites; the numbered sources list; and the text fingerprint. Display only: exports are unchanged."""
    vd = store.verified(case_id)
    d = vd.draft.draft
    text = store.current_text(case_id)
    numbers: dict[str, int] = {}
    for c in d.claims:
        for pid in c.passage_ids:
            numbers.setdefault(pid, len(numbers) + 1)
    segments, cursor, placed = [], 0, 0
    for n, c in enumerate(d.claims, start=1):
        span = find_span(text, c.text, cursor)
        if not span:
            continue
        s, e = span
        if s > cursor:
            segments.append({"text": text[cursor:s], "claim": None, "sources": []})
        segments.append({"text": text[s:e], "claim": n, "sources": [numbers[p] for p in c.passage_ids]})
        cursor, placed = e, placed + 1
    if cursor < len(text):
        segments.append({"text": text[cursor:], "claim": None, "sources": []})
    sources = []
    by_file = _sources_by_file()
    for pid, k in numbers.items():
        p = d.passages.get(pid)
        if p is None:
            sources.append({"n": k, "pid": pid, "missing": True})
            continue
        doc = {"letter": "Denial letter", "notes": "Clinical notes"}.get(p.source) or \
            (by_file.get(getattr(p, "source_file", None) or "", {}).get("title") or p.title)
        sources.append({"n": k, "pid": pid, "missing": False, "kind": p.source, "citation": p.citation,
                        "title": p.title, "document": doc, "page_start": p.page_start, "page_end": p.page_end})
    return {"case_id": case_id, "document_type": d.document_type, "subject": d.subject, "text": text,
            "text_sha256": ex.text_hash(text), "approved": store.approved(case_id),
            "export_blockers": store.export_blockers(case_id), "quarantine_banner": store.quarantine(case_id)["banner"],
            "edited": (store.dir(case_id) / "final.txt").exists(), "segments": segments, "sources": sources,
            "claims_placed": placed, "claims_total": len(d.claims)}


# ------------------------------------------------------------------ library / history / eval
def references(path: Path | str | None = None, today: date | None = None) -> list[dict]:
    """The knowledge-base manifest: title, download date, link, and what it's used for."""
    path = Path(path or SOURCES_JSON)
    if not path.exists():
        return []
    today = today or date.today()
    out = []
    for s in json.loads(path.read_text(encoding="utf-8")):
        got = s.get("downloaded_on")
        out.append({"title": s.get("title") or s["file"], "downloaded_on": got, "url": s.get("url"),
                    "use": "scorecard" if s.get("use") == "scorecard" else "cite",
                    "stale": bool(got) and (today - date.fromisoformat(got)).days > 365})
    return out


def about(sources_path: Path | str | None = None, report: Path | str | None = None) -> dict:
    """Settings > About: the version, the model names from config (FAST_MODEL / STRONG_MODEL in .env; None when not
    set), and the knowledge-base manifest's size and oldest download."""
    def model(fn):
        try:
            return fn()
        except config.ConfigError:
            return None

    path = Path(sources_path or SOURCES_JSON)
    entries = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    dated = sorted((s["downloaded_on"], s.get("title") or s["file"]) for s in entries if s.get("downloaded_on"))
    scorecard = sum(1 for s in entries if s.get("use") == "scorecard")
    return {"version": VERSION, "fast_model": model(config.fast_model), "strong_model": model(config.strong_model),
            "kb": {"sources": len(entries), "cited": len(entries) - scorecard, "scorecard": scorecard,
                   "oldest_download": dated[0][0] if dated else None, "oldest_title": dated[0][1] if dated else None},
            "eval_report": "/eval/report" if Path(report or EVAL_REPORT).exists() else None}


def history(store: CaseStore) -> list[dict]:
    """Cases with at least one export in their audit log, most recent export first."""
    rows = {r.case_id: r for r in store.triage(include_done=True)}
    out = []
    for meta in store.list():
        cid = meta["case_id"]
        log = store.audit_log(cid)
        exports = [e for e in log if e["action"] == "export"]
        if not exports:
            continue
        r = rows.get(cid)
        f = _read(store.dir(cid) / "02_extract.json", {}).get("facts") or {}
        approvals = [e for e in log if e["action"] == "approve"]
        out.append({"case_id": cid, "member_id": mask_id(f.get("member_id")), "plan": f.get("plan"),
                    "exported": exports[-1]["ts"], "by": exports[-1]["actor"], "exports": len(exports),
                    "files": sorted({v for e in exports for v in e["details"].values()}),
                    "approved_by": approvals[-1]["actor"] if approvals else None,
                    "text_sha256": exports[-1]["text_sha256"], "status": status(meta["status"], bool(r and r.done))})
    return sorted(out, key=lambda x: x["exported"], reverse=True)


def plan_scorecard(path: Path | str | None = None) -> dict:
    """Plan Scorecard (app/plan_metrics.py): each MA contract's published prior-authorization metrics, as rows,
    with the insurer's source document, its pages and download date, and the caveat that they aren't SNF-specific."""
    from app import plan_metrics as pm

    data = pm.load(Path(path or pm.OUT))
    if not data or not data.get("contracts"):
        return {"caveat": pm.CAVEAT, "insurers": [], "contracts": []}
    sources = {s["file"]: s for s in data.get("sources", [])}
    out = []
    for c in data["contracts"]:
        src = sources.get(c.get("source_file"), {})
        kinds = [c.get(k) or {} for k in ("standard", "expedited")]
        pages = sorted({m.get("page") for ms in kinds for m in ms.values() if m.get("page")})
        labels = sorted({m["label"] for ms in kinds for k, m in ms.items() if k == "approved_after_appeal" and m.get("label")})
        out.append({"insurer": c["insurer"], "contract": c["contract"], "period": c.get("period") or None,
                    "rows": pm.table(c), "approved_after_appeal_labels": labels, "pages": pages,
                    "source": {"title": src.get("title"), "url": src.get("url") or c.get("source_url"),
                               "downloaded_on": src.get("downloaded_on") or c.get("downloaded_on"),
                               "stale": bool(src.get("stale"))}})
    return {"caveat": data.get("caveat") or pm.CAVEAT, "insurers": sorted({c["insurer"] for c in out}), "contracts": out}


def eval_scorecard(runs_dir: Path | str | None = None) -> dict:
    """The MVP bars from the stored eval runs (evals/scorecard.py), and the newest run they come from."""
    runs_dir = Path(runs_dir or RUNS_DIR)
    if not runs_dir.exists() or not any(runs_dir.glob("*/summary.json")):
        return {"bars": [], "passed": 0, "total": 0, "latest_run": None}
    spec = importlib.util.spec_from_file_location("eval_scorecard", ROOT / "evals" / "scorecard.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    bars = mod.scorecard(runs_dir)
    runs = [b["source"].split(" ")[0] for b in bars if b["source"] not in ("-", "")]
    stamped = sorted(r for r in runs if re.match(r"^\d{8}-\d{6}-", r))
    latest = stamped[-1] if stamped else None
    return {"bars": bars, "passed": sum(b["status"] == "PASS" for b in bars), "total": len(bars),
            "latest_run": latest,
            "latest_run_date": f"{latest[:4]}-{latest[4:6]}-{latest[6:8]}" if latest else None}
