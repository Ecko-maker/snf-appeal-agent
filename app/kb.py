"""Knowledge base: read data/kb/sources.json, chunk each source, store chunks in Chroma.

Chunkers (picked by filename prefix, or a "chunker" field in sources.json):
  cfr     ecfr_*    split by "§ NNN.NN Title" section, then by top-level paragraph (a), (b) ...
                    citation "42 CFR 409.31(b)"
  manual  cms_bpm*  split by numbered manual section ("30.2.1 - Title"), table of contents skipped
                    citation "BPM Ch. 8 §30.2.1"
  page    others    one chunk per page, citation "<short title>, p. 5"

Entries with "use": "scorecard" (plan prior-authorization metrics) are not loaded into Chroma, so drafts can
never cite them; app/plan_metrics.py reads them for the Plan Scorecard instead.

Every chunk keeps page_start/page_end (1-based PDF pages) and how its text was read
(text layer or OCR), so citations can be traced back to the source page.
Long chunks are split at line boundaries into parts that share the same citation.
Text comes from app.pipeline.ingest, cached by file hash because OCR of the eCFR printouts is slow.
"""

from __future__ import annotations

import hashlib
import json
import re
import warnings
from datetime import date
from pathlib import Path
from typing import Any, Callable, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

from app.models import IngestResult
from app.pipeline.ingest import ingest

REPO_ROOT = Path(__file__).resolve().parents[1]
KB_DIR = REPO_ROOT / "data" / "kb"
CHROMA_DIR = REPO_ROOT / "chroma_db"
CACHE_DIR = CHROMA_DIR / "ingest_cache"
COLLECTION = "appeal_kb"  # Chroma needs 3+ characters
STALE_DAYS = 365
MAX_CHARS = 2000
BATCH = 100

Chunker = Literal["cfr", "manual", "page"]
Line = tuple[int, str]  # (page_number, text)


class KBError(Exception):
    """Problem with the knowledge base sources (bad manifest, missing file...)."""


class Source(BaseModel):
    model_config = ConfigDict(extra="allow")
    file: str
    title: str
    url: str
    downloaded_on: date
    chunker: Chunker | None = None
    use: Literal["cite", "scorecard"] = "cite"

    def resolved_chunker(self) -> Chunker:
        if self.chunker:
            return self.chunker
        if self.file.startswith("ecfr_"):
            return "cfr"
        if self.file.startswith("cms_bpm"):
            return "manual"
        return "page"

    @property
    def short_title(self) -> str:
        return self.title.split(" - ")[0].strip()

    @property
    def label(self) -> str:
        """Citation prefix: optional "citation_label" in sources.json, else a shortened title
        ("Medicare Benefit Policy Manual, Chapter 8" -> "BPM Ch. 8")."""
        custom = getattr(self, "citation_label", None)
        if custom:
            return custom
        label = self.short_title.replace("Medicare Benefit Policy Manual", "BPM")
        return re.sub(r",?\s*Chapter\s+(\d+)", r" Ch. \1", label)


class Chunk(BaseModel):
    id: str
    text: str
    citation: str
    section: str = ""
    section_title: str = ""
    paragraph: str = ""
    page_start: int
    page_end: int
    method: Literal["text", "ocr", "mixed"]
    source_file: str
    source_title: str
    source_url: str
    downloaded_on: str
    stale: bool

    def metadata(self) -> dict[str, Any]:
        return self.model_dump(exclude={"id", "text"})


# ---------------------------------------------------------------- manifest

def load_manifest(kb_dir: Path = KB_DIR) -> list[Source]:
    """Read and validate sources.json. Raises KBError listing every problem found."""
    path = kb_dir / "sources.json"
    if not path.is_file():
        raise KBError(f"No sources.json in {kb_dir}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise KBError(f"sources.json is not valid JSON: {e}") from e
    if not isinstance(raw, list):
        raise KBError("sources.json must be a list of entries")

    sources: list[Source] = []
    errors: list[str] = []
    for i, entry in enumerate(raw):
        try:
            s = Source.model_validate(entry)
        except ValidationError as e:
            errors.append(f"entry {i}: {e.errors()[0]['loc']} {e.errors()[0]['msg']}")
            continue
        if not (kb_dir / s.file).is_file():
            errors.append(f"entry {i}: file not found in {kb_dir.name}/: {s.file}")
        sources.append(s)
    names = [s.file for s in sources]
    errors += [f"duplicate entry for {n}" for n in sorted({n for n in names if names.count(n) > 1})]
    if errors:
        raise KBError("sources.json problems:\n  - " + "\n  - ".join(errors))

    unlisted = sorted(p.name for p in kb_dir.glob("*.pdf") if p.name not in names)
    if unlisted:
        warnings.warn(f"PDFs in {kb_dir.name}/ not listed in sources.json (skipped): {unlisted}", UserWarning)
    return sources


def is_stale(downloaded_on: date, today: date) -> bool:
    return (today - downloaded_on).days > STALE_DAYS


# ---------------------------------------------------------------- text extraction

def read_pages(path: Path, cache_dir: Path | None = CACHE_DIR, sort: bool = False) -> IngestResult:
    """ingest() a file, caching the result by content hash (and sort flag)."""
    if cache_dir is None:
        return ingest(path, sort=sort)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
    cache = cache_dir / f"{path.stem}.{digest}{'.sorted' if sort else ''}.json"
    if cache.is_file():
        return IngestResult.model_validate_json(cache.read_text(encoding="utf-8"))
    result = ingest(path, sort=sort)
    cache_dir.mkdir(parents=True, exist_ok=True)
    cache.write_text(result.model_dump_json(), encoding="utf-8")
    return result


# Browser print headers/footers: "11/16/26, 6:09 PM eCFR :: ...", "https ://www.ecfr.gov/...", "2/6",
# and eCFR's own "page 2 of 7".
_NOISE = re.compile(
    r"^\s*(?:\d{1,2}/\d{1,2}/\d{2,4},\s*\d{1,2}:\d{2}\s*[AP]M\b.*|https?\s*:\s*/\s*/.*|\d+\s*/\s*\d+"
    r"|page\s+\d+\s+of\s+\d+)\s*$"
)
# eCFR's PDF export repeats on every page: "42 CFR Part 409 Subpart D (up to date as of 11/13/2026)",
# "42 CFR Part 409 Subpart D (Nov. 13, 2026)", running citations like
# "42 CFR 409.30(b)(1) (enhanced display) page 2 of 7", and a disclaimer line.
_ECFR_RUNNING = re.compile(
    r"^\s*(?:"
    r"\d+\s+CFR\b.*\((?:up to date as of [\d/]+|[A-Z][a-z]{2}\.?\s+\d{1,2},\s+\d{4})\)"
    r"|\d+\s+CFR\s+\d+\.\d+.*\(enhanced display\)(?:\s*page\s+\d+\s+of\s+\d+)?"
    r"|This content is from the eCFR and is authoritative but unofficial\."
    r")\s*$"
)
# Running citation at a page edge without "(enhanced display)": "42 CFR 409.30(b)(1)".
_ECFR_EDGE_CITE = re.compile(r"^\s*\d+\s+CFR\s+\d+\.\d+\b")
_TOP_LINES = 5  # page-top zone: running headers (part title, citations)
_BOTTOM_LINES = 3  # page-bottom zone: running citations


def _clean(line: str) -> str:
    return re.sub(r"\s+", " ", line).strip()


def to_lines(result: IngestResult, ecfr: bool = False) -> list[Line]:
    """Page-numbered lines with headers/footers removed and runs of spaces collapsed.
    ecfr=True also drops eCFR running headers: the part title repeated at the top of the pages
    and running citations at page edges."""
    pages = [
        (p.page_number, [c for c in map(_clean, p.text.splitlines()) if not _NOISE.match(c) and not _ECFR_RUNNING.match(c)])
        for p in result.pages
    ]
    if not ecfr:
        return [(pn, c) for pn, lines in pages for c in lines]
    # A line at the top of at least half the pages (2+) is a running header: drop it there.
    tops: dict[str, int] = {}
    for _, lines in pages:
        for c in {c for c in lines[:_TOP_LINES] if c}:
            tops[c] = tops.get(c, 0) + 1
    repeated = {c for c, n in tops.items() if n >= 2 and n * 2 >= len(pages)}
    out: list[Line] = []
    for pn, lines in pages:
        filled = [k for k, c in enumerate(lines) if c]
        top, bottom = set(filled[:_TOP_LINES]), set(filled[-_BOTTOM_LINES:])
        for k, c in enumerate(lines):
            if k in top and c in repeated:
                continue
            if (k in top or k in bottom) and _ECFR_EDGE_CITE.match(c):
                continue
            out.append((pn, c))
    return out


# ---------------------------------------------------------------- chunkers

class _Piece(BaseModel):
    """Intermediate chunk before ids/metadata are attached."""
    citation: str
    section: str = ""
    section_title: str = ""
    paragraph: str = ""
    header: str = ""
    lines: list[Line]


# Section heading: "§ 409.31 Level of care requirement." or "§ 422.584" with the title on the next line.
# Cross-references that wrap to a line start ("§ 422.101(c) of this chapter") don't match: the title
# must start with a capital letter.
_CFR_HEADING = re.compile(r"^\s*§\s*(\d{1,3})\.(\d{1,4})(?:\s+([A-Z].*?))?\s*$")
# Top-level paragraph: "(b) Timeframe..." or "(b)" alone on its line (eCFR PDF export). Wrapped
# cross-references ("(b) of this section") start lowercase and are not matched.
_CFR_PARA = re.compile(r"^\s*\(([a-z])\)(?:\s+([A-Z\"“].*))?\s*$")
_ROMAN_II = re.compile(r"^\s*\(ii\)")
_PARA_J = re.compile(r"^\s*\(j\)")


def _next_text(lines: list[Line], i: int) -> str:
    return next((t.strip() for _, t in lines[i + 1 : i + 3] if t.strip()), "")


def _cfr_headings(lines: list[Line]) -> list[tuple[int, str, str]]:
    heads = []
    for i, (_, line) in enumerate(lines):
        m = _CFR_HEADING.match(line)
        if not m:
            continue
        title = m[3] or _next_text(lines, i)
        if not re.match(r"[A-Z]", title):
            continue
        heads.append((i, f"{m[1]}.{m[2]}", title.rstrip(".")))
    return heads


def _is_para_marker(lines: list[Line], j: int, letter: str) -> bool:
    m = _CFR_PARA.match(lines[j][1])
    if not m or m[1] != letter:
        return False
    if not m[2] and not re.match(r"[A-Z\"“]", _next_text(lines, j)):
        return False  # "(b)" alone followed by lowercase text is a wrapped cross-reference
    if letter == "i":  # (i) after (h), or roman (i) nested deeper? Roman is followed by (ii) before (j).
        for _, t in lines[j + 1 :]:
            if _ROMAN_II.match(t):
                return False
            if _PARA_J.match(t):
                break
    return True


def chunk_cfr(lines: list[Line], cfr_title: str) -> list[_Piece]:
    heads = _cfr_headings(lines)
    if not heads:
        return []
    # A table of contents lists every section first; the body starts where the first number repeats.
    # Text before the first body heading (title page, TOC, authority) is dropped.
    repeat = [h for h in heads[1:] if h[1] == heads[0][1]]
    start = repeat[0][0] if repeat else heads[0][0]
    body: list[tuple[int, str, str]] = []
    last: tuple[int, ...] = ()
    for i, num, title in heads:
        key = tuple(int(x) for x in num.split("."))
        if i >= start and key > last:
            body.append((i, num, title))
            last = key
    bounds = [h[0] for h in body] + [len(lines)]

    pieces: list[_Piece] = []
    for (i, num, title), end in zip(body, bounds[1:]):
        sec_lines = lines[i:end]
        base = f"{cfr_title} CFR {num}"
        groups: list[tuple[str, list[Line]]] = [("", [])]
        expected = "a"
        for j, (pn, line) in enumerate(sec_lines):
            if _is_para_marker(sec_lines, j, expected):
                groups.append((f"({expected})", []))
                expected = chr(ord(expected) + 1)
            groups[-1][1].append((pn, line))
        intro = groups[0][1]
        rest = [t for _, t in intro[1:] if t.strip() and t.strip().rstrip(".") != title]
        if len(groups) > 1 and not rest:
            groups = groups[1:]  # intro is just the heading; it goes in each chunk's header
        for para, glines in groups:
            pieces.append(_Piece(
                citation=base + para, section=num, section_title=title, paragraph=para,
                header=f"[{base}{para}] {title}", lines=glines,
            ))
    return pieces


# "30.2.1 - Skilled Services Defined". Spaces around the dash are required so wrapped
# cross-references like "100-04, Medicare Claims Processing Manual" are not taken as headings.
_MANUAL_HEADING = re.compile(r"^\s*(\d{2,3}(?:\.\d+)*)\s+[-–—]\s+(\S.*?)\s*$")


def chunk_manual(lines: list[Line], label: str) -> list[_Piece]:
    heads = [i for i, (_, t) in enumerate(lines) if _MANUAL_HEADING.match(t)]
    if not heads:
        return chunk_pages(lines, label)
    # The table of contents lists every heading first; the body starts where the first number repeats.
    first = _MANUAL_HEADING.match(lines[heads[0]][1])[1]
    body = [i for i in heads[1:] if _MANUAL_HEADING.match(lines[i][1])[1] == first]
    start = body[0] if body else heads[0]
    bounds = [h for h in heads if h >= start] + [len(lines)]
    pieces: list[_Piece] = []
    for a, b in zip(bounds, bounds[1:]):
        m = _MANUAL_HEADING.match(lines[a][1])
        pieces.append(_Piece(
            citation=f"{label} §{m[1]}", section=m[1], section_title=m[2],
            header=f"[{label} §{m[1]}] {m[2]}", lines=lines[a:b],
        ))
    return pieces


def chunk_pages(lines: list[Line], label: str) -> list[_Piece]:
    by_page: dict[int, list[Line]] = {}
    for pn, t in lines:
        by_page.setdefault(pn, []).append((pn, t))
    return [
        _Piece(citation=f"{label}, p. {pn}", header=f"[{label}, p. {pn}]", lines=pl)
        for pn, pl in by_page.items()
        if any(t.strip() for _, t in pl)
    ]


def _split_long(lines: list[Line], max_chars: int) -> list[list[Line]]:
    parts: list[list[Line]] = [[]]
    size = 0
    for pn, t in lines:
        if parts[-1] and size + len(t) + 1 > max_chars:
            parts.append([])
            size = 0
        parts[-1].append((pn, t))
        size += len(t) + 1
    return parts


def chunk_source(source: Source, result: IngestResult, today: date, max_chars: int = MAX_CHARS) -> list[Chunk]:
    kind = source.resolved_chunker()
    lines = to_lines(result, ecfr=kind == "cfr")
    if kind == "cfr":
        m = re.match(r"\s*(\d+)\s*CFR", source.title)
        if not m:
            raise KBError(f"{source.file}: cfr chunker needs a title starting with '<title> CFR'")
        pieces = chunk_cfr(lines, m[1])
    elif kind == "manual":
        pieces = chunk_manual(lines, source.label)
    else:
        pieces = chunk_pages(lines, source.label)

    methods = {p.page_number: p.method for p in result.pages}
    stem = Path(source.file).stem
    stale = is_stale(source.downloaded_on, today)
    chunks: list[Chunk] = []
    seen: dict[str, int] = {}
    for piece in pieces:
        parts = [p for p in _split_long(piece.lines, max_chars) if any(t.strip() for _, t in p)]
        for n, part in enumerate(parts, start=1):
            key = piece.citation + (f" part {n}" if len(parts) > 1 else "")
            seen[key] = seen.get(key, 0) + 1
            cid = f"{stem}::{key}" + (f" #{seen[key]}" if seen[key] > 1 else "")
            pages = sorted({pn for pn, _ in part})
            used = {methods.get(pn, "text") for pn in pages}
            body = re.sub(r"\n{3,}", "\n\n", "\n".join(t for _, t in part)).strip()
            chunks.append(Chunk(
                id=cid,
                text=f"{piece.header}\n{body}" if piece.header else body,
                citation=piece.citation, section=piece.section, section_title=piece.section_title,
                paragraph=piece.paragraph, page_start=pages[0], page_end=pages[-1],
                method=used.pop() if len(used) == 1 else "mixed",
                source_file=source.file, source_title=source.title, source_url=source.url,
                downloaded_on=source.downloaded_on.isoformat(), stale=stale,
            ))
    return chunks


# ---------------------------------------------------------------- build + store

class SourceReport(BaseModel):
    file: str
    chunks: int
    method: str
    stale: bool
    downloaded_on: str


def build_chunks(
    kb_dir: Path = KB_DIR,
    cache_dir: Path | None = CACHE_DIR,
    today: date | None = None,
    log: Callable[[str], None] = print,
) -> tuple[list[Chunk], list[SourceReport]]:
    today = today or date.today()
    chunks: list[Chunk] = []
    report: list[SourceReport] = []
    for source in load_manifest(kb_dir):
        if source.use == "scorecard":
            log(f"skipping {source.file} (plan metrics for the scorecard, not a citable rule)")
            continue
        log(f"reading {source.file} ...")
        # eCFR PDFs store text blocks out of order; sort them by position on the page.
        result = read_pages(kb_dir / source.file, cache_dir, sort=source.resolved_chunker() == "cfr")
        sc = chunk_source(source, result, today)
        if not sc:
            raise KBError(f"{source.file}: no text found, nothing to load")
        methods = {p.method for p in result.pages}
        report.append(SourceReport(
            file=source.file, chunks=len(sc), method=methods.pop() if len(methods) == 1 else "mixed",
            stale=sc[0].stale, downloaded_on=source.downloaded_on.isoformat(),
        ))
        chunks += sc
    return chunks, report


def load_kb(
    kb_dir: Path = KB_DIR,
    chroma_dir: Path = CHROMA_DIR,
    collection: str = COLLECTION,
    embedding_function: Any = None,
    cache_dir: Path | None = CACHE_DIR,
    today: date | None = None,
    log: Callable[[str], None] = print,
) -> list[SourceReport]:
    """Rebuild the Chroma collection from scratch. embedding_function=None uses Chroma's default."""
    import chromadb

    chunks, report = build_chunks(kb_dir, cache_dir, today, log)
    client = chromadb.PersistentClient(path=str(chroma_dir))
    try:
        client.delete_collection(collection)
    except Exception:  # not there yet; chroma's error type differs between versions
        pass
    kwargs = {"embedding_function": embedding_function} if embedding_function is not None else {}
    col = client.create_collection(collection, **kwargs)
    for i in range(0, len(chunks), BATCH):
        batch = chunks[i : i + BATCH]
        col.add(ids=[c.id for c in batch], documents=[c.text for c in batch], metadatas=[c.metadata() for c in batch])
    return report


def open_collection(chroma_dir: Path = CHROMA_DIR, collection: str = COLLECTION, embedding_function: Any = None):
    import chromadb

    client = chromadb.PersistentClient(path=str(chroma_dir))
    kwargs = {"embedding_function": embedding_function} if embedding_function is not None else {}
    return client.get_collection(collection, **kwargs)
