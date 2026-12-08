"""Fake Anthropic client for tests: no network, no API key, records every request."""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any, Callable

from app.models import DenialFacts, FactQuote, IngestResult


def fake_response(parsed: Any, *, input_tokens: int = 1000, output_tokens: int = 200, cache_read: int = 0,
                  stop_reason: str = "end_turn", model: str = "claude-haiku-5-5", refusal_category: str | None = None):
    return SimpleNamespace(
        parsed_output=parsed,
        usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens,
                              cache_creation_input_tokens=0, cache_read_input_tokens=cache_read),
        stop_reason=stop_reason,
        stop_details=SimpleNamespace(category=refusal_category) if stop_reason == "refusal" else None,
        model=model,
        _request_id="req_fake_123",
    )


class FakeMessages:
    def __init__(self, responder: Callable[[dict], Any]):
        self.responder = responder
        self.calls: list[dict] = []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        return self.responder(kwargs)


class FakeBatches:
    """Message Batches API stand-in: answers every request with batch_responder(params) -> (status, message)."""

    def __init__(self, batch_responder: Callable[[dict], Any] | None):
        self.batch_responder = batch_responder
        self.created: list[list[dict]] = []
        self.polls = 0

    def create(self, requests):
        self.created.append(requests)
        return SimpleNamespace(id=f"batch_fake_{len(self.created)}")

    def retrieve(self, batch_id):
        self.polls += 1
        status = "ended" if self.polls > 1 else "in_progress"
        return SimpleNamespace(id=batch_id, processing_status=status,
                               request_counts=SimpleNamespace(processing=0, succeeded=0, errored=0))

    def results(self, batch_id):
        for req in reversed(self.created[-1]):  # deliberately out of order
            kind, message = self.batch_responder(req["params"])
            yield SimpleNamespace(custom_id=req["custom_id"],
                                  result=SimpleNamespace(type=kind, message=message))


class FakeClient:
    def __init__(self, responder: Callable[[dict], Any], batch_responder: Callable[[dict], Any] | None = None):
        self.messages = FakeMessages(responder)
        self.messages.batches = FakeBatches(batch_responder)


def fake_batch_message(text: str, input_tokens: int = 10_000, output_tokens: int = 2_000,
                       stop_reason: str = "end_turn", model: str = "claude-sonnet-5-5"):
    return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], model=model, stop_reason=stop_reason,
                           usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens,
                                                 cache_creation_input_tokens=0, cache_read_input_tokens=0))


def _find_quote(ingested: IngestResult, pattern: str) -> FactQuote | None:
    for p in ingested.pages:
        m = re.search(pattern, p.text)
        if m:
            return m.group(0).strip(), p.page_number
    return None


def perfect_facts(case: dict, ingested: IngestResult | None = None) -> DenialFacts:
    """DenialFacts equal to the case's expected facts, with quotes located in the ingested letter."""
    f = case["expected"]["facts"]
    quotes = []
    if ingested is not None:
        wanted = {
            "plan": r"Plan:[^\n]*",
            "claim_number": r"(?:Reference \(claim\) number|Claim number):[^\n]*",
            "decision_date": r"Date of notice:[^\n]*",
            "appeal_deadline": r"received by [A-Z][a-z]+ \d{1,2}, \d{4}",
            "request_date": r"Date request received:[^\n]*",
            "admission_date": r"Dates of service:[^\n]*",
            "auth_request_date": r"A request received on [A-Z][a-z]+ \d{1,2}, \d{4}",
            "claim_received_date": r"Date claim received:[^\n]*",
        }
        for field, pat in wanted.items():
            if field in f:
                hit = _find_quote(ingested, pat)
                if hit:
                    quotes.append(FactQuote(field=field, quote=hit[0], page_number=hit[1]))
    return DenialFacts(
        plan=f["plan"], member_name=f.get("member_name"), member_id=f.get("member_id"),
        claim_number=f["claim_number"], appeal_type=f["appeal_type"],
        request_date=f.get("request_date"), admission_date=f.get("admission_date"),
        auth_request_date=f.get("auth_request_date"), claim_received_date=f.get("claim_received_date"),
        decision_date=f["decision_date"], appeal_level=f["appeal_level"], appeal_deadline=f["appeal_deadline"],
        facility_npi=f.get("facility_npi"), diagnosis_codes=f.get("diagnosis_codes", []),
        procedure_codes=f.get("procedure_codes", []), denial_reason=f.get("denial_reason", "x"), quotes=quotes,
        unclear=[],
    )
