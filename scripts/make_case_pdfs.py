"""Build test PDFs for synthetic cases from data/cases/<case_id>/case.json.

For each case it writes:
  denial_letter.pdf       born-digital, has a text layer
  clinical_notes.pdf      born-digital, has a text layer
  denial_letter_scan.pdf  image-only (rasterized, slight skew + speckle noise) to test OCR

Every page gets a "Page X of Y" footer so citations can point at page numbers.
Output is deterministic (fixed metadata, seeded noise) so rebuilding doesn't churn git.

Usage:
  python scripts/make_case_pdfs.py               # all cases
  python scripts/make_case_pdfs.py snf-001 ...   # specific cases
"""

from __future__ import annotations

import argparse
import io
import json
import random
import sys
from pathlib import Path

import pymupdf
from PIL import Image, ImageFilter

REPO_ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = REPO_ROOT / "data" / "cases"

# Layout (points; US Letter)
PAGE_W, PAGE_H = 612, 792
MARGIN = 72
FONT = "helv"
FONT_BOLD = "hebo"
FONT_SIZE = 10.5
LINE_H = 14
FOOTER_SIZE = 9

SCAN_DPI = 150          # resolution of the fake scan image
SCAN_SKEW_DEG = 0.6     # max rotation of the "scanned" page
SCAN_SPECKLES = 1500    # noise dots per page

FIXED_METADATA = {
    "producer": "appeal-agent make_case_pdfs.py",
    "creator": "appeal-agent make_case_pdfs.py",
    "creationDate": "D:20260101000000Z",
    "modDate": "D:20260101000000Z",
}

Line = tuple[str, bool]  # (text, bold)


def _is_heading(line: str) -> bool:
    s = line.strip()
    return s.startswith("===") or (len(s) > 3 and s.isupper())


def wrap_text(text: str, width: float = PAGE_W - 2 * MARGIN) -> list[Line]:
    """Word-wrap text into lines that fit the page width. Blank lines are kept."""
    out: list[Line] = []
    for para in text.split("\n"):
        bold = _is_heading(para)
        font = FONT_BOLD if bold else FONT
        if not para.strip():
            out.append(("", False))
            continue
        current = ""
        for word in para.split(" "):
            candidate = f"{current} {word}" if current else word
            if pymupdf.get_text_length(candidate, fontname=font, fontsize=FONT_SIZE) <= width:
                current = candidate
            else:
                if current:
                    out.append((current, bold))
                current = word
        out.append((current, bold))
    return out


PAGE_BREAK = "<<PAGEBREAK>>"  # a line with only this starts a new page (e.g. after a fax cover sheet)


def paginate(lines: list[Line]) -> list[list[Line]]:
    per_page = int((PAGE_H - 2 * MARGIN) // LINE_H)
    pages = [lines[i : i + per_page] for i in range(0, len(lines), per_page)]
    # Don't start a page with a blank line.
    return [p[1:] if p and not p[0][0] and i else p for i, p in enumerate(pages)] or [[]]


def text_to_pdf(text: str, title: str) -> pymupdf.Document:
    """Render plain text into a born-digital PDF with page-number footers."""
    pages = [page for section in text.split(f"\n{PAGE_BREAK}\n") for page in paginate(wrap_text(section))]
    doc = pymupdf.open()
    total = len(pages)
    for n, page_lines in enumerate(pages, start=1):
        page = doc.new_page(width=PAGE_W, height=PAGE_H)
        y = MARGIN + FONT_SIZE
        for line, bold in page_lines:
            if line:
                page.insert_text(
                    (MARGIN, y), line, fontname=FONT_BOLD if bold else FONT, fontsize=FONT_SIZE
                )
            y += LINE_H
        footer = f"Page {n} of {total}"
        fw = pymupdf.get_text_length(footer, fontname=FONT, fontsize=FOOTER_SIZE)
        page.insert_text(
            ((PAGE_W - fw) / 2, PAGE_H - MARGIN / 2), footer, fontname=FONT, fontsize=FOOTER_SIZE
        )
    doc.set_metadata({**FIXED_METADATA, "title": title})
    return doc


def _noisy_scan(img: Image.Image, rng: random.Random) -> Image.Image:
    """Make a clean page render look like a cheap office scan."""
    img = img.convert("L")
    angle = rng.uniform(-SCAN_SKEW_DEG, SCAN_SKEW_DEG)
    img = img.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=255)
    px = img.load()
    w, h = img.size
    for _ in range(SCAN_SPECKLES):
        x, y = rng.randrange(w), rng.randrange(h)
        px[x, y] = rng.choice((0, 60, 120, 200))
    return img.filter(ImageFilter.GaussianBlur(radius=0.4))


def scan_pdf(src: pymupdf.Document, title: str, seed: int) -> pymupdf.Document:
    """Rasterize each page and rebuild as an image-only PDF (no text layer)."""
    rng = random.Random(seed)
    out = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=SCAN_DPI, colorspace=pymupdf.csGRAY)
        img = Image.frombytes("L", (pix.width, pix.height), pix.samples)
        img = _noisy_scan(img, rng)
        buf = io.BytesIO()
        img.save(buf, format="PNG", optimize=True)
        new_page = out.new_page(width=page.rect.width, height=page.rect.height)
        new_page.insert_image(new_page.rect, stream=buf.getvalue())
    out.set_metadata({**FIXED_METADATA, "title": title})
    return out


def _save(doc: pymupdf.Document, path: Path) -> None:
    doc.save(path, garbage=4, deflate=True, no_new_id=True)
    doc.close()


def build_case(case_dir: Path, out_dir: Path | None = None) -> list[Path]:
    """Build the 3 PDFs for one case. Returns the written paths."""
    case_file = case_dir / "case.json"
    if not case_file.exists():
        raise FileNotFoundError(f"No case.json in {case_dir}")
    case = json.loads(case_file.read_text(encoding="utf-8"))
    case_id = case["case_id"]
    inputs = case["inputs"]
    out_dir = out_dir or case_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    denial = out_dir / "denial_letter.pdf"
    notes = out_dir / "clinical_notes.pdf"
    scan = out_dir / "denial_letter_scan.pdf"

    denial_doc = text_to_pdf(inputs["denial_letter"], f"{case_id} denial letter")
    # Seed from the case id so each case gets its own (but repeatable) noise.
    seed = sum(ord(c) for c in case_id)
    _save(scan_pdf(denial_doc, f"{case_id} denial letter (scan)", seed), scan)
    _save(denial_doc, denial)
    _save(text_to_pdf(inputs["clinical_notes"], f"{case_id} clinical notes"), notes)
    return [denial, notes, scan]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("case_ids", nargs="*", help="case ids to build (default: all)")
    args = parser.parse_args(argv)

    if args.case_ids:
        case_dirs = [CASES_DIR / cid for cid in args.case_ids]
    else:
        case_dirs = sorted(p for p in CASES_DIR.iterdir() if (p / "case.json").exists())
    if not case_dirs:
        print(f"No cases found in {CASES_DIR}", file=sys.stderr)
        return 1

    for case_dir in case_dirs:
        try:
            paths = build_case(case_dir)
        except FileNotFoundError as e:
            print(f"ERROR: {e}", file=sys.stderr)
            return 1
        print(f"{case_dir.name}: " + ", ".join(p.name for p in paths))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
