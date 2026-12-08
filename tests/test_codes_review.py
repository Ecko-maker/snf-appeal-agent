import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("codes_review", ROOT / "scripts" / "codes_review.py")
cr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cr)


def test_every_case_code_is_listed_with_a_description_from_the_case():
    text = cr.build(11, 56)
    for n in range(11, 57):
        facts = json.loads((ROOT / "data" / "cases" / f"snf-{n:03d}" / "case.json").read_text(encoding="utf-8"))["expected"]["facts"]
        for code in (facts.get("diagnosis_codes") or []) + (facts.get("procedure_codes") or []):
            row = next(l for l in text.splitlines() if l.startswith(f"snf-{n:03d}") and f" {code} " in l)
            assert "(not in letter text)" not in row


def test_description_comes_from_the_line_and_stops_at_the_next_code():
    letter = "Diagnosis: E11.621 Type 2 diabetes with foot ulcer; L97.516 Chronic ulcer of right foot\n" \
             "Procedure: 28805 Amputation, foot; transmetatarsal (performed 10/28/2026)"
    assert cr.description("E11.621", letter) == "Type 2 diabetes with foot ulcer"
    assert cr.description("28805", letter) == "Amputation, foot; transmetatarsal"
    assert cr.description("Z99.9", letter) == "(not in letter text)"


def test_review_notes_are_printed_on_their_rows():
    text = cr.build(33, 56)
    for (case, code), note in cr.NOTES.items():
        row = next(l for l in text.splitlines() if l.startswith(case) and f" {code} " in l)
        assert row.endswith(f"NOTE: {note}")
