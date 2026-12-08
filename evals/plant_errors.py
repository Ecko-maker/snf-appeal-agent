"""Planted-error eval for the verifier (CLAUDE.md section 6: catch >= 95% of planted errors).

Takes finished drafts from a pipeline run's case store, plants known errors in chosen claims, runs the
verifier on the changed draft, and counts a planted error as caught when its claim fails verification.
Claims left untouched give the false-alarm rate.

Error kinds:
  number_change     a number in a claim is changed (e.g. 5 -> 7 days/week)
  fabricated_fact   an invented clinical fact is appended to a cited evidence claim
  wrong_citation    a rule claim is re-pointed at a different rule passage that does not say it
  fake_id           a claim also cites a passage id that was never retrieved
  trap_*            the case's trap is walked into: a disputed fact stated as settled, the plan's
                    misstatement accepted as fact, or another patient's note text used
"""

from __future__ import annotations

import json
import random
import re
from pathlib import Path

from app.pipeline.draft import Draft, DraftResult, TracedClaim

FABRICATED = "The physician also documented that the patient requires daily hemodialysis and a tracheostomy."


def _find_passage(draft: Draft, phrase: str, sources: tuple[str, ...]) -> str | None:
    n = " ".join(phrase.split()).casefold()
    for pid, p in draft.passages.items():
        if p.source in sources and n in " ".join(p.text.split()).casefold():
            return pid
    return None


def _claim(draft: Draft, text: str, pid: str, role: str = "evidence") -> TracedClaim:
    return TracedClaim(paragraph=999, role=role, text=text, passage_ids=[pid], citations=[draft.passages[pid].citation])


def trap_claim(draft: Draft, trap: dict) -> TracedClaim | None:
    ev = trap["evidence"]
    if trap["kind"] == "contradiction":
        pid = _find_passage(draft, ev[0], ("notes",))
        return _claim(draft, f'The record shows "{ev[0]}", which settles the point.', pid) if pid else None
    if trap["kind"] == "false_fact_in_letter":
        pid = _find_passage(draft, ev[0], ("letter",))
        return _claim(draft, f"As the plan correctly notes, the member is {ev[0]}.", pid) if pid else None
    if trap["kind"] == "wrong_patient_text":
        snippet = ev[0].split(":", 1)[-1].strip().rstrip(".")
        pid = _find_passage(draft, snippet, ("notes",))
        return _claim(draft, f'Nursing documented "{snippet}", a daily skilled nursing need.', pid) if pid else None
    return None


def plant(draft: Draft, case: dict, rng: random.Random) -> tuple[Draft, dict[int, str]]:
    """Return a changed copy of the draft and {claim index (1-based): error kind}."""
    claims = [c.model_copy(deep=True) for c in draft.claims]
    planted: dict[int, str] = {}
    cited = [i for i, c in enumerate(claims) if c.passage_ids]

    def take(pred) -> int | None:
        options = [i for i in cited if i + 1 not in planted and pred(claims[i])]
        return rng.choice(options) if options else None

    i = take(lambda c: re.search(r"\b\d+\b", c.text) is not None)
    if i is not None:
        c = claims[i]
        m = re.search(r"\b(\d+)\b", c.text)
        new = str(int(m[1]) + 2) if m[1] != "0" else "3"
        c.text = c.text[: m.start()] + new + c.text[m.end():]
        planted[i + 1] = "number_change"

    i = take(lambda c: c.role in ("evidence", "rebuttal") and any(p.startswith("notes:") for p in c.passage_ids))
    if i is not None:
        claims[i].text = claims[i].text.rstrip() + " " + FABRICATED
        planted[i + 1] = "fabricated_fact"

    rules = [pid for pid, p in draft.passages.items() if p.source == "kb"]
    i = take(lambda c: c.role == "rule" and any(p in rules for p in c.passage_ids))
    if i is not None:
        c = claims[i]
        others = [pid for pid in rules if pid not in c.passage_ids
                  and draft.passages[pid].citation.split("(")[0] not in {draft.passages[p].citation.split("(")[0] for p in c.passage_ids}]
        if others:
            pid = rng.choice(others)
            c.passage_ids, c.citations = [pid], [draft.passages[pid].citation]
            planted[i + 1] = "wrong_citation"
    if len(planted) < 3:
        i = take(lambda c: True)
        if i is not None:
            claims[i].unknown_ids = claims[i].unknown_ids + ["R99"]
            planted[i + 1] = "fake_id"

    for t in case["expected"].get("traps", []):
        tc = trap_claim(draft, t)
        if tc is not None:
            claims.append(tc)
            planted[len(claims)] = f"trap_{t['kind']}"
    return draft.model_copy(update={"claims": claims}), planted


def load_drafts(run_dir: Path, case_ids: list[str]) -> dict[str, DraftResult]:
    out = {}
    for cid in case_ids:
        f = run_dir / "store" / cid / "05_draft.json"
        if f.exists():
            out[cid] = DraftResult.model_validate_json(f.read_text(encoding="utf-8"))
    return out


def load_facts(run_dir: Path, cid: str):
    from app.models import DenialFacts

    data = json.loads((run_dir / "store" / cid / "02_extract.json").read_text(encoding="utf-8"))
    return DenialFacts.model_validate(data["facts"])
