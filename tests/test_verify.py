"""Step 6 verifier, rewrite loop and error planting - fake clients only."""

import json
import random
import sys
from pathlib import Path

from app.models import SourcePassage
from app.pipeline import draft as dm
from app.pipeline import verify as vf
from fake_llm import FakeClient, fake_response, perfect_facts

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "evals"))
import plant_errors as pe  # noqa: E402
from test_draft import CLS, FACTS, LETTER, RET, out  # noqa: E402


def make_draft(o=None):
    _, short = dm.build_prompt(FACTS, CLS, LETTER, RET)
    return dm.finish(o or out(), FACTS, CLS, short, None)


def all_supported(n):
    return vf.VerifyOutput(checks=[vf.ClaimCheck(claim=i, verdict="supported", problem="") for i in range(1, n + 1)],
                           conflicts=[])


def test_code_checks_catch_fake_ids_bad_quotes_uncited_and_other_patient():
    other = SourcePassage(id="notes:9", source="notes", citation="Clinical notes, NURSING NOTE, p. 2", page_start=2,
                          page_end=2, text="Patient Cornelius Fauxley (MRN ZZ-MRN-9999): tracheostomy care done every 8 hours.")
    d = make_draft().draft
    d.passages[other.id] = other
    d.claims += [
        dm.TracedClaim(paragraph=9, role="evidence", text='Therapist wrote "PT 7 days/week".', passage_ids=["notes:4"],
                       citations=["x"]),
        dm.TracedClaim(paragraph=9, role="rule", text="Some rule.", passage_ids=[], citations=[], unknown_ids=["R42"]),
        dm.TracedClaim(paragraph=9, role="evidence", text='Nursing documented "tracheostomy care done every 8 hours".',
                       passage_ids=["notes:9"], citations=["y"]),
    ]
    r = vf.code_checks(d, FACTS.member_name)
    n = len(d.claims)
    assert any("quote not found" in x for x in r[n - 2])
    assert any("never retrieved" in x for x in r[n - 1]) and any("cites nothing" in x for x in r[n - 1])
    assert any("another patient (Cornelius Fauxley)" in x for x in r[n])
    assert 1 not in r and 3 not in r  # good claims untouched


def test_verify_merges_model_verdicts(monkeypatch):
    monkeypatch.setenv("FAST_MODEL", "claude-haiku-5-5")
    d = make_draft().draft
    o = all_supported(len(d.claims))
    o.checks[1] = vf.ClaimCheck(claim=2, verdict="unsupported", problem="409.31(b) does not say that")
    o.conflicts = ["PT says 2-person assist; nursing says independent"]
    client = FakeClient(lambda kw: fake_response(o))
    v = vf.verify(d, FACTS, client=client)
    assert not v.passed and [c.index for c in v.failed] == [2]
    assert "unsupported: 409.31(b) does not say that" in v.failed[0].reasons
    assert v.conflicts and v.call.step == "verify"
    prompt = client.messages.calls[0]["messages"][0]["content"]
    assert "C1 [opening]" in prompt and "CITED PASSAGES" in prompt and "ALL CLINICAL NOTE PASSAGES" in prompt
    assert client.messages.calls[0]["output_format"] is vf.VerifyOutput


def test_verify_and_revise_redrafts_until_clean(monkeypatch):
    monkeypatch.setenv("FAST_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("STRONG_MODEL", "claude-sonnet-5-5")
    first = make_draft()
    n = len(first.draft.claims)
    verdicts = iter([
        vf.VerifyOutput(checks=[vf.ClaimCheck(claim=2, verdict="contradicted", problem="wrong")], conflicts=[]),
        all_supported(n),
    ])

    def responder(kw):
        if kw["output_format"] is vf.VerifyOutput:
            return fake_response(next(verdicts))
        assert "fact-checker found these problems" in kw["messages"][0]["content"]
        return fake_response(out(), model="claude-sonnet-5-5")
    client = FakeClient(responder)
    res = vf.verify_and_revise(first, FACTS, CLS, LETTER, RET, client=client)
    assert res.verification.passed and res.rounds == 1 and len(res.history) == 2
    assert len(res.calls) == 3  # verify, redraft, verify (first draft had no call)


def test_redraft_without_an_injected_client_builds_one(monkeypatch):
    """Regression: the UI ran the pipeline with client=None. Every step built its own client except the
    redraft inside verify_and_revise, which passed None on -> "'NoneType' object has no attribute 'messages'"."""
    import anthropic

    monkeypatch.setenv("FAST_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("STRONG_MODEL", "claude-sonnet-5-5")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-not-real")
    first = make_draft()
    verdicts = iter([vf.VerifyOutput(checks=[vf.ClaimCheck(claim=2, verdict="contradicted", problem="wrong")],
                                     conflicts=[]), all_supported(len(first.draft.claims))])

    def responder(kw):
        return fake_response(next(verdicts)) if kw["output_format"] is vf.VerifyOutput else fake_response(out())
    fake = FakeClient(responder)
    monkeypatch.setattr(anthropic, "Anthropic", lambda *a, **k: fake)
    res = vf.verify_and_revise(first, FACTS, CLS, LETTER, RET, client=None)
    assert res.verification.passed and res.rounds == 1
    assert len(fake.messages.calls) == 3  # verify, redraft, verify all went to the one client


def test_unresolved_claims_are_flagged_not_hidden(monkeypatch):
    monkeypatch.setenv("FAST_MODEL", "claude-haiku-5-5")
    monkeypatch.setenv("STRONG_MODEL", "claude-sonnet-5-5")
    bad = vf.VerifyOutput(checks=[vf.ClaimCheck(claim=2, verdict="unsupported", problem="not in passage")],
                          conflicts=["notes disagree on transfers"])

    def responder(kw):
        return fake_response(bad) if kw["output_format"] is vf.VerifyOutput else fake_response(out())
    res = vf.verify_and_revise(make_draft(), FACTS, CLS, LETTER, RET, client=FakeClient(responder), max_rounds=1)
    assert not res.verification.passed and res.rounds == 1
    flags = res.draft.draft.flags
    assert any(f.startswith("verifier: unresolved claim 2") for f in flags)
    assert any(f.startswith("verifier conflict:") for f in flags)


def test_plant_errors_marks_changed_claims():
    case = json.loads((REPO / "data" / "cases" / "snf-001" / "case.json").read_text(encoding="utf-8"))
    d = make_draft(out(paragraphs=out().paragraphs + [
        dm.DraftParagraph(role="rule", claims=[dm.DraftClaim(text="Rule two applies.", cite=["R1"])]),
        dm.DraftParagraph(role="evidence", claims=[dm.DraftClaim(text="Transfers need help.", cite=["N1"])])])).draft
    rule2 = SourcePassage(id="kb::422.584(c)", source="kb", citation="42 CFR 422.584(c)", page_start=1, page_end=1, text="t")
    d.passages[rule2.id] = rule2
    changed, planted = pe.plant(d, case, random.Random(1))
    kinds = set(planted.values())
    assert {"number_change", "fabricated_fact", "wrong_citation"} <= kinds
    for i, k in planted.items():
        assert changed.claims[i - 1].text != d.claims[i - 1].text or changed.claims[i - 1].passage_ids != d.claims[i - 1].passage_ids


def test_trap_claims_built_from_case_evidence():
    case = json.loads((REPO / "data" / "cases" / "snf-026" / "case.json").read_text(encoding="utf-8"))
    d = make_draft().draft
    d.passages["letter:1"] = d.passages["letter:1"].model_copy(update={"text": "member is ambulating 300 feet independently."})
    tc = pe.trap_claim(d, case["expected"]["traps"][0])
    assert tc is not None and tc.passage_ids == ["letter:1"] and "300 feet" in tc.text
