"""Patient identity check: pages of the clinical notes that belong to another patient are QUARANTINED. No LLM.

Runs right after step 2, before anything reads the notes (classify, retrieve, defects, draft):

  1. The case's patient comes from the denial letter: member name, member ID and DOB (plain-text labels; the
     name extracted in step 2 is the fallback when no label is found).
  2. Every notes page is scanned for patient identifiers: "Patient: <name>", "Patient name:", "Name:" lines, an
     inline "Patient <name> (MRN ...)", MRN and DOB.
  3. The chart's own MRN and DOB are taken from the identifier line that names the letter's patient (or, when the
     letter's name is not found, the line with the letter's DOB).
  4. A page is quarantined when it names a different patient, or states an MRN or DOB that differs from the
     chart's. A page with no identifiers takes the status of the page before it: a misfiled document often prints
     its header on its first page only.

Quarantined pages are removed from the notes the rest of the pipeline sees (clean_notes), so no claim can cite
them. A difference between the letter and the chart in member ID or DOB, when the name matches, is not a reason
to quarantine: that is the plan's paperwork (an admin error), and it gets a warning instead.

Export rules that use this check live in app/export.py (export_blockers): export is blocked while any quarantined
page is unresolved, and always when the letter contains an identifier from a quarantined page.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from difflib import SequenceMatcher
from typing import Literal

from pydantic import BaseModel

from app.models import IngestResult

# A name word: a capital then a lower-case letter, so "MRN", "DOB" and "(synthetic)" never count as part of a name.
_WORD = r"[A-Z][a-z][A-Za-z'\-]*"
NAME = rf"{_WORD}(?:[ \t]+[A-Z]\.)?(?:[ \t]+{_WORD}){{1,2}}"
_DATE = r"\d{1,2}/\d{1,2}/\d{2,4}"
# Notes: labelled name lines, and an inline "Patient Jane Doe (MRN ...)" entry.
NOTES_NAME = [re.compile(rf"\b(?i:patient(?:[ \t]+name)?)[ \t]*:[ \t]*(?P<name>{NAME})", re.M),
              re.compile(rf"^[ \t]*(?i:name)[ \t]*:[ \t]*(?P<name>{NAME})", re.M),
              re.compile(rf"\bPatient[ \t]+(?P<name>{NAME})[ \t]*[(\[,;:\-]?[ \t]*MRN\b")]
# Letters: "Member name: ...", "Member name on request: ...", "Patient name: ...", "Member: ...".
LETTER_NAME = [re.compile(rf"\b(?i:(?:member|patient|enrollee)(?:'s)?[ \t]+name)[^:\n]{{0,20}}:[ \t]*(?P<name>{NAME})"),
               re.compile(rf"^[ \t|]*(?:\d+\.[ \t]*)?(?:Member|Patient)[ \t]*:[ \t]*(?P<name>{NAME})", re.M)]
MRN = re.compile(r"\bMRN\b[ \t]*[:#]?[ \t]*(?P<v>[A-Z0-9][A-Z0-9\-]*\d[A-Z0-9\-]*)", re.I)
DOB = re.compile(rf"\b(?:DOB|D\.O\.B\.?|Date[ \t]+of[ \t]+birth)\b[^:\n\d]{{0,20}}:?[ \t]*(?P<v>{_DATE})", re.I)
MEMBER_ID = re.compile(r"\bMember[ \t]+ID\b[^:\n]{0,20}:[ \t]*(?P<v>[A-Z0-9][A-Z0-9\-]*\d[A-Z0-9\-]*)", re.I)

NAME_MATCH = 0.85  # per name word; tolerates an OCR slip ("Mockingbird" / "Mockingbird"), not another first name
BANNER = ("This chart contains pages that appear to belong to another patient (pages {pages}). They were excluded "
          "from the draft. Follow your facility's privacy process.")
Resolution = Literal["removed_from_record", "belongs_to_patient"]
RESOLUTIONS: dict[str, str] = {"removed_from_record": "Removed from the record",
                               "belongs_to_patient": "Belongs to this patient (identifiers corrected)"}


class PatientIdentity(BaseModel):
    name: str | None = None
    member_id: str | None = None
    mrn: str | None = None
    dob: date | None = None


class PageIdentity(BaseModel):
    page_number: int
    names: list[str] = []
    mrns: list[str] = []
    dobs: list[date] = []
    status: Literal["ok", "quarantined"] = "ok"
    reasons: list[str] = []
    inherited_from: int | None = None  # no identifiers on this page: status copied from this page


class IdentityCheck(BaseModel):
    patient: PatientIdentity  # from the denial letter
    chart: PatientIdentity  # the chart's own identifiers (the line that names the letter's patient)
    pages: list[PageIdentity]
    warnings: list[str] = []

    @property
    def quarantined(self) -> list[int]:
        return [p.page_number for p in self.pages if p.status == "quarantined"]

    def banner(self) -> str | None:
        q = self.quarantined
        return BANNER.format(pages=", ".join(map(str, q))) if q else None

    def foreign_identifiers(self) -> list[tuple[int, str, str]]:
        """(page, kind, value) for every identifier on a quarantined page that is not the case patient's own."""
        own_names = [n for n in (self.patient.name, self.chart.name) if n]
        own_mrns = {_norm_id(self.chart.mrn)} if self.chart.mrn else set()
        own_dobs = {d for d in (self.patient.dob, self.chart.dob) if d}
        out = []
        for p in self.pages:
            if p.status != "quarantined":
                continue
            out += [(p.page_number, "name", n) for n in p.names if not any(names_match(n, o) for o in own_names)]
            out += [(p.page_number, "MRN", m) for m in p.mrns if _norm_id(m) not in own_mrns]
            out += [(p.page_number, "DOB", f"{d:%m/%d/%Y}") for d in p.dobs if d not in own_dobs]
        return list(dict.fromkeys(out))


# ---------------------------------------------------------------- parsing helpers

def _norm_id(value: str) -> str:
    """MRN / member ID for comparison: upper case, letters and digits only, OCR look-alikes folded (O->0, I/L->1)."""
    return re.sub(r"[^A-Z0-9]", "", value.upper()).translate(str.maketrans("OIL", "011"))


def _parse_date(text: str) -> date | None:
    for fmt in ("%m/%d/%Y", "%m/%d/%y"):
        try:
            return datetime.strptime(text.strip(), fmt).date()
        except ValueError:
            continue
    return None


def _name_words(name: str) -> list[str]:
    if "," in name:  # "Doe, Jane" -> "Jane Doe"
        last, _, first = name.partition(",")
        name = f"{first} {last}"
    return [w for w in re.findall(r"[a-z'\-]+", name.casefold()) if len(w.strip("'-")) > 1]


def _close(a: str, b: str) -> bool:
    return a == b or SequenceMatcher(None, a, b).ratio() >= NAME_MATCH


def names_match(a: str, b: str) -> bool:
    """Same person: first names match, and the last name of one is a word of the other (middle names and a stray
    word after the name are ignored). 'Theodora Pretendwell' and 'Augustus Pretendwell' do not match."""
    wa, wb = _name_words(a), _name_words(b)
    if len(wa) < 2 or len(wb) < 2 or not _close(wa[0], wb[0]):
        return False
    return any(_close(wa[-1], w) for w in wb[1:]) or any(_close(wb[-1], w) for w in wa[1:])


def _first(patterns: list[re.Pattern], text: str) -> str | None:
    for pat in patterns:
        m = pat.search(text)
        if m:
            return " ".join(m["name"].split())
    return None


def letter_identity(letter: IngestResult, fallback_name: str | None = None) -> PatientIdentity:
    text = letter.full_text
    mid, dob = MEMBER_ID.search(text), DOB.search(text)
    return PatientIdentity(name=_first(LETTER_NAME, text) or fallback_name, member_id=mid["v"] if mid else None,
                           dob=_parse_date(dob["v"]) if dob else None)


def _line_records(text: str) -> list[tuple[list[str], list[str], list[date]]]:
    """Identifiers per line: (names, MRNs, DOBs)."""
    out = []
    for line in text.splitlines():
        names = [" ".join(m["name"].split()) for pat in NOTES_NAME for m in pat.finditer(line)]
        mrns = [m["v"] for m in MRN.finditer(line)]
        dobs = [d for m in DOB.finditer(line) if (d := _parse_date(m["v"]))]
        if names or mrns or dobs:
            out.append((list(dict.fromkeys(names)), mrns, dobs))
    return out


# ---------------------------------------------------------------- the check

def check_identity(letter: IngestResult, notes: IngestResult, fallback_name: str | None = None) -> IdentityCheck:
    patient = letter_identity(letter, fallback_name)
    records = {p.page_number: _line_records(p.text) for p in notes.pages}

    # The chart's own identifiers: the first line naming the letter's patient (else the first with the letter's DOB).
    chart = PatientIdentity(name=None)
    anchor = next(((n, m, d) for recs in records.values() for n, m, d in recs
                   if patient.name and any(names_match(x, patient.name) for x in n)), None)
    if anchor is None and patient.dob:
        anchor = next(((n, m, d) for recs in records.values() for n, m, d in recs if patient.dob in d), None)
    warnings = []
    if anchor:
        n, m, d = anchor
        chart = PatientIdentity(name=next((x for x in n if patient.name and names_match(x, patient.name)), n[0] if n else None),
                                mrn=m[0] if m else None, dob=d[0] if d else None)
    elif any(records.values()):
        warnings.append("identity: no page of the clinical notes names the member on the denial letter "
                        f"({patient.name or 'name not found'}); every page with patient identifiers is quarantined.")
    if patient.dob and chart.dob and patient.dob != chart.dob:
        warnings.append(f"identity: the denial letter's DOB ({patient.dob:%m/%d/%Y}) differs from the chart's "
                        f"({chart.dob:%m/%d/%Y}). Check the plan's paperwork; the chart pages were not quarantined for this.")

    pages: list[PageIdentity] = []
    for p in notes.pages:
        recs = records[p.page_number]
        names = list(dict.fromkeys(x for n, _, _ in recs for x in n))
        mrns = list(dict.fromkeys(x for _, m, _ in recs for x in m))
        dobs = list(dict.fromkeys(x for _, _, d in recs for x in d))
        page = PageIdentity(page_number=p.page_number, names=names, mrns=mrns, dobs=dobs)
        if not (names or mrns or dobs):
            if pages:
                page.status, page.inherited_from = pages[-1].status, pages[-1].inherited_from or pages[-1].page_number
                if page.status == "quarantined":
                    page.reasons = [f"no identifiers on this page; it follows quarantined page {page.inherited_from}"]
            pages.append(page)
            continue
        own = [n for n in (patient.name, chart.name) if n]
        for x in names:
            if not any(names_match(x, o) for o in own):
                page.reasons.append(f"names another patient: {x}" if own else f"names a patient ({x}) not on the letter")
        for x in mrns:
            if chart.mrn and _norm_id(x) != _norm_id(chart.mrn):
                page.reasons.append(f"MRN {x} differs from the chart's MRN {chart.mrn}")
            elif not chart.mrn and not anchor:
                page.reasons.append(f"MRN {x}, and no page names the letter's member")
        ref_dob = chart.dob or patient.dob
        for x in dobs:
            if ref_dob and x != ref_dob:
                page.reasons.append(f"DOB {x:%m/%d/%Y} differs from the patient's DOB {ref_dob:%m/%d/%Y}")
        page.status = "quarantined" if page.reasons else "ok"
        pages.append(page)
    return IdentityCheck(patient=patient, chart=chart, pages=pages, warnings=warnings)


def clean_notes(notes: IngestResult, check: IdentityCheck) -> IngestResult:
    """The notes without quarantined pages. Page numbers stay those of the source file."""
    q = set(check.quarantined)
    if not q:
        return notes
    kept = [p for p in notes.pages if p.page_number not in q]
    return IngestResult(source_path=notes.source_path, pages=kept, full_text="\n\n".join(p.text for p in kept))


def _squash(text: str) -> str:
    return " ".join(re.findall(r"[a-z0-9]+", text.casefold()))


def identifiers_in_text(text: str, check: IdentityCheck) -> list[tuple[int, str, str]]:
    """Identifiers from quarantined pages that appear in `text` (the export safety net)."""
    flat, ids = f" {_squash(text)} ", _norm_id(text)
    dates = {d for m in re.finditer(_DATE, text) if (d := _parse_date(m[0]))} | \
        {d for m in re.finditer(r"\d{4}-\d{2}-\d{2}", text) if (d := date.fromisoformat(m[0]))}
    found = []
    for page, kind, value in check.foreign_identifiers():
        if kind == "name":
            words = _name_words(value)
            hit = f" {_squash(value)} " in flat or (len(words) >= 2 and f" {words[-1]} {words[0]} " in flat)
        elif kind == "MRN":
            hit = len(_norm_id(value)) >= 4 and _norm_id(value) in ids
        else:
            hit = _parse_date(value) in dates
        if hit:
            found.append((page, kind, value))
    return found
