import csv
import json
import sys
from datetime import date
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "evals"))

import run_evals as ev  # noqa: E402
from app.llm import LLMError  # noqa: E402
from fake_llm import FakeClient, fake_response, perfect_facts  # noqa: E402

CASES = REPO_ROOT / "data" / "cases"
CASE_FILES = {p.name: json.loads((p / "case.json").read_text(encoding="utf-8"))
              for p in CASES.iterdir() if (p / "case.json").exists()}


def responder(mutate=None):
    """Answer each request with the expected facts of the case whose claim number is in the prompt."""
    def answer(kw):
        prompt = kw["messages"][0]["content"]
        case = next(c for c in CASE_FILES.values() if c["expected"]["facts"]["claim_number"] in prompt)
        facts = perfect_facts(case)
        if mutate:
            facts = mutate(case["case_id"], facts)
        return fake_response(facts, input_tokens=2000, output_tokens=400)
    return answer


def run(case_ids, mutate=None, tmp=None):
    return ev.run_extract_eval([CASES / c for c in case_ids], ["text"], FakeClient(responder(mutate)),
                               "claude-haiku-5-5", "low", out_dir=tmp, log=lambda m: None)


def test_score_facts_normalizes_and_handles_null_dates():
    expected = {"plan": "Fake Plan HMO", "claim_number": "C-1", "decision_date": "2026-10-06",
                "request_date": "2026-10-05", "diagnosis_codes": ["S72.142A", "I10"]}
    got = {"plan": "fake  plan hmo", "claim_number": "C-1", "decision_date": "2026-10-06",
           "request_date": "2026-10-05", "admission_date": None, "diagnosis_codes": ["I10", "S72. 142A"]}
    scores = ev.score_facts(expected, got)
    assert all(scores.values())
    assert "admission_date" in scores  # unlabeled payment dates must be null
    assert "member_id" not in scores  # other unlabeled fields aren't scored
    assert ev.score_facts(expected, {**got, "admission_date": "2026-10-01"})["admission_date"] is False


def test_perfect_run_passes_all_bars(tmp_path):
    summary = run(["snf-001", "snf-005", "snf-010"], tmp=tmp_path)
    assert summary["paperwork_pass_rate"] == 1.0 and summary["field_accuracy"] == 1.0
    assert summary["calls"] == 3 and summary["errors"] == 0
    assert summary["cost_usd"] == pytest.approx(3 * (2000 * 0.10 + 400 * 0.50) / 1e6)
    assert summary["per_field"]["facility_npi"] == "1/1"  # only snf-010 labels it
    rows = [json.loads(line) for line in (tmp_path / "results.jsonl").read_text().splitlines()]
    assert len(rows) == 3 and json.loads((tmp_path / "summary.json").read_text())["calls"] == 3


def test_wrong_paperwork_field_fails_the_case():
    def wrong_deadline(cid, facts):
        return facts.model_copy(update={"appeal_deadline": date(2026, 12, 1)}) if cid == "snf-001" else facts
    rows = []
    summary = ev.run_extract_eval([CASES / "snf-001", CASES / "snf-002"], ["text"], FakeClient(responder(wrong_deadline)),
                                  "claude-haiku-5-5", "low", log=rows.append)
    assert summary["paperwork_pass_rate"] == 0.5
    assert summary["per_field"]["appeal_deadline"] == "1/2"
    assert "PAPERWORK FAIL" in rows[0] and "WRONG: appeal_deadline" in rows[0]
    assert (summary["silent_errors"], summary["flagged_missing"]) == (1, 0)


def test_flagged_missing_paperwork_passes_bar_but_not_exact():
    def unreadable_deadline(cid, facts):
        return facts.model_copy(update={"appeal_deadline": None})  # extract warns "states no appeal deadline"
    rows = []
    summary = ev.run_extract_eval([CASES / "snf-001"], ["text"], FakeClient(responder(unreadable_deadline)),
                                  "claude-haiku-5-5", "low", log=rows.append)
    assert (summary["paperwork_pass_rate"], summary["paperwork_exact_rate"]) == (1.0, 0.0)
    assert (summary["silent_errors"], summary["flagged_missing"]) == (0, 1)
    assert "ok (flagged)" in rows[0] and "flagged: appeal_deadline" in rows[0]


def test_classify_misses_flagged_vs_silent():
    expected = {"appeal_deadline": "2027-01-10", "request_date": "2026-11-04", "claim_number": "C-1",
                "diagnosis_codes": ["M16.11", "Z47.1"]}
    got = {"appeal_deadline": None, "request_date": None, "claim_number": "C-1.", "diagnosis_codes": ["M16.11"]}
    scores = ev.score_facts(expected, got)
    flagged, silent = ev.classify_misses(expected, got, scores, [
        "letter states no appeal deadline; compute it", "unclear in letter: diagnosis code '247. 1'"])
    assert sorted(flagged) == ["appeal_deadline", "diagnosis_codes"]
    # request_date missing with no warning naming it, and a wrong (not missing) claim number, are silent
    assert sorted(silent) == ["claim_number", "request_date"]
    # an extra, invented code is never just "flagged"
    f2, s2 = ev.classify_misses(expected, {**got, "diagnosis_codes": ["M16.11", "Z99.9"]}, ev.score_facts(
        expected, {**got, "diagnosis_codes": ["M16.11", "Z99.9"]}), ["unclear in letter: diagnosis code"])
    assert "diagnosis_codes" in s2


def test_errors_are_recorded_with_cost():
    def boom(kw):
        return fake_response(None, stop_reason="max_tokens")
    summary = ev.run_extract_eval([CASES / "snf-001"], ["text"], FakeClient(boom), "claude-haiku-5-5", "low",
                                  log=lambda m: None)
    assert summary["errors"] == 1 and summary["paperwork_pass_rate"] == 0.0
    assert summary["cost_usd"] > 0  # the failed call was still billed


def test_cost_log_appends_with_one_header(tmp_path):
    log = tmp_path / "cost_log.csv"
    summary = run(["snf-001"])
    ev.append_cost_log(summary, log, timestamp="t1")
    ev.append_cost_log(summary, log, timestamp="t2")
    rows = list(csv.DictReader(log.open()))
    assert [r["timestamp"] for r in rows] == ["t1", "t2"]
    assert rows[0]["model"] == "claude-haiku-5-5" and rows[0]["sources"] == "text"
    assert float(rows[0]["cost_usd"]) == pytest.approx(summary["cost_usd"])


def test_cost_log_upgrades_old_header(tmp_path):
    log = tmp_path / "cost_log.csv"
    log.write_text("timestamp,step,cost_usd\nt0,extract,0.5\n", encoding="utf-8")
    ev.append_cost_log(run(["snf-001"]), log, timestamp="t1")
    rows = list(csv.DictReader(log.open()))
    assert list(rows[0].keys()) == ev.COST_COLUMNS
    assert (rows[0]["timestamp"], rows[0]["cost_usd"], rows[0]["silent_errors"]) == ("t0", "0.5", "")
    assert rows[1]["timestamp"] == "t1" and rows[1]["silent_errors"] == "0"


def test_llm_error_is_imported():
    assert issubclass(LLMError, RuntimeError)


def test_export_eval_checks_every_stored_draft(tmp_path):
    from test_export import make_draft, verification
    from app.pipeline.draft import DraftResult
    from app.pipeline.verify import VerifiedDraft

    run = tmp_path / "run"
    for cid in ["snf-901", "snf-902"]:
        vd = VerifiedDraft(draft=DraftResult(draft=make_draft(), warnings=[], call=None), verification=verification(),
                           rounds=0, history=[])
        (run / "store" / cid).mkdir(parents=True)
        (run / "store" / cid / "06_verify.json").write_text(vd.model_dump_json(), encoding="utf-8")
    bad = make_draft()
    bad.text = "No disclaimer here."
    vd = VerifiedDraft(draft=DraftResult(draft=bad, warnings=[], call=None), verification=verification(), rounds=0,
                       history=[])
    (run / "store" / "snf-902" / "06_verify.json").write_text(vd.model_dump_json(), encoding="utf-8")
    s = ev.run_export_eval(run, tmp_path / "out")
    assert s["cases"] == 2 and s["exported_ok"] == 1
    assert s["rows"][1]["problems"] == ["disclaimer missing"]
    assert not (run / "store" / "snf-901" / "export").exists()  # original run untouched
    assert ev.run_export_eval(run, tmp_path / "out2", ["snf-901"])["cases"] == 1
