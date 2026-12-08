"""Shared test setup."""

from pathlib import Path

import pytest

REAL_COST_LOG = Path(__file__).resolve().parents[1] / "evals" / "cost_log.csv"


@pytest.fixture(autouse=True, scope="session")
def _real_cost_log_untouched():
    """No test may write to the real spend log (it counts toward the API spend cap)."""
    before = REAL_COST_LOG.read_bytes() if REAL_COST_LOG.exists() else None
    yield
    after = REAL_COST_LOG.read_bytes() if REAL_COST_LOG.exists() else None
    assert after == before, "a test wrote to evals/cost_log.csv"


@pytest.fixture(autouse=True)
def _private_cost_log(tmp_path, monkeypatch):
    """Runs started through the app append their model cost to the cost log (app/spend.py). Tests use a private
    copy, never evals/cost_log.csv, and the cap is the default unless a test sets SPEND_CAP_USD."""
    monkeypatch.setenv("COST_LOG", str(tmp_path / "cost_log.csv"))
    monkeypatch.delenv("SPEND_CAP_USD", raising=False)


@pytest.fixture(autouse=True)
def _model_names(monkeypatch):
    """A fresh clone has no .env. The tests use fake clients, but the pipeline still reads the model names, so give
    them defaults (no model is called). A .env value or a test's own setenv/delenv still wins."""
    import os
    for name, default in (("FAST_MODEL", "claude-haiku-5-5"), ("STRONG_MODEL", "claude-sonnet-5-5")):
        if not os.getenv(name, "").strip():
            monkeypatch.setenv(name, default)
