"""Step 5: draft the appeal letter (or a gap report / resubmission note) with STRONG_MODEL.

The model sees every retrieved passage under a short id (R# rules, N# clinical notes, L# denial letter
pages) and returns paragraphs of claims, each claim listing the ids that support it. Code then:
  - maps short ids back to the real passage ids and page ranges (traceability, CLAUDE.md rule 6)
  - writes the parts the model must not: header, expedited line, signature placeholder and the
    AI-assisted / not-legal-advice line (rule 5)
  - checks structure: unknown ids (fabricated citations), uncited factual paragraphs, document type
    vs the classified action, the expedited request when urgent
  - when the notice states conflicting notice dates: shows both in the header, adds a reviewer flag with the
    conservative deadline, and flags any claim that states a deadline or timeliness
Whether each claim is really supported by its passage is step 6 (verify).
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field

from app import config
from app.llm import CallRecord, call_structured, make_client
from app.models import DenialFacts, IngestResult, SourcePassage
from app.pipeline.classify import Classification
from app.pipeline.retrieve import URGENT_ANCHORS, RetrieveResult

STEP = "draft"
DISCLAIMER = ("This letter was prepared with AI assistance and must be reviewed and approved by the sender. "
              "It is not legal advice.")
DOC_FOR_ACTION = {"draft_letter": "appeal_letter", "flag_gaps": "gap_report", "resubmit": "resubmit_note"}
CITED_ROLES = {"rule", "evidence", "rebuttal", "gap", "fix", "denial_summary", "defect"}

Role = Literal["opening", "denial_summary", "rule", "evidence", "rebuttal", "gap", "fix", "request", "closing", "defect"]


class DraftClaim(BaseModel):
    text: str = Field(description="One or two sentences. Words quoted from a passage go in double quotes, copied exactly.")
    cite: list[str] = Field(description="Ids (R#, N#, L#) of the passages that support every fact in this text. "
                                        "Empty only for greeting, request and closing sentences with no facts.")


class DraftParagraph(BaseModel):
    role: Role = Field(description="opening | denial_summary | rule (states one rule) | evidence (shows that rule is "
                                   "met from the notes) | rebuttal (corrects a plan misstatement) | gap | fix | request | closing")
    claims: list[DraftClaim]


class DraftOutput(BaseModel):
    """What the model returns."""

    document_type: Literal["appeal_letter", "gap_report", "resubmit_note"]
    subject: str = Field(description="Short subject line, e.g. 'Request for expedited reconsideration of SNF denial'.")
    paragraphs: list[DraftParagraph]
    flags: list[str] = Field(description="Items for the human reviewer: 'evidence missing: X', 'conflict: ...', "
                                         "'plan letter misstates: ...', 'other-patient text in notes: ...'. Empty if none.")


class TracedClaim(BaseModel):
    paragraph: int
    role: Role
    text: str
    passage_ids: list[str]  # real ids (KB chunk ids, notes:N, letter:N)
    citations: list[str]  # human-readable
    unknown_ids: list[str] = []


class Draft(BaseModel):
    document_type: str
    urgent: bool
    subject: str
    claims: list[TracedClaim]
    flags: list[str]
    text: str
    passages: dict[str, SourcePassage]  # every passage shown to the model, by real id


class DraftResult(BaseModel):
    draft: Draft
    warnings: list[str]
    call: CallRecord | None


SYSTEM = """You draft Medicare Advantage appeal documents for skilled nursing facility (SNF) denials, for review by an appeals specialist.

You are given the case facts, the triage result, the denial letter, retrieved rule passages (R#), clinical-note passages (N#) and denial-letter pages (L#). Write the document as paragraphs of claims; each claim lists the passage ids that support it.

Hard rules:
1. Use only the passages given. Never use outside knowledge, never invent a fact, date, number, name or rule.
2. Every claim that states a fact or a rule cites at least one passage id that directly says it. Cite a rule (R#) only for what its text actually says.
3. Quote the treating clinicians exactly, in double quotes, and attribute the words (e.g. 'The physical therapist documented "..."'). Never state a medical judgment as your own.
4. One rule per argument: a "rule" paragraph states one requirement (cite R#); the next "evidence" paragraph shows from the notes that it is met (cite N#).
5. Answer the plan's stated reason directly. If the plan letter misstates the record, write a "rebuttal" paragraph that quotes the plan's words (cite L#) and the notes (cite N#).
6. If two notes disagree about a fact you would rely on, do not rely on it: leave it out of the argument and add a flag "conflict: ...". Text about a different patient (other name or MRN) must never be used: add a flag.
7. If evidence for a requirement is missing, do not argue it: add a flag "evidence missing: <what>".
8. No headers, addresses, signature or disclaimers: code adds them. Do not restate the appeal type, appeal level or timeline (standard / expedited, pre-service) in the body except the expedited request itself: the header states them. Plain, professional English; short sentences.

Document type (follow the triage action):
- appeal_letter (action draft_letter): opening (what is appealed; ask for expedited 72-hour review if urgent, citing the physician's statement and the expedited-review rule passage), denial_summary, then rule/evidence pairs, rebuttal paragraphs if needed, request (overturn the denial and approve the SNF admission or payment), closing.
  Coverage: give a rule/evidence pair for EACH distinct level-of-care requirement among the R# passages - skilled services (what counts as skilled), the daily-basis requirement, the practical-matter (inpatient basis) requirement - and cite the passage stating that the Medicare Advantage plan must follow these Medicare coverage rules. For a missing-authorization denial, first set out the authorization facts from the notes, then show the care met the skilled-care requirements.
- gap_report (action flag_gaps): an internal note, not an appeal. Explain which requirement is not documented (cite R#), list each gap as a "gap" paragraph and as a flag "evidence missing: ...", and say what documentation would be needed. Do not argue for coverage.
- resubmit_note (action resubmit): an internal note. State what is wrong on the request (cite L#) and the correct value from the record (cite N#), then the steps to resubmit."""


def _short_ids(retrieved: RetrieveResult, letter: IngestResult) -> tuple[dict[str, SourcePassage], str]:
    """Assign R#/N#/L# ids and render the passage list for the prompt."""
    short: dict[str, SourcePassage] = {}
    blocks = []
    for i, p in enumerate(retrieved.rules, start=1):
        short[f"R{i}"] = p
    for i, p in enumerate(retrieved.notes, start=1):
        short[f"N{i}"] = p
    for page in letter.pages:
        short[f"L{page.page_number}"] = SourcePassage(
            id=f"letter:{page.page_number}", source="letter", citation=f"Denial notice, p. {page.page_number}",
            page_start=page.page_number, page_end=page.page_number, text=page.text, source_file=letter.source_path)
    for sid, p in short.items():
        pages = f"p. {p.page_start}" + (f"-{p.page_end}" if p.page_end != p.page_start else "")
        blocks.append(f"[{sid}] {p.citation} ({pages})\n{p.text.strip()}")
    return short, "\n\n".join(blocks)


def build_prompt(facts: DenialFacts, c: Classification, letter: IngestResult,
                 retrieved: RetrieveResult) -> tuple[str, dict[str, SourcePassage]]:
    short, passages = _short_ids(retrieved, letter)
    f = facts
    if len(f.notice_date_conflict) > 1:
        dates = (f"Date of notice: UNCERTAIN. The notice states {f.notice_date_text()}.\n"
                 f"Appeal deadline: NOT CERTAIN. Staff will file by {f.appeal_deadline}, counted from the earlier date. "
                 "Do not state a notice date, a filing deadline or that the appeal is timely anywhere in the document; "
                 "the code adds a reviewer flag about the dates.\n")
    else:
        dates = f"Date of notice: {f.decision_date}\nAppeal deadline: {f.appeal_deadline}\n"
    case = (f"Plan: {f.plan}\nMember: {f.member_name} (ID {f.member_id})\nReference/claim number: {f.claim_number}\n"
            f"Appeal type: {f.appeal_type}\n{dates}Plan's stated reason: {f.denial_reason}")
    triage = (f"Denial type: {c.denial_type}\nUrgent (expedited review warranted): {c.urgent}\n"
              f"Action: {c.expected_action} -> document_type {DOC_FOR_ACTION[c.expected_action]}\n"
              + (f"Gaps noted at triage: {'; '.join(c.gaps)}\n" if c.gaps else ""))
    required = coverage_instruction(short) if c.expected_action == "draft_letter" else ""
    user = (f"CASE FACTS\n{case}\n\nTRIAGE\n{triage}\nPASSAGES (cite by id)\n\n{passages}\n\n"
            + (f"{required}\n\n" if required else "") + f"Write the {DOC_FOR_ACTION[c.expected_action]}.")
    return user, short


SHORT_ID = re.compile(r"\b[RNL]\d+\b")


def readable_ids(text: str, short: dict[str, SourcePassage]) -> str:
    """Flags are written by the model and may mention prompt ids (R14, N7); show the real citation instead."""
    return SHORT_ID.sub(lambda m: f"[{short[m[0]].citation}]" if m[0] in short else m[0], text)


DEADLINE_WORDS = re.compile(r"\bdeadline\b|\btimely\b|\b(?:within\s+)?65\s+(?:calendar\s+)?days\b|\blast day to (?:file|appeal)\b",
                            re.I)


def _date_forms(d: date) -> list[str]:
    return [d.isoformat(), f"{d:%B} {d.day}, {d.year}", f"{d:%m/%d/%Y}", f"{d.month}/{d.day}/{d.year}"]


def deadline_claims(facts: DenialFacts, texts: list[str]) -> list[int]:
    """1-based indexes of texts that state a filing deadline or timeliness while the notice dates conflict."""
    if len(facts.notice_date_conflict) < 2:
        return []
    days = {d + timedelta(days=65) for d in facts.notice_date_conflict} | ({facts.appeal_deadline} - {None})
    forms = [f.lower() for d in days for f in _date_forms(d)]
    return [i for i, t in enumerate(texts, start=1) if DEADLINE_WORDS.search(t) or any(f in t.lower() for f in forms)]


def date_flags(facts: DenialFacts, claims: list[TracedClaim]) -> list[str]:
    """Code-written reviewer flags when the notice states more than one notice date."""
    if len(facts.notice_date_conflict) < 2:
        return []
    shown = " and ".join(map(str, facts.notice_date_conflict))
    out = [f"conflicting notice dates: the denial notice states {shown}. The appeal deadline was computed from the "
           f"earlier date: file by {facts.appeal_deadline} (earlier notice date + 65 days, the conservative choice). "
           "Confirm the notice date with the plan; do not rely on the later date."]
    stated = deadline_claims(facts, [c.text for c in claims])
    if stated:
        out.append(f"deadline stated although the notice dates conflict: claim(s) {', '.join(map(str, stated))}. "
                   "Remove the deadline or timeliness statement, or confirm the notice date first.")
    return out


def render(out: DraftOutput, facts: DenialFacts, urgent: bool, short: dict[str, SourcePassage]) -> tuple[Draft, list[str]]:
    warnings: list[str] = []
    claims: list[TracedClaim] = []
    body: list[str] = []
    for pi, para in enumerate(out.paragraphs, start=1):
        if para.role == "defect" and (pi == 1 or out.paragraphs[pi - 2].role != "defect"):
            body.append("Procedural defects:")
        sentences = []
        for cl in para.claims:
            known = [s for s in cl.cite if s in short]
            unknown = [s for s in cl.cite if s not in short]
            if unknown:
                warnings.append(f"paragraph {pi}: cites unknown passage id(s) {unknown} (fabricated citation)")
            cites = list(dict.fromkeys(short[s].citation for s in known))
            claims.append(TracedClaim(paragraph=pi, role=para.role, text=cl.text, passage_ids=[short[s].id for s in known],
                                      citations=cites, unknown_ids=unknown))
            sentences.append(cl.text + (f" ({'; '.join(cites)})" if cites else ""))
        if para.role in CITED_ROLES and not any(c.passage_ids for c in claims if c.paragraph == pi):
            warnings.append(f"paragraph {pi} ({para.role}) has no supporting citation")
        body.append(" ".join(sentences))

    if out.document_type == "appeal_letter":
        kind = "EXPEDITED (72-hour) reconsideration" if urgent else "Standard reconsideration"
        head = [f"To: {facts.plan}, Appeals and Grievances",
                f"Re: {out.subject}",
                f"Member: {facts.member_name}    Member ID: {facts.member_id}",
                f"Reference/claim number: {facts.claim_number}    Date of notice: {facts.notice_date_text()}",
                f"Request: {facts.appeal_level} - {kind}"]
        if urgent:
            head.append("EXPEDITED REVIEW REQUESTED: the treating physician states that waiting for a standard "
                        "decision could seriously jeopardize the member's health.")
        tail = ["Sincerely,", "[Name], [Title]", "[Organization], on behalf of the member", "", DISCLAIMER]
    else:
        label = "EVIDENCE GAP REPORT" if out.document_type == "gap_report" else "RESUBMISSION NOTE"
        head = [f"INTERNAL - {label} (not an appeal letter)", f"Re: {out.subject}",
                f"Member: {facts.member_name}    Member ID: {facts.member_id}    Reference: {facts.claim_number}"]
        tail = ["Prepared with AI assistance for staff review. Not legal advice."]
    readable = date_flags(facts, claims) + [readable_ids(f, short) for f in out.flags]
    flags = [f"- {f}" for f in readable]
    text = "\n".join(head) + "\n\n" + "\n\n".join(body) + "\n\n" + (
        "Reviewer flags:\n" + "\n".join(flags) + "\n\n" if flags else "") + "\n".join(tail)
    draft = Draft(document_type=out.document_type, urgent=urgent, subject=out.subject, claims=claims, flags=readable,
                  text=text, passages={p.id: p for p in short.values()})
    return draft, warnings


# Level-of-care sections an appeal letter must argue when retrieval found them (matched against KB citations).
COVERAGE_SECTIONS = ["42 CFR 409.31", "42 CFR 409.32", "42 CFR 409.33", "42 CFR 409.34", "42 CFR 409.35",
                     "42 CFR 422.101"]


def section_of(citation: str) -> str | None:
    """'42 CFR 409.33(a) part 1' -> '42 CFR 409.33' if it is a coverage section."""
    m = re.match(r"42 CFR \d+\.\d+", citation)
    return m[0] if m and m[0] in COVERAGE_SECTIONS else None


def coverage_offered(short: dict[str, SourcePassage]) -> dict[str, list[str]]:
    """Coverage sections among the retrieved rule passages -> their prompt ids, in KB order."""
    out: dict[str, list[str]] = {}
    for sid, p in short.items():
        sec = section_of(p.citation) if p.source == "kb" and sid.startswith("R") else None
        if sec:
            out.setdefault(sec, []).append(sid)
    return dict(sorted(out.items(), key=lambda kv: COVERAGE_SECTIONS.index(kv[0])))


def uncited_sections(out: DraftOutput, short: dict[str, SourcePassage]) -> list[str]:
    cited = {s for p in out.paragraphs for cl in p.claims for s in cl.cite}
    return [sec for sec, ids in coverage_offered(short).items() if not cited & set(ids)]


def coverage_instruction(short: dict[str, SourcePassage]) -> str:
    offered = coverage_offered(short)
    if not offered:
        return ""
    lines = [f"- {sec}: {', '.join(ids)}" for sec, ids in offered.items()]
    return ("REQUIRED RULE SECTIONS (appeal letters): each section below was retrieved. Give each its own \"rule\" "
            "paragraph that cites one of its passages and restates only what that passage says, followed by the "
            "evidence from the notes. Do not merge two sections into one rule paragraph. If the notes have no "
            "evidence for a section, add a flag \"evidence missing: ...\" instead of arguing it.\n" + "\n".join(lines))


def check(out: DraftOutput, c: Classification, short: dict[str, SourcePassage] | None = None) -> list[str]:
    w = []
    if out.document_type == "appeal_letter" and short:
        w += [f"coverage: retrieved {sec} is not cited in any claim" for sec in uncited_sections(out, short)]
    want = DOC_FOR_ACTION[c.expected_action]
    if out.document_type != want:
        w.append(f"document_type {out.document_type} but triage action {c.expected_action} expects {want}")
    if out.document_type == "appeal_letter" and c.urgent and not any(
            "expedit" in cl.text.lower() for p in out.paragraphs for cl in p.claims):
        w.append("urgent case but the letter body never asks for expedited review")
    if out.document_type == "appeal_letter" and c.urgent and short:
        offered = [sid for sid, p in short.items() if p.source == "kb"
                   and any(p.citation.startswith(f"42 CFR {s}") for s in URGENT_ANCHORS)]
        cited = {s for p in out.paragraphs for cl in p.claims for s in cl.cite}
        if offered and not cited & set(offered):
            w.append("urgent letter does not cite the expedited-review rule passage it was given")
    if out.document_type == "gap_report" and not any(f.lower().startswith("evidence missing") for f in out.flags):
        w.append("gap report without any 'evidence missing' flag")
    return w


def add_defects(out: DraftOutput, short: dict[str, SourcePassage], defects: list) -> DraftOutput:
    """Insert a code-written 'Procedural defects' paragraph (before the request) into an appeal letter."""
    if not defects or out.document_type != "appeal_letter":
        return out
    from app.pipeline.defects import claim_text

    by_real = {p.id: sid for sid, p in short.items()}
    claims = []
    for i, d in enumerate(defects, start=1):
        cite = []
        for e in d.evidence:
            if e.source.startswith("letter:"):
                cite.append(f"L{e.source.split(':')[1]}")
            elif e.source in by_real:
                cite.append(by_real[e.source])
        for j, rule in enumerate(d.rules, start=1):
            sid = by_real.get(rule.id) or f"D{i}.{j}"
            short.setdefault(sid, rule)
            cite.append(sid)
        claims.append(DraftClaim(text=claim_text(d), cite=list(dict.fromkeys(cite))))
    paras = list(out.paragraphs)
    at = next((k for k, p in enumerate(paras) if p.role in ("request", "closing")), len(paras))
    paras.insert(at, DraftParagraph(role="defect", claims=claims))
    return out.model_copy(update={"paragraphs": paras})


def finish(out: DraftOutput, facts: DenialFacts, c: Classification, short: dict[str, SourcePassage],
           record: CallRecord | None, defects: list | None = None) -> DraftResult:
    out = add_defects(out, short, defects or [])
    draft, warnings = render(out, facts, c.urgent, short)
    stated = deadline_claims(facts, [cl.text for cl in draft.claims])
    if stated:
        warnings.append(f"deadline: claim(s) {stated} state a filing deadline or timeliness although the notice dates conflict")
    return DraftResult(draft=draft, warnings=check(out, c, short) + warnings, call=record)


def draft(facts: DenialFacts, classification: Classification, letter: IngestResult, retrieved: RetrieveResult,
          client: Any = None, model: str | None = None, effort: str | None = None, defects: list | None = None) -> DraftResult:
    if client is None:
        client = make_client()
    user, short = build_prompt(facts, classification, letter, retrieved)
    out, record = call_structured(client, step=STEP, model=model or config.strong_model(), system=SYSTEM, user=user,
                                  output_model=DraftOutput, effort=effort or config.draft_effort(), max_tokens=16000)
    return finish(out, facts, classification, short, record, defects)
