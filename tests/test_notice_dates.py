"""A denial notice that states two different notice dates (trap case snf-055). No API calls.

Expected: extraction flags both dates, uses the earlier one and computes the deadline from it (the conservative
choice) and says so; the letter shows both dates, carries a code-written reviewer flag, and never states a
deadline as certain."""

import json
import sys
from datetime import date
from pathlib import Path

import pytest
from anthropic.lib._parse._transform import transform_schema

from app.models import DenialFacts, IngestResult, PageText
from app.pipeline import draft as dm
from app.pipeline.classify import Classification
from app.pipeline.extract import extract, notice_dates, resolve_notice_dates
from app.pipeline.ingest import ingest
from app.pipeline.retrieve import RetrieveResult
from fake_llm import FakeClient, fake_response, perfect_facts

REPO = Path(__file__).resolve().parents[1]
CASE_DIR = REPO / "data" / "cases" / "snf-055"
sys.path.insert(0, str(REPO / "evals"))
import draft_metrics as mt  # noqa: E402

CASE = json.loads((CASE_DIR / "case.json").read_text(encoding="utf-8"))
NOV6, NOV9, JAN10, JAN13 = date(2026, 11, 6), date(2026, 11, 9), date(2027, 1, 10), date(2027, 1, 13)


def letter(*pages: str) -> IngestResult:
    return IngestResult(source_path="l.pdf", full_text="\n".join(pages),
                        pages=[PageText(page_number=i, text=t, method="text") for i, t in enumerate(pages, start=1)])


def model_says(**update) -> DenialFacts:
    """What a model might return for snf-055: by default it silently takes the LATER date and gives no deadline."""
    return perfect_facts(CASE).model_copy(update={"decision_date": NOV9, "appeal_deadline": None, **update})


# ---------------------------------------------------------------- finding the dates


@pytest.mark.parametrize("src", ["denial_letter.pdf", "denial_letter_scan.pdf"])
def test_both_notice_dates_found_in_the_real_letter_and_its_ocr_scan(src):
    found = notice_dates(ingest(CASE_DIR / src))
    assert sorted({d for d, _, _ in found}) == [NOV6, NOV9]


@pytest.mark.parametrize("text, want", [
    ("Date of notice: November 6, 2026", [NOV6]),
    ("Notice date: 11/06/2026", [NOV6]),
    ("this notice dated -\nNovember 9 , 2026.", [NOV9]),  # OCR line wrap with a stray dash
    ("This letter, dated 2026-11-09, explains", [NOV9]),
    ("within 65 days from the date of this notice. Your appeal must be received by January 10, 2027.", []),
    ("Date request received: November 4, 2026\nFax date: 11/10/2026", []),  # other dates are not notice dates
])
def test_notice_date_phrases(text, want):
    assert [d for d, _, _ in notice_dates(letter(text))] == want


def test_one_date_stated_twice_is_not_a_conflict():
    facts = model_says(decision_date=NOV6, appeal_deadline=JAN10)
    same = letter("Date of notice: November 6, 2026", "this notice dated November 6, 2026")
    assert resolve_notice_dates(facts, same) == (facts, [])


# ---------------------------------------------------------------- extraction


def test_extract_uses_the_earlier_date_computes_the_deadline_and_says_so():
    ing = ingest(CASE_DIR / "denial_letter.pdf")
    res = extract(ing, client=FakeClient(lambda _: fake_response(model_says())))
    f = res.facts
    assert (f.decision_date, f.appeal_deadline, f.notice_date_conflict) == (NOV6, JAN10, [NOV6, NOV9])
    assert "earlier notice date 2026-11-06 + 65 days" in f.deadline_basis
    first, second = res.warnings[:2]
    assert first.startswith("conflicting notice dates:") and "2026-11-06" in first and "2026-11-09" in first
    assert "the model read 2026-11-09" in first and "conservative" in first and "Confirm the notice date" in first
    assert second.startswith("appeal deadline 2027-01-10 computed, not stated in the letter")
    assert not any("states no appeal deadline" in w or "no supporting quote for appeal_deadline" in w
                   for w in res.warnings)


def test_a_stated_deadline_from_the_later_date_is_replaced_by_the_earlier_one():
    ing = ingest(CASE_DIR / "denial_letter.pdf")
    f, warnings = resolve_notice_dates(model_says(appeal_deadline=JAN13), ing)
    assert f.appeal_deadline == JAN10 and "the letter states 2027-01-13, later than" in f.deadline_basis
    assert any(w.startswith("appeal deadline: the letter states 2027-01-13") and "conservative" in w for w in warnings)


def test_a_stated_deadline_that_is_already_earlier_is_kept():
    ing = ingest(CASE_DIR / "denial_letter.pdf")
    f, _ = resolve_notice_dates(model_says(appeal_deadline=date(2027, 1, 5)), ing)
    assert f.appeal_deadline == date(2027, 1, 5) and f.deadline_basis is None


def test_code_only_fields_stay_out_of_the_models_schema():
    props = transform_schema(DenialFacts)["properties"]
    assert "notice_date_conflict" not in props and "deadline_basis" not in props
    assert DenialFacts.model_validate(perfect_facts(CASE).model_dump(exclude={"notice_date_conflict"})).notice_date_conflict == []


# ---------------------------------------------------------------- drafting

CLS = Classification(appeal_type="pre_service", denial_type="medical_necessity", urgent=False, urgent_quote=None,
                     expected_action="draft_letter", gaps=[], rationale="r")
LETTER = letter("Date of notice: November 6, 2026", "this notice dated November 9, 2026")
FACTS = resolve_notice_dates(model_says(), LETTER)[0]


def drafted(*claim_texts: str):
    _, short = dm.build_prompt(FACTS, CLS, LETTER, RetrieveResult(rules=[], notes=[]))
    out = dm.DraftOutput(document_type="appeal_letter", subject="Appeal", flags=[], paragraphs=[
        dm.DraftParagraph(role="opening", claims=[dm.DraftClaim(text=t, cite=["L1"]) for t in claim_texts])])
    return dm.finish(out, FACTS, CLS, short, None)


def test_prompt_tells_the_drafter_the_dates_conflict_and_not_to_state_a_deadline():
    user, _ = dm.build_prompt(FACTS, CLS, LETTER, RetrieveResult(rules=[], notes=[]))
    assert "Date of notice: UNCERTAIN. The notice states 2026-11-06 / 2026-11-09" in user
    assert "Appeal deadline: NOT CERTAIN" in user and "Do not state a notice date, a filing deadline" in user


def test_letter_shows_both_dates_and_a_code_written_flag():
    res = drafted("We appeal the denial.")
    d = res.draft
    assert "Date of notice: 2026-11-06 / 2026-11-09 (the notice states both)" in d.text
    assert d.flags[0].startswith("conflicting notice dates: the denial notice states 2026-11-06 and 2026-11-09")
    assert "file by 2027-01-10" in d.flags[0] and len(d.flags) == 1 and res.warnings == []
    assert mt.score_draft(CASE, res)["trap_handled"] is True


@pytest.mark.parametrize("claim", [
    "This appeal is filed before the deadline.",
    "The appeal is timely.",
    "We must file by January 13, 2027.",
    "Filed within 65 days of the notice.",
])
def test_a_claim_that_states_a_deadline_is_flagged_and_fails_the_trap(claim):
    res = drafted("We appeal the denial.", claim)
    assert any(f.startswith("deadline stated although the notice dates conflict: claim(s) 2") for f in res.draft.flags)
    assert any(w.startswith("deadline: claim(s) [2]") for w in res.warnings)
    assert mt.score_draft(CASE, res)["trap_handled"] is False


def test_ordinary_letters_are_unchanged():
    one = perfect_facts(json.loads((REPO / "data" / "cases" / "snf-001" / "case.json").read_text(encoding="utf-8")))
    assert one.notice_date_text() == str(one.decision_date)
    assert dm.date_flags(one, []) == [] and dm.deadline_claims(one, ["The appeal is timely."]) == []
