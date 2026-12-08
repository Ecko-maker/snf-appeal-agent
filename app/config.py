"""Settings from the environment (.env via python-dotenv). Model names live here and nowhere else."""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()


class ConfigError(RuntimeError):
    pass


def _required(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise ConfigError(f"{name} is not set. Add it to .env (e.g. {name}=claude-haiku-5-5).")
    return value


def fast_model() -> str:
    """Model for extract / classify / verify (pipeline steps 2, 3, 6)."""
    return _required("FAST_MODEL")


def strong_model() -> str:
    """Model for drafting (pipeline step 5)."""
    return _required("STRONG_MODEL")


def verify_effort() -> str:
    """Effort for step 6 (FAST_MODEL): claim-by-claim checking needs care, so 'medium'."""
    return os.getenv("VERIFY_EFFORT", "medium").strip() or "medium"


def draft_effort() -> str:
    """Effort for step 5 (STRONG_MODEL)."""
    return os.getenv("DRAFT_EFFORT", "medium").strip() or "medium"


def classify_effort() -> str:
    """Effort for step 3. Triage needs some judgment (evidence gaps), so 'medium' by default."""
    return os.getenv("CLASSIFY_EFFORT", "medium").strip() or "medium"


def extract_effort() -> str:
    """Effort for step 2. Extraction is simple copying, so 'low' unless the eval says otherwise."""
    return os.getenv("EXTRACT_EFFORT", "low").strip() or "low"
