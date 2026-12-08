import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))

import scorecard as sc  # noqa: E402

PIPE = {"cases": 50, "verify": True, "batch": True, "fabricated_citations": 0, "quotes": 500, "unsupported_quotes": 1,
        "any_rule_rate": 1.0, "rule_coverage": 0.83, "gap_flagging": 1.0}


def run(root, name, summary, rows=()):
    d = root / name
    d.mkdir(parents=True)
    (d / "summary.json").write_text(json.dumps(summary), encoding="utf-8")
    (d / "results.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")


def full(root, **pipe):
    run(root, "20261101-000000-extract", {"cases": 50, "paperwork_pass_rate": 1.0, "silent_errors": 0,
                                          "paperwork_exact_rate": 0.96, "flagged_missing": 3, "sources": ["text"]})
    run(root, "20261101-000001-classify", {"cases": 50, "denial_type_accuracy": 0.92})
    run(root, "20261101-000002-planted", {"cases": 16, "caught": 52, "planted": 54, "catch_rate": 52 / 54,
                                          "false_alarm_rate": 0.03,
                                          "by_kind": {"number_change": "16/16", "trap_contradiction": "2/3"}})
    run(root, "20261101-000003-defects", {"cases": 4, "defect_recall": 1.0, "false_positives": 0, "labelled_defects": 7})
    run(root, "20261101-000004-pipeline", {**PIPE, **pipe}, [{"timings": {"extract": 5, "verify": 60}}])
    run(root, "20261101-000005-pipeline", {**PIPE, "cases": 3, "batch": False},
        [{"timings": {"extract": 5, "draft": 20, "verify": 40}}, {"timings": {"draft": 100, "verify": 150}}])


def by_name(bars):
    return {b["bar"].split(" (")[0]: b for b in bars}


def test_all_bars_pass_and_sources_are_named(tmp_path):
    full(tmp_path)
    bars = by_name(sc.scorecard(tmp_path))
    assert {b["status"] for b in bars.values()} == {"PASS"}
    assert bars["Planted errors caught"]["note"].startswith("trap cases 2/3")
    assert bars["Fabricated citations"]["source"] == "20261101-000004-pipeline (50 cases)"  # not the 3-case run
    t = bars["Time to draft"]
    assert t["value"] == "median 158s, max 250s" and t["source"].startswith("2 live cases")
    assert "full run without the first draft" in t["note"]
    assert "8/8 bars pass" in sc.render(list(bars.values()))


def test_failing_bars(tmp_path):
    full(tmp_path, fabricated_citations=2, gap_flagging=0.9)
    run(tmp_path, "20261101-000009-pipeline", {**PIPE, "cases": 1, "batch": False},
        [{"timings": {"draft": 200, "verify": 200}}])
    bars = by_name(sc.scorecard(tmp_path))
    assert bars["Fabricated citations"]["status"] == "FAIL"
    assert bars["Gap flagging"]["status"] == "FAIL"
    assert bars["Time to draft"]["status"] == "FAIL"  # one live case took 400s
    assert bars["Denial-type accuracy"]["status"] == "PASS"


def test_unverified_pipeline_runs_are_ignored_and_missing_data_is_reported(tmp_path):
    run(tmp_path, "20261101-000004-pipeline", {**PIPE, "verify": False})
    bars = by_name(sc.scorecard(tmp_path))
    assert bars["Fabricated citations"]["status"] == "NO DATA"
    assert bars["Denial-type accuracy"]["status"] == "NO DATA"
    assert bars["Time to draft"]["status"] == "NO DATA"


def test_batch_run_already_over_limit_fails_time_bar(tmp_path):
    full(tmp_path)
    (tmp_path / "20261101-000004-pipeline" / "results.jsonl").write_text(
        json.dumps({"timings": {"verify": 400}}) + "\n", encoding="utf-8")
    assert by_name(sc.scorecard(tmp_path))["Time to draft"]["status"] == "FAIL"
