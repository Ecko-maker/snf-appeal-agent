import re
from difflib import SequenceMatcher
from pathlib import Path

import pymupdf
import pytesseract
import pytest

from app.pipeline import ingest as ingest_mod
from app.pipeline.ingest import (
    IngestError,
    TesseractNotFoundError,
    UnsupportedFileTypeError,
    ingest,
)

CASE = Path(__file__).resolve().parents[1] / "data" / "cases" / "snf-001"
DENIAL_PHRASES = [
    "PA-2026-100501",
    "Sunnybrook Fictional Health Plan",
    "Marigold Testerson",
    "December 10, 2026",
    "lower level of care",
]


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def fuzzy_contains(haystack: str, needle: str, threshold: float = 0.85) -> bool:
    """True if some window of haystack is >= threshold similar to needle (tolerates OCR slips)."""
    h, n = norm(haystack), norm(needle)
    if n in h:
        return True
    size = len(n)
    for start in range(0, max(1, len(h) - size + 1)):
        if SequenceMatcher(None, h[start : start + size], n).ratio() >= threshold:
            return True
    return False


@pytest.fixture(scope="module")
def digital():
    return ingest(CASE / "denial_letter.pdf")


@pytest.fixture(scope="module")
def scan():
    return ingest(CASE / "denial_letter_scan.pdf")


# ---- born-digital PDFs ----

def test_digital_uses_text_layer(digital):
    assert digital.pages and all(p.method == "text" for p in digital.pages)
    for phrase in DENIAL_PHRASES:
        assert norm(phrase) in norm(digital.full_text), phrase


def test_page_numbers_are_1_based_and_ordered(digital):
    with pymupdf.open(CASE / "denial_letter.pdf") as d:
        assert [p.page_number for p in digital.pages] == list(range(1, d.page_count + 1))
    for p in digital.pages:
        assert f"page {p.page_number} of {len(digital.pages)}" in norm(p.text)


def test_clinical_notes_phrase_on_right_page():
    res = ingest(CASE / "clinical_notes.pdf")
    assert len(res.pages) >= 2
    hits = [p.page_number for p in res.pages if "2-person assist for transfers" in p.text]
    assert hits, "phrase not found on any page"
    assert res.source_path.endswith("clinical_notes.pdf")


def test_full_text_joins_pages(digital):
    assert digital.full_text == ingest_mod.PAGE_SEPARATOR.join(p.text for p in digital.pages)


# ---- scanned / OCR ----

def test_scan_uses_ocr(scan, digital):
    assert [p.method for p in scan.pages] == ["ocr"] * len(digital.pages)
    assert [p.page_number for p in scan.pages] == [p.page_number for p in digital.pages]
    for phrase in DENIAL_PHRASES:
        assert fuzzy_contains(scan.full_text, phrase), phrase


def test_mixed_pdf_picks_method_per_page(tmp_path):
    """Page 1 has a text layer, page 2 is an image of text: methods should differ."""
    with pymupdf.open(CASE / "denial_letter.pdf") as digital_doc, pymupdf.open(
        CASE / "denial_letter_scan.pdf"
    ) as scan_doc:
        mixed = pymupdf.open()
        mixed.insert_pdf(digital_doc, from_page=0, to_page=0)
        mixed.insert_pdf(scan_doc, from_page=1, to_page=1)
        out = tmp_path / "mixed.pdf"
        mixed.save(out)
        mixed.close()
    res = ingest(out)
    assert [(p.page_number, p.method) for p in res.pages] == [(1, "text"), (2, "ocr")]


def test_sort_orders_text_by_position(tmp_path):
    """Text written bottom-first comes out in file order by default, top-to-bottom with sort=True."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 200), "Second line, lower on the page.", fontsize=10)
    page.insert_text((72, 100), "First line, higher on the page.", fontsize=10)
    out = tmp_path / "order.pdf"
    doc.save(out)
    doc.close()
    default, ordered = ingest(out).full_text, ingest(out, sort=True).full_text
    assert default.index("Second") < default.index("First")
    assert ordered.index("First") < ordered.index("Second")


def test_near_empty_text_layer_falls_back_to_ocr(tmp_path):
    """A page whose only text is a short stamp (<= 20 chars) should be OCR'd."""
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Scanned 10/06", fontsize=10)
    out = tmp_path / "stamp.pdf"
    doc.save(out)
    doc.close()
    assert ingest(out).pages[0].method == "ocr"


def test_png_image_is_ocrd(tmp_path):
    with pymupdf.open(CASE / "denial_letter_scan.pdf") as d:
        png = tmp_path / "page1.png"
        d[0].get_pixmap(dpi=200).save(png)
    res = ingest(png)
    assert [(p.page_number, p.method) for p in res.pages] == [(1, "ocr")]
    assert fuzzy_contains(res.full_text, "PA-2026-100501")


# ---- errors ----

def test_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError, match="not found"):
        ingest(tmp_path / "nope.pdf")


def test_unsupported_type(tmp_path):
    f = tmp_path / "letter.docx"
    f.write_bytes(b"x")
    with pytest.raises(UnsupportedFileTypeError, match="Unsupported file type"):
        ingest(f)


def test_corrupt_pdf(tmp_path):
    f = tmp_path / "broken.pdf"
    f.write_bytes(b"not a pdf")
    with pytest.raises(IngestError):
        ingest(f)


def test_missing_tesseract(monkeypatch):
    monkeypatch.setattr(pytesseract.pytesseract, "tesseract_cmd", r"C:\nope\tesseract.exe")
    with pytest.raises(TesseractNotFoundError, match="TESSERACT_CMD"):
        ingest(CASE / "denial_letter_scan.pdf")


def test_missing_tesseract_not_needed_for_text_pdf(monkeypatch):
    monkeypatch.setattr(pytesseract.pytesseract, "tesseract_cmd", r"C:\nope\tesseract.exe")
    assert ingest(CASE / "denial_letter.pdf").pages[0].method == "text"
