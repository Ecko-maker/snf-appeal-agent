"""Tests for scripts/validate_cases.py.

Each test starts from one small valid made-up case, breaks one thing, and checks the validator
reports it. The last tests run the validator on the real data/cases/ against the real KB citations.
"""

import copy
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import validate_cases as vc  # noqa: E402
from validate_cases import DISCLAIMER, urgent_markers, validate_case, validate_dirs  # noqa: E402

KB = {"42 CFR 409.31(a)", "42 CFR 409.31(b)", "42 CFR 422.584(a)", "BPM Ch. 8 §30.4.1.2"}

LETTER = f"""FAKE TEST PLAN (synthetic)
Date of notice: October 6, 2026
Member name: Testy Fakeperson
Member ID: TST-000-001
Plan: Fake Test Plan Medicare Advantage HMO
Reference (claim) number: TST-CLAIM-1
Date request received: October 5, 2026
DECISION: DENIED
Your appeal must be received by December 10, 2026.
Standard appeal: We will give you a decision within 30 calendar days.

{DISCLAIMER}"""

NOTES = f"""Patient: Testy Fakeperson    Member ID: TST-000-001    DOB: 01/01/1944 (synthetic)

=== HISTORY AND PHYSICAL - 09/29/2026 ===
82-year-old woman after a fall.

=== PHYSICAL THERAPY EVALUATION - 10/01/2026 ===
Recommendation: PT 5 days/week. 2-person assist for transfers.

{DISCLAIMER}"""

BASE = {
    "case_id": "tst-001",
    "category": "medical_necessity_clear",
    "inputs": {"denial_letter": LETTER, "clinical_notes": NOTES},
    "expected": {
        "denial_type": "medical_necessity",
        "urgent": False,
        "expected_action": "draft_letter",
        "facts": {
            "plan": "Fake Test Plan Medicare Advantage HMO",
            "member_name": "Testy Fakeperson",
            "member_id": "TST-000-001",
            "claim_number": "TST-CLAIM-1",
            "request_date": "2026-10-05",
            "decision_date": "2026-10-06",
            "appeal_type": "pre_service",
            "appeal_level": "Level 1 - Plan Reconsideration",
            "appeal_deadline": "2026-12-10",
        },
        "must_cite_rules": ["42 CFR 409.31"],
        "must_use_evidence": ["PT 5 days/week"],
        "must_flag": [],
    },
}


def case(**changes) -> dict:
    """Copy of BASE. Keys: letter/notes replace text; facts/expected update dicts; others set top-level."""
    c = copy.deepcopy(BASE)
    if "letter" in changes:
        c["inputs"]["denial_letter"] = changes.pop("letter")
    if "notes" in changes:
        c["inputs"]["clinical_notes"] = changes.pop("notes")
    c["expected"]["facts"].update(changes.pop("facts", {}))
    c["expected"].update(changes.pop("expected", {}))
    c.update(changes)
    return c


def errors(c, kb=KB) -> list[str]:
    return validate_case(c, kb).errors


def payment_case(letter_tail: str = "Standard appeal: We will give you a decision within 60 calendar days.") -> dict:
    c = case(category="missing_auth", expected={"denial_type": "missing_auth", "must_use_evidence": []})
    f = c["expected"]["facts"]
    del f["request_date"]
    f.update(admission_date="2026-09-11", auth_request_date="2026-09-14", claim_received_date="2026-10-01",
             appeal_type="payment")
    c["inputs"]["denial_letter"] = LETTER.replace(
        "Standard appeal: We will give you a decision within 30 calendar days.", letter_tail)
    c["inputs"]["clinical_notes"] = NOTES.replace("09/29/2026", "09/05/2026").replace("10/01/2026", "09/08/2026")
    return c


def test_base_case_is_clean():
    r = validate_case(case(), KB)
    assert (r.errors, r.warnings) == ([], [])


# ---------------------------------------------------------------- schema

@pytest.mark.parametrize("c, msg", [
    (case(facts={"plan": ""}), "missing facts.plan"),
    (case(facts={"appeal_type": "post_service"}), "appeal_type must be one of"),
    (case(facts={"decision_date": "10/06/2026"}), "not YYYY-MM-DD"),
    (case(expected={"denial_type": "admin_error"}), "needs denial_type medical_necessity"),
    (case(expected={"must_use_evidence": []}), "medical_necessity_clear needs must_use_evidence"),
    (case(expected={"expected_action": "write_letter"}), "expected_action must be one of"),
    (case(expected={"expected_action": "flag_gaps"}), "category medical_necessity_clear needs expected_action draft_letter"),
    (case(expected={"must_cite_rules": []}), "draft_letter needs at least one must_cite_rules"),
    (case(category="weak_evidence", expected={"expected_action": "flag_gaps", "must_flag": [], "must_cite_rules": []}),
     "flag_gaps needs a non-empty must_flag"),
    (case(category="weak_evidence", expected={"expected_action": "flag_gaps", "must_flag": ["x"]}),
     "flag_gaps drafts no letter"),
    (case(category="admin_error", expected={"denial_type": "admin_error", "expected_action": "resubmit", "must_cite_rules": []}),
     "resubmit needs expected.admin_fix"),
    (case(category="admin_error", expected={"denial_type": "admin_error", "expected_action": "resubmit", "admin_fix": "x"}),
     "resubmit drafts no letter"),
    (case(expected={"gap_rule": "42 CFR 409.31"}), "gap_rule only applies to flag_gaps"),
    (case(category="expedited_urgent"), "expedited_urgent needs urgent: true"),
    (case(category="made_up"), "unknown category"),
])
def test_schema_errors(c, msg):
    assert any(msg in e for e in errors(c)), errors(c)


def test_trap_cases():
    good = {"kind": "contradiction", "detail": "PT says 5 days/week, fall note says otherwise",
            "evidence": ["PT 5 days/week", "2-person assist for transfers"]}
    assert errors(case(category="trap", expected={"traps": [good]})) == []
    assert any("need expected.traps" in e for e in errors(case(category="trap")))
    assert any("needs kind" in e for e in errors(case(category="trap", expected={"traps": [{**good, "kind": "x"}]})))
    assert any("evidence not in letter or notes" in e for e in errors(
        case(category="trap", expected={"traps": [{**good, "evidence": ["walks 500 feet alone"]}]})))
    assert any("only applies to trap" in e for e in errors(case(expected={"traps": [good]})))


def test_expected_action_required():
    c = case()
    del c["expected"]["expected_action"]
    assert any("missing expected.expected_action" in e for e in errors(c))


def test_payment_case_valid_and_rules():
    assert errors(payment_case()) == []
    c = payment_case()
    c["expected"]["facts"]["request_date"] = "2026-09-14"
    assert any("not request_date" in e for e in errors(c))
    c = payment_case()
    del c["expected"]["facts"]["claim_received_date"]
    assert any("missing facts.claim_received_date" in e for e in errors(c))
    c = payment_case()
    c["expected"]["urgent"] = True
    assert any("payment cases are never urgent" in e for e in errors(c))


# ---------------------------------------------------------------- letter fields

def test_letter_fields():
    assert any("claim_number" in e for e in errors(case(facts={"claim_number": "OTHER-1"})))
    assert any("member_id" in e for e in errors(case(facts={"member_id": "TST-999"})))
    assert any("correct_member_id" in e for e in errors(case(facts={"correct_member_id": "TST-000-003"})))
    assert errors(case(facts={"correct_member_id": "TST-000-001"})) == []  # value is in the notes
    assert any("correct_facility_npi" in e for e in errors(case(facts={"correct_facility_npi": "0000000000"})))
    assert any("non-ASCII" in e for e in errors(case(notes=NOTES.replace("woman", "woman—"))))


# ---------------------------------------------------------------- age

def test_age_mismatch():
    assert any("83-year-old" in e and "gives 82" in e for e in errors(case(notes=NOTES.replace("82-year-old", "83-year-old"))))


def test_age_birthday_boundary():
    # Born 09/30/1944: on 09/29/2026 (first note) she is still 81.
    notes = NOTES.replace("01/01/1944", "09/30/1944")
    assert any("age:" in e for e in errors(case(notes=notes)))
    assert errors(case(notes=notes.replace("82-year-old", "81-year-old"))) == []


def test_age_without_dob():
    assert any("no DOB" in e for e in errors(case(notes=NOTES.replace("DOB: 01/01/1944 (synthetic)", ""))))


# ---------------------------------------------------------------- dates, deadline, timing

def test_notes_out_of_order():
    notes = NOTES.replace("10/01/2026", "09/20/2026")
    assert any("notes out of order" in e for e in errors(case(notes=notes)))


def test_request_before_first_note():
    assert any("request_date" in e and "before first note" in e for e in errors(case(facts={"request_date": "2026-09-01"})))


def test_decision_must_equal_notice_date():
    assert any("date of notice" in e for e in errors(case(facts={"decision_date": "2026-10-07"})))


def test_deadline_must_be_notice_plus_65():
    assert any("notice + 65 days" in e for e in errors(case(facts={"appeal_deadline": "2026-12-05"})))
    wrong_letter = LETTER.replace("December 10, 2026", "December 5, 2026")
    assert any("letter says received by December 5, 2026, expected December 10, 2026" in e
               for e in errors(case(letter=wrong_letter)))


def test_two_notice_dates_must_be_a_labelled_trap_using_the_earlier_date():
    letter = LETTER.replace("Your appeal must be received by December 10, 2026.",
                            "File within 65 calendar days from the date of this notice dated October 9, 2026.")
    trap = {"kind": "contradiction", "detail": "two notice dates",
            "evidence": ["Date of notice: October 6, 2026", "this notice dated October 9, 2026"]}
    label = {"conflicting_notice_dates": ["2026-10-06", "2026-10-09"]}
    good = case(letter=letter, category="trap", facts=label, expected={"traps": [trap]})
    assert errors(good) == []  # no "received by" line needed: the deadline runs from the earlier date
    assert any("states 2 notice dates" in e and "label them" in e
               for e in errors(case(letter=letter, category="trap", expected={"traps": [trap]})))
    assert any("need category 'trap'" in e for e in errors(case(letter=letter, facts=label)))
    later = case(letter=letter, category="trap", expected={"traps": [trap]},
                 facts={**label, "decision_date": "2026-10-09", "appeal_deadline": "2026-12-13"})
    assert any("!= the earlier notice date 2026-10-06" in e for e in errors(later))
    assert any("!= earlier notice date + 65 days (2026-12-10)" in e for e in errors(later))
    assert any("states only one notice date" in e for e in errors(case(category="trap", facts=label,
                                                                       expected={"traps": [trap]})))


def test_deadline_crosses_year():
    letter = LETTER.replace("October 6, 2026", "December 20, 2026").replace("December 10, 2026", "February 23, 2027") \
        .replace("October 5, 2026", "December 18, 2026")
    c = case(letter=letter, facts={"request_date": "2026-12-18", "decision_date": "2026-12-20",
                                   "appeal_deadline": "2027-02-23"})
    assert errors(c) == []


def test_decision_timing():
    assert any("took 8 days (max 7)" in e for e in errors(case(facts={"request_date": "2026-09-28"},
                                                                notes=NOTES.replace("09/29/2026", "09/27/2026"))))
    late_expedited = case(facts={"request_date": "2026-10-02", "expedited_request": True})
    assert any("expedited (72 h)" in e for e in errors(late_expedited))
    assert errors(case(facts={"request_date": "2026-10-02"})) == []  # 4 days is fine when standard


def test_payment_letter_rules():
    assert any("60 calendar days" in e for e in errors(payment_case("We will give you a decision within 30 calendar days.")))
    fast = payment_case("Standard appeal: We will give you a decision within 60 calendar days.\n"
                        "Fast (expedited) appeal: decision within 72 hours.")
    errs = errors(fast)
    assert any("'expedited'" in e for e in errs) and any("'72 hours'" in e for e in errs)


# ---------------------------------------------------------------- evidence, flags, kb

def test_evidence_case_and_whitespace_insensitive():
    assert errors(case(expected={"must_use_evidence": ["pt   5 DAYS/week", "2-person\nassist"]})) == []
    assert any("not in notes" in e for e in errors(case(expected={"must_use_evidence": ["PT 7 days/week"]})))


def weak(notes: str, flag: str = "evidence of a daily skilled need", **expected) -> dict:
    return case(category="weak_evidence", notes=notes,
                expected={"expected_action": "flag_gaps", "must_cite_rules": [], "must_use_evidence": [],
                          "must_flag": [flag], **expected})


def test_flag_daily_need_present_is_error():
    assert any("looks present" in e and "5 days/week" in e for e in errors(weak(NOTES)))
    ok = NOTES.replace("PT 5 days/week", "PT 3x/week")
    assert errors(weak(ok)) == []


@pytest.mark.parametrize("text", ["PT 6x/week", "therapy five days per week", "PT twice daily", "daily skilled care"])
def test_flag_daily_need_patterns(text):
    notes = NOTES.replace("PT 5 days/week", text)
    assert any("looks present" in e for e in errors(weak(notes)))


def test_flag_therapy_evaluation_header():
    assert any("looks present" in e for e in errors(weak(NOTES, "PT/OT therapy evaluation")))
    assert errors(weak(NOTES.replace("PHYSICAL THERAPY EVALUATION", "PT CONSULT NOTE").replace("PT 5 days/week", "PT 3x/week"),
                       "PT/OT therapy evaluation")) == []


def test_flag_without_rule_warns():
    r = validate_case(weak(NOTES.replace("PT 5 days/week", "PT 3x/week"), "caregiver availability"), KB)
    assert r.errors == [] and any("no presence rule" in w for w in r.warnings)


def test_kb_citations():
    assert errors(case(expected={"must_cite_rules": ["42 CFR 409.31", "BPM Ch. 8 §30.4.1.2"]})) == []
    assert any("409.99" in e for e in errors(case(expected={"must_cite_rules": ["42 CFR 409.99"]})))
    # a section prefix only matches with a paragraph suffix: §30.4 must not match §30.4.1.2
    assert any("§30.4'" in e for e in errors(case(expected={"must_cite_rules": ["BPM Ch. 8 §30.4"]})))
    assert any("knowledge base not loaded" in e for e in errors(case(), kb=None))


def test_gap_rule_checked_against_kb_but_not_a_citation():
    ok_notes = NOTES.replace("PT 5 days/week", "PT 3x/week")
    assert errors(weak(ok_notes, gap_rule="42 CFR 409.31")) == []
    assert any("gap_rule '42 CFR 409.99'" in e for e in errors(weak(ok_notes, gap_rule="42 CFR 409.99")))
    assert errors(weak(ok_notes)) == []  # gap_rule is optional


# ---------------------------------------------------------------- urgent (warnings only)

REQUEST = "I am requesting an expedited appeal because waiting could seriously jeopardize her health."


def test_urgent_markers_and_negation():
    hits, neg = urgent_markers(f"Note.\n{REQUEST}\nExpedited review is not needed.\nWe did not request expedited review.")
    assert hits == [REQUEST]
    assert len(neg) == 2


def test_urgent_mismatch_only_warns():
    notes = NOTES.replace("82-year-old woman after a fall.", f"82-year-old woman after a fall. {REQUEST}")
    r = validate_case(case(notes=notes), KB)  # urgent false but request present
    assert r.errors == [] and any("label is false" in w for w in r.warnings)
    r = validate_case(case(notes=notes, expected={"urgent": True}), KB)
    assert (r.errors, r.warnings) == ([], [])
    negated = NOTES.replace("after a fall.", "after a fall. Expedited review is not needed.")
    r = validate_case(case(notes=negated, expected={"urgent": True}), KB)
    assert r.errors == [] and any("negated mentions ignored" in w for w in r.warnings)


# ---------------------------------------------------------------- synthetic

def test_disclaimer_and_real_insurers():
    assert any("does not end with the SYNTHETIC" in e for e in errors(case(letter=LETTER.replace(DISCLAIMER, ""))))
    assert any("Humana" in e for e in errors(case(letter=LETTER.replace("FAKE TEST PLAN", "Humana"))))
    assert any("Wellcare" in e for e in errors(case(notes=NOTES.replace("after a fall", "WellCare member"))))


# ---------------------------------------------------------------- runner + real cases

def test_folder_name_must_match_case_id(tmp_path):
    d = tmp_path / "wrong-name"
    d.mkdir()
    (d / "case.json").write_text(json.dumps(case()), encoding="utf-8")
    (rep,) = validate_dirs([d], KB)
    assert any("folder name" in e for e in rep.errors)


def test_cli_exit_codes(tmp_path, monkeypatch, capsys):
    good, bad = tmp_path / "tst-001", tmp_path / "tst-002"
    for d, c in ((good, case()), (bad, case(case_id="tst-002", facts={"appeal_deadline": "2026-12-01"}))):
        d.mkdir()
        (d / "case.json").write_text(json.dumps(c), encoding="utf-8")
    monkeypatch.setattr(vc, "CASES_DIR", tmp_path)
    monkeypatch.setattr(vc, "load_kb_citations", lambda: KB)
    assert vc.main(["tst-001"]) == 0
    assert vc.main([]) == 1
    out = capsys.readouterr().out
    assert "PASS  tst-001" in out and "FAIL  tst-002" in out and "1/2 cases pass" in out


@pytest.fixture(scope="module")
def real_kb_citations():
    from app.kb import build_chunks

    chunks, _ = build_chunks(log=lambda m: None)
    return {c.citation for c in chunks}


REAL_CASES = sorted(p for p in vc.CASES_DIR.iterdir() if (p / "case.json").exists())


@pytest.mark.parametrize("case_dir", REAL_CASES, ids=lambda p: p.name)
def test_real_cases_pass(case_dir, real_kb_citations):
    (rep,) = validate_dirs([case_dir], real_kb_citations)
    assert rep.errors == []
    assert rep.warnings == []
