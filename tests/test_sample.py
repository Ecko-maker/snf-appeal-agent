"""Demo mode: "Load sample case" opens a stored, verified draft with no upload and no model call.
(Moved from the Streamlit tests when app/ui.py was removed; the web UI calls the same CaseStore.load_sample.)"""

import json

from app.cases import CaseStore
from test_api import CASE, FakeRunner


def sample_dir(tmp_path, drafted=True):
    src = tmp_path / "sample"
    src.mkdir()
    for name in ("denial_letter.pdf", "clinical_notes.pdf"):
        (src / name).write_bytes((CASE / name).read_bytes())
    (src / "sample.json").write_text(json.dumps({"source_case": "snf-001", "run": "test", "seconds": 61.0,
                                                 "cost_usd": 0.1}), encoding="utf-8")
    if drafted:  # the stored step-6 log, as FakeRunner writes it
        FakeRunner()(None, None, store_dir=src)
    return src


def test_load_sample_opens_a_drafted_case_without_upload_or_model_call(tmp_path):
    store = CaseStore(tmp_path / "store")
    cid = store.load_sample(sample_dir(tmp_path))
    meta = store.meta(cid)
    assert meta["status"] == "drafted" and meta["sample"] == "snf-001" and meta["seconds"] == 61.0
    assert store.verified(cid).draft.draft.claims
    assert [e["action"] for e in store.audit_log(cid)] == ["upload", "load_sample"]


def test_load_sample_without_stored_draft_waits_for_drafting(tmp_path):
    store = CaseStore(tmp_path / "store")
    assert store.meta(store.load_sample(sample_dir(tmp_path, drafted=False)))["status"] == "uploaded"


def test_bundled_sample_case_is_synthetic_and_drafted():
    from app import deid
    from app.cases import SAMPLE_DIR
    info = json.loads((SAMPLE_DIR / "sample.json").read_text(encoding="utf-8"))
    assert info["synthetic"] is True and (SAMPLE_DIR / "06_verify.json").exists()
    for name in ("denial_letter.pdf", "clinical_notes.pdf"):
        assert deid.marked_synthetic(deid.read_text(name, (SAMPLE_DIR / name).read_bytes()))
