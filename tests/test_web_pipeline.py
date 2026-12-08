"""The web UI's path end to end: upload -> background job -> polling -> case page data -> edit -> approve -> export,
through FastAPI's TestClient with the REAL pipeline (ingest, extract, classify, retrieve, defects, draft, verify,
evidence kit) and a fake LLM client. One case for each outcome, then the error paths. No network, no API key."""

import csv
import logging
import threading
import time

import pymupdf
import pytest
from fastapi.testclient import TestClient

from app import spend
from app.api import create_app
from app.cases import CaseStore
from app.jobs import explain
from app.llm import LLMRefusal
from app.models import DenialFacts
from app.pipeline import draft as dm
from app.pipeline.classify import Classification
from app.pipeline.defects import IndividualizedCheck
from app.pipeline.ingest import IngestError, TesseractNotFoundError
from app.pipeline.verify import ClaimCheck, VerifyOutput
from fake_llm import FakeClient, fake_response, perfect_facts
from test_draft import CASES, FakeEF, OneRuleKB, load, out

OUTCOME_CASES = {"snf-001": "appeal_letter", "snf-002": "gap_report", "snf-003": "resubmit_note"}
STEP_KEYS = ["read", "extract", "classify", "retrieve", "defects", "draft", "verify"]


def draft_for(case: dict) -> dm.DraftOutput:
    e = case["expected"]
    if e["expected_action"] == "flag_gaps":
        return dm.DraftOutput(document_type="gap_report", subject="Evidence gap report", paragraphs=[
            dm.DraftParagraph(role="gap", claims=[dm.DraftClaim(text="The denial says the record lacks support.", cite=["L1"])])],
            flags=[f"evidence missing: {m}" for m in e["must_flag"]])
    if e["expected_action"] == "resubmit":
        return dm.DraftOutput(document_type="resubmit_note", subject="Resubmission note", paragraphs=[
            dm.DraftParagraph(role="fix", claims=[dm.DraftClaim(text="Resubmit with member ID BSH-000-003.", cite=["L1"])])],
            flags=[])
    return out(paragraphs=[dm.DraftParagraph(role="rule", claims=[dm.DraftClaim(text="Skilled services are needed daily.", cite=["R1"])]),
                           dm.DraftParagraph(role="evidence", claims=[dm.DraftClaim(text="The notes document daily therapy.", cite=["N1"])])])


def responder(kw):
    fmt = kw["output_format"]
    text = kw["messages"][0]["content"]
    if fmt is IndividualizedCheck:
        return fake_response(IndividualizedCheck(specific=True, quote=None))
    if fmt is VerifyOutput:
        n = text.count("\nC")
        return fake_response(VerifyOutput(checks=[ClaimCheck(claim=i, verdict="supported", problem="")
                                                  for i in range(1, n + 1)], conflicts=[]))
    case = next(load(c) for c in OUTCOME_CASES if load(c)["expected"]["facts"]["claim_number"] in text)
    e = case["expected"]
    if fmt is DenialFacts:
        return fake_response(perfect_facts(case))
    if fmt is Classification:
        return fake_response(Classification(appeal_type=e["facts"]["appeal_type"], denial_type=e["denial_type"],
                                            urgent=False, urgent_quote=None, expected_action=e["expected_action"],
                                            gaps=e["must_flag"], rationale="r"))
    if fmt is dm.DraftOutput:
        return fake_response(draft_for(case), model="claude-sonnet-5-5")
    raise AssertionError(fmt)


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("FAST_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("STRONG_MODEL", "claude-sonnet-5-5")


def make_api(tmp_path, client=None, runner=None, **kw):
    fake = client or FakeClient(responder)
    app = create_app(CaseStore(tmp_path / "store", **kw.pop("store_kw", {})), client_factory=lambda: fake,
                     runner=runner, run_kwargs={"kb_collection": OneRuleKB(), "embedding_function": FakeEF()}, **kw)
    return TestClient(app), fake


def upload(api, cid="snf-001", letter=None, notes=None):
    d = CASES / cid
    files = {"denial_letter": ("denial_letter.pdf", letter or (d / "denial_letter.pdf").read_bytes(), "application/pdf"),
             "clinical_notes": ("clinical_notes.pdf", notes or (d / "clinical_notes.pdf").read_bytes(), "application/pdf")}
    return api.post("/cases", files=files, data={"synthetic_only": "true", "actor": "Pat Reviewer"})


def wait(api, job_id, timeout=90):
    seen = []
    end = time.time() + timeout
    while time.time() < end:
        j = api.get(f"/jobs/{job_id}").json()
        seen.append(j)
        if j["state"] != "running":
            return j, seen
        time.sleep(0.05)
    raise AssertionError(f"job did not finish: {seen[-1]}")


# ------------------------------------------------------------------ the three outcomes, end to end
@pytest.mark.parametrize("case_id,doc_type", OUTCOME_CASES.items())
def test_upload_job_poll_review_edit_approve_export(tmp_path, env, case_id, doc_type):
    api, fake = make_api(tmp_path)
    cid = upload(api, case_id).json()["case_id"]

    r = api.post(f"/cases/{cid}/jobs")
    assert r.status_code == 202
    job = r.json()
    assert job["state"] == "running" and job["case_id"] == cid and [s["key"] for s in job["steps"]] == STEP_KEYS

    final, seen = wait(api, job["job_id"])
    assert final["state"] == "done", final["error"]
    assert [s["state"] for s in final["steps"]] == ["done"] * 7
    assert all(isinstance(s["seconds"], float) for s in final["steps"])
    assert final["document_type"] == doc_type and final["error"] is None
    assert final["cost_usd"] > 0 and final["timings"]["extract"] >= 0
    assert api.get(f"/cases/{cid}/job").json()["job_id"] == job["job_id"]

    # the cost is logged (to the test's private cost log, never evals/cost_log.csv)
    rows = list(csv.DictReader(spend.cost_log().open(encoding="utf-8")))
    assert [r["step"] for r in rows] == ["app_run"] and float(rows[0]["cost_usd"]) == final["cost_usd"]
    assert int(rows[0]["calls"]) == len(fake.messages.calls)

    # case page data
    d = api.get(f"/cases/{cid}/detail").json()
    assert d["drafted"] and d["document_type"] == doc_type and d["status"]["key"] == "drafted"
    assert d["outcome"]["action"] == load(case_id)["expected"]["expected_action"]
    assert d["claims"] and all(c["result"] == "verified" for c in d["claims"])
    assert d["facts"]["facts"] and d["meta"]["seconds"] is not None and d["meta"]["cost_usd"] == final["cost_usd"]
    first_cited = next(c for c in d["claims"] if c["passage_ids"])
    src = api.get(f"/cases/{cid}/source", params={"pid": first_cited["passage_ids"][0], "claim": first_cited["n"]}).json()
    assert src["pages"] and src["citation"]
    kit = api.get(f"/cases/{cid}/evidence-kit")
    if doc_type == "gap_report":
        assert len(d["gaps"]) == 2 and d["evidence_kit"]["checklist"]
        assert "FOR PHYSICIAN REVIEW AND SIGNATURE" in d["evidence_kit"]["physician_letter"]
        assert kit.status_code == 200 and "FOR PHYSICIAN REVIEW AND SIGNATURE" in kit.text
        assert "no appeal letter" in d["outcome"]["summary"].lower()
    else:
        assert d["evidence_kit"] is None and kit.status_code == 404 and kit.json()["kind"] == "no_kit"
    if doc_type == "resubmit_note":
        assert "paperwork error" in d["outcome"]["summary"] and "BSH-000-003" in api.get(f"/cases/{cid}").json()["text"]
    letter = api.get(f"/cases/{cid}/letter").json()
    assert letter["document_type"] == doc_type and letter["claims_placed"] == letter["claims_total"]

    # edit, then export is refused until the exact current text is approved
    text = api.get(f"/cases/{cid}").json()["text"] + "\n\nChecked by the reviewer."
    assert api.post(f"/cases/{cid}/review", json={"action": "edit", "actor": "Pat Reviewer", "text": text}).status_code == 200
    assert api.get(f"/cases/{cid}/detail").json()["edited"] is True
    assert api.get(f"/cases/{cid}/export", params={"format": "pdf", "actor": "Pat Reviewer"}).status_code == 409
    r = api.post(f"/cases/{cid}/review", json={"action": "approve", "actor": "Pat Reviewer"})
    assert r.json()["approved"] is True
    for fmt, magic in (("pdf", b"%PDF"), ("docx", b"PK"), ("receipt", b"")):
        r = api.get(f"/cases/{cid}/export", params={"format": fmt, "actor": "Pat Reviewer"})
        assert r.status_code == 200 and r.content.startswith(magic)
    actions = [e["action"] for e in api.get(f"/cases/{cid}/audit").json()]
    assert actions[0] == "upload" and {"edit", "approve", "export"} <= set(actions)
    assert any(h["case_id"] == cid for h in api.get("/history").json())


def test_progress_is_reported_step_by_step(tmp_path, env):
    """A slow fake model: polling sees steps finish one at a time, with the running step marked."""
    def slow(kw):
        time.sleep(0.15)
        return responder(kw)
    api, _ = make_api(tmp_path, client=FakeClient(slow))
    cid = upload(api).json()["case_id"]
    final, seen = wait(api, api.post(f"/cases/{cid}/jobs").json()["job_id"])
    assert final["state"] == "done"
    done_counts = [sum(s["state"] == "done" for s in j["steps"]) for j in seen]
    assert done_counts == sorted(done_counts) and len(set(done_counts)) >= 4  # several intermediate states seen
    running = [j for j in seen if j["state"] == "running"]
    # one step marked running at a time (none in the moment after Verify, while the case is saved)
    assert running and all(sum(s["state"] == "running" for s in j["steps"]) <= 1 for j in running)
    assert any(sum(s["state"] == "running" for s in j["steps"]) == 1 for j in running)


# ------------------------------------------------------------------ error paths
def test_missing_api_key_refuses_to_start(tmp_path, monkeypatch, env):
    import anthropic

    from app import config  # noqa: F401 - .env already loaded, so deleting the variable sticks

    monkeypatch.setattr(anthropic, "Anthropic", lambda *a, **k: pytest.fail("a real client was built"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    api = TestClient(create_app(CaseStore(tmp_path / "s")))  # the real make_client()
    cid = upload(api).json()["case_id"]
    r = api.post(f"/cases/{cid}/jobs")
    assert r.status_code == 503 and r.json()["kind"] == "api_key"
    assert r.json()["detail"].startswith("API key not found, check .env")
    assert api.get(f"/cases/{cid}/detail").json()["meta"]["status"] == "uploaded"
    assert api.get(f"/cases/{cid}/job").json()["state"] == "none"


def test_spend_cap_refuses_to_start(tmp_path, monkeypatch, env):
    api, fake = make_api(tmp_path)
    cid = upload(api).json()["case_id"]
    spend.record([{"step": "x", "model": "claude-sonnet-5-5", "input_tokens": 1, "output_tokens": 1, "cost_usd": 29.8}], ok=True)
    r = api.post(f"/cases/{cid}/jobs")
    assert r.status_code == 402 and r.json()["kind"] == "spend_cap"
    assert "Spend cap reached: $29.80 of the $30.00" in r.json()["detail"]
    assert fake.messages.calls == [] and api.get(f"/cases/{cid}/detail").json()["meta"]["status"] == "uploaded"
    monkeypatch.setenv("SPEND_CAP_USD", "31")  # the owner raises the cap: the run may start
    r = api.post(f"/cases/{cid}/jobs")
    assert r.status_code == 202 and wait(api, r.json()["job_id"])[0]["state"] == "done"


def blank_pdf() -> bytes:
    doc = pymupdf.open()
    doc.new_page()
    return doc.tobytes()


def test_unreadable_scan_fails_at_read_with_an_ocr_message(tmp_path, env):
    api, fake = make_api(tmp_path, store_kw={"deid_reader": lambda name, data: "SYNTHETIC"})
    cid = upload(api, letter=blank_pdf()).json()["case_id"]
    final, _ = wait(api, api.post(f"/cases/{cid}/jobs").json()["job_id"])
    assert final["state"] == "error" and final["error"]["kind"] == "ocr"
    assert final["error"]["message"].startswith("OCR failed") and "denial letter" in final["error"]["message"]
    assert final["steps"][0]["state"] == "failed" and fake.messages.calls == []  # stopped before any model call
    d = api.get(f"/cases/{cid}/detail").json()
    assert d["meta"]["status"] == "error" and d["meta"]["error"].startswith("OCR failed")


def test_identifier_check_failure_is_named(tmp_path, env):
    api, _ = make_api(tmp_path, store_kw={"deid_reader": lambda name, data: "Patient: Jane Realname\nDOB: 01/02/1950"})
    r = upload(api)
    assert r.status_code == 400 and r.json()["kind"] == "identifier_check"
    assert r.json()["detail"].startswith("Identifier check failed. denial_letter: looks like a real patient record")
    assert "Realname" not in r.json()["detail"] and api.get("/cases").json() == []


def test_unexpected_failure_shows_a_message_and_logs_the_traceback(tmp_path, env, caplog):
    def crash(*a, **k):
        raise KeyError("internal_state")
    api, _ = make_api(tmp_path, runner=crash)
    cid = upload(api).json()["case_id"]
    with caplog.at_level(logging.ERROR, logger="app.jobs"):
        final, _ = wait(api, api.post(f"/cases/{cid}/jobs").json()["job_id"])
    msg = final["error"]["message"]
    assert final["state"] == "error" and final["error"]["kind"] == "internal"
    assert "KeyError" in msg and "server console" in msg and "Traceback" not in msg and "File \"" not in msg
    assert any(r.exc_info and r.exc_info[0] is KeyError for r in caplog.records)  # full traceback on the console
    assert "Traceback" not in api.get(f"/cases/{cid}/detail").json()["meta"]["error"]
    r = api.post(f"/cases/{cid}/jobs")  # a failed case can be drafted again
    assert r.status_code == 202
    wait(api, r.json()["job_id"])


def test_model_refusal_mid_run(tmp_path, env):
    def refuse(kw):
        if kw["output_format"] is dm.DraftOutput:
            return fake_response(None, stop_reason="refusal", refusal_category="cyber")
        return responder(kw)
    api, _ = make_api(tmp_path, client=FakeClient(refuse))
    cid = upload(api).json()["case_id"]
    final, _ = wait(api, api.post(f"/cases/{cid}/jobs").json()["job_id"])
    assert final["error"]["kind"] == "model_refusal"
    assert [s["state"] for s in final["steps"]][:5] == ["done"] * 5 and final["steps"][5]["state"] == "failed"
    assert final["cost_usd"] > 0  # the calls made before the refusal are still logged


def test_one_job_per_case_and_no_redraft_of_a_drafted_case(tmp_path, env):
    gate = threading.Event()

    def blocking(*a, **k):
        gate.wait(10)
        raise RuntimeError("stopped by the test")
    api, _ = make_api(tmp_path, runner=blocking)
    cid = upload(api).json()["case_id"]
    first = api.post(f"/cases/{cid}/jobs").json()
    r = api.post(f"/cases/{cid}/jobs")
    assert r.status_code == 409 and r.json()["kind"] == "running"
    gate.set()
    wait(api, first["job_id"])
    assert api.get("/jobs/nope").status_code == 404

    api2, _ = make_api(tmp_path / "b")
    cid2 = upload(api2).json()["case_id"]
    assert wait(api2, api2.post(f"/cases/{cid2}/jobs").json()["job_id"])[0]["state"] == "done"
    r = api2.post(f"/cases/{cid2}/jobs")
    assert r.status_code == 409 and r.json()["kind"] == "already_drafted"


def test_run_interrupted_by_a_restart_is_reported(tmp_path, env):
    api, _ = make_api(tmp_path)
    cid = upload(api).json()["case_id"]
    store = CaseStore(tmp_path / "store")
    meta = store.meta(cid)
    meta["status"] = "running"
    store._save_meta(cid, meta)
    api_after_restart, _ = make_api(tmp_path)  # a new app: no jobs in memory
    assert api_after_restart.get(f"/cases/{cid}/job").json() == {"job_id": None, "case_id": cid, "state": "none",
                                                                   "interrupted": True}
    r = api_after_restart.post(f"/cases/{cid}/jobs")
    assert r.status_code == 202 and wait(api_after_restart, r.json()["job_id"])[0]["state"] == "done"


def test_job_logs_its_cost_where_it_started(tmp_path, env, monkeypatch):
    """Regression: a job that outlives the request (or a test) logs to the cost log it started with."""
    gate = threading.Event()
    api, _ = make_api(tmp_path, runner=lambda *a, **k: gate.wait(10) and None)
    cid = upload(api).json()["case_id"]
    started_with = spend.cost_log()
    job = api.post(f"/cases/{cid}/jobs").json()
    monkeypatch.setenv("COST_LOG", str(tmp_path / "elsewhere.csv"))
    gate.set()
    wait(api, job["job_id"])
    assert started_with.exists() and not (tmp_path / "elsewhere.csv").exists()


@pytest.mark.parametrize("exc,kind,phrase", [
    (TesseractNotFoundError("tesseract missing"), "ocr", "Tesseract was not found"),
    (IngestError("Could not open PDF x"), "ocr", "OCR failed"),
    (LLMRefusal("draft: declined"), "model_refusal", "declined"),
    (spend.SpendCapReached("Spend cap reached: x"), "spend_cap", "Spend cap reached"),
])
def test_explain_kinds(exc, kind, phrase):
    k, msg = explain(exc)
    assert k == kind and phrase in msg


def test_explain_api_errors():
    import anthropic
    import httpx

    req = httpx.Request("POST", "https://api.anthropic.com/v1/messages")

    def status(code, text):
        return httpx.Response(code, request=req, json={"error": {"message": text}})
    assert explain(anthropic.AuthenticationError("bad", response=status(401, "bad"), body=None))[0] == "api_key"
    assert explain(anthropic.RateLimitError("slow", response=status(429, "slow"), body=None))[0] == "model_busy"
    assert explain(anthropic.APIConnectionError(request=req))[0] == "network"
    billing = anthropic.BadRequestError("Your credit balance is too low", response=status(400, "x"), body=None)
    assert explain(billing)[0] == "spend_cap"


def test_plan_scorecard_endpoint(tmp_path, env):
    api, _ = make_api(tmp_path, plan_metrics_path=tmp_path / "missing.json")
    assert api.get("/plan-metrics").json()["contracts"] == []
    real, _ = make_api(tmp_path / "r")  # the committed data/plan_metrics.json
    s = real.get("/plan-metrics").json()
    if not s["contracts"]:
        pytest.skip("data/plan_metrics.json not built")
    c = s["contracts"][0]
    assert "not SNF-specific" in s["caveat"] and c["rows"] and c["source"]["url"] and c["source"]["downloaded_on"]
    assert set(s["insurers"]) == {x["insurer"] for x in s["contracts"]}


def test_new_appeal_page_runs_the_pipeline_as_a_job():
    from app.api import WEB_DIR

    html, js = (WEB_DIR / "new.html").read_text(encoding="utf-8"), (WEB_DIR / "new.js").read_text(encoding="utf-8")
    assert ">Draft and verify</button>" in html
    assert "/jobs`, { method: \"POST\" }" in js and "/jobs/${enc(jobId)}" in js and "/run`" not in js
    review = (WEB_DIR / "review.js").read_text(encoding="utf-8")
    for needle in ("Missing-Evidence Kit", "What to fix and resubmit", "/plan-metrics", "Flag a problem with the whole"):
        assert needle in review
