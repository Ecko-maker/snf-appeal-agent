"""Step 2: denial letter text -> DenialFacts (fast model, structured output).

The model gets the letter page by page ("[Page N]") and must back each key fact with a verbatim
quote and its page number. After the call, plain code checks the result:
  - each quote really appears on the page it names (OCR-tolerant match), else a warning
  - ICD-10/CPT codes are normalized (OCR often inserts spaces: "S72. 142A" -> "S72.142A")
  - the deadline is compared with notice date + 65 days (warning only; the letter is what counts)
  - fields that don't fit the appeal_type are reported
  - every notice date the letter states is found by plain code; if they disagree, the earlier date is used and
    the deadline runs from it (the conservative choice), with a warning that says so
Nothing is "fixed" silently except code spacing; every other mismatch becomes a warning for review.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from typing import Any

from pydantic import BaseModel

from app import config
from app.llm import CallRecord, call_structured, make_client
from app.models import DenialFacts, IngestResult

STEP = "extract"
APPEAL_WINDOW_DAYS = 65
QUOTE_MATCH = 0.85  # similarity needed for a quote to count as found (OCR slips)
QUOTED_FIELDS = ("plan", "claim_number", "decision_date")

SYSTEM = """You extract facts from a Medicare Advantage denial notice for a skilled nursing facility (SNF) admission or stay.

Rules:
- Use only the letter text you are given. Never use outside knowledge and never guess.
- If the letter does not state a field, return null (or an empty list).
- Copy names, IDs, claim/reference numbers and NPIs exactly as printed, even if they look wrong. Do not correct them.
- Dates: return YYYY-MM-DD.
- Codes: return ICD-10 and CPT codes without spaces (the text may come from OCR, e.g. "S72. 142A" means "S72.142A"). Never infer, complete or correct a code: if any character of a code is unclear, leave that code out of the list and describe it in "unclear".
- appeal_type: "pre_service" if the plan denied a request before the service (prior authorization); "payment" if it denied payment for services already given.
- For every fact you return among plan, claim_number, decision_date, appeal_deadline, and request_date (or admission_date, auth_request_date, claim_received_date), add a quote: the exact words from the letter that state it (one line or less) and the [Page N] it is on.
- If a fact is present but garbled or unreadable, do not guess it: leave it null (or out of the list) and describe it in "unclear" with the garbled text."""


class ExtractResult(BaseModel):
    source_path: str
    facts: DenialFacts
    warnings: list[str]
    call: CallRecord


def _norm(s: str) -> str:
    return " ".join(s.split()).lower()


def quote_on_page(quote: str, page_text: str, threshold: float = QUOTE_MATCH) -> bool:
    """True if the quote appears on the page, allowing small OCR differences."""
    q, p = _norm(quote), _norm(page_text)
    if not q:
        return False
    if q in p:
        return True
    size = len(q)
    return any(SequenceMatcher(None, q, p[i : i + size]).ratio() >= threshold
               for i in range(0, max(1, len(p) - size + 1)))


def normalize_code(code: str) -> str:
    return re.sub(r"\s+", "", code).upper()


def strip_id_noise(value: str | None) -> str | None:
    """OCR adds stray punctuation after IDs ('MSC-000-007:', 'PA-2026-1.'); real IDs never end with it."""
    if value is None:
        return None
    return value.strip().rstrip(".,:;'\"`") or None


def clean_id(value: str | None) -> tuple[str | None, str | None]:
    """OCR noise in IDs: spaces around hyphens ('GFC-PA-26- 24024') and a stray trailing letter
    ('LIH-000-029 a'). Returns (cleaned value, note if a token was dropped)."""
    v = strip_id_noise(value)
    if v is None:
        return None, None
    v = re.sub(r"\s*-\s*", "-", v)
    tokens = v.split()
    if len(tokens) > 1 and len(tokens[-1]) == 1 and tokens[-1].isalpha():
        return strip_id_noise(" ".join(tokens[:-1])), f"dropped stray OCR character {tokens[-1]!r} after {v!r}"
    return v, None


def _squash(s: str) -> str:
    return re.sub(r"\s+", "", s).upper()


def strip_name_noise(value: str | None) -> str | None:
    """Same for names ('Barnaby Notactual.'), but keep a real suffix period ('Jr.', 'Sr.').
    Also drops OCR quote marks at the start of a word ('Medicare ‘Advantage'); apostrophes inside
    a word ("Mary's") are kept."""
    if value is None:
        return None
    v = re.sub(r"(^|\s)[‘’“”'\"`]+(?=\w)", r"\1", value.strip())
    if v.split()[-1:] and v.split()[-1] in ("Jr.", "Sr."):
        return v
    return v.rstrip(".,:;'\"`") or None


_MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"
# "Date of notice: November 6, 2026", "Notice date: 11/06/2026", "this notice dated November 9, 2026". Up to 8
# separator characters between the phrase and the date: OCR turns a line wrap into " -\n" or " —\n".
NOTICE_DATE = re.compile(
    r"(?:date\s+of\s+(?:this\s+)?notice|notice\s+date|(?:notice|letter),?\s+dated)[\s:;,.\-–—_|]{0,8}"
    r"(?P<d>(?:" + _MONTHS + r")\s+\d{1,2}\s*[,.]?\s*\d{4}|\d{1,2}/\d{1,2}/\d{4}|\d{4}-\d{2}-\d{2})", re.I)


def _parse_date(text: str) -> date | None:
    words = re.match(r"([A-Za-z]+)\s+(\d{1,2})\s*[,.]?\s*(\d{4})$", text.strip())
    for value, fmt in ((f"{words[1]} {words[2]} {words[3]}", "%B %d %Y") if words else (text.strip(), "%m/%d/%Y"),
                       (text.strip(), "%Y-%m-%d")):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def notice_dates(ingested: IngestResult) -> list[tuple[date, int, str]]:
    """Every notice date the letter states: (date, page, the words that state it)."""
    found = []
    for page in ingested.pages:
        for m in NOTICE_DATE.finditer(page.text):
            d = _parse_date(m["d"])
            if d:
                found.append((d, page.page_number, " ".join(m[0].split())))
    return found


def resolve_notice_dates(facts: DenialFacts, ingested: IngestResult) -> tuple[DenialFacts, list[str]]:
    """A notice that states two different notice dates is a trap: a deadline counted from the later one may already
    have passed. Use the earlier date, run the deadline from it, and say so. One date (or none found): no change."""
    found = notice_dates(ingested)
    distinct = sorted({d for d, _, _ in found})
    if len(distinct) < 2:
        return facts, []
    earliest = distinct[0]
    computed = earliest + timedelta(days=APPEAL_WINDOW_DAYS)
    where = "; ".join(dict.fromkeys(f"{d} on p. {pg} ({words!r})" for d, pg, words in found))
    read = f" (the model read {facts.decision_date})" if facts.decision_date != earliest else ""
    warnings = [f"conflicting notice dates: the letter states {len(distinct)} different notice dates: {where}. Using "
                f"the earlier date, {earliest}, as the notice date{read}: the conservative choice. Confirm the notice "
                "date with the plan."]
    stated = facts.appeal_deadline
    if stated is None:
        deadline = computed
        basis = f"computed, not stated in the letter: earlier notice date {earliest} + {APPEAL_WINDOW_DAYS} days"
        warnings.append(f"appeal deadline {computed} {basis}. Treat it as the last day to file until the plan "
                        "confirms the notice date.")
    elif stated > computed:
        deadline = computed
        basis = (f"the letter states {stated}, later than earlier notice date {earliest} + {APPEAL_WINDOW_DAYS} days; "
                 f"using {computed}")
        warnings.append(f"appeal deadline: {basis} (the conservative choice).")
    else:
        deadline, basis = stated, None  # the letter's own date is already the earlier one
    facts = facts.model_copy(update={"decision_date": earliest, "appeal_deadline": deadline,
                                     "notice_date_conflict": distinct, "deadline_basis": basis})
    return facts, warnings


def build_prompt(ingested: IngestResult) -> str:
    pages = "\n\n".join(f"[Page {p.page_number}]\n{p.text}" for p in ingested.pages)
    return f"Denial letter ({len(ingested.pages)} page(s)):\n\n{pages}\n\nExtract the facts."


def check_facts(facts: DenialFacts, ingested: IngestResult) -> list[str]:
    warnings: list[str] = []
    pages = {p.page_number: p.text for p in ingested.pages}

    quoted = {q.field for q in facts.quotes}
    for q in facts.quotes:
        if q.page_number not in pages:
            warnings.append(f"quote for {q.field}: page {q.page_number} does not exist")
        elif not quote_on_page(q.quote, pages[q.page_number]):
            warnings.append(f"quote for {q.field} not found on page {q.page_number}: {q.quote!r}")

    expected_quotes = list(QUOTED_FIELDS)
    if facts.appeal_deadline and not facts.deadline_basis:  # a computed deadline has no quote in the letter
        expected_quotes.append("appeal_deadline")
    if facts.appeal_type == "pre_service":
        expected_quotes.append("request_date")
        wrong = [f for f in ("admission_date", "auth_request_date", "claim_received_date") if getattr(facts, f)]
        if not facts.request_date:
            warnings.append("pre_service notice but no request_date found")
    else:
        expected_quotes += [f for f in ("admission_date", "auth_request_date", "claim_received_date") if getattr(facts, f)]
        wrong = ["request_date"] if facts.request_date else []
        if not facts.claim_received_date:
            warnings.append("payment notice but no claim_received_date found")
        if not facts.auth_request_date:
            warnings.append("payment notice but no auth_request_date found; check whether the letter mentions one")
    if wrong:
        warnings.append(f"{facts.appeal_type} notice has fields for the other appeal type: {', '.join(wrong)}")
    for f in expected_quotes:
        if f not in quoted:
            warnings.append(f"no supporting quote for {f}")

    if facts.appeal_deadline is None:
        warnings.append("letter states no appeal deadline; compute it from the notice date and check by hand")
    else:
        expected = facts.decision_date + timedelta(days=APPEAL_WINDOW_DAYS)
        if facts.appeal_deadline != expected:
            warnings.append(f"appeal_deadline {facts.appeal_deadline} is not notice date + {APPEAL_WINDOW_DAYS} days "
                            f"({expected}); check the letter")

    full = _norm(ingested.full_text)
    if _norm(facts.claim_number) not in full:
        warnings.append(f"claim_number {facts.claim_number!r} not found verbatim in the letter text")
    warnings += [f"unclear in letter: {u}" for u in facts.unclear]
    return warnings


def extract(ingested: IngestResult, client: Any = None, model: str | None = None, effort: str | None = None) -> ExtractResult:
    """Run step 2 on an ingested denial letter. `client` defaults to app.llm.make_client()."""
    if client is None:
        client = make_client()
    facts, record = call_structured(
        client,
        step=STEP,
        model=model or config.fast_model(),
        system=SYSTEM,
        user=build_prompt(ingested),
        output_model=DenialFacts,
        effort=effort or config.extract_effort(),
    )
    notes: list[str] = []
    ids = {}
    for field in ("member_id", "claim_number", "facility_npi"):
        ids[field], note = clean_id(getattr(facts, field))
        if note:
            notes.append(f"{field}: {note}; check by hand")
    # Codes are strict: keep a code only if it is printed in the letter (ignoring spaces). The model
    # must never repair a garbled code; anything not found is dropped and flagged.
    squashed = _squash(ingested.full_text)
    codes = {}
    for field, label in (("diagnosis_codes", "diagnosis code"), ("procedure_codes", "procedure code")):
        kept = []
        for c in map(normalize_code, getattr(facts, field)):
            if _squash(c) in squashed:
                kept.append(c)
            else:
                notes.append(f"{label} {c} is not printed in the letter (garbled or inferred); removed, check by hand")
        codes[field] = kept
    facts = facts.model_copy(update={
        "member_id": ids["member_id"],
        "member_name": strip_name_noise(facts.member_name),
        "plan": strip_name_noise(facts.plan) or facts.plan,
        "claim_number": ids["claim_number"] or facts.claim_number,
        "facility_npi": ids["facility_npi"],
        **codes,
    })
    facts, date_notes = resolve_notice_dates(facts, ingested)
    return ExtractResult(source_path=ingested.source_path, facts=facts,
                         warnings=date_notes + notes + check_facts(facts, ingested), call=record)
