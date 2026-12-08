"""Step 1: turn a PDF or image into text, page by page.

For each PDF page we use the embedded text layer when it has meaningful text
(more than MIN_TEXT_CHARS non-space characters); otherwise we render the page at
OCR_DPI and run Tesseract. Images (.png/.jpg/.jpeg) are always OCR'd as one page.
Page numbers are 1-based and match the source file, because later citations depend on them.
"""

from __future__ import annotations

import os
from pathlib import Path

import pymupdf
import pytesseract
from dotenv import load_dotenv
from PIL import Image

from app.models import IngestResult, PageText

MIN_TEXT_CHARS = 20
OCR_DPI = 300
PDF_SUFFIXES = {".pdf"}
IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg"}
PAGE_SEPARATOR = "\n\n"


class IngestError(Exception):
    """Base class for ingest failures."""


class UnsupportedFileTypeError(IngestError, ValueError):
    pass


class TesseractNotFoundError(IngestError, RuntimeError):
    pass


def _configure_tesseract() -> None:
    """Point pytesseract at TESSERACT_CMD from the environment/.env, if set."""
    load_dotenv()
    cmd = os.getenv("TESSERACT_CMD")
    if cmd:
        pytesseract.pytesseract.tesseract_cmd = cmd


_configure_tesseract()


def _meaningful(text: str) -> bool:
    return sum(1 for c in text if not c.isspace()) > MIN_TEXT_CHARS


def _ocr(image: Image.Image) -> str:
    try:
        return pytesseract.image_to_string(image)
    except pytesseract.TesseractNotFoundError as e:
        raise TesseractNotFoundError(
            "Tesseract OCR is not installed or not found at "
            f"{pytesseract.pytesseract.tesseract_cmd!r}. Install it and set TESSERACT_CMD in .env "
            r"(e.g. C:\Program Files\Tesseract-OCR\tesseract.exe)."
        ) from e


def _ingest_pdf(path: Path, sort: bool) -> list[PageText]:
    pages: list[PageText] = []
    try:
        doc = pymupdf.open(path)
    except Exception as e:  # pymupdf raises its own FileDataError etc.
        raise IngestError(f"Could not open PDF {path}: {e}") from e
    with doc:
        for i, page in enumerate(doc, start=1):
            text = page.get_text(sort=sort)
            if _meaningful(text):
                pages.append(PageText(page_number=i, text=text.strip(), method="text"))
                continue
            pix = page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csGRAY)
            img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
            pages.append(PageText(page_number=i, text=_ocr(img).strip(), method="ocr"))
    return pages


def _ingest_image(path: Path) -> list[PageText]:
    try:
        with Image.open(path) as img:
            text = _ocr(img.convert("L"))
    except TesseractNotFoundError:
        raise
    except Exception as e:
        raise IngestError(f"Could not open image {path}: {e}") from e
    return [PageText(page_number=1, text=text.strip(), method="ocr")]


def ingest(path: str | Path, sort: bool = False) -> IngestResult:
    """Extract text from a PDF or image file, page by page.

    sort=True orders a PDF's text layer top-to-bottom by position on the page instead of the order
    stored in the file. Use it for single-column documents whose blocks are stored out of order
    (eCFR's PDF export); leave it off for multi-column layouts.
    """
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"Input file not found: {path}")
    suffix = path.suffix.lower()
    if suffix in PDF_SUFFIXES:
        pages = _ingest_pdf(path, sort)
    elif suffix in IMAGE_SUFFIXES:
        pages = _ingest_image(path)
    else:
        supported = ", ".join(sorted(PDF_SUFFIXES | IMAGE_SUFFIXES))
        raise UnsupportedFileTypeError(f"Unsupported file type {suffix!r} for {path}. Supported: {supported}")
    return IngestResult(
        source_path=str(path),
        pages=pages,
        full_text=PAGE_SEPARATOR.join(p.text for p in pages),
    )
