"""One place for Claude calls: structured output, cost and token tracking, clear errors.

Every pipeline step calls `call_structured(...)` with a pydantic model. The client is injected,
so tests pass a fake client and never touch the API.
"""

from __future__ import annotations

import time
from typing import Any, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)

# USD per 1M tokens, Anthropic first-party API. Source: claude-api reference price table
# (cached 2026-11-03). Re-check https://www.anthropic.com/pricing before trusting totals.
# cache_write = 5-minute cache write (1.25x input); cache_read = cache hit.
PRICES: dict[str, dict[str, float]] = {
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50, "cache_write": 0.125, "cache_read": 0.01},
    "claude-sonnet-5-5": {"input": 2.00, "output": 10.00, "cache_write": 2.50, "cache_read": 0.10},
    "claude-opus-5-5": {"input": 4.00, "output": 20.00, "cache_write": 5.00, "cache_read": 0.20},
}
# Claude Haiku 5.5 charges more for prompts over 100K tokens.
LONG_PROMPT_TOKENS = 100_000
LONG_PROMPT_PRICES: dict[str, dict[str, float]] = {
    "claude-haiku-5-5": {"input": 0.50, "output": 2.50, "cache_write": 0.625, "cache_read": 0.05},
}


API_KEY_MISSING = "API key not found, check .env (ANTHROPIC_API_KEY is not set)."


class APIKeyMissing(RuntimeError):
    """ANTHROPIC_API_KEY is not set, so no model call can be made. Raised before the pipeline starts."""


def make_client() -> Any:
    """The one place a real Anthropic client is built. Loads .env (via app.config) and checks the key is present
    first, so a missing key gives a clear message instead of an authentication error mid-pipeline.
    The key itself is never read into a message, printed or logged; the SDK reads it from the environment."""
    import os

    from app import config  # noqa: F401 - importing it loads .env

    if not os.getenv("ANTHROPIC_API_KEY", "").strip():
        raise APIKeyMissing(API_KEY_MISSING)
    import anthropic

    return anthropic.Anthropic()


class LLMError(RuntimeError):
    """The model call finished but its output can't be used. `.record` holds the (billed) call's cost."""

    def __init__(self, message: str, record: "CallRecord | None" = None):
        super().__init__(message)
        self.record = record


class LLMRefusal(LLMError):
    pass


class CallRecord(BaseModel):
    """What one API call cost. Logged with every step's output."""

    step: str
    model: str
    input_tokens: int
    output_tokens: int
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0
    cost_usd: float | None  # None if the model has no price entry
    latency_s: float
    stop_reason: str | None
    request_id: str | None = None


BATCH_DISCOUNT = 0.5  # Message Batches API: 50% of standard prices


def cost_usd(model: str, input_tokens: int, output_tokens: int, cache_write: int = 0, cache_read: int = 0,
             batch: bool = False) -> float | None:
    prompt_tokens = input_tokens + cache_write + cache_read
    table = LONG_PROMPT_PRICES if prompt_tokens > LONG_PROMPT_TOKENS and model in LONG_PROMPT_PRICES else PRICES
    p = table.get(model)
    if p is None:
        return None
    full = (input_tokens * p["input"] + output_tokens * p["output"]
            + cache_write * p["cache_write"] + cache_read * p["cache_read"]) / 1_000_000
    return full * BATCH_DISCOUNT if batch else full


def call_structured(
    client: Any,
    *,
    step: str,
    model: str,
    system: str,
    user: str,
    output_model: type[T],
    effort: str = "low",
    max_tokens: int = 8000,
) -> tuple[T, CallRecord]:
    """Send one request and return (validated output, CallRecord).

    Raises LLMRefusal on a safety refusal, LLMError if the output was cut off or doesn't validate.
    API errors (rate limits, 5xx...) propagate after the SDK's own retries.
    """
    start = time.perf_counter()
    response = client.messages.parse(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_format=output_model,
        output_config={"effort": effort},
    )
    latency = time.perf_counter() - start

    usage = response.usage
    write = getattr(usage, "cache_creation_input_tokens", 0) or 0
    read = getattr(usage, "cache_read_input_tokens", 0) or 0
    record = CallRecord(
        step=step,
        model=getattr(response, "model", None) or model,
        input_tokens=usage.input_tokens,
        output_tokens=usage.output_tokens,
        cache_creation_input_tokens=write,
        cache_read_input_tokens=read,
        cost_usd=cost_usd(model, usage.input_tokens, usage.output_tokens, write, read),
        latency_s=round(latency, 3),
        stop_reason=response.stop_reason,
        request_id=getattr(response, "_request_id", None),
    )

    if response.stop_reason == "refusal":
        details = getattr(response, "stop_details", None)
        category = getattr(details, "category", None) if details else None
        raise LLMRefusal(f"{step}: model declined the request (category: {category}); request {record.request_id}", record)
    if response.stop_reason == "max_tokens":
        raise LLMError(f"{step}: output hit max_tokens={max_tokens} and was cut off; request {record.request_id}", record)
    parsed = getattr(response, "parsed_output", None)
    if parsed is None:
        raise LLMError(f"{step}: no structured output returned (stop_reason {response.stop_reason}); "
                       f"request {record.request_id}", record)
    return parsed, record
