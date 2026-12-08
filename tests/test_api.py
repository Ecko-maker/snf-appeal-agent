from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.api import create_app
from app.cases import CaseStore
from app.pipeline.draft import DraftResult
from app.pipeline.verify import VerifiedDraft
from fake_llm import FakeClient
from test_export import TEXT, make_draft, verification

CASE = Path(__file__).resolve().parents[1] / "data" / "cases" / "snf-001"


class FakeRunner:
    """Stands in for run_pipeline: records its arguments and writes the step-6 log like the real pipeline."""

    def __init__(self, fail=False):
        self.calls, self.fail = [], fail

    def __call__(self, letter_path, notes_path, client=None, store_dir=None, verify=True, **kw):
        self.calls.append({"letter": letter_path, "notes": notes_path, "client": client, "verify": verify})
        if self.fail:
            raise RuntimeError("model unavailable")
        vd = VerifiedDraft(draft=DraftResult(draft=make_draft(["evidence missing: OT evaluation"]), warnings=[],
                                             call=None),
                           verification=verification({3: ["unsupported: wrong number"]}), rounds=1, history=[])
        (store_dir / "06_verify.json").write_text(vd.model_dump_json(), encoding="utf-8")
        return type("R", (), {"cost_usd": 0.12, "timings_s": {"draft": 1.0}})()


@pytest.fixture
def setup(tmp_path):
    fake = FakeClient(lambda kw: None)
    runner = FakeRunner()
    api = TestClient(create_app(CaseStore(tmp_path), client_factory=lambda: fake, runner=runner))
    return api, runner, fake, tmp_path


def upload(api, synthetic=True, letter_name="denial_letter.pdf"):
    files = {"denial_letter": (letter_name, (CASE / "denial_letter.pdf").read_bytes(), "application/pdf"),
             "clinical_notes": ("clinical_notes.pdf", (CASE / "clinical_notes.pdf").read_bytes(), "application/pdf")}
    return api.post("/cases", files=files, data={"synthetic_only": str(synthetic).lower()})


def ready_case(api):
    cid = upload(api).json()["case_id"]
    assert api.post(f"/cases/{cid}/run").status_code == 200
    return cid


def test_upload_requires_synthetic_confirmation_and_known_file_types(setup):
    api, *_ = setup
    r = upload(api, synthetic=False)
    assert r.status_code == 400 and "Real patient data is refused" in r.json()["detail"]
    r = upload(api, letter_name="letter.exe")
    assert r.status_code == 400 and "unsupported file type .exe" in r.json()["detail"]
    r = upload(api)
    assert r.status_code == 201 and r.json()["case_id"].startswith("case-")
    assert [c["status"] for c in api.get("/cases").json()] == ["uploaded"]


def test_run_passes_uploads_and_client_to_pipeline(setup):
    api, runner, fake, tmp = setup
    cid = upload(api).json()["case_id"]
    assert api.get(f"/cases/{cid}").json() == {"meta": api.get(f"/cases/{cid}").json()["meta"]}  # no draft yet
    meta = api.post(f"/cases/{cid}/run").json()
    assert meta["status"] == "drafted" and meta["cost_usd"] == 0.12
    call = runner.calls[0]
    assert call["client"] is fake and call["verify"] is True
    assert call["letter"].read_bytes() == (CASE / "denial_letter.pdf").read_bytes()
    assert call["letter"].parent == tmp / cid / "uploads"


def test_pipeline_failure_is_recorded(tmp_path):
    api = TestClient(create_app(CaseStore(tmp_path), client_factory=lambda: None, runner=FakeRunner(fail=True)))
    cid = upload(api).json()["case_id"]
    r = api.post(f"/cases/{cid}/run")
    assert r.status_code == 500 and "model unavailable" in r.json()["detail"]
    assert api.get(f"/cases/{cid}").json()["meta"]["status"] == "error"


def test_get_case_receipt_and_claim_sources(setup):
    api, *_ = setup
    cid = ready_case(api)
    c = api.get(f"/cases/{cid}").json()
    assert c["text"] == TEXT and c["approved"] is False and c["rounds"] == 1
    assert [x["result"] for x in c["claims"]][2] == "FLAGGED: unsupported: wrong number"
    assert api.get(f"/cases/{cid}/receipt").text.startswith(f"TRUST RECEIPT - {cid}")
    claim = api.get(f"/cases/{cid}/claims/3").json()
    assert [p["citation"] for p in claim["passages"]] == ["notes:2", "42 CFR 409.31(b)"]
    assert claim["passages"][1]["page_start"] == 2 and claim["passages"][0]["text"] == "PT 2x daily"
    assert api.get(f"/cases/{cid}/claims/99").status_code == 404


def test_review_flow_approve_edit_flag_and_export(setup):
    api, *_ = setup
    cid = ready_case(api)
    assert api.get(f"/cases/{cid}/export").status_code == 409  # not approved yet
    r = api.post(f"/cases/{cid}/review", json={"action": "approve", "actor": "Test Reviewer"})
    assert r.json()["approved"] is True

    edited = TEXT.replace("Long paragraph", "Edited paragraph")
    r = api.post(f"/cases/{cid}/review", json={"action": "edit", "actor": "Test Reviewer", "text": edited})
    assert r.json()["approved"] is False  # edit cancels the approval
    assert api.get(f"/cases/{cid}").json()["text"] == edited
    assert api.get(f"/cases/{cid}/export").status_code == 409

    api.post(f"/cases/{cid}/review", json={"action": "approve", "actor": "Test Reviewer"})
    pdf = api.get(f"/cases/{cid}/export", params={"format": "pdf"})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    docx = api.get(f"/cases/{cid}/export", params={"format": "docx"})
    assert docx.status_code == 200 and docx.content[:2] == b"PK"
    assert api.get(f"/cases/{cid}/export", params={"format": "receipt"}).text.startswith("TRUST RECEIPT")

    r = api.post(f"/cases/{cid}/review", json={"action": "flag", "actor": "Test Reviewer", "note": "check date", "claim": 3})
    assert r.json()["approved"] is False
    log = api.get(f"/cases/{cid}/audit").json()
    assert [e["action"] for e in log] == ["upload", "approve", "edit", "approve", "export", "export", "export", "flag"]
    assert log[-1]["details"] == {"note": "check date", "claim": 3}


def test_review_input_checks(setup):
    api, *_ = setup
    cid = ready_case(api)
    post = lambda body: api.post(f"/cases/{cid}/review", json=body)  # noqa: E731
    assert post({"action": "edit", "actor": "R", "text": "No disclaimer."}).status_code == 400
    assert post({"action": "flag", "actor": "R"}).status_code == 400
    assert post({"action": "approve", "actor": "  "}).status_code == 400
    assert post({"action": "delete", "actor": "R"}).status_code == 422


def test_unknown_and_malformed_case_ids(setup):
    api, *_ = setup
    assert api.get("/cases/case-000000000000").status_code == 404
    assert api.get("/cases/..%2F..%2Fetc").status_code == 404
    assert api.post("/cases/nope/run").status_code == 404


def test_default_runner_is_run_pipeline_with_verify(tmp_path, monkeypatch):
    import app.pipeline.pipeline as pl

    runner = FakeRunner()
    monkeypatch.setattr(pl, "run_pipeline", runner)
    api = TestClient(create_app(CaseStore(tmp_path), client_factory=lambda: "client"))
    cid = upload(api).json()["case_id"]
    assert api.post(f"/cases/{cid}/run").status_code == 200
    assert runner.calls[0]["client"] == "client" and runner.calls[0]["verify"] is True


def write_step_logs(store, cid, deadline, urgent=False, defects=(), gaps=0):
    import json
    d = store.dir(cid)
    (d / "02_extract.json").write_text(json.dumps({"facts": {"appeal_deadline": deadline, "member_name": "Fakey",
                                                             "plan": "Example Plan"}}), encoding="utf-8")
    (d / "03_classify.json").write_text(json.dumps({"classification": {"urgent": urgent,
                                                                       "expected_action": "draft_letter"}}), encoding="utf-8")
    (d / "04_defects.json").write_text(json.dumps({"defects": [{"code": c} for c in defects]}), encoding="utf-8")
    vd = json.loads((d / "06_verify.json").read_text(encoding="utf-8"))
    vd["draft"]["draft"]["flags"] = [f"evidence missing: item {i}" for i in range(gaps)]
    (d / "06_verify.json").write_text(json.dumps(vd), encoding="utf-8")


def test_triage_orders_urgent_then_deadline_then_defects_then_gaps(tmp_path):
    from datetime import date

    store = CaseStore(tmp_path, deid_reader=lambda name, data: "SYNTHETIC")  # stub files; de-id gate in test_deid

    def case(**kw):
        cid = store.create(("l.pdf", b"%PDF-1"), ("n.pdf", b"%PDF-1"), True)
        store.run(cid, runner=FakeRunner())
        write_step_logs(store, cid, **kw)
        return cid

    late = case(deadline="2026-12-30")
    soon = case(deadline="2026-12-05")
    soon_defects = case(deadline="2026-12-05", defects=["late_decision"])
    soon_gaps = case(deadline="2026-12-05", gaps=2)
    urgent = case(deadline="2027-01-20", urgent=True)
    fresh = store.create(("l.pdf", b"%PDF-1"), ("n.pdf", b"%PDF-1"), True)  # not drafted yet
    q = store.triage(today=date(2026, 12, 1))
    assert [r.case_id for r in q] == [urgent, soon_defects, soon_gaps, soon, late, fresh]
    assert q[0].label().startswith(f"{urgent} · URGENT · due in 50d")
    assert q[1].label() == f"{soon_defects} · due in 4d · 1 defects"
    assert q[-1].label() == f"{fresh} · not drafted yet"
    assert store.triage(today=date(2026, 12, 6))[1].label().endswith("OVERDUE 1d · 1 defects")

    store.review(soon, "approve", "R")
    store.export(soon, "R")
    assert soon not in [r.case_id for r in store.triage(today=date(2026, 12, 1))]
    assert [r.done for r in store.triage(today=date(2026, 12, 1), include_done=True) if r.case_id == soon] == [True]


def test_queue_endpoint(setup):
    api, *_ = setup
    cid = ready_case(api)
    fresh = upload(api).json()["case_id"]
    q = {r["case_id"]: r for r in api.get("/queue").json()}  # neither has a deadline here, so order is by id
    assert set(q) == {cid, fresh}
    assert q[fresh]["label"] == f"{fresh} · not drafted yet" and q[cid]["needs_review"] == 1


def test_run_without_api_key_returns_a_clear_503(tmp_path, monkeypatch):
    import anthropic

    from app import config  # noqa: F401 - .env already loaded, so deleting the variable below sticks

    monkeypatch.setattr(anthropic, "Anthropic", lambda *a, **k: pytest.fail("a real client was built"))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    runner = FakeRunner()
    api = TestClient(create_app(CaseStore(tmp_path), runner=runner))  # no client_factory: the real make_client()
    cid = upload(api).json()["case_id"]
    r = api.post(f"/cases/{cid}/run")
    assert r.status_code == 503 and r.json()["detail"].startswith("API key not found, check .env")
    assert runner.calls == [] and api.get(f"/cases/{cid}").json()["meta"]["status"] == "uploaded"
