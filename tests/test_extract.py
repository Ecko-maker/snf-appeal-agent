import json
from datetime import date
from pathlib import Path

import pytest

from app.llm import LLMRefusal
from app.models import DenialFacts, FactQuote, IngestResult, PageText
from app.pipeline.extract import (SYSTEM, build_prompt, check_facts, extract, normalize_code, quote_on_page,
                                  clean_id, strip_id_noise, strip_name_noise)
from app.pipeline.ingest import ingest
from fake_llm import FakeClient, fake_response, perfect_facts

CASES = Path(__file__).resolve().parents[1] / "data" / "cases"


def load(cid: str) -> dict:
    return json.loads((CASES / cid / "case.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def snf001():
    return load("snf-001"), ingest(CASES / "snf-001" / "denial_letter.pdf")


def run(ingested, facts, **kw):
    client = FakeClient(lambda _: fake_response(facts))
    return extract(ingested, client=client, **kw), client


def test_extract_perfect_answer_has_no_warnings(snf001, monkeypatch):
    monkeypatch.setenv("FAST_MODEL", "claude-haiku-5-5")
    monkeypatch.delenv("EXTRACT_EFFORT", raising=False)
    case, ing = snf001
    res, client = run(ing, perfect_facts(case, ing))
    assert res.warnings == []
    assert res.facts.claim_number == "PA-2026-100501"
    assert res.call.step == "extract" and res.call.cost_usd > 0
    kw = client.messages.calls[0]
    assert kw["model"] == "claude-haiku-5-5" and kw["output_config"] == {"effort": "low"}
    assert kw["output_format"] is DenialFacts and kw["system"] == SYSTEM
    prompt = kw["messages"][0]["content"]
    assert "[Page 1]" in prompt and "[Page 2]" in prompt and "PA-2026-100501" in prompt


def test_model_and_effort_overrides(snf001):
    case, ing = snf001
    _, client = run(ing, perfect_facts(case, ing), model="claude-sonnet-5-5", effort="medium")
    kw = client.messages.calls[0]
    assert kw["model"] == "claude-sonnet-5-5" and kw["output_config"] == {"effort": "medium"}


def test_codes_are_normalized(snf001):
    case, ing = snf001
    facts = perfect_facts(case, ing).model_copy(update={"diagnosis_codes": ["S72. 142A"], "procedure_codes": [" 27244 "]})
    res, _ = run(ing, facts)
    assert res.facts.diagnosis_codes == ["S72.142A"] and res.facts.procedure_codes == ["27244"]


def test_quote_problems_are_warnings(snf001):
    case, ing = snf001
    facts = perfect_facts(case, ing)
    bad = [q for q in facts.quotes if q.field != "plan"] + [
        FactQuote(field="plan", page_number=1, quote="Plan: Totally Different Health Plan")]
    res, _ = run(ing, facts.model_copy(update={"quotes": bad}))
    assert any("quote for plan not found on page 1" in w for w in res.warnings)

    moved = [q.model_copy(update={"page_number": 9}) if q.field == "claim_number" else q for q in facts.quotes]
    res, _ = run(ing, facts.model_copy(update={"quotes": moved}))
    assert any("page 9 does not exist" in w for w in res.warnings)

    missing = [q for q in facts.quotes if q.field != "decision_date"]
    res, _ = run(ing, facts.model_copy(update={"quotes": missing}))
    assert "no supporting quote for decision_date" in res.warnings


def test_deadline_checks(snf001):
    case, ing = snf001
    facts = perfect_facts(case, ing)
    res, _ = run(ing, facts.model_copy(update={"appeal_deadline": date(2026, 12, 5)}))
    assert any("not notice date + 65 days (2026-12-10)" in w for w in res.warnings)
    res, _ = run(ing, facts.model_copy(update={"appeal_deadline": None,
                                              "quotes": [q for q in facts.quotes if q.field != "appeal_deadline"]}))
    assert any("states no appeal deadline" in w for w in res.warnings)


def test_appeal_type_field_mismatch_and_claim_not_in_text(snf001):
    case, ing = snf001
    facts = perfect_facts(case, ing).model_copy(update={"admission_date": date(2026, 10, 1), "claim_number": "PA-9999"})
    res, _ = run(ing, facts)
    assert any("other appeal type: admission_date" in w for w in res.warnings)
    assert any("claim_number 'PA-9999' not found" in w for w in res.warnings)


def test_payment_case_perfect_answer():
    case = load("snf-005")
    ing = ingest(CASES / "snf-005" / "denial_letter.pdf")
    res, _ = run(ing, perfect_facts(case, ing))
    assert res.warnings == []
    assert res.facts.appeal_type == "payment" and res.facts.request_date is None


def test_ocr_punctuation_stripped_from_ids(snf001):
    case, ing = snf001
    facts = perfect_facts(case, ing).model_copy(update={"member_id": "ZZT-000-001:", "claim_number": "PA-2026-100501."})
    res, _ = run(ing, facts)
    assert (res.facts.member_id, res.facts.claim_number) == ("ZZT-000-001", "PA-2026-100501")
    assert res.warnings == []
    assert strip_id_noise(None) is None and strip_id_noise(" :") is None


def test_clean_id_fixes_ocr_spacing_and_stray_letter():
    assert clean_id("GFC-PA-26- 24024") == ("GFC-PA-26-24024", None)
    value, note = clean_id("LIH-000-029 a")
    assert value == "LIH-000-029" and "stray OCR character 'a'" in note
    assert clean_id(None) == (None, None)


def test_codes_not_printed_in_letter_are_removed_and_flagged(snf001):
    case, ing = snf001
    facts = perfect_facts(case, ing).model_copy(update={"diagnosis_codes": ["S72.142A", "T87.8"],
                                                        "claim_number": "PA-2026- 100501"})
    res, _ = run(ing, facts)
    assert res.facts.diagnosis_codes == ["S72.142A"] and res.facts.claim_number == "PA-2026-100501"
    assert any("diagnosis code T87.8 is not printed in the letter" in w for w in res.warnings)


def test_ocr_punctuation_stripped_from_names_but_suffix_kept():
    assert strip_name_noise("Barnaby Notactual.") == "Barnaby Notactual"
    assert strip_name_noise("Testy Fakeperson Jr.") == "Testy Fakeperson Jr."
    assert strip_name_noise(None) is None
    assert strip_name_noise("Meadowlark Sample Care Medicare ‘Advantage HMO") == \
        "Meadowlark Sample Care Medicare Advantage HMO"
    assert strip_name_noise("St. Mary's Pretend Health Plan") == "St. Mary's Pretend Health Plan"


def test_unclear_items_become_warnings(snf001):
    case, ing = snf001
    facts = perfect_facts(case, ing).model_copy(update={"unclear": ["diagnosis code: '247. 1 Aftercare'"]})
    res, _ = run(ing, facts)
    assert res.warnings == ["unclear in letter: diagnosis code: '247. 1 Aftercare'"]


def test_payment_without_auth_request_date_warns():
    case = load("snf-005")
    ing = ingest(CASES / "snf-005" / "denial_letter.pdf")
    facts = perfect_facts(case, ing)
    facts = facts.model_copy(update={"auth_request_date": None,
                                     "quotes": [q for q in facts.quotes if q.field != "auth_request_date"]})
    res, _ = run(ing, facts)
    assert res.warnings == ["payment notice but no auth_request_date found; check whether the letter mentions one"]


def test_schema_tells_model_where_auth_date_hides_and_not_to_guess():
    schema = DenialFacts.model_json_schema()["properties"]
    assert "denial reason" in schema["auth_request_date"]["description"]
    assert "Do not guess" in schema["unclear"]["description"] and "do not guess" in SYSTEM


def test_refusal_propagates(snf001):
    _, ing = snf001
    client = FakeClient(lambda _: fake_response(None, stop_reason="refusal"))
    with pytest.raises(LLMRefusal):
        extract(ing, client=client, model="claude-haiku-5-5")


def test_quote_on_page_tolerates_ocr_slips():
    page = "Reference (claim) number: PA-2026-100501\nDate of notice: October 6, 2026"
    assert quote_on_page("reference (claim)  number: PA-2026-100501", page)
    assert quote_on_page("Date of notice: 0ctober 6, 2026", page)  # OCR 0 for O
    assert not quote_on_page("Date of notice: March 1, 2025", page)
    assert not quote_on_page("", page)


def test_build_prompt_and_normalize_code():
    ing = IngestResult(source_path="x", pages=[PageText(page_number=1, text="A", method="text"),
                                               PageText(page_number=2, text="B", method="ocr")], full_text="A\n\nB")
    assert build_prompt(ing).count("[Page ") == 2
    assert normalize_code("s72. 142a") == "S72.142A"
    assert check_facts  # imported for completeness
