import json
import sys
from pathlib import Path

import pytest

from app.pipeline.classify import SYSTEM, Classification, build_prompt, check, classify
from app.pipeline.ingest import ingest
from fake_llm import FakeClient, fake_response

REPO = Path(__file__).resolve().parents[1]
CASES = REPO / "data" / "cases"
sys.path.insert(0, str(REPO / "evals"))
import run_evals as ev  # noqa: E402

CASE_FILES = {p.name: json.loads((p / "case.json").read_text(encoding="utf-8"))
              for p in CASES.iterdir() if (p / "case.json").exists()}
URGENT_QUOTE = "I am requesting an expedited (72-hour) appeal"


def cls(**kw) -> Classification:
    base = dict(appeal_type="pre_service", denial_type="medical_necessity", urgent=False, urgent_quote=None,
                expected_action="draft_letter", gaps=[], rationale="r")
    return Classification(**{**base, **kw})


@pytest.fixture(scope="module")
def docs001():
    return ingest(CASES / "snf-001" / "denial_letter.pdf"), ingest(CASES / "snf-001" / "clinical_notes.pdf")


def test_classify_request_and_clean_result(docs001, monkeypatch):
    monkeypatch.setenv("FAST_MODEL", "claude-haiku-5-5")
    monkeypatch.delenv("CLASSIFY_EFFORT", raising=False)
    letter, notes = docs001
    client = FakeClient(lambda kw: fake_response(cls(urgent=True, urgent_quote=URGENT_QUOTE)))
    res = classify(letter, notes, client=client)
    assert res.warnings == [] and res.classification.urgent is True
    kw = client.messages.calls[0]
    assert kw["model"] == "claude-haiku-5-5" and kw["output_config"] == {"effort": "medium"}
    assert kw["output_format"] is Classification and kw["system"] == SYSTEM
    prompt = kw["messages"][0]["content"]
    assert "[Letter page 1]" in prompt and "[Notes page 3]" in prompt and "CLINICAL NOTES" in prompt
    assert res.call.step == "classify"


def test_payment_appeal_is_never_urgent(docs001):
    _, notes = docs001
    c, warnings = check(cls(appeal_type="payment", urgent=True, urgent_quote=URGENT_QUOTE), notes)
    assert c.urgent is False and c.urgent_quote is None
    assert any("422.584" in w for w in warnings)


def test_urgent_quote_must_be_in_notes(docs001):
    _, notes = docs001
    _, w = check(cls(urgent=True, urgent_quote="Doctor says this is an emergency."), notes)
    assert any("urgent quote not found" in x for x in w)
    _, w = check(cls(urgent=True), notes)
    assert any("no supporting quote" in x for x in w)


@pytest.mark.parametrize("kw, msg", [
    (dict(denial_type="admin_error", expected_action="draft_letter"), "expected resubmit"),
    (dict(expected_action="resubmit"), "action resubmit but denial type"),
    (dict(expected_action="flag_gaps"), "flag_gaps without any gaps"),
])
def test_consistency_warnings(docs001, kw, msg):
    _, notes = docs001
    _, w = check(cls(**kw), notes)
    assert any(msg in x for x in w)


def test_build_prompt_tags_both_documents(docs001):
    letter, notes = docs001
    p = build_prompt(letter, notes)
    assert p.index("DENIAL LETTER") < p.index("CLINICAL NOTES")


def perfect_responder(kw):
    prompt = kw["messages"][0]["content"]
    case = next(c for c in CASE_FILES.values() if c["expected"]["facts"]["claim_number"] in prompt)
    e = case["expected"]
    return fake_response(cls(appeal_type=e["facts"]["appeal_type"], denial_type=e["denial_type"], urgent=e["urgent"],
                             urgent_quote=None, expected_action=e["expected_action"],
                             gaps=["x"] if e["expected_action"] == "flag_gaps" else []))


def test_classify_eval_scores_and_misses(tmp_path):
    ids = ["snf-001", "snf-003", "snf-005"]
    summary = ev.run_classify_eval([CASES / c for c in ids], FakeClient(perfect_responder), "claude-haiku-5-5",
                                   "medium", out_dir=tmp_path, log=lambda m: None)
    assert (summary["denial_type_accuracy"], summary["urgent_accuracy"], summary["action_accuracy"]) == (1.0, 1.0, 1.0)
    assert summary["calls"] == 3 and summary["cost_usd"] > 0 and (tmp_path / "summary.json").exists()

    def wrong(kw):
        r = perfect_responder(kw)
        r.parsed_output = r.parsed_output.model_copy(update={"denial_type": "missing_auth"})
        return r
    lines = []
    summary = ev.run_classify_eval([CASES / "snf-001"], FakeClient(wrong), "claude-haiku-5-5", "medium", log=lines.append)
    assert summary["denial_type_accuracy"] == 0.0
    assert summary["misses"]["snf-001"]["denial_type"] == {"expected": "medical_necessity", "got": "missing_auth"}
    assert "MISS" in lines[0]
