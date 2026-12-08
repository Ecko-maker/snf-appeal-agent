import re

from app.pipeline import draft as dm
from app.pipeline.evidence_kit import BLANK, HEADER, build_kit
from test_draft import CLS, FACTS, LETTER, RET, out


def gap_draft(flags):
    gap_cls = CLS.model_copy(update={"expected_action": "flag_gaps", "urgent": False})
    o = out(document_type="gap_report", flags=flags, paragraphs=[
        dm.DraftParagraph(role="gap", claims=[dm.DraftClaim(text="Daily skilled need is not documented.", cite=["R1"])])])
    _, short = dm.build_prompt(FACTS, gap_cls, LETTER, RET)
    return dm.finish(o, FACTS, gap_cls, short, None).draft


def test_checklist_from_flags_and_standard_requests():
    kit = build_kit(gap_draft(["evidence missing: physical therapy evaluation with functional status",
                               "evidence missing: physician statement of daily skilled need", "conflict: x"]), FACTS)
    assert kit.checklist[0] == "Request: physical therapy evaluation with functional status"
    assert any(c.startswith("Physical and/or occupational therapy evaluation") for c in kit.checklist)
    assert any(c.startswith("Signed and dated physician statement") for c in kit.checklist)
    assert not any("conflict" in c for c in kit.checklist)


def test_physician_letter_has_only_record_facts_and_blanks():
    kit = build_kit(gap_draft(["evidence missing: evidence of a daily skilled need"]), FACTS)
    letter = kit.physician_letter
    assert letter.startswith(HEADER) and "FOR PHYSICIAN REVIEW AND SIGNATURE" in kit.text
    assert f"Plan reference number: {FACTS.claim_number}   (source: denial notice)" in letter
    assert "42 CFR 409.31(b)" in letter  # requirement cited in the gap report
    # every clinical section is a blank for the physician, never filled in
    for section in ("Skilled services needed every day:", "Why these services can only be provided",
                    "Current function and condition:"):
        line = next(l for l in letter.splitlines() if l.startswith(section))
        assert "[PHYSICIAN TO COMPLETE:" in line
    assert letter.count("[PHYSICIAN TO COMPLETE:") == 5
    assert BLANK.format(what="x") == "[PHYSICIAN TO COMPLETE: x]"


def test_covers_matches_case_flags():
    from app.pipeline.evidence_kit import covers

    kit = build_kit(gap_draft(["evidence missing: no PT/OT evaluation was done",
                               "evidence missing: daily skilled need not documented"]), FACTS)
    assert covers("physical therapy evaluation with functional status", kit.checklist)
    assert covers("evidence of a daily skilled need", kit.checklist)
    assert not covers("physician statement that daily skilled services are needed", kit.checklist[:1])


def test_record_without_therapy_eval_or_physician_statement_adds_requests():
    kit = build_kit(gap_draft(["evidence missing: daily skilled need"]), FACTS)  # fixture notes have neither
    assert any(c.startswith("Physical and/or occupational therapy evaluation") for c in kit.checklist)
    assert any(c.startswith("Signed and dated physician statement") for c in kit.checklist)


def test_no_clinical_numbers_leak_into_template():
    letter = build_kit(gap_draft(["evidence missing: therapy evaluation"]), FACTS).physician_letter
    for line in letter.splitlines():
        if "source:" in line or "PHYSICIAN TO COMPLETE" in line or not line.strip():
            continue
        assert not re.search(r"\b\d+ (feet|days/week|mg)\b", line), line
