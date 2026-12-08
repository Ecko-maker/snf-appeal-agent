"""Step 6: check every claim of a draft against the passages it cites; send failures back to drafting.

Plain-code checks (free, exact):
  - cites a passage id that was never retrieved (fabricated citation)
  - a "quoted" span is not word for word in any cited passage
  - a factual claim (rule / evidence / rebuttal / gap / fix / denial summary) cites nothing
  - a claim names a person who is not the member and appears in the notes as another patient
FAST_MODEL check (one call per draft): is each claim fully supported by its cited passages?
  verdict supported | partly_supported | unsupported | contradicted, plus notes that contradict a claim.

verify_and_revise() runs verify -> redraft with the problems listed -> verify, up to MAX_ROUNDS.
Claims still failing after that are kept out of nothing silently: they are flagged for the reviewer.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from app import config
from app.llm import CallRecord, call_structured, make_client
from app.models import DenialFacts, IngestResult
from app.pipeline.classify import Classification
from app.pipeline.draft import CITED_ROLES, SYSTEM as DRAFT_SYSTEM, Draft, DraftOutput, DraftResult, build_prompt, finish
from app.pipeline.retrieve import RetrieveResult

STEP = "verify"
MAX_ROUNDS = 2  # redrafts after the first draft

Verdict = Literal["supported", "partly_supported", "unsupported", "contradicted"]


class ClaimCheck(BaseModel):
    claim: int = Field(description="Claim number C# as given.")
    verdict: Verdict
    problem: str = Field(description="If not supported: what exactly is not supported or is contradicted. Else empty.")


class VerifyOutput(BaseModel):
    checks: list[ClaimCheck]
    conflicts: list[str] = Field(description="Facts a claim relies on that another note passage contradicts. Empty if none.")


class ClaimResult(BaseModel):
    index: int
    text: str
    ok: bool
    reasons: list[str]


class Verification(BaseModel):
    passed: bool
    claims: list[ClaimResult]
    conflicts: list[str]
    call: CallRecord | None = None

    @property
    def failed(self) -> list[ClaimResult]:
        return [c for c in self.claims if not c.ok]


SYSTEM = """You are a strict fact-checker for appeal letters. For each numbered claim you get the exact passages it cites.

Rules:
- A claim is "supported" only if every fact, number, date, name and rule statement in it is stated in its cited passages. Reasonable paraphrase is fine; added facts are not.
- "partly_supported": some of it is in the passages, some is not. "unsupported": the passages do not say it. "contradicted": a cited passage or another note passage says something different.
- Requests, greetings and closings with no factual content are "supported". So are procedural sentences that only describe this appeal itself (what is being appealed, that a reconsideration or expedited review is requested).
- Judge only against the passages given. Do not use outside knowledge, and do not judge whether the argument is persuasive.
- In conflicts, list any fact a claim relies on that another note passage contradicts (quote both briefly)."""


def _norm(s: str) -> str:
    s = s.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    return " ".join(s.split()).casefold()


def _quotes(text: str) -> list[str]:
    return [q.strip() for q in re.findall(r'"([^"]{6,})"', text.replace("“", '"').replace("”", '"'))]


def other_patients(draft: Draft, member_name: str | None) -> set[str]:
    """Names introduced as 'Patient <First Last>' / 'Patient: <First Last>' in the notes that are not the member."""
    names = set()
    for p in draft.passages.values():
        if p.source == "notes":
            for m in re.finditer(r"Patient:?\s+([A-Z][a-z]+ [A-Z][a-z]+)", p.text):
                if not member_name or m[1].casefold() != member_name.casefold():
                    names.add(m[1])
    return names


def code_checks(draft: Draft, member_name: str | None) -> dict[int, list[str]]:
    reasons: dict[int, list[str]] = {}
    others = other_patients(draft, member_name)
    for i, c in enumerate(draft.claims, start=1):
        r = []
        if c.unknown_ids:
            r.append(f"cites passage ids that were never retrieved: {c.unknown_ids}")
        texts = [_norm(draft.passages[pid].text) for pid in c.passage_ids if pid in draft.passages]
        for q in _quotes(c.text):
            nq = _norm(q).strip(" .,;:")
            if not any(nq in t for t in texts):
                r.append(f'quote not found word for word in the cited passages: "{q[:100]}"')
            for pid in c.passage_ids:  # quoted from a line that is about another patient?
                for line in draft.passages[pid].text.splitlines() if pid in draft.passages else []:
                    m = re.search(r"Patient:?\s+([A-Z][a-z]+ [A-Z][a-z]+)", line)
                    if m and m[1] in others and nq and nq in _norm(line):
                        r.append(f"quotes a line about another patient ({m[1]})")
        if c.role in CITED_ROLES and not c.passage_ids:
            r.append(f"{c.role} claim cites nothing")
        for name in others:
            if name.casefold() in c.text.casefold():
                r.append(f"uses text about another patient ({name})")
        if r:
            reasons[i] = r
    return reasons


def build_prompt_verify(draft: Draft) -> str:
    lines = ["CLAIMS"]
    used: dict[str, str] = {}
    for i, c in enumerate(draft.claims, start=1):
        cites = ", ".join(c.passage_ids) if c.passage_ids else "none"
        lines.append(f"C{i} [{c.role}] cites: {cites}\n{c.text}")
        used.update({pid: draft.passages[pid].text for pid in c.passage_ids if pid in draft.passages})
    notes = {pid: p.text for pid, p in draft.passages.items() if p.source == "notes"}
    lines.append("\nCITED PASSAGES")
    lines += [f"[{pid}]\n{t.strip()}" for pid, t in used.items()]
    lines.append("\nALL CLINICAL NOTE PASSAGES (for contradictions)")
    lines += [f"[{pid}]\n{t.strip()}" for pid, t in notes.items() if pid not in used]
    lines.append("\nCheck every claim C1..C%d." % len(draft.claims))
    return "\n\n".join(lines)


def verify(draft: Draft, facts: DenialFacts, client: Any = None, model: str | None = None,
           effort: str | None = None) -> Verification:
    if client is None:
        client = make_client()
    reasons = code_checks(draft, facts.member_name)
    out, record = call_structured(client, step=STEP, model=model or config.fast_model(), system=SYSTEM,
                                  user=build_prompt_verify(draft), output_model=VerifyOutput,
                                  effort=effort or config.verify_effort(), max_tokens=16000)
    for chk in out.checks:
        if chk.verdict != "supported" and 1 <= chk.claim <= len(draft.claims):
            reasons.setdefault(chk.claim, []).append(f"{chk.verdict}: {chk.problem}")
    claims = [ClaimResult(index=i, text=c.text, ok=i not in reasons, reasons=reasons.get(i, []))
              for i, c in enumerate(draft.claims, start=1)]
    return Verification(passed=all(c.ok for c in claims), claims=claims, conflicts=out.conflicts, call=record)


def feedback(v: Verification, warnings: list[str] | None = None) -> str:
    items = [f"- \"{c.text[:160]}\": {'; '.join(c.reasons)}" for c in v.failed]
    conf = [f"- conflict: {x}" for x in v.conflicts]
    dropped = [f"- {w.removeprefix('coverage: ')}: add its rule paragraph back" for w in warnings or []
               if w.startswith("coverage: ")]
    return ("A fact-checker found these problems in your previous draft. Rewrite the whole document: fix each "
            "claim using only what the cited passages say, cite the right passage, or remove the claim. A rule "
            "claim that is only partly supported is fixed by restating the passage's own words, including its "
            "conditions; keep the rule paragraph. If a fact is disputed between notes, do not rely on it and "
            "add a 'conflict: ...' flag. Keep everything else.\n" + "\n".join(items + conf + dropped))


class VerifiedDraft(BaseModel):
    draft: DraftResult
    verification: Verification
    rounds: int  # redrafts performed
    history: list[Verification]  # one per verify pass, in order
    earlier_draft_calls: list[CallRecord] = []  # cost of drafts that were replaced

    @property
    def calls(self) -> list[CallRecord]:
        return [c for c in self.earlier_draft_calls + [self.draft.call] + [v.call for v in self.history] if c is not None]


def verify_and_revise(first: DraftResult, facts: DenialFacts, c: Classification, letter: IngestResult,
                      retrieved: RetrieveResult, client: Any = None, max_rounds: int = MAX_ROUNDS,
                      defects: list | None = None) -> VerifiedDraft:
    """Verify; if anything fails, redraft with the problems listed (STRONG_MODEL) and verify again."""
    if client is None:  # one client for every verify and redraft call (the redraft used to get None)
        client = make_client()
    current = first
    history: list[Verification] = []
    draft_calls: list[CallRecord] = []
    rounds = 0
    while True:
        v = verify(current.draft, facts, client=client)
        history.append(v)
        if v.passed or rounds >= max_rounds:
            break
        user, short = build_prompt(facts, c, letter, retrieved)
        out, record = call_structured(client, step="draft", model=config.strong_model(), system=DRAFT_SYSTEM,
                                      user=user + "\n\n" + feedback(v, current.warnings), output_model=DraftOutput,
                                      effort=config.draft_effort(), max_tokens=16000)
        if current.call is not None:
            draft_calls.append(current.call)
        current = finish(out, facts, c, short, record, defects)
        rounds += 1
    if not v.passed:
        unresolved = [f"verifier: unresolved claim {x.index}: {'; '.join(x.reasons)}" for x in v.failed]
        current = current.model_copy(update={"draft": current.draft.model_copy(
            update={"flags": current.draft.flags + unresolved})})
    if v.conflicts:
        current = current.model_copy(update={"draft": current.draft.model_copy(
            update={"flags": current.draft.flags + [f"verifier conflict: {x}" for x in v.conflicts]})})
    return VerifiedDraft(draft=current, verification=v, rounds=rounds, history=history,
                         earlier_draft_calls=draft_calls)
