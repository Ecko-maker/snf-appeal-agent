"""Shared pydantic models for the appeal pipeline."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field
from pydantic.json_schema import SkipJsonSchema


class PageText(BaseModel):
    page_number: int = Field(ge=1, description="1-based page number in the source file")
    text: str
    method: Literal["text", "ocr"]


class IngestResult(BaseModel):
    source_path: str
    pages: list[PageText]
    full_text: str


# ---------------------------------------------------------------- step 4: retrieve


class SourcePassage(BaseModel):
    """A citable passage: a knowledge-base rule chunk or a clinical-note passage.
    `id` is what drafts cite; `page_start`/`page_end` locate it in the source PDF."""

    id: str
    source: Literal["kb", "notes", "letter"]
    citation: str = Field(description="Human-readable citation, e.g. '42 CFR 409.31(b)' or 'Clinical notes p. 2'.")
    title: str = ""
    page_start: int
    page_end: int
    text: str
    source_file: str = ""
    rank: int = 0  # 1 = best match within its source group


# ---------------------------------------------------------------- step 2: extract

AppealLevel = Literal[
    "Level 1 - Plan Reconsideration",
    "Level 2 - Independent Review Entity",
    "Level 3 - Administrative Law Judge",
    "Level 4 - Medicare Appeals Council",
    "Level 5 - Federal District Court",
]


class FactQuote(BaseModel):
    """Where a fact came from: the exact words in the letter and the page they're on."""

    field: str = Field(description="Name of the DenialFacts field this quote supports, e.g. 'claim_number'.")
    page_number: int = Field(description="The [Page N] the quote is on.")
    quote: str = Field(description="Exact words copied from the letter (one line or less) that state this fact.")


class DenialFacts(BaseModel):
    """Facts from a Medicare Advantage denial notice. Only what the letter states; null if it doesn't."""

    plan: str = Field(description="Plan name exactly as written on the notice's Plan line.")
    member_name: str | None = Field(description="Member name as printed.")
    member_id: str | None = Field(description="Member ID exactly as printed on the notice, even if it looks wrong.")
    claim_number: str = Field(description="Reference, claim or authorization number exactly as printed.")
    appeal_type: Literal["pre_service", "payment"] = Field(
        description="pre_service: a request for coverage before the service (prior authorization). "
                    "payment: a claim for services already given was denied.")
    request_date: date | None = Field(description="pre_service only: date the plan received the request.")
    admission_date: date | None = Field(description="payment only: first date of service / admission.")
    auth_request_date: date | None = Field(
        description="payment only: date the plan says it received a prior authorization request. Often stated inside "
                    "the denial reason, e.g. 'A request received on <date> was after the admission date'.")
    claim_received_date: date | None = Field(description="payment only: date the plan received the claim.")
    decision_date: date = Field(description="Date of the notice / decision.")
    appeal_level: AppealLevel = Field(description="The appeal level this notice says to request next.")
    appeal_deadline: date | None = Field(description="Last day to file the appeal if the letter states one; null if it doesn't.")
    facility_npi: str | None = Field(description="Facility NPI exactly as printed on the notice, if one is printed.")
    diagnosis_codes: list[str] = Field(description="ICD-10 codes listed on the notice, without spaces, e.g. 'S72.142A'.")
    procedure_codes: list[str] = Field(description="CPT/HCPCS codes listed on the notice.")
    denial_reason: str = Field(description="The plan's stated reason for the denial, summarized in one or two sentences.")
    quotes: list[FactQuote] = Field(
        description="One quote per stated fact for: plan, claim_number, decision_date, appeal_deadline, "
                    "and request_date or the payment dates.")
    unclear: list[str] = Field(
        description="Facts the letter seems to state but that are garbled or unreadable (e.g. OCR errors in a date, "
                    "ID or code). For each, name the field and quote the garbled text. Do not guess the value; "
                    "leave the field null or leave the item out of the list.")
    # Filled by code in step 2, never by the model (SkipJsonSchema keeps them out of the output schema).
    notice_date_conflict: SkipJsonSchema[list[date]] = Field(
        default_factory=list, description="Every distinct notice date the letter states, when it states more than one.")
    deadline_basis: SkipJsonSchema[str | None] = Field(
        default=None, description="How appeal_deadline was computed when the letter's own date could not be used.")

    def notice_date_text(self) -> str:
        """The notice date as documents should show it: every stated date when the notice contradicts itself."""
        if len(self.notice_date_conflict) > 1:
            both = "both" if len(self.notice_date_conflict) == 2 else "each of these"
            return " / ".join(map(str, self.notice_date_conflict)) + f" (the notice states {both})"
        return str(self.decision_date)
