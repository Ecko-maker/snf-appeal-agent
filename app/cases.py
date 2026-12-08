"""Case store for step 7 (human review), shared by the API and the review screen.

Layout of case_store/<case_id>/ :
  meta.json                     status, created, upload names, last error, timings, cost
  uploads/denial_letter.<ext>   uploaded files
  uploads/clinical_notes.<ext>
  01_ingest.json .. 07_*.json   pipeline step logs (app/pipeline/pipeline.py)
  final.txt                     the reviewer's edited letter (absent until someone edits)
  audit.jsonl                   append-only review log (app/export.audit)
  export/                       letter.pdf, letter.docx, trust_receipt.txt

Approval rule: a letter may be exported only when the latest approve / edit / flag entry in the audit
log is an approval of exactly the current text (same sha256). Any edit or flag after an approval
cancels it.

Other-patient pages (app/pipeline/identity.py): export is also blocked while any quarantined page is unresolved
(a reviewer records "Removed from the record" or "Belongs to this patient (identifiers corrected)", logged with
their name), and always when the letter contains an identifier from a quarantined page.
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel

from app import deid
from app import export as ex
from app.llm import make_client
from app.pipeline.identity import RESOLUTIONS
from app.pipeline.verify import VerifiedDraft

DEFAULT_ROOT = Path(__file__).resolve().parents[1] / "case_store"
SAMPLE_DIR = Path(__file__).resolve().parents[1] / "data" / "demo" / "sample_case"
ALLOWED_TYPES = (".pdf", ".png", ".jpg", ".jpeg")
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
CASE_ID = re.compile(r"^case-[0-9a-f]{12}$")
ReviewAction = Literal["approve", "edit", "flag"]


class CaseError(Exception):
    """Bad request from the user (shown as 400 / 404 / 409 by the API)."""

    def __init__(self, message: str, status: int = 400, kind: str = "case"):
        super().__init__(message)
        self.status = status
        self.kind = kind  # "identifier_check" when the de-identification gate refused an upload


class ClaimDetail(BaseModel):
    n: int
    role: str
    text: str
    result: str
    passages: list[dict]  # id, citation, source, title, page_start, page_end, text


class CaseStore:
    def __init__(self, root: Path | str | None = None, deid_reader: Callable[[str, bytes], str] | None = None):
        self.root = Path(root or os.environ.get("CASE_STORE") or DEFAULT_ROOT)
        self.deid_reader = deid_reader  # tests only: replaces reading the upload's text for the de-id gate

    # ------------------------------------------------------------ files
    def dir(self, case_id: str) -> Path:
        if not CASE_ID.match(case_id):
            raise CaseError(f"invalid case id: {case_id!r}", 404)
        d = self.root / case_id
        if not (d / "meta.json").exists():
            raise CaseError(f"no such case: {case_id}", 404)
        return d

    def meta(self, case_id: str) -> dict:
        return json.loads((self.dir(case_id) / "meta.json").read_text(encoding="utf-8"))

    def _save_meta(self, case_id: str, meta: dict) -> None:
        (self.root / case_id / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")

    def list(self) -> list[dict]:
        if not self.root.exists():
            return []
        return [json.loads((d / "meta.json").read_text(encoding="utf-8"))
                for d in sorted(self.root.iterdir()) if CASE_ID.match(d.name) and (d / "meta.json").exists()]

    # ------------------------------------------------------------ create / run
    def create(self, letter: tuple[str, bytes], notes: tuple[str, bytes], synthetic_only: bool,
               actor: str = "uploader") -> str:
        """letter / notes: (filename, content). Refuses anything not confirmed synthetic (CLAUDE.md hard rule 1), and
        any file that contains patient identifiers without a SYNTHETIC marker (app/deid.py)."""
        if not synthetic_only:
            raise CaseError("Only synthetic test documents are accepted. Real patient data is refused until HIPAA "
                            "safeguards exist.", kind="synthetic")
        files = {}
        for kind, (name, data) in {"denial_letter": letter, "clinical_notes": notes}.items():
            ext = Path(name or "").suffix.lower()
            if ext not in ALLOWED_TYPES:
                raise CaseError(f"{kind}: unsupported file type {ext or '(none)'}; use {', '.join(ALLOWED_TYPES)}")
            if not data:
                raise CaseError(f"{kind}: empty file")
            if len(data) > MAX_UPLOAD_BYTES:
                raise CaseError(f"{kind}: file is larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
            files[kind] = (ext, data, name)
        for kind, (ext, data, name) in files.items():  # before anything is stored
            try:
                deid.check_upload(kind, name, data, **({"reader": self.deid_reader} if self.deid_reader else {}))
            except deid.DeidError as e:
                msg = str(e)
                raise CaseError(msg if msg.startswith(kind) else f"{kind}: {msg}", kind="identifier_check") from e
        case_id = f"case-{uuid.uuid4().hex[:12]}"
        up = self.root / case_id / "uploads"
        up.mkdir(parents=True)
        meta = {"case_id": case_id, "created": _now(), "status": "uploaded", "uploads": {}, "error": None}
        for kind, (ext, data, name) in files.items():
            (up / f"{kind}{ext}").write_bytes(data)
            meta["uploads"][kind] = {"file": f"{kind}{ext}", "original_name": Path(name).name}
        self._save_meta(case_id, meta)
        ex.audit(self.root / case_id, actor, "upload", "", {"files": list(meta["uploads"])})
        return case_id

    def load_sample(self, sample_dir: Path | str | None = None, actor: str = "demo") -> str:
        """Demo mode: add the bundled synthetic sample case (data/demo/sample_case/) without any file upload.

        The sample's PDFs go through the normal create() checks. When the sample folder also holds stored
        pipeline logs (NN_*.json, from scripts/make_demo_case.py), they are copied in, so the case opens as
        drafted with no model call; otherwise it waits for "Draft appeal" like any upload."""
        src = Path(sample_dir or SAMPLE_DIR)
        info = json.loads((src / "sample.json").read_text(encoding="utf-8"))
        cid = self.create(("denial_letter.pdf", (src / "denial_letter.pdf").read_bytes()),
                          ("clinical_notes.pdf", (src / "clinical_notes.pdf").read_bytes()), True, actor)
        logs = sorted(src.glob("[0-9][0-9]_*.json"))
        meta = self.meta(cid)
        meta["sample"] = info.get("source_case")
        if logs:
            for f in logs:
                (self.root / cid / f.name).write_bytes(f.read_bytes())
            meta.update(status="drafted", seconds=info.get("seconds"), cost_usd=info.get("cost_usd"),
                        timings=info.get("timings"))
        self._save_meta(cid, meta)
        ex.audit(self.root / cid, actor, "load_sample", "",
                 {"source_case": info.get("source_case"), "stored_draft": bool(logs), "run": info.get("run")})
        return cid

    def upload_path(self, case_id: str, kind: str) -> Path:
        return self.dir(case_id) / "uploads" / self.meta(case_id)["uploads"][kind]["file"]

    def run(self, case_id: str, runner: Callable[..., Any] | None = None, client: Any = None, **kw) -> dict:
        """Run the pipeline (steps 1-6) into the case folder. `runner` defaults to run_pipeline(verify=True)."""
        d = self.dir(case_id)
        if runner is None:
            from app.pipeline.pipeline import run_pipeline as runner  # noqa: N813
            if client is None:  # before the case is marked running: a missing key (APIKeyMissing) changes nothing
                client = make_client()
        meta = self.meta(case_id)
        meta.update(status="running", error=None)
        self._save_meta(case_id, meta)
        start = time.perf_counter()
        try:
            res = runner(self.upload_path(case_id, "denial_letter"), self.upload_path(case_id, "clinical_notes"),
                         client=client, store_dir=d, verify=True, **kw)
        except Exception as e:  # noqa: BLE001 - recorded on the case, re-raised for the caller
            meta.update(status="error", error=f"{type(e).__name__}: {e}")
            self._save_meta(case_id, meta)
            raise
        meta.update(status="drafted", seconds=round(time.perf_counter() - start, 1),
                    cost_usd=getattr(res, "cost_usd", None), timings=getattr(res, "timings_s", None))
        self._save_meta(case_id, meta)
        return meta

    def set_cost(self, case_id: str, cost_usd: float) -> None:
        """The run's full model cost as logged to the cost log (app/spend.py), including the defect scanner's call."""
        meta = self.meta(case_id)
        meta["cost_usd"] = cost_usd
        self._save_meta(case_id, meta)

    def set_error(self, case_id: str, message: str) -> None:
        """Replace the last run's error with a message for the reviewer (the raw one is in the server console)."""
        meta = self.meta(case_id)
        meta.update(status="error", error=message)
        self._save_meta(case_id, meta)

    # ------------------------------------------------------------ draft / review
    def verified(self, case_id: str) -> VerifiedDraft:
        d = self.dir(case_id)
        if not (d / "06_verify.json").exists():
            raise CaseError(f"{case_id} has no verified draft yet (status: {self.meta(case_id)['status']})", 409)
        return ex.load_verified(d)

    def current_text(self, case_id: str) -> str:
        final = self.dir(case_id) / "final.txt"
        return final.read_text(encoding="utf-8") if final.exists() else self.verified(case_id).draft.draft.text

    def receipt(self, case_id: str) -> str:
        vd = self.verified(case_id)
        idc = ex.load_identity(self.dir(case_id))
        return ex.trust_receipt(vd.draft.draft, vd.verification, case_id, rounds=vd.rounds,
                                excluded_pages=idc.quarantined if idc else None)

    # ------------------------------------------------------------ other-patient pages
    def quarantine(self, case_id: str) -> dict:
        """Clinical-notes pages the identity check quarantined: why, the page text (to view, never to cite), and the
        reviewer's resolution. `blockers` says why export is blocked right now."""
        d = self.dir(case_id)
        idc = ex.load_identity(d)
        if idc is None:
            return {"checked": False, "pages": [], "banner": None, "unresolved": [], "blockers": []}
        notes = {p["page_number"]: p["text"] for p in (_read(d / "01_ingest.json", {}).get("notes") or {}).get("pages", [])}
        done = ex.quarantine_resolutions(d)
        pages = []
        for p in idc.pages:
            if p.status != "quarantined":
                continue
            r = done.get(p.page_number)
            pages.append({"page": p.page_number, "reasons": p.reasons, "inherited_from": p.inherited_from,
                          "text": notes.get(p.page_number, ""),
                          "resolution": None if r is None else {"choice": r["details"]["resolution"],
                                                                "label": RESOLUTIONS[r["details"]["resolution"]],
                                                                "actor": r["actor"], "ts": r["ts"],
                                                                "note": r["details"].get("note", "")}})
        has_text = (d / "06_verify.json").exists()
        return {"checked": True, "patient": idc.patient.model_dump(mode="json"), "chart": idc.chart.model_dump(mode="json"),
                "pages": pages, "banner": idc.banner(), "unresolved": [p["page"] for p in pages if not p["resolution"]],
                "warnings": idc.warnings, "choices": RESOLUTIONS,
                "blockers": ex.export_blockers(d, self.current_text(case_id)) if has_text else []}

    def resolve_quarantine(self, case_id: str, page: int, resolution: str, actor: str, note: str = "") -> dict:
        """Record the reviewer's decision on one quarantined page in the audit log, with the reviewer's name."""
        d = self.dir(case_id)
        if not actor.strip():
            raise CaseError("actor (reviewer name) is required")
        if resolution not in RESOLUTIONS:
            raise CaseError(f"resolution must be one of {sorted(RESOLUTIONS)}")
        idc = ex.load_identity(d)
        if idc is None or page not in idc.quarantined:
            raise CaseError(f"page {page} of the clinical notes is not quarantined", 404)
        text = self.current_text(case_id) if (d / "06_verify.json").exists() else ""
        return ex.audit(d, actor, ex.QUARANTINE_ACTION, text,
                        {"page": page, "resolution": resolution, "label": RESOLUTIONS[resolution]}
                        | ({"note": note.strip()} if note.strip() else {}))

    def export_blockers(self, case_id: str) -> list[str]:
        """Why export is refused now: not approved, unresolved quarantined pages, other-patient identifiers."""
        out = [] if self.approved(case_id) else \
            ["Approve the current text before exporting (an edit or flag after approval cancels it)."]
        return out + ex.export_blockers(self.dir(case_id), self.current_text(case_id))

    def claim(self, case_id: str, n: int) -> ClaimDetail:
        """One claim with the full text of every passage it cites (for 'click a sentence to see its source')."""
        vd = self.verified(case_id)
        d = vd.draft.draft
        if not 1 <= n <= len(d.claims):
            raise CaseError(f"claim {n} does not exist (1..{len(d.claims)})", 404)
        c = d.claims[n - 1]
        row = ex.receipt_rows(d, vd.verification)[n - 1]
        passages = []
        for pid in c.passage_ids:
            p = d.passages.get(pid)
            passages.append({"id": pid, "missing": True} if p is None else
                            {"id": pid, "missing": False, "citation": p.citation, "source": p.source, "title": p.title,
                             "page_start": p.page_start, "page_end": p.page_end, "text": p.text})
        return ClaimDetail(n=n, role=c.role, text=c.text, result=row.result, passages=passages)

    def review(self, case_id: str, action: ReviewAction, actor: str, text: str | None = None,
               note: str = "", claim: int | None = None) -> dict:
        d = self.dir(case_id)
        if not actor.strip():
            raise CaseError("actor (reviewer name) is required")
        if action == "edit":
            if not text or not text.strip():
                raise CaseError("edit needs the new letter text")
            if not ex.has_disclaimer(text):
                raise CaseError("the edited letter must keep the AI-assisted / not-legal-advice line")
            (d / "final.txt").write_text(text, encoding="utf-8")
        elif action == "flag" and not note.strip():
            raise CaseError("flag needs a note saying what is wrong")
        current = self.current_text(case_id)
        details = {k: v for k, v in {"note": note, "claim": claim}.items() if v}
        entry = ex.audit(d, actor, action, current, details)
        meta = self.meta(case_id)
        meta["status"] = {"approve": "approved", "edit": "edited", "flag": "flagged"}[action]
        self._save_meta(case_id, meta)
        return entry

    def approved(self, case_id: str) -> bool:
        decisions = [e for e in ex.read_audit(self.dir(case_id)) if e["action"] in ("approve", "edit", "flag")]
        return bool(decisions) and decisions[-1]["action"] == "approve" and \
            decisions[-1]["text_sha256"] == ex.text_hash(self.current_text(case_id))

    def export(self, case_id: str, actor: str) -> dict[str, Path]:
        if not self.approved(case_id):
            raise CaseError("approve the current text before exporting (an edit or flag after approval cancels it)", 409)
        try:
            return ex.export_case(self.dir(case_id), self.current_text(case_id), actor, case_label=case_id)
        except ex.ExportBlocked as e:  # other-patient pages: unresolved, or an identifier in the letter (no override)
            raise CaseError(f"Export blocked. {e}", 409, kind="quarantine") from e

    def audit_log(self, case_id: str) -> list[dict]:
        return ex.read_audit(self.dir(case_id))

    # ------------------------------------------------------------ triage queue
    def triage(self, today: date | None = None, include_done: bool = False) -> list["TriageRow"]:
        """Open cases, most pressing first: urgent (72-hour) cases, then nearest appeal deadline, then most
        procedural defects, then most evidence gaps. A case is done once its approved text was exported."""
        today = today or date.today()
        rows = []
        for meta in self.list():
            cid = meta["case_id"]
            d = self.root / cid
            facts = _read(d / "02_extract.json", {}).get("facts", {})
            cls = _read(d / "03_classify.json", {}).get("classification", {})
            defects = _read(d / "04_defects.json", {}).get("defects", [])
            vd = _read(d / "06_verify.json", None)
            flags = vd["draft"]["draft"]["flags"] if vd else []
            log = ex.read_audit(d)
            done = self.approved(cid) and any(e["action"] == "export" for e in log) if vd else False
            if done and not include_done:
                continue
            deadline = date.fromisoformat(facts["appeal_deadline"]) if facts.get("appeal_deadline") else None
            rows.append(TriageRow(
                case_id=cid, status=meta["status"], member=facts.get("member_name"), plan=facts.get("plan"),
                urgent=bool(cls.get("urgent")), action=cls.get("expected_action"), deadline=deadline,
                days_left=(deadline - today).days if deadline else None,
                defects=[x["code"] for x in defects],
                gaps=sum(1 for f in flags if f.lower().startswith("evidence missing")),
                needs_review=sum(1 for c in (vd["verification"]["claims"] if vd else []) if not c["ok"]), done=done))
        return sorted(rows, key=lambda r: (not r.urgent, r.days_left if r.days_left is not None else 10**6,
                                           -len(r.defects), -r.gaps, r.case_id))


class TriageRow(BaseModel):
    case_id: str
    status: str
    member: str | None
    plan: str | None
    urgent: bool
    action: str | None
    deadline: date | None
    days_left: int | None
    defects: list[str]
    gaps: int
    needs_review: int
    done: bool

    def label(self) -> str:
        due = ("not drafted yet" if self.deadline is None else
               f"OVERDUE {-self.days_left}d" if self.days_left < 0 else f"due in {self.days_left}d")
        bits = ["URGENT"] * self.urgent + [due] + [f"{len(self.defects)} defects"] * bool(self.defects) + \
            [f"{self.gaps} gaps"] * bool(self.gaps)
        return f"{self.case_id} · " + " · ".join(bits)


def _read(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
