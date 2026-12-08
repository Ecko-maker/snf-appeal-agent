"""Missing-Evidence Kit for flag_gaps cases (no LLM - nothing can be invented).

Produces:
  1. A checklist of specific documents to request, from the gap report's "evidence missing" flags plus
     standard requests mapped from the gap type.
  2. A physician support letter template, pre-filled ONLY with facts read from the record (each labelled
     with its source), with blanks for every clinical statement, marked for physician review and signature.
"""

from __future__ import annotations

import re

from pydantic import BaseModel

from app.models import DenialFacts
from app.pipeline.draft import Draft

HEADER = "DRAFT - FOR PHYSICIAN REVIEW AND SIGNATURE"
BLANK = "[PHYSICIAN TO COMPLETE: {what}]"

# gap keyword -> standard document request
STANDARD_REQUESTS: list[tuple[str, str]] = [
    (r"therapy evaluation|functional status|pt eval|ot eval",
     "Physical and/or occupational therapy evaluation documenting current function (assist level for transfers "
     "and walking, distance, balance scores) and the recommended therapy frequency in days per week."),
    (r"physician statement|certif|physician",
     "Signed and dated physician statement that the patient needs daily skilled services that, as a practical "
     "matter, can only be provided in a skilled nursing facility, naming each skilled service."),
    (r"daily skilled|daily basis|daily need|skilled need",
     "Documentation of each skilled service needed every day (for example therapy at least 5 days a week, IV "
     "medication, wound care, injections, catheter care or monitoring of an unstable condition), with frequency."),
    (r"caregiver|home|practical matter|alternative",
     "Notes on why care at home or as an outpatient is not feasible (caregiver availability, home access, safety)."),
]


def covers(gap: str, checklist: list[str]) -> bool:
    """Does the checklist ask for this gap? Via the standard request for its type, or a request repeating
    at least half of its words."""
    for pattern, request in STANDARD_REQUESTS:
        if re.search(pattern, gap, re.I) and request in checklist:
            return True
    words = set(re.findall(r"[a-z]{4,}", gap.lower()))
    return any(len(words & set(re.findall(r"[a-z]{4,}", c.lower()))) >= max(1, len(words) // 2)
               for c in checklist if c.startswith("Request:"))


class EvidenceKit(BaseModel):
    checklist: list[str]
    physician_letter: str
    text: str


def _gaps(draft: Draft) -> list[str]:
    out = []
    for f in draft.flags:
        m = re.match(r"\s*evidence missing:\s*(.+)", f, re.I)
        if m:
            out.append(m[1].strip().rstrip("."))
    return out


def build_kit(draft: Draft, facts: DenialFacts) -> EvidenceKit:
    gaps = _gaps(draft)
    checklist = [f"Request: {g}" for g in gaps]
    joined = " ".join(gaps).lower()
    # Also check the record itself: no therapy evaluation note / no physician statement -> request them,
    # even if the gap report did not say so.
    notes = [p for p in draft.passages.values() if p.source == "notes"]
    if not any("THERAPY EVALUATION" in p.title.upper() for p in notes):
        joined += " therapy evaluation"
    if not any("PHYSICIAN STATEMENT" in p.title.upper() or "i certify" in p.text.lower() for p in notes):
        joined += " physician statement"
    for pattern, request in STANDARD_REQUESTS:
        if re.search(pattern, joined) and request not in checklist:
            checklist.append(request)
    requirements = sorted({c for cl in draft.claims for c in cl.citations
                           if cl.role == "gap" and not c.startswith(("Clinical notes", "Denial notice"))})

    record = [
        ("Patient", facts.member_name, "denial notice"),
        ("Member ID", facts.member_id, "denial notice"),
        ("Plan", facts.plan, "denial notice"),
        ("Plan reference number", facts.claim_number, "denial notice"),
        ("Date of the plan's notice", facts.notice_date_text(), "denial notice"),
        ("Diagnosis codes", ", ".join(facts.diagnosis_codes) or None, "denial notice"),
        ("Plan's stated reason", facts.denial_reason, "denial notice, summarized"),
    ]
    filled = [f"{label}: {value}   (source: {src})" for label, value, src in record if value]
    letter = "\n".join([
        HEADER,
        "Do not send until the treating physician has written, reviewed and signed every clinical statement.",
        "",
        "To: Appeals and Grievances, " + facts.plan,
        "Re: Physician statement in support of skilled nursing facility care",
        *filled,
        *(["Requirement the plan says is not documented: " + "; ".join(requirements) + "   (source: knowledge base)"]
          if requirements else []),
        "",
        "I am the treating physician for this patient. " + BLANK.format(what="your role and how long you have treated the patient"),
        "",
        "Skilled services needed every day: " + BLANK.format(what="each skilled nursing or therapy service, how often, and why it requires skilled staff"),
        "",
        "Why these services can only be provided in a skilled nursing facility: "
        + BLANK.format(what="why home health or outpatient care is not safe or feasible for this patient"),
        "",
        "Current function and condition: " + BLANK.format(what="assist levels, therapy findings, medical stability"),
        "",
        BLANK.format(what="signature, printed name, credentials, NPI and date"),
    ])
    text = "\n".join(["MISSING-EVIDENCE KIT (internal)", "", "1. Documents to request:"]
                     + [f"   [ ] {c}" for c in checklist] + ["", "2. Physician support letter template:", "", letter])
    return EvidenceKit(checklist=checklist, physician_letter=letter, text=text)
