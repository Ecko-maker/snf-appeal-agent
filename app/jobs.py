"""Background pipeline runs for the web UI.

POST /cases/{id}/jobs starts a run in a thread and returns a job id at once; GET /jobs/{job_id} reports each
pipeline step as its log appears in the case folder (with how long it took), then the outcome. A failed run
gets a plain-language message (explain()); the full traceback goes to the server console only, never to the UI.

Jobs live in memory. After a server restart a case left "running" has no job: the UI says the run was
interrupted and offers to draft again.
"""

from __future__ import annotations

import logging
import sys
import threading
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Callable

from app import spend
from app.cases import CaseError, CaseStore
from app.config import ConfigError
from app.llm import APIKeyMissing, LLMError, LLMRefusal
from app.pipeline.ingest import IngestError, TesseractNotFoundError

log = logging.getLogger("app.jobs")
if not log.handlers:  # uvicorn configures only its own loggers: make sure tracebacks reach the console
    _h = logging.StreamHandler(sys.stderr)
    _h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)

# The pipeline's step logs in the order the pipeline writes them (app/pipeline/pipeline.py: retrieve runs before
# the defect scan, which uses the retrieved notes).
STEPS = [("read", "Read", "01_ingest"), ("extract", "Extract", "02_extract"), ("classify", "Classify", "03_classify"),
         ("retrieve", "Retrieve", "04_retrieve"), ("defects", "Defects", "04_defects"), ("draft", "Draft", "05_draft"),
         ("verify", "Verify", "06_verify")]
STALE_S = 0.05  # a step log counts for this run only if written after the run started


def explain(e: BaseException) -> tuple[str, str]:
    """(kind, message for the reviewer). Never includes a traceback or the API key."""
    if isinstance(e, APIKeyMissing):
        return "api_key", "API key not found, check .env (ANTHROPIC_API_KEY). No model call was made."
    if isinstance(e, spend.SpendCapReached):
        return "spend_cap", str(e)
    if isinstance(e, TesseractNotFoundError):
        return "ocr", ("OCR failed: Tesseract was not found, so a scanned page could not be read. Check TESSERACT_CMD "
                       "in .env, or upload a PDF with a text layer.")
    if isinstance(e, IngestError):
        return "ocr", f"OCR failed: the document could not be read ({e}). Upload a clearer scan or a PDF with a text layer."
    if isinstance(e, CaseError):
        return "case", str(e)
    if isinstance(e, ConfigError):
        return "config", f"Configuration problem: {e}"
    if isinstance(e, LLMRefusal):
        return "model_refusal", f"The model declined this request ({e}). Nothing was drafted; handle this case by hand."
    if isinstance(e, LLMError):
        return "model_output", f"The model's answer could not be used ({e}). Try again; if it repeats, report it."
    try:
        import anthropic
    except ImportError:  # pragma: no cover - installed
        anthropic = None
    if anthropic is not None:
        if isinstance(e, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
            return "api_key", "The API key was rejected, check ANTHROPIC_API_KEY in .env."
        if isinstance(e, anthropic.RateLimitError):
            return "model_busy", "The model service is rate-limiting requests. Wait a minute and try again."
        if isinstance(e, anthropic.APIConnectionError):
            return "network", "Could not reach the model service. Check the internet connection and try again."
        if isinstance(e, anthropic.APIStatusError):
            if "credit balance" in str(e).lower():
                return "spend_cap", "The Anthropic account has no credit left. Add credit before drafting."
            return "model_error", f"The model service returned an error (HTTP {e.status_code}). Try again in a minute."
    msg = str(e).strip().splitlines()[0][:300] if str(e).strip() else ""
    return "internal", (f"The pipeline stopped with an unexpected error ({type(e).__name__}{': ' + msg if msg else ''}). "
                        "The full details are in the server console.")


def _iso(t: float | None) -> str | None:
    return datetime.fromtimestamp(t, timezone.utc).isoformat(timespec="seconds") if t else None


class JobManager:
    def __init__(self, store: CaseStore):
        self.store = store
        self.jobs: dict[str, dict] = {}
        self.lock = threading.Lock()

    def running(self, case_id: str) -> dict | None:
        with self.lock:
            return next((j for j in self.jobs.values() if j["case_id"] == case_id and j["state"] == "running"), None)

    def latest(self, case_id: str) -> dict | None:
        with self.lock:
            js = [j for j in self.jobs.values() if j["case_id"] == case_id]
        return max(js, key=lambda j: j["t0"]) if js else None

    def start(self, case_id: str, client: Any, runner: Callable[..., Any] | None, run_kwargs: dict | None = None) -> dict:
        job = {"job_id": uuid.uuid4().hex[:16], "case_id": case_id, "state": "running", "t0": time.time(),
               "t1": None, "error": None, "cost_usd": None,
               "cost_log": spend.cost_log()}  # fixed at start: the run is logged where it began, whatever happens later
        with self.lock:
            if any(j["case_id"] == case_id and j["state"] == "running" for j in self.jobs.values()):
                raise CaseError(f"{case_id} is already being drafted", 409)
            self.jobs[job["job_id"]] = job
        threading.Thread(target=self._run, args=(job, client, runner, run_kwargs or {}), daemon=True,
                         name=f"pipeline-{case_id}").start()
        return self.status(job["job_id"])

    def _run(self, job: dict, client: Any, runner, run_kwargs: dict) -> None:
        cid = job["case_id"]
        log.info("pipeline job %s started for %s", job["job_id"], cid)
        ok = False
        try:
            self.store.run(cid, runner=runner, client=client, **run_kwargs)
            ok = True
        except Exception as e:  # noqa: BLE001 - every failure becomes a message; the traceback goes to the console
            log.exception("pipeline job %s for %s failed", job["job_id"], cid)
            kind, message = explain(e)
            job["error"] = {"kind": kind, "message": message, "step": self._steps(job)[1]}
            try:
                self.store.set_error(cid, message)
            except Exception:  # noqa: BLE001
                log.exception("could not record the error on %s", cid)
        finally:
            try:
                calls = spend.run_calls(self.store.root / cid, since=job["t0"] - STALE_S)
                job["cost_usd"] = spend.record(calls, ok=ok, path=job["cost_log"], note=f"web:{cid}")["cost_usd"]
                if ok:
                    self.store.set_cost(cid, job["cost_usd"])
            except Exception:  # noqa: BLE001 - cost logging must never hide the run's own result
                log.exception("could not log the cost of job %s", job["job_id"])
            job["t1"] = time.time()
            job["state"] = "done" if ok else "error"
            log.info("pipeline job %s for %s %s in %.1fs", job["job_id"], cid, job["state"], job["t1"] - job["t0"])

    def _steps(self, job: dict) -> tuple[list[dict], str | None]:
        """Per step: done / running / waiting / failed, and seconds taken (from when each log was written)."""
        d = self.store.root / job["case_id"]
        prev, out, current = job["t0"], [], None
        for key, label, stem in STEPS:
            p = d / f"{stem}.json"
            at = p.stat().st_mtime if p.exists() else None
            if at is not None and at >= job["t0"] - STALE_S:
                out.append({"key": key, "label": label, "state": "done", "seconds": round(max(0.0, at - prev), 1)})
                prev = at
            else:
                if current is None:
                    current = key
                out.append({"key": key, "label": label, "state": "waiting", "seconds": None})
        if current:
            i = next(i for i, s in enumerate(out) if s["key"] == current)
            if job["state"] == "running":
                out[i]["state"] = "running"
                out[i]["seconds"] = round(time.time() - prev, 1)
            elif job["state"] == "error" or job["error"]:
                out[i]["state"] = "failed"
        return out, current

    def status(self, job_id: str) -> dict:
        with self.lock:
            job = self.jobs.get(job_id)
        if job is None:
            raise CaseError("No such job. The server may have restarted; open the case and draft again.", 404)
        steps, _ = self._steps(job)
        end = job["t1"] or time.time()
        out = {"job_id": job["job_id"], "case_id": job["case_id"], "state": job["state"], "started": _iso(job["t0"]),
               "finished": _iso(job["t1"]), "seconds": round(end - job["t0"], 1), "steps": steps,
               "error": job["error"], "cost_usd": job["cost_usd"], "document_type": None}
        if job["state"] == "done":
            meta = self.store.meta(job["case_id"])
            out["timings"] = meta.get("timings")
            try:
                out["document_type"] = self.store.verified(job["case_id"]).draft.draft.document_type
            except CaseError:
                pass
        return out
