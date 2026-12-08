"""FastAPI endpoints for upload -> draft -> review -> export (CLAUDE.md step 7).

Run:  uvicorn app.api:app --reload      (needs ANTHROPIC_API_KEY, FAST_MODEL, STRONG_MODEL in .env)

  GET  /health
  POST /cases                      multipart: denial_letter, clinical_notes, synthetic_only=true
  GET  /cases                      list cases
  GET  /queue?include_done=false   triage queue: urgent, nearest deadline, most defects, most gaps first
  POST /cases/{id}/jobs            start steps 1-6 in the background (202 + job id); 503 no API key, 402 spend cap
  GET  /jobs/{job_id}              job state, each step done/running/waiting/failed with seconds, error message
  GET  /cases/{id}/job             the case's latest job (or "interrupted" after a server restart)
  POST /cases/{id}/run             run steps 1-6 synchronously (scripts; the web UI uses jobs)
  GET  /cases/{id}/evidence-kit    Missing-Evidence Kit (text) for evidence gap reports
  GET  /plan-metrics               Plan Scorecard: published PA metrics per MA contract, with source and caveat
  GET  /cases/{id}                 status, current letter text, claims with verifier results, flags
  GET  /cases/{id}/receipt         Trust Receipt (text)
  GET  /cases/{id}/claims/{n}      one claim with the full text of the passages it cites
  POST /cases/{id}/review          {"action": "approve"|"edit"|"flag", "actor": ..., "text"?, "note"?, "claim"?}
  GET  /cases/{id}/audit           audit log
  GET  /cases/{id}/quarantine      notes pages quarantined as another patient's: reasons, page text, resolution
  POST /cases/{id}/quarantine/{page}   {"resolution": "removed_from_record"|"belongs_to_patient", "actor": ..., "note"?}
  GET  /cases/{id}/export?format=pdf|docx|receipt   only after the current text was approved, every quarantined
                                   page is resolved, and the letter holds no identifier from one (409 otherwise)

Read-only views for the web UI (app/web_data.py), and the UI itself:
  GET  /dashboard?deadline_days=45 4 counts + triage queue (member IDs masked to the last 3 characters)
  GET  /cases/{id}/detail          facts with source page, classification, defects, claims, receipt summary
  GET  /cases/{id}/source?pid=&claim=   one cited passage: document, page text, spans to highlight
  GET  /cases/{id}/letter          letter segments with numbered source markers, sources list, fingerprint
  GET  /cases/{id}/progress        which pipeline steps have written their log (polled during a run)
  GET  /references                 data/kb/sources.json: title, download date, link, use
  GET  /history                    exported cases from the audit logs
  GET  /about                      Settings > About: version, model names from config, KB source count + oldest date
  GET  /eval/report                evals/REPORT.md as text
  GET  /eval/scorecard             MVP bars from the newest stored eval runs (evals/scorecard.py)
  POST /sample                     add the bundled synthetic demo case (CaseStore.load_sample)
  GET  /app/                       the web UI (static files in app/web/)

Everything goes through app.cases.CaseStore; create_app() takes the store, the LLM client and the
pipeline runner so tests run without the API.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path
from typing import Any, Callable, Literal

from fastapi import FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app import spend
from app import web_data as wd
from app.cases import CaseError, CaseStore, ReviewAction
from app.export import receipt_rows
from app.jobs import STALE_S, JobManager, explain
from app.llm import APIKeyMissing, make_client

WEB_DIR = Path(__file__).resolve().parent / "web"
log = logging.getLogger("app.jobs")  # same console handler as the background jobs


class ApiError(Exception):
    """An error the UI shows as is: {"detail": message, "kind": ...}. Never carries a traceback."""

    def __init__(self, status: int, message: str, kind: str):
        super().__init__(message)
        self.status, self.message, self.kind = status, message, kind

MEDIA = {"pdf": "application/pdf", "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         "receipt": "text/plain; charset=utf-8"}


class SampleIn(BaseModel):
    actor: str = "demo"


class ResolveIn(BaseModel):
    resolution: Literal["removed_from_record", "belongs_to_patient"]
    actor: str
    note: str = ""


class ReviewIn(BaseModel):
    action: ReviewAction
    actor: str
    text: str | None = None
    note: str = ""
    claim: int | None = None


def create_app(store: CaseStore | None = None, client_factory: Callable[[], Any] | None = None,
               runner: Callable[..., Any] | None = None, run_kwargs: dict | None = None,
               sources_path: Path | None = None, runs_dir: Path | None = None,
               sample_dir: Path | None = None, eval_report: Path | None = None,
               plan_metrics_path: Path | None = None) -> FastAPI:
    store = store or CaseStore()
    api = FastAPI(title="SNF Denial Appeal Agent", version="0.1",
                  description="Synthetic data only. Drafts are AI-assisted, not legal advice, and need human approval.")

    jobs = JobManager(store)
    api.state.jobs = jobs

    @api.exception_handler(ApiError)
    def api_error(_request: Request, e: ApiError):
        return JSONResponse(status_code=e.status, content={"detail": e.message, "kind": e.kind})

    @api.exception_handler(Exception)
    def unexpected(_request: Request, e: Exception):  # the UI never sees a traceback; the console gets it
        log.error("unhandled error in the API", exc_info=e)
        return JSONResponse(status_code=500, content={"detail": "Internal error. The details are in the server console.",
                                                      "kind": "internal"})

    def call(fn, *a, **kw):
        try:
            return fn(*a, **kw)
        except CaseError as e:
            raise HTTPException(status_code=e.status, detail=str(e)) from e

    def client():
        try:
            return client_factory() if client_factory else make_client()
        except APIKeyMissing as e:  # before the case is marked running; the message never contains the key
            raise ApiError(503, explain(e)[1], "api_key") from e

    def can_spend():
        try:
            spend.check()
        except spend.SpendCapReached as e:
            raise ApiError(402, str(e), "spend_cap") from e

    @api.get("/health")
    def health():
        return {"ok": True}

    @api.post("/cases", status_code=201)
    async def create_case(denial_letter: UploadFile = File(...), clinical_notes: UploadFile = File(...),
                          synthetic_only: bool = Form(False), actor: str = Form("uploader")):
        letter = (denial_letter.filename or "", await denial_letter.read())
        notes = (clinical_notes.filename or "", await clinical_notes.read())
        try:
            return {"case_id": store.create(letter, notes, synthetic_only, actor)}
        except CaseError as e:
            msg = f"Identifier check failed. {e}" if e.kind == "identifier_check" else str(e)
            raise ApiError(e.status, msg, e.kind) from e

    @api.get("/cases")
    def list_cases():
        return store.list()

    @api.get("/queue")
    def queue(include_done: bool = False):
        return [r.model_dump(mode="json") | {"label": r.label()} for r in store.triage(include_done=include_done)]

    @api.post("/cases/{case_id}/run")
    def run_case(case_id: str):
        """Synchronous run (scripts and older clients). The web UI uses the background job below."""
        call(store.dir, case_id)  # 404 before creating an API client
        llm = client()  # 503 "API key not found" before the case is touched
        can_spend()
        t0, ok = time.time(), False
        try:
            meta = store.run(case_id, runner=runner, client=llm, **(run_kwargs or {}))
            ok = True
        except CaseError as e:
            raise HTTPException(status_code=e.status, detail=str(e)) from e
        except Exception as e:  # noqa: BLE001 - pipeline failure is recorded on the case
            log.error("pipeline run for %s failed", case_id, exc_info=e)
            kind, message = explain(e)
            store.set_error(case_id, message)
            raise ApiError(500, f"Pipeline failed: {message}", kind) from e
        finally:
            row = spend.record(spend.run_calls(store.root / case_id, since=t0 - STALE_S), ok=ok, note=f"api:{case_id}")
        if row["calls"]:
            store.set_cost(case_id, row["cost_usd"])
            meta = store.meta(case_id)
        return meta

    @api.post("/cases/{case_id}/jobs", status_code=202)
    def start_job(case_id: str):
        """Start steps 1-6 in the background; poll GET /jobs/{job_id}."""
        meta = call(store.meta, case_id)
        if meta["status"] not in ("uploaded", "error", "running"):
            raise ApiError(409, f"{case_id} already has a draft (status {meta['status']}).", "already_drafted")
        if jobs.running(case_id):
            raise ApiError(409, f"{case_id} is already being drafted.", "running")
        llm = client()
        can_spend()
        return call(jobs.start, case_id, llm, runner, run_kwargs)

    @api.get("/jobs/{job_id}")
    def job_status(job_id: str):
        return call(jobs.status, job_id)

    @api.get("/cases/{case_id}/job")
    def case_job(case_id: str):
        """The case's latest job, or why there is none (a run that a server restart interrupted)."""
        meta = call(store.meta, case_id)
        job = jobs.latest(case_id)
        if job:
            return jobs.status(job["job_id"])
        return {"job_id": None, "case_id": case_id, "state": "none", "interrupted": meta["status"] == "running"}

    @api.get("/cases/{case_id}")
    def get_case(case_id: str):
        meta = call(store.meta, case_id)
        if meta["status"] in ("uploaded", "running", "error"):
            return {"meta": meta}
        vd = call(store.verified, case_id)
        d = vd.draft.draft
        return {"meta": meta, "document_type": d.document_type, "urgent": d.urgent, "subject": d.subject,
                "text": call(store.current_text, case_id), "edited": (store.dir(case_id) / "final.txt").exists(),
                "approved": call(store.approved, case_id), "flags": d.flags, "rounds": vd.rounds,
                "claims": [r.model_dump() for r in receipt_rows(d, vd.verification)]}

    @api.get("/cases/{case_id}/receipt", response_class=PlainTextResponse)
    def get_receipt(case_id: str):
        return call(store.receipt, case_id)

    @api.get("/cases/{case_id}/claims/{n}")
    def get_claim(case_id: str, n: int):
        return call(store.claim, case_id, n).model_dump()

    @api.post("/cases/{case_id}/review")
    def review(case_id: str, body: ReviewIn):
        entry = call(store.review, case_id, body.action, body.actor, body.text, body.note, body.claim)
        return {"entry": entry, "approved": call(store.approved, case_id)}

    @api.get("/cases/{case_id}/audit")
    def audit(case_id: str):
        return call(store.audit_log, case_id)

    @api.get("/cases/{case_id}/quarantine")
    def quarantine(case_id: str):
        return call(store.quarantine, case_id)

    @api.post("/cases/{case_id}/quarantine/{page}")
    def resolve_quarantine(case_id: str, page: int, body: ResolveIn):
        entry = call(store.resolve_quarantine, case_id, page, body.resolution, body.actor, body.note)
        return {"entry": entry, "quarantine": call(store.quarantine, case_id)}

    @api.get("/cases/{case_id}/export")
    def export(case_id: str, format: Literal["pdf", "docx", "receipt"] = "pdf", actor: str = "reviewer"):
        files = call(store.export, case_id, actor)
        path = files[format]
        return FileResponse(path, media_type=MEDIA[format], filename=f"{case_id}-{path.name}")

    # ------------------------------------------------------------ read-only views for the web UI
    @api.get("/dashboard")
    def dashboard(deadline_days: int = Query(wd.DEADLINE_SOON_DAYS, ge=1, le=365)):
        return wd.dashboard(store, deadline_days=deadline_days)

    @api.get("/cases/{case_id}/detail")
    def case_detail(case_id: str):
        return call(wd.detail, store, case_id)

    @api.get("/cases/{case_id}/source")
    def case_source(case_id: str, pid: str, claim: int | None = None):
        out = call(wd.source, store, case_id, pid, claim)
        if out.get("missing"):
            raise HTTPException(status_code=404, detail=f"passage {pid!r} was never retrieved for this case")
        return out

    @api.get("/cases/{case_id}/letter")
    def case_letter(case_id: str):
        return call(wd.letter, store, case_id)

    @api.get("/cases/{case_id}/progress")
    def case_progress(case_id: str):
        return call(wd.progress, store, case_id)

    @api.get("/cases/{case_id}/evidence-kit", response_class=PlainTextResponse)
    def evidence_kit(case_id: str):
        path = call(store.dir, case_id) / "evidence_kit.txt"
        if not path.exists():
            raise ApiError(404, "This case has no Missing-Evidence Kit (only evidence gap reports have one).", "no_kit")
        return PlainTextResponse(path.read_text(encoding="utf-8"), headers={
            "Content-Disposition": f'attachment; filename="{case_id}-evidence_kit.txt"'})

    @api.get("/plan-metrics")
    def plan_metrics():
        return wd.plan_scorecard(plan_metrics_path)

    @api.get("/references")
    def references():
        return wd.references(sources_path)

    @api.get("/history")
    def history():
        return wd.history(store)

    @api.get("/about")
    def about():
        return wd.about(sources_path, eval_report)

    @api.get("/eval/report", response_class=PlainTextResponse)
    def eval_report_text():
        path = Path(eval_report or wd.EVAL_REPORT)
        if not path.exists():
            raise HTTPException(status_code=404, detail="evals/REPORT.md not found")
        return PlainTextResponse(path.read_text(encoding="utf-8"), media_type="text/markdown; charset=utf-8")

    @api.get("/eval/scorecard")
    def eval_scorecard():
        return wd.eval_scorecard(runs_dir)

    @api.post("/sample", status_code=201)
    def load_sample(body: SampleIn | None = None):
        try:
            return {"case_id": store.load_sample(sample_dir, actor=(body.actor if body else "demo") or "demo")}
        except CaseError as e:
            raise HTTPException(status_code=e.status, detail=str(e)) from e
        except OSError as e:
            raise HTTPException(status_code=500, detail=f"could not load the sample case: {e}") from e

    @api.get("/", include_in_schema=False)
    def root():
        return RedirectResponse("/app/")

    api.mount("/app", StaticFiles(directory=WEB_DIR, html=True), name="web")
    return api


app = create_app()
