import pytest
from pydantic import BaseModel

from app import config
from app.llm import APIKeyMissing, LLMError, LLMRefusal, call_structured, cost_usd, make_client
from fake_llm import FakeClient, fake_response


class Out(BaseModel):
    answer: str


def test_cost_haiku_sonnet_opus():
    assert cost_usd("claude-haiku-5-5", 1000, 200) == pytest.approx((1000 * 0.10 + 200 * 0.50) / 1e6)
    assert cost_usd("claude-sonnet-5-5", 1000, 200) == pytest.approx((1000 * 2 + 200 * 10) / 1e6)
    assert cost_usd("claude-opus-5-5", 1000, 200) == pytest.approx((1000 * 4 + 200 * 20) / 1e6)


def test_cost_cache_tokens_and_long_prompt_tier():
    assert cost_usd("claude-sonnet-5-5", 100, 10, cache_write=1000, cache_read=5000) == \
        pytest.approx((100 * 2 + 10 * 10 + 1000 * 2.5 + 5000 * 0.10) / 1e6)
    # Haiku prompts over 100K tokens use the higher tier
    assert cost_usd("claude-haiku-5-5", 120_000, 1000) == pytest.approx((120_000 * 0.50 + 1000 * 2.50) / 1e6)
    assert cost_usd("claude-sonnet-5-5", 120_000, 1000) == pytest.approx((120_000 * 2 + 1000 * 10) / 1e6)


def test_cost_unknown_model_is_none():
    assert cost_usd("claude-made-up-9", 1000, 200) is None


def test_call_structured_sends_request_and_records_cost():
    client = FakeClient(lambda kw: fake_response(Out(answer="ok"), input_tokens=500, output_tokens=50))
    parsed, rec = call_structured(client, step="t", model="claude-haiku-5-5", system="sys", user="hi",
                                  output_model=Out, effort="low")
    assert parsed.answer == "ok"
    kw = client.messages.calls[0]
    assert kw["model"] == "claude-haiku-5-5" and kw["output_format"] is Out
    assert kw["output_config"] == {"effort": "low"} and kw["system"] == "sys"
    assert kw["messages"] == [{"role": "user", "content": "hi"}]
    assert "temperature" not in kw  # rejected by current models
    assert (rec.input_tokens, rec.output_tokens, rec.request_id) == (500, 50, "req_fake_123")
    assert rec.cost_usd == pytest.approx((500 * 0.10 + 50 * 0.50) / 1e6)


@pytest.mark.parametrize("resp, exc, msg", [
    (fake_response(None, stop_reason="refusal", refusal_category="bio"), LLMRefusal, "declined.*bio"),
    (fake_response(None, stop_reason="max_tokens"), LLMError, "max_tokens"),
    (fake_response(None), LLMError, "no structured output"),
])
def test_call_structured_errors_keep_cost(resp, exc, msg):
    client = FakeClient(lambda kw: resp)
    with pytest.raises(exc, match=msg) as info:
        call_structured(client, step="t", model="claude-haiku-5-5", system="s", user="u", output_model=Out)
    assert info.value.record is not None and info.value.record.cost_usd > 0  # billed even when unusable


def test_config_requires_model_env(monkeypatch):
    monkeypatch.delenv("FAST_MODEL", raising=False)
    with pytest.raises(config.ConfigError, match="FAST_MODEL"):
        config.fast_model()
    monkeypatch.setenv("FAST_MODEL", "claude-haiku-5-5")
    assert config.fast_model() == "claude-haiku-5-5"


# ------------------------------------------------------------------ client creation (make_client)
def _no_real_client(monkeypatch):
    """Any attempt to build a real SDK client fails the test, so these tests can never call the API."""
    import anthropic

    def boom(*a, **k):
        raise AssertionError("a real Anthropic client was built")
    monkeypatch.setattr(anthropic, "Anthropic", boom)


def test_make_client_without_key_says_check_env(monkeypatch):
    _no_real_client(monkeypatch)  # config was imported above, so .env is already loaded and can't refill the key
    for empty in (None, "", "   "):
        if empty is None:
            monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        else:
            monkeypatch.setenv("ANTHROPIC_API_KEY", empty)
        with pytest.raises(APIKeyMissing, match="API key not found, check .env"):
            make_client()


def test_make_client_with_key_builds_one_client_and_never_shows_the_key(monkeypatch):
    import anthropic

    secret = "sk-test-do-not-print-0123456789"
    monkeypatch.setenv("ANTHROPIC_API_KEY", secret)
    built = []
    monkeypatch.setattr(anthropic, "Anthropic", lambda *a, **k: built.append((a, k)) or "client")
    assert make_client() == "client"
    assert built == [((), {})]  # the SDK reads the key from the environment; we never pass or copy it
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    with pytest.raises(APIKeyMissing) as e:
        make_client()
    assert secret not in str(e.value)


def test_case_run_without_key_stops_before_the_pipeline(tmp_path, monkeypatch):
    """The UI path (store.run with no client): a missing key is caught before step 1 and the case is unchanged."""
    from app.cases import CaseStore
    from test_api import CASE

    _no_real_client(monkeypatch)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    store = CaseStore(tmp_path)
    cid = store.create(("denial_letter.pdf", (CASE / "denial_letter.pdf").read_bytes()),
                       ("clinical_notes.pdf", (CASE / "clinical_notes.pdf").read_bytes()), True)
    with pytest.raises(APIKeyMissing):
        store.run(cid)
    assert store.meta(cid)["status"] == "uploaded" and not store.meta(cid).get("error")
    assert not list((tmp_path / cid).glob("0*_*.json"))  # no step ran


def test_run_pipeline_without_key_fails_before_ingest(tmp_path, monkeypatch):
    from app.pipeline.pipeline import run_pipeline
    from test_api import CASE

    _no_real_client(monkeypatch)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(APIKeyMissing):
        run_pipeline(CASE / "denial_letter.pdf", CASE / "clinical_notes.pdf", store_dir=tmp_path / "s")
    assert not (tmp_path / "s").exists()
