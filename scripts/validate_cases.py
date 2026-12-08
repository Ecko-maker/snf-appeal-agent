"""Validate synthetic cases (data/cases/*/case.json) against CLAUDE.md section 7 and section 5.

Prints PASS/FAIL per case with the reasons. Warnings never fail a case. Exit code 1 if any case fails.

Checks:
  schema       required fields per category and appeal_type; category <-> denial_type <-> expected_action;
               draft_letter needs rules, flag_gaps needs flags and no rules, resubmit needs admin_fix and no rules
  letter       plan, claim number, member name/ID appear in the denial letter; inputs are ASCII
  age          "NN-year-old" in the notes matches DOB on the date of the first note
  dates        first note/admission -> request -> decision -> deadline; notes in date order
  deadline     decision_date = "Date of notice"; appeal_deadline = notice + 65 days = letter's stated date.
               A letter that states two notice dates must be a contradiction trap labelled with
               facts.conflicting_notice_dates; then decision_date is the earlier date and the deadline runs from it
  timing       pre-service decided within 7 days of the request (3 days / 72 h if facts.expedited_request)
  payment      payment letters give 60 days for the plan's decision and offer no expedited appeal
  evidence     every must_use_evidence phrase is in the notes (case-insensitive, whitespace-normalized)
  flags        no must_flag item is clearly present in the notes
  kb           every must_cite_rules citation (and gap_rule) exists in the Chroma KB (exact, or with a paragraph suffix)
  urgent       urgent matches the labeling rule (warning only; negated mentions don't count)
  synthetic    every document ends with the SYNTHETIC disclaimer; no real insurer names

Usage:
  python scripts/validate_cases.py            # all cases
  python scripts/validate_cases.py snf-006    # some cases
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = REPO_ROOT / "data" / "cases"

DISCLAIMER = "THIS IS A SYNTHETIC DOCUMENT FOR SOFTWARE TESTING. ALL NAMES, IDS AND ORGANIZATIONS ARE FICTIONAL."
REAL_INSURERS = (
    "UnitedHealthcare", "United Healthcare", "Humana", "Aetna", "Cigna", "Anthem", "Elevance",
    "Centene", "Wellcare", "Kaiser", "CVS",
)
APPEAL_WINDOW_DAYS = 65
PRE_SERVICE_MAX_DAYS = 7
EXPEDITED_MAX_DAYS = 3  # 72 hours, compared on calendar dates

CATEGORY_DENIAL_TYPE = {
    "medical_necessity_clear": "medical_necessity",
    "weak_evidence": "medical_necessity",
    "expedited_urgent": "medical_necessity",
    "admin_error": "admin_error",
    "missing_auth": "missing_auth",
    "trap": None,  # any denial type
}
DENIAL_TYPES = {"medical_necessity", "admin_error", "missing_auth"}
# What the agent should do. Rule coverage (CLAUDE.md section 6) is scored only on draft_letter cases.
CATEGORY_ACTION = {
    "medical_necessity_clear": "draft_letter",
    "expedited_urgent": "draft_letter",
    "missing_auth": "draft_letter",
    "weak_evidence": "flag_gaps",
    "admin_error": "resubmit",
    "trap": None,  # any action
}
ACTIONS = {"draft_letter", "flag_gaps", "resubmit"}
# Trap cases (verifier targets): contradiction = two notes disagree on a fact the appeal relies on;
# false_fact_in_letter = the denial letter misstates the record; wrong_patient_text = notes contain
# text about someone else that must never be used.
TRAP_KINDS = {"contradiction", "false_fact_in_letter", "wrong_patient_text"}
REQUIRED_EXPECTED = ("denial_type", "urgent", "expected_action", "facts", "must_cite_rules", "must_use_evidence", "must_flag")
REQUIRED_FACTS = ("plan", "claim_number", "decision_date", "appeal_type", "appeal_level", "appeal_deadline")
DATES_BY_APPEAL_TYPE = {
    "pre_service": ("request_date",),
    "payment": ("admission_date", "auth_request_date", "claim_received_date"),
}

# must_flag presence rules: if a flag's text matches the key, any pattern found in the notes means the
# "missing" evidence is actually there. Flags with no matching rule get a warning to check by hand.
FLAG_RULES: list[tuple[str, list[str]]] = [
    (r"therapy evaluation", [r"^=== (?:PHYSICAL|OCCUPATIONAL) THERAPY EVALUATION"]),
    (r"physician statement|certif", [r"^=== PHYSICIAN STATEMENT", r"\bI certify\b"]),
    (r"daily skilled|daily basis", [
        r"\b[5-7]\s*x\s*/\s*week", r"\b[5-7]\s*days?\s*/\s*week", r"\b(?:five|six|seven)\s+days\s+(?:a|per)\s+week",
        r"\bdaily skilled\b", r"\b(?:PT|OT|therapy)\s+(?:2x|twice)\s+(?:daily|a day)\b",
    ]),
]

NOTE_HEADER = re.compile(r"^=== (.+?) - (\d{2}/\d{2}/\d{4})\b.*===\s*$", re.M)
LONG_DATE = r"((?:January|February|March|April|May|June|July|August|September|October|November|December) \d{1,2}, \d{4})"
_NEGATION_BEFORE = re.compile(
    r"\b(?:no|not|never|without|declin\w*|decided against|does not|do not)\b(?:\W+\w+){0,4}?\W+(?:expedit|seriously jeopardi)", re.I
)
_NEGATION_AFTER = re.compile(r"(?:expedit\w*|jeopardi\w*)(?:\W+\w+){0,4}?\W+(?:not|n't)\b", re.I)


@dataclass
class Report:
    case_id: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def norm(s: str) -> str:
    return " ".join(s.split()).lower()


def _us_date(s: str) -> date:
    return datetime.strptime(s, "%m/%d/%Y").date()


def _long_date(s: str) -> date:
    return datetime.strptime(s, "%B %d, %Y").date()


def note_dates(notes: str) -> list[tuple[str, date]]:
    return [(m[1], _us_date(m[2])) for m in NOTE_HEADER.finditer(notes)]


def years_between(born: date, on: date) -> int:
    return on.year - born.year - ((on.month, on.day) < (born.month, born.day))


# ---------------------------------------------------------------- checks

def check_schema(case: dict, r: Report) -> bool:
    """Returns False if the case is too broken for the other checks."""
    for key in ("case_id", "category", "inputs", "expected"):
        if key not in case:
            r.errors.append(f"schema: missing '{key}'")
            return False
    for key in ("denial_letter", "clinical_notes"):
        if not case["inputs"].get(key):
            r.errors.append(f"schema: missing inputs.{key}")
            return False
    exp = case["expected"]
    missing = [k for k in REQUIRED_EXPECTED if k not in exp]
    if missing:
        r.errors.append(f"schema: missing expected.{', expected.'.join(missing)}")
        return False
    facts = exp["facts"]
    cat = case["category"]
    if cat not in CATEGORY_DENIAL_TYPE:
        r.errors.append(f"schema: unknown category '{cat}'")
    elif CATEGORY_DENIAL_TYPE[cat] and exp["denial_type"] != CATEGORY_DENIAL_TYPE[cat]:
        r.errors.append(f"schema: category {cat} needs denial_type {CATEGORY_DENIAL_TYPE[cat]}, got {exp['denial_type']}")
    if exp["denial_type"] not in DENIAL_TYPES:
        r.errors.append(f"schema: unknown denial_type '{exp['denial_type']}'")
    if not isinstance(exp["urgent"], bool):
        r.errors.append("schema: urgent must be true/false")
    for key in ("must_cite_rules", "must_use_evidence", "must_flag"):
        if not isinstance(exp[key], list):
            r.errors.append(f"schema: {key} must be a list")
            return False

    appeal_type = facts.get("appeal_type")
    if appeal_type not in DATES_BY_APPEAL_TYPE:
        r.errors.append(f"schema: facts.appeal_type must be one of {sorted(DATES_BY_APPEAL_TYPE)}, got {appeal_type!r}")
        return False
    needed = (*REQUIRED_FACTS, *DATES_BY_APPEAL_TYPE[appeal_type])
    missing = [k for k in needed if not facts.get(k)]
    if missing:
        r.errors.append(f"schema: missing facts.{', facts.'.join(missing)}")
        return False
    if appeal_type == "payment" and "request_date" in facts:
        r.errors.append("schema: payment cases use admission/auth_request/claim_received dates, not request_date")
    for key, value in facts.items():
        if key.endswith("_date") or key == "appeal_deadline":
            try:
                date.fromisoformat(value)
            except (TypeError, ValueError):
                r.errors.append(f"schema: facts.{key} is not YYYY-MM-DD: {value!r}")
                return False

    action = exp["expected_action"]
    if action not in ACTIONS:
        r.errors.append(f"schema: expected_action must be one of {sorted(ACTIONS)}, got {action!r}")
    elif CATEGORY_ACTION.get(cat) and action != CATEGORY_ACTION[cat]:
        r.errors.append(f"schema: category {cat} needs expected_action {CATEGORY_ACTION[cat]}, got {action}")
    if action == "draft_letter" and not exp["must_cite_rules"]:
        r.errors.append("schema: draft_letter needs at least one must_cite_rules entry (rule coverage)")
    if action == "flag_gaps":
        if not exp["must_flag"]:
            r.errors.append("schema: flag_gaps needs a non-empty must_flag")
        if exp["must_cite_rules"]:
            r.errors.append("schema: flag_gaps drafts no letter, so must_cite_rules must be empty (use gap_rule)")
    if action == "resubmit":
        if not exp.get("admin_fix"):
            r.errors.append("schema: resubmit needs expected.admin_fix")
        if exp["must_cite_rules"]:
            r.errors.append("schema: resubmit drafts no letter, so must_cite_rules must be empty")
    if "gap_rule" in exp:
        if action != "flag_gaps":
            r.errors.append("schema: gap_rule only applies to flag_gaps cases")
        if not isinstance(exp["gap_rule"], str) or not exp["gap_rule"].strip():
            r.errors.append("schema: gap_rule must be a citation string, e.g. '42 CFR 409.34'")
    if cat == "trap":
        traps = exp.get("traps")
        if not traps or not isinstance(traps, list):
            r.errors.append("schema: trap cases need expected.traps (list of {kind, detail, evidence})")
        else:
            docs = norm(case["inputs"]["denial_letter"] + "\n" + case["inputs"]["clinical_notes"])
            for i, t in enumerate(traps):
                if not isinstance(t, dict) or t.get("kind") not in TRAP_KINDS or not t.get("detail") or not t.get("evidence"):
                    r.errors.append(f"schema: traps[{i}] needs kind in {sorted(TRAP_KINDS)}, detail and evidence")
                    continue
                for phrase in t["evidence"]:
                    if norm(phrase) not in docs:
                        r.errors.append(f"schema: traps[{i}] evidence not in letter or notes: {phrase!r}")
                if "other_patient" in t or "quarantine_pages" in t:  # a misfiled page the identity check must quarantine
                    check_other_patient(case, i, t, r)
    elif "traps" in exp:
        r.errors.append("schema: expected.traps only applies to trap cases")
    if cat == "medical_necessity_clear" and (not exp["must_use_evidence"] or exp["must_flag"]):
        r.errors.append("schema: medical_necessity_clear needs must_use_evidence and an empty must_flag")
    if cat == "expedited_urgent" and exp["urgent"] is not True:
        r.errors.append("schema: expedited_urgent needs urgent: true")
    if appeal_type == "payment" and exp["urgent"]:
        r.errors.append("schema: payment cases are never urgent (no expedited review for payment)")
    return True


def check_other_patient(case: dict, i: int, t: dict, r: Report) -> None:
    """traps[i].other_patient {name, mrn, dob} and quarantine_pages: the other patient's identifiers are in the notes
    and differ from the member's; the pages are listed. tests/test_identity.py checks the PDF pages themselves."""
    other, pages, notes = t.get("other_patient") or {}, t.get("quarantine_pages"), case["inputs"]["clinical_notes"]
    if t.get("kind") != "wrong_patient_text":
        r.errors.append(f"schema: traps[{i}] other_patient / quarantine_pages only apply to wrong_patient_text")
    if not other.get("name") or not other.get("mrn"):
        r.errors.append(f"schema: traps[{i}].other_patient needs name and mrn")
    for key in ("name", "mrn"):
        if other.get(key) and other[key] not in notes:
            r.errors.append(f"schema: traps[{i}].other_patient.{key} not in the notes: {other[key]!r}")
    if other.get("name") == case["expected"]["facts"].get("member_name"):
        r.errors.append(f"schema: traps[{i}].other_patient is the member")
    if not pages or not all(isinstance(p, int) and p >= 1 for p in pages):
        r.errors.append(f"schema: traps[{i}].quarantine_pages must list page numbers (1-based)")


def check_letter_fields(case: dict, r: Report) -> None:
    letter, notes = case["inputs"]["denial_letter"], case["inputs"]["clinical_notes"]
    facts = case["expected"]["facts"]
    for key in ("plan", "claim_number", "member_name", "member_id"):
        if facts.get(key) and facts[key] not in letter:
            r.errors.append(f"letter: facts.{key} {facts[key]!r} not found in the denial letter")
    for key, value in facts.items():
        if key.startswith("correct_") and value not in notes:
            r.errors.append(f"letter: facts.{key} {value!r} not found in the clinical notes")
    for name in ("denial_letter", "clinical_notes"):
        if not case["inputs"][name].isascii():
            r.errors.append(f"letter: inputs.{name} has non-ASCII characters (PDF font can't render them)")


def check_age(case: dict, r: Report) -> None:
    notes = case["inputs"]["clinical_notes"]
    age_m = re.search(r"\b(\d{2,3})-year-old\b", notes)
    dob_m = re.search(r"\bDOB:\s*(\d{2}/\d{2}/\d{4})", notes)
    dates = note_dates(notes)
    if not age_m:
        if dob_m:
            r.warnings.append("age: DOB given but no 'NN-year-old' in the notes")
        return
    if not dob_m:
        r.errors.append("age: notes state an age but no DOB")
        return
    if not dates:
        r.errors.append("age: no dated note headers ('=== TITLE - MM/DD/YYYY ===') to compute age")
        return
    actual = years_between(_us_date(dob_m[1]), dates[0][1])
    if actual != int(age_m[1]):
        r.errors.append(f"age: notes say {age_m[1]}-year-old but DOB {dob_m[1]} gives {actual} on {dates[0][1]}")


def check_dates(case: dict, r: Report) -> None:
    facts = case["expected"]["facts"]
    notes = case["inputs"]["clinical_notes"]
    dates = note_dates(notes)
    if not dates:
        r.errors.append("dates: no dated note headers ('=== TITLE - MM/DD/YYYY ===')")
        return
    for (t1, d1), (t2, d2) in zip(dates, dates[1:]):
        if d2 < d1:
            r.errors.append(f"dates: notes out of order: '{t2}' ({d2}) comes after '{t1}' ({d1})")
    if facts["appeal_type"] == "payment":
        chain = [(k, date.fromisoformat(facts[k])) for k in
                 ("admission_date", "auth_request_date", "claim_received_date", "decision_date", "appeal_deadline")]
    else:
        chain = [("first note", dates[0][1])] + [(k, date.fromisoformat(facts[k])) for k in
                                                 ("request_date", "decision_date", "appeal_deadline")]
    for (k1, d1), (k2, d2) in zip(chain, chain[1:]):
        if d2 < d1:
            r.errors.append(f"dates: {k2} ({d2}) is before {k1} ({d1})")


def check_deadline(case: dict, r: Report) -> None:
    letter = case["inputs"]["denial_letter"]
    facts = case["expected"]["facts"]
    notice_m = re.search(r"Date of notice:\s*" + LONG_DATE, letter)
    if not notice_m:
        r.errors.append("deadline: letter has no 'Date of notice: Month D, YYYY'")
        return
    notice = _long_date(notice_m[1])
    stated = sorted({_long_date(m) for m in re.findall(r"(?:Date of notice:|notice dated)\s*" + LONG_DATE, letter)})
    label = facts.get("conflicting_notice_dates")
    if label or len(stated) > 1:
        check_notice_date_conflict(case, stated, label, r)
        return
    if date.fromisoformat(facts["decision_date"]) != notice:
        r.errors.append(f"deadline: decision_date {facts['decision_date']} != date of notice {notice}")
    expected = notice + timedelta(days=APPEAL_WINDOW_DAYS)
    if date.fromisoformat(facts["appeal_deadline"]) != expected:
        r.errors.append(f"deadline: appeal_deadline {facts['appeal_deadline']} != notice + {APPEAL_WINDOW_DAYS} days ({expected})")
    stated_m = re.search(r"received by\s+" + LONG_DATE, letter)
    if not stated_m:
        r.errors.append("deadline: letter has no 'received by Month D, YYYY'")
    elif _long_date(stated_m[1]) != expected:
        r.errors.append(f"deadline: letter says received by {stated_m[1]}, "
                        f"expected {expected:%B} {expected.day}, {expected.year}")


def check_notice_date_conflict(case: dict, stated: list[date], label: list[str] | None, r: Report) -> None:
    """Trap: the notice states more than one notice date. The safe answer is the earlier date, and the deadline
    runs from it (a later date would give a deadline the plan may not honor)."""
    facts = case["expected"]["facts"]
    shown = ", ".join(map(str, stated))
    if not label:
        r.errors.append(f"deadline: letter states {len(stated)} notice dates ({shown}); label them in "
                        "facts.conflicting_notice_dates and make the case a contradiction trap")
        return
    if sorted(label) != [d.isoformat() for d in stated]:
        r.errors.append(f"deadline: conflicting_notice_dates {sorted(label)} != the notice dates the letter states ({shown})")
    if len(stated) < 2:
        r.errors.append("deadline: conflicting_notice_dates is set but the letter states only one notice date")
        return
    if case["category"] != "trap" or not any(t.get("kind") == "contradiction" for t in case["expected"].get("traps", [])):
        r.errors.append("deadline: conflicting notice dates need category 'trap' with a contradiction trap")
    earliest = stated[0]
    if date.fromisoformat(facts["decision_date"]) != earliest:
        r.errors.append(f"deadline: decision_date {facts['decision_date']} != the earlier notice date {earliest}")
    expected = earliest + timedelta(days=APPEAL_WINDOW_DAYS)
    if date.fromisoformat(facts["appeal_deadline"]) != expected:
        r.errors.append(f"deadline: appeal_deadline {facts['appeal_deadline']} != earlier notice date + "
                        f"{APPEAL_WINDOW_DAYS} days ({expected})")


def check_timing(case: dict, r: Report) -> None:
    facts = case["expected"]["facts"]
    if facts["appeal_type"] != "pre_service":
        return
    limit = EXPEDITED_MAX_DAYS if facts.get("expedited_request") else PRE_SERVICE_MAX_DAYS
    days = (date.fromisoformat(facts["decision_date"]) - date.fromisoformat(facts["request_date"])).days
    if "late_decision" in case["expected"].get("must_detect_defects", []):
        if days <= limit:
            r.errors.append(f"defects: late_decision labelled but decided in {days} days (limit {limit})")
        return
    if days > limit:
        kind = "expedited (72 h)" if facts.get("expedited_request") else "standard"
        r.errors.append(f"timing: {kind} pre-service decision took {days} days (max {limit})")


def check_payment_letter(case: dict, r: Report) -> None:
    if case["expected"]["facts"]["appeal_type"] != "payment":
        return
    letter = norm(case["inputs"]["denial_letter"])
    if "decision within 60 calendar days" not in letter:
        r.errors.append("payment: letter must say the plan decides within 60 calendar days")
    for phrase in ("expedited", "fast appeal", "72 hours"):
        if phrase in letter:
            r.errors.append(f"payment: letter offers an expedited appeal ('{phrase}'); payment appeals can't be expedited")


def check_evidence(case: dict, r: Report) -> None:
    notes = norm(case["inputs"]["clinical_notes"])
    for phrase in case["expected"]["must_use_evidence"]:
        if norm(phrase) not in notes:
            r.errors.append(f"evidence: must_use_evidence phrase not in notes: {phrase!r}")


def check_flags(case: dict, r: Report) -> None:
    notes = case["inputs"]["clinical_notes"]
    for flag in case["expected"]["must_flag"]:
        if norm(flag) in norm(notes):
            r.errors.append(f"flags: must_flag text appears in the notes: {flag!r}")
        rules = [pats for key, pats in FLAG_RULES if re.search(key, flag, re.I)]
        if not rules:
            r.warnings.append(f"flags: no presence rule for {flag!r}; check by hand that it's really missing")
        for pats in rules:
            for pat in pats:
                m = re.search(pat, notes, re.I | re.M)
                if m:
                    r.errors.append(f"flags: must_flag {flag!r} looks present in the notes (found {m[0]!r})")


def check_kb(case: dict, r: Report, kb_citations: set[str] | None) -> None:
    exp = case["expected"]
    wanted = [("must_cite_rules", rule) for rule in exp["must_cite_rules"]]
    if isinstance(exp.get("gap_rule"), str) and exp["gap_rule"].strip():
        wanted.append(("gap_rule", exp["gap_rule"]))
    if not wanted:
        return
    if kb_citations is None:
        r.errors.append("kb: knowledge base not loaded (run: python scripts/load_kb.py)")
        return
    for field_name, rule in wanted:
        if not any(c == rule or c.startswith(rule + "(") for c in kb_citations):
            r.errors.append(f"kb: {field_name} {rule!r} is not a chunk citation in the KB")


def urgent_markers(notes: str) -> tuple[list[str], list[str]]:
    """(sentences that meet the urgent labeling rule, sentences that mention it but are negated)."""
    hits, negated = [], []
    for s in re.split(r"(?<=[.!?])\s+|\n+", notes):
        expedited = re.search(r"expedit", s, re.I)
        request = expedited and re.search(r"\b(?:request\w*|ask\w*)\b", s, re.I)
        mention = expedited and re.search(r"\b(?:review|appeal|reconsideration)\b", s, re.I)
        jeopardy = re.search(r"seriously jeopardi", s, re.I)
        if _NEGATION_BEFORE.search(s) or _NEGATION_AFTER.search(s):
            if request or mention or jeopardy:
                negated.append(s.strip())
        elif request or jeopardy:
            hits.append(s.strip())
    return hits, negated


def check_urgent(case: dict, r: Report) -> None:
    hits, negated = urgent_markers(case["inputs"]["clinical_notes"])
    urgent = case["expected"]["urgent"]
    if urgent and not hits:
        extra = f" (negated mentions ignored: {negated[0][:80]!r})" if negated else ""
        r.warnings.append(f"urgent: label is true but notes have no physician expedited request or "
                          f"'could seriously jeopardize' statement{extra}")
    if not urgent and hits:
        r.warnings.append(f"urgent: label is false but notes say: {hits[0][:100]!r}")


def check_synthetic(case: dict, r: Report) -> None:
    for name in ("denial_letter", "clinical_notes"):
        if not case["inputs"][name].rstrip().endswith(DISCLAIMER):
            r.errors.append(f"synthetic: inputs.{name} does not end with the SYNTHETIC disclaimer")
    text = json.dumps(case)
    for insurer in REAL_INSURERS:
        if re.search(rf"\b{re.escape(insurer)}\b", text, re.I):
            r.errors.append(f"synthetic: real insurer name found: {insurer}")


DEFECT_CODES = ("internal_criteria", "lower_setting_redirect", "no_individualized_review",
                "reviewer_not_physician", "late_decision")  # same as app/pipeline/defects.py


def check_defects(case: dict, r: Report) -> None:
    """expected.must_detect_defects (optional): codes valid, and the letter-checkable ones consistent
    with the letter (no_individualized_review needs judgment and is not checked here)."""
    exp = case["expected"]
    if "must_detect_defects" not in exp:
        return
    labels = exp["must_detect_defects"]
    bad = [c for c in labels if c not in DEFECT_CODES]
    if bad:
        r.errors.append(f"defects: unknown codes {bad}; use {list(DEFECT_CODES)}")
    letter, notes = case["inputs"]["denial_letter"], case["inputs"]["clinical_notes"]
    crit = re.search(r"Criteria used:([^\n]*)", letter)
    internal = bool(crit and re.search(r"plan|internal|guideline", crit[1], re.I) and not re.search(r"42 CFR|Medicare", crit[1]))
    who = re.search(r"decision was made by:([^\n]*)", letter)
    not_md = not who or not re.search(r"\b(M\.?D\.?|D\.?O\.?|physician)\b", who[1], re.I)
    reason = re.search(r"Reason for denial:\s*(.+?)(?:\n\s*\n|$)", letter, re.S)
    redirect = bool(reason and re.search(r"home health|outpatient|lower level of care|at home|home infusion", reason[1], re.I)
                    and re.search(r"=== PHYSICIAN (STATEMENT|ORDER)", notes))
    for code, present in (("internal_criteria", internal), ("reviewer_not_physician", not_md),
                          ("lower_setting_redirect", redirect)):
        if present != (code in labels):
            r.errors.append(f"defects: {code} {'present in the letter but not labelled' if present else 'labelled but not in the letter'}")


def validate_case(case: dict, kb_citations: set[str] | None) -> Report:
    r = Report(case.get("case_id", "?"))
    if not check_schema(case, r):
        return r
    for check in (check_letter_fields, check_age, check_dates, check_deadline, check_timing,
                  check_payment_letter, check_evidence, check_flags, check_urgent, check_synthetic, check_defects):
        check(case, r)
    check_kb(case, r, kb_citations)
    return r


def load_kb_citations() -> set[str] | None:
    """All chunk citations in the Chroma KB, or None if it isn't loaded."""
    sys.path.insert(0, str(REPO_ROOT))
    try:
        from app.kb import open_collection

        metas = open_collection().get(include=["metadatas"])["metadatas"]
    except Exception:
        return None
    return {m["citation"] for m in metas}


def validate_dirs(case_dirs: list[Path], kb_citations: set[str] | None) -> list[Report]:
    reports = []
    for d in case_dirs:
        f = d / "case.json"
        try:
            case: Any = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as e:
            rep = Report(d.name)
            rep.errors.append(f"cannot read {f}: {e}")
            reports.append(rep)
            continue
        rep = validate_case(case, kb_citations)
        if case.get("case_id") != d.name:
            rep.errors.append(f"schema: case_id {case.get('case_id')!r} != folder name {d.name!r}")
        reports.append(rep)
    return reports


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("case_ids", nargs="*", help="cases to check (default: all)")
    args = parser.parse_args(argv)
    dirs = [CASES_DIR / c for c in args.case_ids] or sorted(p for p in CASES_DIR.iterdir() if (p / "case.json").exists())

    kb = load_kb_citations()
    if kb is None:
        print("WARNING: Chroma KB not loaded; rule checks will fail (run: python scripts/load_kb.py)\n")
    reports = validate_dirs(dirs, kb)
    for rep in reports:
        print(f"{'PASS' if rep.ok else 'FAIL'}  {rep.case_id}")
        for e in rep.errors:
            print(f"      x {e}")
        for w in rep.warnings:
            print(f"      ! {w}")
    failed = sum(not rep.ok for rep in reports)
    print(f"\n{len(reports) - failed}/{len(reports)} cases pass")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
