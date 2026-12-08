"""Run many structured-output requests through the Message Batches API (50% price, asynchronous).

    results = run_batch(client, requests, output_model=DraftOutput, step="draft", model=..., effort=...)
    # -> {custom_id: (parsed_output | None, CallRecord | None, error | None)}

Results come back in any order and are keyed by custom_id, never by position.
"""

from __future__ import annotations

import time
from typing import Any, Callable

import anthropic
from pydantic import BaseModel, ValidationError

from app.llm import CallRecord, cost_usd


def batch_params(*, model: str, system: str, user: str, output_model: type[BaseModel], effort: str,
                 max_tokens: int) -> dict:
    return {
        "model": model,
        "max_tokens": max_tokens,
        "system": system,
        "messages": [{"role": "user", "content": user}],
        "output_config": {"effort": effort,
                          "format": {"type": "json_schema", "schema": anthropic.transform_schema(output_model)}},
    }


def run_batch(client: Any, requests: dict[str, dict], output_model: type[BaseModel], step: str,
              poll_s: float = 30.0, log: Callable[[str], None] = print, timeout_s: float = 6 * 3600) -> dict:
    """requests: {custom_id: params}. Returns {custom_id: (parsed | None, CallRecord | None, error | None)}."""
    batch = client.messages.batches.create(
        requests=[{"custom_id": cid, "params": params} for cid, params in requests.items()])
    log(f"batch {batch.id} submitted with {len(requests)} requests")
    start = time.time()
    while True:
        batch = client.messages.batches.retrieve(batch.id)
        if batch.processing_status == "ended":
            break
        if time.time() - start > timeout_s:
            raise TimeoutError(f"batch {batch.id} not finished after {timeout_s}s")
        c = batch.request_counts
        log(f"  {int(time.time() - start)}s: processing={c.processing} succeeded={c.succeeded} errored={c.errored}")
        time.sleep(poll_s)
    elapsed = time.time() - start

    out: dict[str, tuple] = {}
    for item in client.messages.batches.results(batch.id):
        cid = item.custom_id
        model = requests[cid]["model"]
        if item.result.type != "succeeded":
            out[cid] = (None, None, f"batch result {item.result.type}")
            continue
        msg = item.result.message
        u = msg.usage
        write = getattr(u, "cache_creation_input_tokens", 0) or 0
        read = getattr(u, "cache_read_input_tokens", 0) or 0
        record = CallRecord(step=step, model=msg.model or model, input_tokens=u.input_tokens,
                            output_tokens=u.output_tokens, cache_creation_input_tokens=write,
                            cache_read_input_tokens=read,
                            cost_usd=cost_usd(model, u.input_tokens, u.output_tokens, write, read, batch=True),
                            latency_s=round(elapsed, 1), stop_reason=msg.stop_reason, request_id=batch.id)
        if msg.stop_reason in ("refusal", "max_tokens"):
            out[cid] = (None, record, f"stop_reason {msg.stop_reason}")
            continue
        text = next((b.text for b in msg.content if b.type == "text"), None)
        try:
            out[cid] = (output_model.model_validate_json(text or ""), record, None)
        except ValidationError as e:
            out[cid] = (None, record, f"invalid output: {e.errors()[0]['msg']}")
    for cid in requests:
        out.setdefault(cid, (None, None, "missing from batch results"))
    return out
