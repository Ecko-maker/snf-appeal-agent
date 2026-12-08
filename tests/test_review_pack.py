import csv
import importlib.util
import json
from pathlib import Path

import pymupdf

from test_api import FakeRunner

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("make_review_pack", ROOT / "scripts" / "make_review_pack.py")
rp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rp)


def fake_run(tmp_path, cases):
    run = tmp_path / "runs" / "r1"
    for cid in cases:
        d = run / "store" / cid
        d.mkdir(parents=True)
        FakeRunner()(None, None, store_dir=d)
    (run / "results.jsonl").write_text("\n".join(json.dumps({"case_id": c}) for c in cases), encoding="utf-8")
    return tmp_path / "runs"


def pdf_text(path):
    with pymupdf.open(path) as doc:
        return "\n".join(p.get_text() for p in doc)


def test_pack_has_one_pdf_per_document_with_banner_letter_and_receipt(tmp_path):
    out = tmp_path / "pack"
    docs = rp.build("r1", ["snf-001", "snf-003"], out=out, runs_root=fake_run(tmp_path, ["snf-001", "snf-003"]))
    assert [d["file"] for d in docs] == ["01_snf-001_appeal_letter.pdf", "02_snf-003_appeal_letter.pdf"]
    text = pdf_text(out / docs[0]["file"])
    assert "SYNTHETIC TEST CASE" in text and "NOT approved" in text and "for rating only" in text
    assert "TRUST RECEIPT" in text.upper() and "42 CFR 409.31(b)" in text
    assert docs[1]["category"] == "admin_error" and docs[0]["need_review"] == 1


def test_a_case_can_come_from_another_run(tmp_path):
    runs = fake_run(tmp_path, ["snf-001"])
    (runs / "r2" / "store" / "snf-012").mkdir(parents=True)
    FakeRunner()(None, None, store_dir=runs / "r2" / "store" / "snf-012")
    docs = rp.build("r1", ["snf-001", "snf-012@r2"], out=tmp_path / "pack", runs_root=runs)
    assert [(d["case_id"], d["run"]) for d in docs] == [("snf-001", "r1"), ("snf-012", "r2")]
    assert docs[1]["file"] == "02_snf-012_appeal_letter.pdf"


def test_rating_form_has_all_criteria_for_every_document(tmp_path):
    out = tmp_path / "pack"
    rp.build("r1", ["snf-001", "snf-002"], out=out, runs_root=fake_run(tmp_path, ["snf-001", "snf-002"]))
    form = pdf_text(out / "rating_form.pdf")
    for label in ("Accuracy", "Citations correct", "Persuasiveness", "Ready to sign with light edits",
                  "Overall quality", "Comments: ___"):
        assert form.count(label) == 2, label
    rows = list(csv.reader(open(out / "rating_form.csv", encoding="utf-8")))
    assert rows[0] == ["reviewer", "document", "file", "accuracy", "citations", "persuasive", "ready", "overall",
                       "comments"]
    assert [r[1] for r in rows[1:]] == ["01", "02"]
    assert {"README.txt", "manifest.json"} <= {p.name for p in out.iterdir()}
