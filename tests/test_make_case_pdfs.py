"""Tests for scripts/make_case_pdfs.py.

Case content (schema, dates, evidence, urgent rule, ...) is checked by scripts/validate_cases.py,
which is tested in tests/test_validate_cases.py.
"""

import sys
from pathlib import Path

import pymupdf
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import make_case_pdfs  # noqa: E402

CASES_DIR = REPO_ROOT / "data" / "cases"
CASE_DIRS = sorted(p for p in CASES_DIR.iterdir() if (p / "case.json").exists())


@pytest.mark.parametrize("case_dir", CASE_DIRS, ids=lambda p: p.name)
def test_case_pdfs_are_committed(case_dir):
    for name in ("denial_letter.pdf", "clinical_notes.pdf", "denial_letter_scan.pdf"):
        assert (case_dir / name).exists(), f"run scripts/make_case_pdfs.py {case_dir.name}"


# ---- PDF builder ----

def test_build_case_writes_three_pdfs(tmp_path):
    case_dir = CASES_DIR / "snf-001"
    paths = make_case_pdfs.build_case(case_dir, out_dir=tmp_path)
    assert [p.name for p in paths] == ["denial_letter.pdf", "clinical_notes.pdf", "denial_letter_scan.pdf"]
    assert all(p.exists() and p.stat().st_size > 0 for p in paths)

    with pymupdf.open(paths[0]) as d:
        text = "".join(page.get_text() for page in d)
        assert "PA-2026-100501" in text
        assert "December 10, 2026" in text
        assert f"Page 1 of {d.page_count}" in d[0].get_text()

    with pymupdf.open(paths[1]) as n:
        assert n.page_count >= 2  # multi-page, so page-number citations matter
        text = " ".join(page.get_text() for page in n)
        assert "2-person assist for transfers" in text
        assert f"Page {n.page_count} of {n.page_count}" in n[-1].get_text()


def test_scan_has_no_text_layer(tmp_path):
    paths = make_case_pdfs.build_case(CASES_DIR / "snf-001", out_dir=tmp_path)
    with pymupdf.open(paths[0]) as d, pymupdf.open(paths[2]) as s:
        assert s.page_count == d.page_count
        for page in s:
            assert page.get_text().strip() == ""
            assert page.get_images()


def test_build_is_deterministic(tmp_path):
    a = make_case_pdfs.build_case(CASES_DIR / "snf-001", out_dir=tmp_path / "a")
    b = make_case_pdfs.build_case(CASES_DIR / "snf-001", out_dir=tmp_path / "b")
    for pa, pb in zip(a, b):
        assert pa.read_bytes() == pb.read_bytes(), pa.name


def test_wrap_text_fits_width():
    long = "word " * 200
    width = make_case_pdfs.PAGE_W - 2 * make_case_pdfs.MARGIN
    for line, _ in make_case_pdfs.wrap_text(long):
        assert pymupdf.get_text_length(line, fontname="helv", fontsize=make_case_pdfs.FONT_SIZE) <= width


def test_page_break_marker_starts_new_page():
    doc = make_case_pdfs.text_to_pdf("FAX COVER\nPages: 2\n<<PAGEBREAK>>\nNOTICE text", "t")
    assert doc.page_count == 2
    assert "FAX COVER" in doc[0].get_text() and "NOTICE text" in doc[1].get_text()
    assert "PAGEBREAK" not in doc[0].get_text() + doc[1].get_text()
    assert "Page 1 of 2" in doc[0].get_text()


def test_missing_case_json_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        make_case_pdfs.build_case(tmp_path)
