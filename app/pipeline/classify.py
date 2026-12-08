"""Step 3: denial letter + clinical notes -> Classification (fast model, structured output).

Decides the denial type, whether the appeal should be expedited (72-hour review), and what the
agent should do next (draft a letter, flag evidence gaps, or fix and resubmit).

Plain-code checks after the call:
  - the urgent_quote must really be in the clinical notes, else urgent is reported as unsupported
  - payment (post-service) appeals are never expedited (42 CFR 422.584(a)): urgent is forced to
    false with a warning
  - expected_action must fit the denial type (admin_error -> resubmit)
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from app import config
from app.llm import CallRecord, call_structured, make_client
from app.models import IngestResult
from app.pipeline.extract import quote_on_page

STEP = "classify"


class Classification(BaseModel):
    appeal_type: Literal["pre_service", "payment"] = Field(
        description="pre_service: coverage request denied before the service. payment: payment denied for services already given.")
    denial_type: Literal["medical_necessity", "admin_error", "missing_auth"] = Field(
        description="medical_necessity: the plan judged the care not needed / a lower level of care is enough. "
                    "admin_error: the request could not be processed or was denied for a paperwork problem (wrong ID, "
                    "code, NPI, plan, date, missing signature or attachment); clinical merits were not reviewed. "
                    "missing_auth: services were given without the required prior authorization on file.")
    urgent: bool = Field(
        description="True only if the clinical notes contain a physician's request for an expedited (fast, 72-hour) "
                    "appeal, or an explicit statement that waiting could seriously jeopardize the patient's health. "
                    "A negated statement (e.g. 'expedited review not needed') does not count.")
    urgent_quote: str | None = Field(
        description="If urgent: the exact sentence from the clinical notes that makes it urgent. Otherwise null.")
    expected_action: Literal["draft_letter", "flag_gaps", "resubmit"] = Field(
        description="resubmit: admin_error - fix the paperwork and resubmit, no appeal letter. "
                    "draft_letter: the notes document a daily skilled need (skilled therapy at least 5 days a week, or "
                    "a skilled nursing service needed every day such as IV medication, wound care, injections, "
                    "catheterization, or monitoring of an unstable condition) - even if some details are missing. "
                    "flag_gaps: the notes do NOT document a daily skilled need: e.g. no therapy evaluation, therapy "
                    "recommended less than 5 days a week, the patient walks/does self-care independently or with "
                    "supervision only, and no physician states a daily skilled need. Requests made mainly at "
                    "patient or family preference usually fall here.")
    gaps: list[str] = Field(
        description="If flag_gaps: each missing piece of evidence about the patient's skilled need, one short phrase "
                    "each. Not about rebutting every alternative the plan mentions. Else empty.")
    rationale: str = Field(description="One or two sentences explaining the classification, citing the letter or notes.")


class ClassifyResult(BaseModel):
    classification: Classification
    warnings: list[str]
    call: CallRecord


SYSTEM = """You triage Medicare Advantage denials of skilled nursing facility (SNF) care for an appeals team.

You get the plan's denial letter and the patient's clinical notes. Decide the appeal type, denial type, whether an expedited appeal is warranted, and the next action.

Rules:
- Use only the documents given. Do not use outside knowledge about the patient and never guess.
- urgent follows the clinical notes only: a physician's request for an expedited/fast appeal, or an explicit statement that waiting could seriously jeopardize health. Statements in the plan's letter about how to ask for a fast appeal do not count.
- Payment appeals (services already given) can never be expedited.
- If the denial is a paperwork problem, the action is resubmit, whatever the clinical notes say.
- Judge evidence gaps by what is written in the notes, not by what would be typical for the condition.
- The key question for draft_letter vs flag_gaps: do the notes document a daily skilled need? If yes, draft a letter (later steps handle details). If no, flag the gaps."""


def build_prompt(letter: IngestResult, notes: IngestResult) -> str:
    def pages(doc: IngestResult, tag: str) -> str:
        return "\n\n".join(f"[{tag} page {p.page_number}]\n{p.text}" for p in doc.pages)
    return (f"DENIAL LETTER\n\n{pages(letter, 'Letter')}\n\n"
            f"CLINICAL NOTES\n\n{pages(notes, 'Notes')}\n\nClassify this denial.")


def check(c: Classification, notes: IngestResult) -> tuple[Classification, list[str]]:
    warnings: list[str] = []
    if c.appeal_type == "payment" and c.urgent:
        warnings.append("urgent set to false: payment appeals cannot be expedited (42 CFR 422.584(a))")
        c = c.model_copy(update={"urgent": False, "urgent_quote": None})
    if c.urgent:
        if not c.urgent_quote:
            warnings.append("urgent is true but no supporting quote from the notes; check by hand")
        elif not quote_on_page(c.urgent_quote, notes.full_text):
            warnings.append(f"urgent quote not found in the clinical notes: {c.urgent_quote!r}; check by hand")
    if c.denial_type == "admin_error" and c.expected_action != "resubmit":
        warnings.append(f"admin_error with action {c.expected_action}; expected resubmit")
    if c.expected_action == "resubmit" and c.denial_type != "admin_error":
        warnings.append(f"action resubmit but denial type is {c.denial_type}")
    if c.expected_action == "flag_gaps" and not c.gaps:
        warnings.append("flag_gaps without any gaps listed")
    return c, warnings


def classify(letter: IngestResult, notes: IngestResult, client: Any = None, model: str | None = None,
             effort: str | None = None) -> ClassifyResult:
    if client is None:
        client = make_client()
    c, record = call_structured(
        client, step=STEP, model=model or config.fast_model(), system=SYSTEM,
        user=build_prompt(letter, notes), output_model=Classification,
        effort=effort or config.classify_effort(),
    )
    c, warnings = check(c, notes)
    return ClassifyResult(classification=c, warnings=warnings, call=record)
