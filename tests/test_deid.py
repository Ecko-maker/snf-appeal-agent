from pathlib import Path

import fitz  # PyMuPDF
import pytest

from app import deid
from app.cases import CaseError, CaseStore

ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "data" / "cases" / "snf-001"

REAL_LOOKING = ("RIVERSIDE GENERAL HOSPITAL\nPROGRESS NOTE 11/02/2026\n"
                "Patient: John Carter    MRN: 00482913    DOB: 03/14/1948\n"
                "Member ID: XQH448812201\nAssessment: walking 40 feet with a walker, moderate assist.")


def pdf_bytes(text: str) -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(fitz.Rect(50, 50, 550, 800), text, fontsize=10)
    data = doc.tobytes()
    doc.close()
    return data


@pytest.mark.parametrize("line, kind", [
    ("Patient: Mary O'Neil", "patient name"),
    ("Member name: Robert J. Smith", "patient name"),
    ("Member ID: ABC123456", "member ID"),
    ("Medicare # 1EG4TE5MK73", "member ID"),
    ("DOB: 4/5/1950", "date of birth"),
    ("Date of birth: March 3, 1944", "date of birth"),
    ("MRN 7781234", "MRN"),
    ("Medical record number: A-99812", "MRN"),
    ("SSN 123-45-6789", "SSN"),
])
def test_each_identifier_kind_is_found(line, kind):
    assert kind in deid.identifiers(line)


def test_plain_clinical_text_has_no_identifiers():
    assert deid.identifiers("PT 5x/week. Transfers moderate assist. Plan: SNF admission on 11/04/2026.") == []


def test_synthetic_marker_must_be_explicit():
    assert deid.problem(REAL_LOOKING) == ["patient name", "member ID", "date of birth", "MRN"]
    assert deid.problem(REAL_LOOKING + "\nTHIS IS A SYNTHETIC DOCUMENT FOR SOFTWARE TESTING.") == []
    assert deid.problem(REAL_LOOKING.replace("03/14/1948", "03/14/1948 (synthetic)")) == []
    # the ordinary lower-case word is not a marker
    assert deid.problem(REAL_LOOKING + "\nRepair used a synthetic graft.") != []


def test_store_refuses_real_looking_pdf_without_storing_or_echoing_values(tmp_path):
    store = CaseStore(tmp_path)
    notes = ("clinical_notes.pdf", (CASE / "clinical_notes.pdf").read_bytes())
    with pytest.raises(CaseError) as e:
        store.create(("denial_letter.pdf", pdf_bytes(REAL_LOOKING)), notes, True)
    msg = str(e.value)
    assert msg.startswith("denial_letter: looks like a real patient record")
    assert "patient name" in msg and "MRN" in msg and "date of birth" in msg
    assert "John" not in msg and "00482913" not in msg and "1948" not in msg
    assert not tmp_path.exists() or not any(tmp_path.iterdir())  # nothing stored


def test_store_accepts_the_same_pdf_when_marked_synthetic(tmp_path):
    store = CaseStore(tmp_path)
    marked = pdf_bytes(REAL_LOOKING + "\nTHIS IS A SYNTHETIC DOCUMENT. ALL NAMES ARE FICTIONAL.")
    cid = store.create(("denial_letter.pdf", marked), ("clinical_notes.pdf", (CASE / "clinical_notes.pdf").read_bytes()),
                       True)
    assert store.meta(cid)["status"] == "uploaded"


def test_checkbox_is_still_required_even_for_marked_files(tmp_path):
    with pytest.raises(CaseError, match="Only synthetic test documents"):
        CaseStore(tmp_path).create(("l.pdf", (CASE / "denial_letter.pdf").read_bytes()),
                                   ("n.pdf", (CASE / "clinical_notes.pdf").read_bytes()), False)


def test_unreadable_file_is_refused_and_its_temporary_copy_deleted(tmp_path, monkeypatch):
    import tempfile
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    with pytest.raises(CaseError, match="clinical_notes: could not be read"):
        CaseStore(tmp_path / "store").create(("l.pdf", (CASE / "denial_letter.pdf").read_bytes()),
                                             ("n.pdf", b"%PDF-1"), True)
    assert list((tmp_path / "tmp").iterdir()) == []


def test_every_committed_case_pdf_passes_the_gate():
    texts = {}
    for f in sorted((ROOT / "data" / "cases").glob("*/*.pdf")):
        if f.name.endswith("_scan.pdf"):
            continue  # same text as the born-digital letter; OCR is covered by the ingest tests
        texts[f"{f.parent.name}/{f.name}"] = deid.read_text(f.name, f.read_bytes())
    blocked = {k: deid.problem(t) for k, t in texts.items() if deid.problem(t)}
    cases = len(list((ROOT / "data" / "cases").glob("*/case.json")))
    assert cases >= 55 and len(texts) == 2 * cases and blocked == {}  # letter + notes for every case
