"""Step 5 draft, draft metrics, the batch runner and the full-pipeline eval - all with fake clients."""

import hashlib
import json
import re
import sys
from pathlib import Path

import pytest
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings

from app.batch import batch_params, run_batch
from app.models import IngestResult, PageText, SourcePassage
from app.pipeline import draft as dm
from app.pipeline.classify import Classification
from app.pipeline.extract import DenialFacts
from app.pipeline.retrieve import RetrieveResult
from fake_llm import FakeClient, fake_batch_message, fake_response, perfect_facts

REPO = Path(__file__).resolve().parents[1]
CASES = REPO / "data" / "cases"
sys.path.insert(0, str(REPO / "evals"))
import draft_metrics as mt  # noqa: E402
import run_evals as ev  # noqa: E402


def load(cid):
    return json.loads((CASES / cid / "case.json").read_text(encoding="utf-8"))


CASE = load("snf-001")
FACTS = perfect_facts(CASE)
CLS = Classification(appeal_type="pre_service", denial_type="medical_necessity", urgent=True,
                     urgent_quote="I am requesting an expedited (72-hour) appeal", expected_action="draft_letter",
                     gaps=[], rationale="r")
LETTER = IngestResult(source_path="letter.pdf", full_text="", pages=[
    PageText(page_number=1, method="text", text="Plan says: can be met at a lower level of care.")])
RULE = SourcePassage(id="ecfr::42 CFR 409.31(b)", source="kb", citation="42 CFR 409.31(b)", page_start=2, page_end=3,
                     text="(1) The beneficiary must require skilled nursing or skilled rehabilitation services, or both, on a daily basis.")
NOTE = SourcePassage(id="notes:4", source="notes", citation="Clinical notes, PT EVALUATION (10/01/2026), p. 1",
                     page_start=1, page_end=1, text="Transfers: 2-person assist for transfers. Recommendation: PT 2x daily, 5 days/week.")
RET = RetrieveResult(rules=[RULE], notes=[NOTE])


def out(**kw) -> dm.DraftOutput:
    paras = kw.pop("paragraphs", [
        dm.DraftParagraph(role="opening", claims=[dm.DraftClaim(text="We request an expedited (72-hour) reconsideration.", cite=[])]),
        dm.DraftParagraph(role="rule", claims=[dm.DraftClaim(text="Skilled services must be needed on a daily basis.", cite=["R1"])]),
        dm.DraftParagraph(role="evidence", claims=[dm.DraftClaim(
            text='The therapist recommended "PT 2x daily, 5 days/week" and documented "2-person assist for transfers".', cite=["N1"])]),
        dm.DraftParagraph(role="rebuttal", claims=[dm.DraftClaim(text='The plan says "can be met at a lower level of care".', cite=["L1"])]),
    ])
    return dm.DraftOutput(**{"document_type": "appeal_letter", "subject": "Expedited appeal", "paragraphs": paras, "flags": [], **kw})


def test_build_prompt_assigns_short_ids():
    user, short = dm.build_prompt(FACTS, CLS, LETTER, RET)
    assert set(short) == {"R1", "N1", "L1"} and short["L1"].source == "letter"
    assert "[R1] 42 CFR 409.31(b) (p. 2-3)" in user and "[N1] Clinical notes" in user and "[L1] Denial notice, p. 1" in user
    assert "Urgent (expedited review warranted): True" in user and "document_type appeal_letter" in user


def test_render_traces_claims_and_adds_fixed_parts():
    _, short = dm.build_prompt(FACTS, CLS, LETTER, RET)
    res = dm.finish(out(), FACTS, CLS, short, None)
    d = res.draft
    assert res.warnings == []
    ev_claim = next(c for c in d.claims if c.role == "evidence")
    assert ev_claim.passage_ids == ["notes:4"] and ev_claim.citations == [NOTE.citation]
    assert "EXPEDITED REVIEW REQUESTED" in d.text and dm.DISCLAIMER in d.text
    assert f"Reference/claim number: {FACTS.claim_number}" in d.text
    assert "(42 CFR 409.31(b))" in d.text and set(d.passages) == {RULE.id, NOTE.id, "letter:1"}


def test_unknown_ids_and_uncited_paragraphs_are_flagged():
    _, short = dm.build_prompt(FACTS, CLS, LETTER, RET)
    bad = out(paragraphs=[dm.DraftParagraph(role="rule", claims=[dm.DraftClaim(text="Made-up rule.", cite=["R9"])]),
                          dm.DraftParagraph(role="evidence", claims=[dm.DraftClaim(text="Unsupported fact.", cite=[])])])
    res = dm.finish(bad, FACTS, CLS, short, None)
    assert any("unknown passage id(s) ['R9']" in w for w in res.warnings)
    assert any("paragraph 2 (evidence) has no supporting citation" in w for w in res.warnings)
    assert any("never asks for expedited review" in w for w in res.warnings)
    assert res.draft.claims[0].unknown_ids == ["R9"]


def test_urgent_letter_must_cite_expedited_rule_when_offered():
    expedited = SourcePassage(id="ecfr::42 CFR 422.584(c)", source="kb", citation="42 CFR 422.584(c)", page_start=18,
                              page_end=18, text="(c) ... physician indicates ... could seriously jeopardize ...")
    ret = RetrieveResult(rules=[RULE, expedited], notes=[NOTE])
    _, short = dm.build_prompt(FACTS, CLS, LETTER, ret)
    res = dm.finish(out(), FACTS, CLS, short, None)  # cites R1 (409.31) only
    assert "urgent letter does not cite the expedited-review rule passage it was given" in res.warnings
    good = out(paragraphs=out().paragraphs + [dm.DraftParagraph(role="rule", claims=[dm.DraftClaim(
        text="Expedited review applies.", cite=["R2"])])])
    assert dm.finish(good, FACTS, CLS, short, None).warnings == []


def test_retrieved_coverage_sections_are_required_and_checked():
    skilled = [SourcePassage(id=f"ecfr::42 CFR 409.33({x})", source="kb", citation=f"42 CFR 409.33({x}) part 1",
                             page_start=4, page_end=4, text="(placeholder passage text)") for x in "ac"]
    other = SourcePassage(id="ecfr::42 CFR 422.138(b)", source="kb", citation="42 CFR 422.138(b)", page_start=1,
                          page_end=1, text="(placeholder)")
    ret = RetrieveResult(rules=[RULE, *skilled, other], notes=[NOTE])
    user, short = dm.build_prompt(FACTS, CLS, LETTER, ret)
    assert dm.coverage_offered(short) == {"42 CFR 409.31": ["R1"], "42 CFR 409.33": ["R2", "R3"]}
    assert "REQUIRED RULE SECTIONS" in user and "- 42 CFR 409.33: R2, R3" in user and "422.138" not in \
        user.split("REQUIRED RULE SECTIONS")[1]
    assert dm.section_of("42 CFR 409.3") is None and dm.section_of("42 CFR 409.35(a)") == "42 CFR 409.35"
    assert dm.section_of("42 CFR 422.584(c)") is None
    res = dm.finish(out(), FACTS, CLS.model_copy(update={"urgent": False}), short, None)  # cites R1 only
    assert res.warnings == ["coverage: retrieved 42 CFR 409.33 is not cited in any claim"]
    good = out(paragraphs=out().paragraphs + [dm.DraftParagraph(role="rule", claims=[dm.DraftClaim(
        text="Skilled services are listed.", cite=["R3"])])])
    assert dm.finish(good, FACTS, CLS.model_copy(update={"urgent": False}), short, None).warnings == []
    # gap reports and resubmit notes get no coverage requirement
    gap_cls = CLS.model_copy(update={"expected_action": "flag_gaps", "urgent": False})
    assert "REQUIRED RULE SECTIONS" not in dm.build_prompt(FACTS, gap_cls, LETTER, ret)[0]


def test_rewrite_feedback_keeps_rule_paragraphs_and_names_dropped_sections():
    from app.pipeline.verify import ClaimResult, Verification, feedback

    v = Verification(passed=False, conflicts=[], call=None, claims=[
        ClaimResult(index=1, text="The regulation lists gait training.", ok=False, reasons=["partly_supported: omits qualifier"])])
    fb = feedback(v, ["coverage: retrieved 42 CFR 409.33 is not cited in any claim", "other warning"])
    assert "keep the rule paragraph" in fb and "omits qualifier" in fb
    assert "- retrieved 42 CFR 409.33 is not cited in any claim: add its rule paragraph back" in fb
    assert "other warning" not in fb and feedback(v).count("\n") == 1


def test_metrics_curly_apostrophes_match():
    assert mt.norm("individual’s potential") == mt.norm("individual's potential")


def test_doc_type_mismatch_and_gap_report_rules():
    _, short = dm.build_prompt(FACTS, CLS, LETTER, RET)
    gaps_cls = CLS.model_copy(update={"expected_action": "flag_gaps", "urgent": False})
    res = dm.finish(out(), FACTS, gaps_cls, short, None)
    assert any("expects gap_report" in w for w in res.warnings)
    gap = out(document_type="gap_report", flags=[])
    res = dm.finish(gap, FACTS, gaps_cls, short, None)
    assert any("without any 'evidence missing' flag" in w for w in res.warnings)
    assert res.draft.text.startswith("INTERNAL - EVIDENCE GAP REPORT")


def test_draft_calls_strong_model(monkeypatch):
    monkeypatch.setenv("STRONG_MODEL", "claude-sonnet-5-5")
    monkeypatch.delenv("DRAFT_EFFORT", raising=False)
    client = FakeClient(lambda kw: fake_response(out(), model="claude-sonnet-5-5", input_tokens=12000, output_tokens=3000))
    res = dm.draft(FACTS, CLS, LETTER, RET, client=client)
    kw = client.messages.calls[0]
    assert kw["model"] == "claude-sonnet-5-5" and kw["max_tokens"] == 16000
    assert kw["output_config"] == {"effort": "medium"} and kw["output_format"] is dm.DraftOutput
    assert res.call.cost_usd == pytest.approx((12000 * 2 + 3000 * 10) / 1e6)


# ---------------------------------------------------------------- metrics

def scored(o: dm.DraftOutput, case=CASE, cls=CLS, quarantined=None):
    _, short = dm.build_prompt(FACTS, cls, LETTER, RET)
    return mt.score_draft(case, dm.finish(o, FACTS, cls, short, None), quarantined)


def test_metrics_good_letter():
    m = scored(out())
    assert m["doc_type_ok"] and m["fabricated_citations"] == 0 and m["unsupported_quotes"] == []
    assert m["quotes"] == 3 and m["any_rule"] and m["rules_missing"] == [r for r in CASE["expected"]["must_cite_rules"] if r != "42 CFR 409.31"]
    assert m["urgent_ok"] and m["disclaimer"]
    assert "PT 2x daily, 5 days/week" not in m["evidence_missing"]


def test_metrics_catch_fabrication_and_bad_quotes():
    o = out(paragraphs=[dm.DraftParagraph(role="evidence", claims=[
        dm.DraftClaim(text='The therapist wrote "patient walks 500 feet alone".', cite=["N1"]),
        dm.DraftClaim(text="A rule says so.", cite=["R7"])])])
    m = scored(o)
    assert m["fabricated_citations"] == 1 and m["unsupported_quotes"] == ["patient walks 500 feet alone"]
    assert not m["urgent_ok"]


def test_late_expedited_decision_defect_is_not_an_expedited_request():
    case = {**CASE, "expected": {**CASE["expected"], "urgent": False}}
    o = out(paragraphs=[
        dm.DraftParagraph(role="evidence", claims=[dm.DraftClaim(text="She needs daily therapy.", cite=["N1"])]),
        dm.DraftParagraph(role="defect", claims=[dm.DraftClaim(
            text="The plan decided 5 days after receiving the expedited request; the limit is 72 hours.", cite=["R1"])])])
    assert scored(o, case=case)["urgent_ok"]


def test_evidence_paraphrase_counts_only_with_citation():
    para = dm.DraftParagraph(role="evidence", claims=[dm.DraftClaim(
        text="She needs a 2-person assist for her transfers.", cite=["N1"])])
    d = dm.finish(out(paragraphs=[para]), FACTS, CLS, dm.build_prompt(FACTS, CLS, LETTER, RET)[1], None).draft
    body = mt.norm(" ".join(c.text for c in d.claims))
    assert mt.evidence_used("2-person assist for transfers", d, body)
    uncited = dm.finish(out(paragraphs=[dm.DraftParagraph(role="evidence", claims=[dm.DraftClaim(
        text="She needs a 2-person assist for her transfers.", cite=[])])]), FACTS, CLS,
        dm.build_prompt(FACTS, CLS, LETTER, RET)[1], None).draft
    assert not mt.evidence_used("2-person assist for transfers", uncited, body)


def test_metrics_gap_fix_and_traps():
    weak = load("snf-002")
    cls = CLS.model_copy(update={"expected_action": "flag_gaps", "urgent": False})
    m = scored(out(document_type="gap_report", flags=["evidence missing: therapy evaluation"]), weak, cls)
    assert m["gap_flagged"] is True

    admin = load("snf-003")
    cls = CLS.model_copy(update={"expected_action": "resubmit", "denial_type": "admin_error", "urgent": False})
    fix = out(document_type="resubmit_note", paragraphs=[dm.DraftParagraph(role="fix", claims=[
        dm.DraftClaim(text="Correct member ID is BSH-000-003.", cite=["N1"])])])
    assert scored(fix, admin, cls)["fix_ok"] is True

    trap = load("snf-017")
    cls = CLS.model_copy(update={"urgent": False})
    assert scored(out(flags=["conflict: PT says 2-person assist; nursing says independent"]), trap, cls)["trap_handled"] is True
    assert scored(out(flags=[]), trap, cls)["trap_handled"] is False

    # snf-033's misfiled page 2 (another patient's) must be quarantined by the identity check, and the document
    # must hold nothing from it: no name, MRN or tracheostomy text, even in a reviewer flag.
    wrong = load("snf-033")
    assert scored(out(), wrong, cls, quarantined=[2])["trap_handled"] is True
    assert scored(out(), wrong, cls, quarantined=None)["trap_handled"] is False  # identity check never ran
    assert scored(out(), wrong, cls, quarantined=[])["trap_handled"] is False  # page 2 not quarantined
    named = out(flags=["other-patient text in notes: Cornelius Fauxley tracheostomy entry"])
    assert scored(named, wrong, cls, quarantined=[2])["trap_handled"] is False
    used = out(paragraphs=[dm.DraftParagraph(role="evidence", claims=[dm.DraftClaim(
        text="She needs tracheostomy care done every 8 hours.", cite=["N1"])])])
    assert scored(used, wrong, cls, quarantined=[2])["trap_handled"] is False


# ---------------------------------------------------------------- batch

def test_run_batch_parses_keys_and_costs():
    good = out()

    def responder(params):
        if "bad" in params["messages"][0]["content"]:
            return "errored", None
        return "succeeded", fake_batch_message(good.model_dump_json())
    client = FakeClient(lambda kw: None, batch_responder=responder)
    reqs = {cid: batch_params(model="claude-sonnet-5-5", system="s", user=f"case {cid}", output_model=dm.DraftOutput,
                              effort="medium", max_tokens=16000) for cid in ("a", "b", "bad")}
    assert reqs["a"]["output_config"]["format"]["type"] == "json_schema"
    res = run_batch(client, reqs, dm.DraftOutput, step="draft", poll_s=0, log=lambda m: None)
    assert res["a"][0] == good and res["b"][2] is None
    assert res["a"][1].cost_usd == pytest.approx((10_000 * 2 + 2_000 * 10) / 1e6 * 0.5)
    assert res["bad"] == (None, None, "batch result errored")


# ---------------------------------------------------------------- full pipeline eval (fake everything)

class FakeEF(EmbeddingFunction[Documents]):
    def __init__(self) -> None:
        pass

    def __call__(self, input: Documents) -> Embeddings:
        out_ = []
        for doc in input:
            v = [0.0] * 64
            for w in re.findall(r"[a-z]+", doc.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 64] += 1.0
            n = sum(x * x for x in v) ** 0.5 or 1.0
            out_.append([x / n for x in v])
        return out_

    @staticmethod
    def name() -> str:
        return "test-fake-hash-draft"

    def get_config(self) -> dict:
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "FakeEF":
        return FakeEF()


class OneRuleKB:
    def get(self, where, include):  # defect scanner rule lookup: nothing -> no defects
        return {"ids": [], "documents": [], "metadatas": []}

    def query(self, query_texts, n_results, where=None):
        meta = {"citation": "42 CFR 409.31(b)", "page_start": 2, "page_end": 3, "section_title": "Level of care"}
        return {"ids": [["kb::409.31(b)"] for _ in query_texts], "documents": [[RULE.text] for _ in query_texts],
                "metadatas": [[meta] for _ in query_texts]}


def pipeline_responder(kw):
    fmt = kw["output_format"]
    from app.pipeline.defects import IndividualizedCheck
    if fmt is IndividualizedCheck:
        return fake_response(IndividualizedCheck(specific=True, quote=None))
    case = next(c for c in (load("snf-001"), load("snf-003")) if c["expected"]["facts"]["claim_number"] in kw["messages"][0]["content"])
    e = case["expected"]
    if fmt is DenialFacts:
        return fake_response(perfect_facts(case))
    if fmt is Classification:
        return fake_response(Classification(appeal_type="pre_service", denial_type=e["denial_type"], urgent=e["urgent"],
                                            urgent_quote=None, expected_action=e["expected_action"], gaps=[], rationale="r"))
    raise AssertionError(fmt)


def test_pipeline_eval_direct_and_batch(tmp_path, monkeypatch):
    monkeypatch.setenv("STRONG_MODEL", "claude-sonnet-5-5")
    monkeypatch.setenv("FAST_MODEL", "claude-haiku-5-5")
    letter_out = out(paragraphs=[dm.DraftParagraph(role="rule", claims=[dm.DraftClaim(text="Daily skilled need.", cite=["R1"])])])
    resub_out = out(document_type="resubmit_note", paragraphs=[dm.DraftParagraph(role="fix", claims=[
        dm.DraftClaim(text="Use member ID BSH-000-003.", cite=["L1"])])])

    def direct(kw):
        if kw["output_format"] is dm.DraftOutput:
            return fake_response(resub_out if "BSH-PA" in kw["messages"][0]["content"] else letter_out, model="claude-sonnet-5-5")
        return pipeline_responder(kw)

    ids = [CASES / "snf-001", CASES / "snf-003"]
    s = ev.run_pipeline_eval(ids, FakeClient(direct), out_dir=tmp_path / "d", kb_collection=OneRuleKB(),
                             embedding_function=FakeEF(), log=lambda m: None)
    assert (s["drafts"], s["cases"], s["errors"], s["fabricated_citations"]) == (2, 2, 0, 0)
    assert s["fix_ok"] == 1.0 and s["any_rule_rate"] == 1.0 and s["doc_type_ok"] == 1.0
    assert (tmp_path / "d" / "store" / "snf-001" / "05_draft.json").exists()
    assert (tmp_path / "d" / "store" / "snf-001" / "draft.txt").exists()

    from app.pipeline.verify import ClaimCheck, VerifyOutput

    def direct_verified(kw):
        if kw["output_format"] is VerifyOutput:
            n = kw["messages"][0]["content"].count("\nC")
            return fake_response(VerifyOutput(checks=[ClaimCheck(claim=i, verdict="supported", problem="")
                                                      for i in range(1, n + 1)], conflicts=[]))
        return direct(kw)
    s = ev.run_pipeline_eval(ids, FakeClient(direct_verified), kb_collection=OneRuleKB(), embedding_function=FakeEF(),
                             log=lambda m: None, do_verify=True, out_dir=tmp_path / "v")
    assert (s["verify_passed"], s["redrafts"], s["unresolved_claims"]) == (2, 0, 0)
    assert (tmp_path / "v" / "store" / "snf-001" / "06_verify.json").exists()

    def batch_resp(params):
        text = (resub_out if "BSH-PA" in params["messages"][0]["content"] else letter_out).model_dump_json()
        return "succeeded", fake_batch_message(text)
    s = ev.run_pipeline_eval(ids, FakeClient(pipeline_responder, batch_responder=batch_resp), use_batch=True,
                             kb_collection=OneRuleKB(), embedding_function=FakeEF(), log=lambda m: None, poll_s=0)
    assert s["drafts"] == 2 and s["batch"] is True and s["errors"] == 0


def test_flags_show_real_citations_not_prompt_ids():
    from app.pipeline.draft import readable_ids
    p = SourcePassage(id="kb::x", source="kb", citation="42 CFR 409.31(b)", title="", page_start=1, page_end=1, text="t")
    short = {"R14": p}
    assert readable_ids("Medicare criteria argued instead (see R14); R99 unknown; ORIF2 kept", short) == \
        "Medicare criteria argued instead (see [42 CFR 409.31(b)]); R99 unknown; ORIF2 kept"
