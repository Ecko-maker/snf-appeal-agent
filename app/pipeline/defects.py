"""Denial Defect Scanner (runs after classify). Finds procedural defects in the plan's notice and cites,
for each, the evidence (quoted from the letter or notes) and the rule passages - only from the KB.

Defects:
  internal_criteria         plan's own criteria used where Medicare SNF criteria (42 CFR 409) are fully
                            established (42 CFR 422.101(b)(6))
  lower_setting_redirect    plan points to home health / outpatient / a lower setting although the treating
                            physician ordered or certified SNF care (422.101(c): physician recommendations;
                            409.35: practical matter)
  no_individualized_review  the stated reason refers to nothing specific about this patient (422.101(c))
  reviewer_not_physician    the notice does not identify the decision-maker as a physician or other
                            appropriate health care professional (422.566(d))
  late_decision             decided later than 7 calendar days (standard prior authorization) or 72 hours
                            (expedited) after the request (422.568(b), 422.572(a))

Everything except no_individualized_review is plain code. A defect whose rule passage is not in the KB
is dropped (never cited from memory).

Where it applies, a defect also quotes CMS's Feb. 6, 2024 FAQ memo on coverage criteria and utilization
management (CMS-4201-F): one exact span per defect (MEMO_QUOTES), taken from the KB chunk that contains it.
If the memo or the span is not in the KB, the claim simply leaves the memo out.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from app import config
from app.llm import CallRecord, call_structured, make_client
from app.models import DenialFacts, IngestResult, SourcePassage

DefectCode = Literal["internal_criteria", "lower_setting_redirect", "no_individualized_review",
                     "reviewer_not_physician", "late_decision"]
DEFECT_CODES = ("internal_criteria", "lower_setting_redirect", "no_individualized_review",
                "reviewer_not_physician", "late_decision")
RULES: dict[str, list[str]] = {
    "internal_criteria": ["42 CFR 422.101(b)"],
    "lower_setting_redirect": ["42 CFR 422.101(c)", "42 CFR 409.35(a)"],
    "no_individualized_review": ["42 CFR 422.101(c)"],
    "reviewer_not_physician": ["42 CFR 422.566(d)"],
    "late_decision_standard": ["42 CFR 422.568(b)"],
    "late_decision_expedited": ["42 CFR 422.572(a)"],
}
MEMO = "CMS FAQ memo (Feb. 6, 2024)"  # citation_label of the memo in data/kb/sources.json
# defect -> (memo page, first words, last words): the quoted span runs from the first to the last words inclusive
MEMO_QUOTES: dict[str, tuple[int, str, str]] = {
    "internal_criteria": (1, "in line with all fully established", "Traditional Medicare coverage criteria"),
    "no_individualized_review": (1, "based on the circumstances of each specific individual", "clinical notes"),
    "lower_setting_redirect": (6, "if a patient is being discharged", "redirect the care to a different setting"),
    "reviewer_not_physician": (10, "must be reviewed by a physician", "appropriate health care professional"),
}
STANDARD_DAYS, EXPEDITED_DAYS = 7, 3  # 72 hours, compared on calendar dates
LOWER_SETTING = re.compile(r"home health|outpatient|lower level of care|at home|home infusion|lower setting", re.I)
PHYSICIAN_CREDENTIAL = re.compile(r"\b(M\.?D\.?|D\.?O\.?|physician)\b", re.I)


class Evidence(BaseModel):
    quote: str
    source: str  # "letter:<page>" or a notes passage id


class Defect(BaseModel):
    code: DefectCode
    description: str
    evidence: list[Evidence]
    rules: list[SourcePassage]  # KB passages


class IndividualizedCheck(BaseModel):
    specific: bool = Field(description="True if the reason states at least one fact particular to THIS patient: a "
                                       "diagnosis, injury or procedure detail, the course of the illness, a living "
                                       "situation or caregiver, a function level, a therapy or test finding, a "
                                       "treatment status, or a dated note. False if it only uses general coverage "
                                       "language and names the requested services or settings.")
    quote: str | None = Field(description="The patient-specific words, copied exactly from the reason, or null.")


INDIVIDUALIZED_SYSTEM = """You check whether a health plan's denial reason shows individualized review. Use only the text given.

Specific (individualized) - the reason states a fact about this particular patient, whether or not it is correct:
- a diagnosis, injury or procedure detail ("rib fractures", "did not require surgery", "after heart surgery")
- the course of the illness or a treatment status ("confusion is expected to improve", "treated with oral medication")
- a living situation or caregiver ("lives with a family member who can provide care")
- a function level, therapy or test finding, or a dated note ("walking 120 feet", "the PT note of 11/12")

Generic - none of the above; only general coverage language and the services or settings requested:
- "medically stable", "condition has stabilized", "is improving", "does not meet criteria"
- "needs can be met at a lower level of care / at home with home health / with home infusion"
- "the documentation does not show a need for daily skilled services"
- naming the requested service itself ("IV antibiotics can be given at home", "wound care can be done by home health")

If there is at least one specific fact, answer specific = true and copy those words exactly."""
DATED_NOTE = re.compile(r"\b(note|evaluation|assessment)\b[^.]{0,40}\b\d{1,2}/\d{1,2}(/\d{2,4})?\b", re.I)


class DefectResult(BaseModel):
    defects: list[Defect]
    call: CallRecord | None = None


def _line(letter: IngestResult, pattern: str) -> tuple[str, int] | None:
    for p in letter.pages:
        for line in p.text.splitlines():
            if re.search(pattern, line, re.I):
                return line.strip(" |"), p.page_number
    return None


TITLES = ("Dr.", "Mr.", "Mrs.", "Ms.", "St.")


def split_sentences(text: str) -> list[str]:
    """Split at '. ' before a capitalised word, but not after a title such as 'Dr.'."""
    parts = re.split(r"(?<=[.])\s+(?=[A-Z])", text.strip())
    out: list[str] = []
    for p in parts:
        if out and out[-1].split()[-1:] and out[-1].split()[-1] in TITLES:
            out[-1] = out[-1] + " " + p
        else:
            out.append(p)
    return [s.strip() for s in out if s.strip()]


def _sentence_with(text: str, pattern: re.Pattern) -> str:
    for s in split_sentences(text):
        if pattern.search(s):
            return s
    return text[:200]


def rule_sentence(passage: SourcePassage, phrase: str) -> tuple[str, str] | None:
    """The sentence of a KB passage that contains `phrase`, word for word (whitespace normalised), and its
    paragraph marker such as "(6)" when the sentence opens the paragraph. Paragraphs are split on blank lines
    first, so a sentence never runs across a paragraph marker."""
    for para in re.split(r"\n\s*\n", passage.text):
        flat = " ".join(para.split())
        for s in split_sentences(flat):
            if phrase.lower() in s.lower():
                m = re.match(r"\((\d+|[a-z]|[ivx]+)\)\s+", s)
                return (s[m.end():], f"({m[1]})") if m else (s, "")
    return None


SNF_MENTION = re.compile(r"skilled\s+nursing\s+facility|\bSNF\b", re.I)
NOT_CLINICAL = re.compile(r"SYNTHETIC|FICTIONAL", re.I)


def _clip(sentence: str, after: int, limit: int = 300) -> str:
    """Shorten a long sentence at the first ':' or ';' after position `after` (keeps a verbatim prefix)."""
    if len(sentence) <= limit:
        return sentence
    m = re.search(r"[:;]", sentence[after:])
    if m:
        return sentence[:after + m.start()]
    return sentence[:sentence.rfind(" ", 0, limit)]


def physician_snf_evidence(phys: SourcePassage) -> tuple[str, str | None] | None:
    """Evidence that the treating physician supports SNF care, quoted word for word from the statement.

    Returns (sentence, None) for a body sentence naming SNF care (an explicit order preferred), or
    (first clinical sentence, title) when only the statement's own title names SNF admission. None when the
    statement says nothing about SNF care: then there is no defect claim. Lines are joined before splitting
    into sentences, because PDF text wraps mid-sentence ("skilled\\nnursing facility")."""
    lines = phys.text.splitlines()
    header = next((l.strip(" =") for l in lines if l.strip().startswith("===")), "")
    body = " ".join(l.strip() for l in lines if l.strip() and not l.strip().startswith(("===", "By:")))
    sentences = [s for s in split_sentences(body) if not NOT_CLINICAL.search(s)]
    for pattern in (re.compile(r"\border(ed)?\b.*(skilled\s+nursing\s+facility|\bSNF\b)", re.I), SNF_MENTION):
        for s in sentences:
            m = pattern.search(s)
            if m:
                return _clip(s, m.end()), None
    title = re.split(r"\s+-\s+\d", header)[0].strip()
    if sentences and SNF_MENTION.search(title):
        return _clip(sentences[0], 0), title
    return None


def _norm(text: str) -> str:
    return " ".join(text.split())


def memo_span(text: str, first: str, last: str) -> str | None:
    """The memo's own words from `first` through `last` (whitespace normalized), or None if not both present."""
    t = _norm(text)
    i = t.find(first)
    j = t.find(last, i) if i >= 0 else -1
    return t[i : j + len(last)] if j >= 0 else None


def memo_quote(d: "Defect") -> tuple[str, int] | None:
    if d.code not in MEMO_QUOTES:
        return None
    page, first, last = MEMO_QUOTES[d.code]
    for r in d.rules:
        if r.citation == f"{MEMO}, p. {page}" and (span := memo_span(r.text, first, last)):
            return span, page
    return None


def claim_text(d: "Defect") -> str:
    """The letter sentence for a defect, plus the CMS FAQ memo sentence where the memo applies."""
    text = _claim_text(d)
    mq = memo_quote(d)
    if not mq:
        return text
    span, page = mq
    lead = {
        "internal_criteria": "CMS has explained that Medicare Advantage plans must make medical necessity "
                             f'determinations "{span}"',
        "no_individualized_review": "CMS has explained that Medicare Advantage plans must make medical necessity "
                                    f'determinations "{span}"',
        "lower_setting_redirect": f'CMS has stated that "{span}"',
        "reviewer_not_physician": f'CMS has stated that an adverse medical necessity decision "{span}" '
                                  "before the plan issues it",
    }[d.code]
    return f"{text} In its February 6, 2024 FAQ memo (p. {page}), {lead}."


def _claim_text(d: "Defect") -> str:
    """Quotes the evidence word for word; the rule is quoted from the KB passage where a fixed sentence would
    overstate it, otherwise paraphrased closely."""
    q = [e.quote for e in d.evidence if not e.quote.startswith("(")]
    if d.code == "internal_criteria":
        rule = next((r for r in d.rules if r.citation.startswith("42 CFR 422.101(b)")), d.rules[0] if d.rules else None)
        found = rule_sentence(rule, "internal coverage criteria") if rule else None
        if found:
            sentence, marker = found
            return (f'The notice bases the denial on the plan\'s own criteria ("{q[0]}"). Under {rule.citation}{marker}, '
                    f'"{sentence}"')
        return (f'The notice bases the denial on the plan\'s own criteria ("{q[0]}"). 42 CFR 422.101(b) sets out when a '
                f"Medicare Advantage plan may create internal coverage criteria.")
    if d.code == "lower_setting_redirect":
        if len(q) > 2:  # statement titled for SNF admission; body sentence states the need
            phys = f'the treating physician\'s "{q[2]}" says: "{q[1]}"'
        else:
            phys = f'the treating physician wrote: "{q[1]}"'
        return (f'The plan points to a lower level of care ("{q[0]}"), but {phys}. Medical necessity decisions must '
                f"take into account physician recommendations and clinical notes, and the practical-matter test "
                f"considers whether alternatives are available and feasible for this patient.")
    if d.code == "no_individualized_review":
        return (f'The stated reason ("{q[0]}") does not refer to anything specific in this patient\'s records. Medical '
                f"necessity decisions must be based on the enrollee's medical history, physician recommendations and "
                f"clinical notes.")
    if d.code == "reviewer_not_physician":
        who = f' ("{q[0]}")' if q else " (no reviewer is named)"
        return (f"The notice does not identify the reviewer as a physician or other appropriate health care "
                f"professional{who}, as required before a medical necessity denial.")
    return d.description + (" (" + "; ".join(f'"{x}"' for x in q) + ")" if q else "")


def reason_text(letter: IngestResult) -> tuple[str, int]:
    for p in letter.pages:
        m = re.search(r"Reason for denial:\s*(.+?)(?:\n\s*\n|This decision was made by|Criteria used|$)", p.text, re.S | re.I)
        if m:
            return " ".join(m[1].split()), p.page_number
    return "", 1


# Long paragraphs are split into several chunks: pick the chunk that contains the relevant language.
KEY_PHRASE = {
    "42 CFR 422.101(b)": "internal coverage criteria",
    "42 CFR 422.101(c)": "physician recommendations",
    "42 CFR 409.35(a)": "practical matter",
    "42 CFR 422.566(d)": "physician or other appropriate health care professional",
    "42 CFR 422.568(b)": "7 calendar days",
    "42 CFR 422.572(a)": "72 hours",
}


def kb_rules(collection: Any, citations: list[str]) -> list[SourcePassage]:
    out = []
    for cit in citations:
        res = collection.get(where={"citation": cit}, include=["documents", "metadatas"])
        rows = list(zip(res["ids"], res["documents"], res["metadatas"]))
        if cit.startswith(MEMO):  # memo pages: only the chunk that holds the defect's quoted span
            spans = [v for v in MEMO_QUOTES.values() if f"{MEMO}, p. {v[0]}" == cit]
            rows = [r for r in rows if any(memo_span(r[1], a, b) for _, a, b in spans)]
        key = KEY_PHRASE.get(cit, "").lower()
        rows = [r for r in rows if key in " ".join(r[1].split()).lower()] or rows
        for cid, doc, meta in rows[:1]:
            out.append(SourcePassage(id=cid, source="kb", citation=meta["citation"], title=meta.get("section_title", ""),
                                     page_start=meta["page_start"], page_end=meta["page_end"], text=doc,
                                     source_file=meta.get("source_file", "")))
    return out


def scan(letter: IngestResult, notes: list[SourcePassage], facts: DenialFacts, denial_type: str,
         collection: Any = None, client: Any = None, model: str | None = None) -> DefectResult:
    if collection is None:
        from app.kb import open_collection

        collection = open_collection()
    found: list[tuple[str, str, list[Evidence], list[str]]] = []
    medical = denial_type == "medical_necessity"
    reason, reason_page = reason_text(letter)

    crit = _line(letter, r"Criteria used:.*(plan|internal|guideline)")
    if medical and crit and not re.search(r"42 CFR|Medicare", crit[0]):
        found.append(("internal_criteria",
                      "The notice relies on the plan's own criteria, although Medicare's SNF level-of-care criteria are "
                      "fully established in regulation.", [Evidence(quote=crit[0], source=f"letter:{crit[1]}")],
                      RULES["internal_criteria"]))

    phys = next((p for p in notes if "PHYSICIAN STATEMENT" in p.title.upper() or "PHYSICIAN ORDER" in p.title.upper()), None)
    snf_ev = physician_snf_evidence(phys) if phys else None
    if medical and snf_ev and LOWER_SETTING.search(reason):
        sentence, title = snf_ev
        ev = [Evidence(quote=_sentence_with(reason, LOWER_SETTING), source=f"letter:{reason_page}"),
              Evidence(quote=sentence, source=phys.id)]
        if title:
            ev.append(Evidence(quote=title, source=phys.id))
        found.append(("lower_setting_redirect",
                      "The plan points to a lower setting although the treating physician's statement supports skilled "
                      "nursing facility care.", ev, RULES["lower_setting_redirect"]))

    who = _line(letter, r"decision was made by:")
    if medical and (who is None or not PHYSICIAN_CREDENTIAL.search(who[0].split(":", 1)[-1])):
        ev = [Evidence(quote=who[0], source=f"letter:{who[1]}")] if who else [
            Evidence(quote="(no reviewer named in the notice)", source="letter:1")]
        found.append(("reviewer_not_physician",
                      "The notice does not identify the reviewer as a physician or other appropriate health care "
                      "professional.", ev, RULES["reviewer_not_physician"]))

    if facts.appeal_type == "pre_service" and facts.request_date:
        expedited = bool(_line(letter, r"expedited.*(organization determination|request)"))
        limit = EXPEDITED_DAYS if expedited else STANDARD_DAYS
        days = (facts.decision_date - facts.request_date).days
        if days > limit:
            ev = [Evidence(quote=x[0], source=f"letter:{x[1]}") for x in
                  (_line(letter, r"Date request received:"), _line(letter, r"Date of notice:")) if x]
            found.append(("late_decision",
                          f"The plan decided {days} days after receiving the {'expedited' if expedited else 'standard'} "
                          f"request; the limit is {'72 hours' if expedited else '7 calendar days'}.", ev,
                          RULES["late_decision_expedited" if expedited else "late_decision_standard"]))

    record = None
    if medical and reason and not DATED_NOTE.search(reason):  # a dated note reference is individualized by definition
        if client is None:
            client = make_client()
        service = _line(letter, r"Service requested:")
        chk, record = call_structured(
            client, step="defects", model=model or config.fast_model(), system=INDIVIDUALIZED_SYSTEM,
            user=(f"Service requested: {service[0].split(':', 1)[-1].strip() if service else '(not stated)'}\n\n"
                  f"Plan's stated reason for denial:\n{reason}\n\nDoes the reason state any fact particular to this "
                  f"patient?"),
            output_model=IndividualizedCheck, effort="medium", max_tokens=2000)
        if not chk.specific:
            found.append(("no_individualized_review",
                          "The stated reason is generic and refers to nothing specific in this patient's records.",
                          [Evidence(quote=reason[:300], source=f"letter:{reason_page}")], RULES["no_individualized_review"]))

    defects = []
    for code, desc, ev, cits in found:
        memo = [f"{MEMO}, p. {MEMO_QUOTES[code][0]}"] if code in MEMO_QUOTES else []
        rules = kb_rules(collection, cits)
        rules += [r for r in kb_rules(collection, memo) if memo_span(r.text, *MEMO_QUOTES[code][1:])]
        if rules:  # no KB source -> no defect claim
            defects.append(Defect(code=code, description=desc, evidence=ev, rules=rules))
    return DefectResult(defects=defects, call=record)
