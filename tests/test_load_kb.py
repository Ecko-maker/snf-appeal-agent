"""Tests for app/kb.py and scripts/load_kb.py.

Unit tests use small made-up PDFs in tmp_path ("§ 999.10 Example rule" - obviously fake,
never written to data/kb/) and a fake bag-of-words embedder, so no network or model download.
Tests marked slow read the real data/kb/ (OCR, cached in chroma_db/ingest_cache/): pytest --runslow
"""

import hashlib
import json
import re
from datetime import date
from pathlib import Path

import pymupdf
import pytest
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings

from app import kb
from app.kb import KBError, Source, build_chunks, chunk_source, load_kb, load_manifest, open_collection
from app.models import IngestResult, PageText

REPO_ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 11, 16)


class FakeEF(EmbeddingFunction[Documents]):
    """Deterministic bag-of-words hash embedding: same words -> close vectors."""

    def __init__(self) -> None:
        pass

    def __call__(self, input: Documents) -> Embeddings:
        out = []
        for doc in input:
            v = [0.0] * 128
            for w in re.findall(r"[a-z]+", doc.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 128] += 1.0
            norm = sum(x * x for x in v) ** 0.5 or 1.0
            out.append([x / norm for x in v])  # unit length, like real sentence embeddings
        return out

    @staticmethod
    def name() -> str:
        return "test-fake-hash"

    def get_config(self) -> dict:
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "FakeEF":
        return FakeEF()


def make_pdf(path: Path, pages: list[str]) -> Path:
    doc = pymupdf.open()
    for text in pages:
        page = doc.new_page()
        y = 50
        for line in text.splitlines():
            page.insert_text((40, y), line, fontname="helv", fontsize=9)
            y += 12
    doc.save(path)
    doc.close()
    return path


def result(pages: list[str], method: str = "text") -> IngestResult:
    ps = [PageText(page_number=i, text=t, method=method) for i, t in enumerate(pages, start=1)]
    return IngestResult(source_path="x.pdf", pages=ps, full_text="\n\n".join(t for t in pages))


def source(file: str, title: str, downloaded_on: str = "2026-11-16", **kw) -> Source:
    return Source(file=file, title=title, url="https://example.invalid/x", downloaded_on=downloaded_on, **kw)


# Fake eCFR printout: browser header/footer noise, a TOC line, nested paragraphs, a wrapped
# lowercase cross-reference "(c) of this section", and a cross-reference to another section.
FAKE_CFR_P1 = """11/16/26, 6:09 PM eCFR :: 99 CFR Part 999 Subpart Z -- Example Rules
Table of contents: 999.10 Example rule. 999.12 Second example.
§ 999.10 Example rule.
(a) General. Fake rule text alpha about daily widgets.
(b) Specific conditions. Fake text beta, see paragraph
(c) of this section and § 999.12 of this part.
(1) Fake item one.
(i) Fake roman item that must stay in (b).
https ://w w w.ecfr.gov/current/title-99/part-999
1/2"""
FAKE_CFR_P2 = """11/16/26, 6:09 PM eCFR :: 99 CFR Part 999 Subpart Z -- Example Rules
(ii) Fake roman item two, continued on page 2.
(c) Exception. Fake text gamma.
§ 999.12 Second example.
Intro sentence for the second example with no paragraphs.
https ://w w w.ecfr.gov/current/title-99/part-999
2/2"""


# ---------------------------------------------------------------- chunkers

def test_cfr_chunker_sections_paragraphs_pages():
    chunks = chunk_source(source("ecfr_fake.pdf", "99 CFR Part 999 Subpart Z - Example"),
                          result([FAKE_CFR_P1, FAKE_CFR_P2], method="ocr"), TODAY)
    got = [(c.citation, c.page_start, c.page_end) for c in chunks]
    assert got == [
        ("99 CFR 999.10(a)", 1, 1),
        ("99 CFR 999.10(b)", 1, 2),  # (b) runs onto page 2; (i)/(ii) stay inside it
        ("99 CFR 999.10(c)", 2, 2),
        ("99 CFR 999.12", 2, 2),
    ]
    b = chunks[1]
    assert b.section == "999.10" and b.paragraph == "(b)" and b.section_title == "Example rule"
    assert b.text.startswith("[99 CFR 999.10(b)] Example rule\n(b) Specific conditions.")
    assert "Fake roman item two" in b.text and "(c) of this section" in b.text
    assert all(c.method == "ocr" for c in chunks)
    joined = "\n".join(c.text for c in chunks)
    assert "eCFR ::" not in joined and "ecfr.gov" not in joined and "\n1/2" not in joined
    assert "Table of contents" not in joined  # text before the first section is dropped


# Fake eCFR *export* layout: running header block, disclaimer, a table of contents (one heading split
# over two lines), paragraph markers alone on their line, running citation + "page N of M" at the bottom,
# and in § 999.20 a nested roman (i)/(ii) under (h) followed by a real top-level (i).
FAKE_EXPORT = [
    [
        "99 CFR Part 999 Subpart Z (up to date as of 11/13/2026)",
        "99 CFR Part 999 Subpart Z (Nov. 13, 2026)",
        "Example Rules",
        "This content is from the eCFR and is authoritative but unofficial.",
        "Title 99 - Fake Title",
        "§ 999.10 Example rule.",
        "§ 999.20",
        "Second example with many paragraphs.",
        "§ 999.10 Example rule.",
        "(a)",
        "General. Fake rule alpha about daily widgets.",
        "(b)",
        "Specific. Fake rule beta.",
        "99 CFR 999.10(b) (enhanced display) page 1 of 2",
    ],
    [
        "99 CFR Part 999 Subpart Z (up to date as of 11/13/2026)",
        "99 CFR 999.10(b)",
        "Example Rules",
        "§ 999.20 Second example with many paragraphs.",
        *[f"({c}) Fake paragraph {c}." for c in "abcdefg"],
        "(h) Fake paragraph h with items.",
        "(1) Fake item.",
        "(i) Fake roman one.",
        "(ii) Fake roman two.",
        "(i) Vacating. Fake top-level paragraph i.",
        "(j) Fake paragraph j.",
        "99 CFR 999.20 “Fake term” (enhanced display) page 2 of 2",
    ],
]


def make_shuffled_pdf(path: Path, pages: list[list[str]]) -> Path:
    """Lines placed top-to-bottom but written to the file bottom-first, like eCFR's out-of-order blocks."""
    doc = pymupdf.open()
    for lines in pages:
        page = doc.new_page()
        for k, line in reversed(list(enumerate(lines))):
            page.insert_text((40, 50 + 14 * k), line, fontname="helv", fontsize=9)
    doc.save(path)
    doc.close()
    return path


def test_ecfr_export_layout(tmp_path):
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    make_shuffled_pdf(kb_dir / "ecfr_fake.pdf", FAKE_EXPORT)
    (kb_dir / "sources.json").write_text(json.dumps([entry("ecfr_fake.pdf", "99 CFR Part 999 - Example")]))
    chunks, report = build_chunks(kb_dir, cache_dir=None, today=TODAY, log=lambda m: None)
    assert [(c.citation, c.page_start) for c in chunks] == [
        ("99 CFR 999.10(a)", 1),
        ("99 CFR 999.10(b)", 1),
        *[(f"99 CFR 999.20({c})", 2) for c in "abcdefghij"],
    ]
    by_cit = {c.citation: c.text for c in chunks}
    assert "Fake roman two" in by_cit["99 CFR 999.20(h)"]
    assert "(i) Vacating." in by_cit["99 CFR 999.20(i)"]
    assert by_cit["99 CFR 999.10(a)"].startswith("[99 CFR 999.10(a)] Example rule\n(a)\nGeneral.")
    joined = "\n".join(by_cit.values())
    for noise in ("up to date as of", "Nov. 13, 2026", "enhanced display", "page 1 of", "unofficial",
                  "Example Rules", "Title 99", "99 CFR 999.10(b)\n"):
        assert noise not in joined, noise


def test_cfr_chunker_needs_cfr_title():
    with pytest.raises(KBError, match="CFR"):
        chunk_source(source("ecfr_fake.pdf", "Some regulation"), result([FAKE_CFR_P1]), TODAY)


FAKE_MANUAL = [
    "Example Manual Chapter 9\nTable of Contents\n10 - General\n10.1 - Overview\n20 - Level of Care",
    "10 - General\n(Rev. 1)\nFake general text.\n10.1 - Overview\nFake overview text, see Pub.\n"
    "100-04, Example Claims Manual, for billing.\n20 - Level of Care\nFake level of care text.",
]


def test_manual_chunker_skips_toc_and_cross_refs():
    chunks = chunk_source(source("cms_bpm_fake.pdf", "Example Manual, Chapter 9 - Fake Services"),
                          result(FAKE_MANUAL), TODAY)
    assert [(c.citation, c.page_start) for c in chunks] == [
        ("Example Manual Ch. 9 §10", 2),
        ("Example Manual Ch. 9 §10.1", 2),
        ("Example Manual Ch. 9 §20", 2),
    ]
    assert "100-04, Example Claims Manual" in chunks[1].text


def test_citation_label():
    assert source("x.pdf", "Medicare Benefit Policy Manual, Chapter 8 - Coverage").label == "BPM Ch. 8"
    assert source("x.pdf", "HHS OIG OEI-09-24-00331 - Report").label == "HHS OIG OEI-09-24-00331"
    assert source("x.pdf", "Long Title - X", citation_label="Short").label == "Short"


def test_page_chunker_and_long_split():
    long_page = "\n".join(f"Fake sentence number {i} about widgets." for i in range(200))
    chunks = chunk_source(source("oig_fake.pdf", "Fake OIG Report - Long Title"),
                          result(["Short page one.", "   ", long_page]), TODAY)
    assert chunks[0].citation == "Fake OIG Report, p. 1"
    later = chunks[1:]
    assert len(later) > 1, "long page should be split"
    assert {c.citation for c in later} == {"Fake OIG Report, p. 3"}  # blank page 2 skipped
    assert all(len(c.text) <= kb.MAX_CHARS + 100 for c in chunks)
    ids = [c.id for c in chunks]
    assert len(ids) == len(set(ids))
    assert ids[1] == "oig_fake::Fake OIG Report, p. 3 part 1"


def test_chunker_override_in_manifest():
    s = source("random_name.pdf", "99 CFR 999.10 - Example", chunker="cfr")
    assert s.resolved_chunker() == "cfr"
    assert source("ecfr_x.pdf", "t").resolved_chunker() == "cfr"
    assert source("cms_bpm_x.pdf", "t").resolved_chunker() == "manual"
    assert source("other.pdf", "t").resolved_chunker() == "page"


def test_stale_flag():
    old = chunk_source(source("oig_fake.pdf", "Fake", downloaded_on="2025-11-15"), result(["Text."]), TODAY)
    new = chunk_source(source("oig_fake.pdf", "Fake", downloaded_on="2025-11-16"), result(["Text."]), TODAY)
    assert old[0].stale is True and new[0].stale is False


# ---------------------------------------------------------------- manifest

def write_kb(tmp_path: Path, entries: list[dict], files: dict[str, list[str]]) -> Path:
    kb_dir = tmp_path / "kb"
    kb_dir.mkdir()
    for name, pages in files.items():
        make_pdf(kb_dir / name, pages)
    (kb_dir / "sources.json").write_text(json.dumps(entries), encoding="utf-8")
    return kb_dir


def entry(file, title="Fake Source - Long", downloaded_on="2026-11-16"):
    return {"file": file, "title": title, "url": "https://example.invalid/x", "downloaded_on": downloaded_on}


def test_manifest_ok_warns_on_unlisted(tmp_path):
    kb_dir = write_kb(tmp_path, [entry("a.pdf")], {"a.pdf": ["Fake text."], "extra.pdf": ["Fake."]})
    with pytest.warns(UserWarning, match="extra.pdf"):
        sources = load_manifest(kb_dir)
    assert [s.file for s in sources] == ["a.pdf"]


@pytest.mark.parametrize(
    "entries, match",
    [
        ([entry("missing.pdf")], "file not found.*missing.pdf"),
        ([entry("a.pdf", downloaded_on="16/11/2026")], "downloaded_on"),
        ([{"file": "a.pdf", "title": "t", "downloaded_on": "2026-11-16"}], "url"),
        ([entry("a.pdf"), entry("a.pdf")], "duplicate entry for a.pdf"),
        ({"file": "a.pdf"}, "must be a list"),
    ],
)
def test_manifest_errors(tmp_path, entries, match):
    kb_dir = write_kb(tmp_path, entries, {"a.pdf": ["Fake text."]})
    with pytest.raises(KBError, match=match):
        load_manifest(kb_dir)


def test_scorecard_sources_are_never_chunked(tmp_path):
    kb_dir = write_kb(tmp_path, [entry("a.pdf"), {**entry("plan_metrics.pdf"), "use": "scorecard"}],
                      {"a.pdf": ["Fake rule text for the knowledge base."], "plan_metrics.pdf": ["Fake 97.2% approved."]})
    chunks, report = build_chunks(kb_dir, cache_dir=None, today=TODAY, log=lambda m: None)
    assert {c.source_file for c in chunks} == {"a.pdf"} and [r.file for r in report] == ["a.pdf"]


def test_manifest_missing(tmp_path):
    with pytest.raises(KBError, match="No sources.json"):
        load_manifest(tmp_path)


# ---------------------------------------------------------------- cache + chroma

def test_read_pages_uses_cache(tmp_path, monkeypatch):
    pdf = make_pdf(tmp_path / "a.pdf", ["Fake cached text with enough characters."])
    first = kb.read_pages(pdf, tmp_path / "cache")
    monkeypatch.setattr(kb, "ingest", lambda p: (_ for _ in ()).throw(AssertionError("cache not used")))
    assert kb.read_pages(pdf, tmp_path / "cache") == first


def test_load_kb_into_chroma(tmp_path):
    kb_dir = write_kb(
        tmp_path,
        [entry("ecfr_fake.pdf", "99 CFR Part 999 - Example"), entry("oig_fake.pdf", "Fake OIG Report - X", "2024-01-01")],
        {"ecfr_fake.pdf": [FAKE_CFR_P1, FAKE_CFR_P2], "oig_fake.pdf": ["Fake findings about appeal overturn rates."]},
    )
    args = dict(kb_dir=kb_dir, chroma_dir=tmp_path / "chroma", collection="test_kb",
                embedding_function=FakeEF(), cache_dir=None, today=TODAY, log=lambda m: None)
    report = load_kb(**args)
    assert [(r.file, r.chunks, r.method, r.stale) for r in report] == [
        ("ecfr_fake.pdf", 4, "text", False),
        ("oig_fake.pdf", 1, "text", True),
    ]
    col = open_collection(tmp_path / "chroma", "test_kb", FakeEF())
    assert col.count() == 5

    hit = col.query(query_texts=["fake exception gamma"], n_results=1)
    meta = hit["metadatas"][0][0]
    assert meta["citation"] == "99 CFR 999.10(c)"
    assert (meta["page_start"], meta["page_end"], meta["source_file"]) == (2, 2, "ecfr_fake.pdf")
    assert hit["ids"][0][0] == "ecfr_fake::99 CFR 999.10(c)"

    load_kb(**args)  # rebuild replaces, never duplicates
    assert open_collection(tmp_path / "chroma", "test_kb", FakeEF()).count() == 5


def test_cli_reports_bad_manifest(tmp_path, monkeypatch, capsys):
    import sys
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
    import load_kb as cli

    monkeypatch.setattr(cli, "load_kb", lambda: (_ for _ in ()).throw(KBError("sources.json problems: x")))
    assert cli.main([]) == 1
    assert "ERROR: sources.json problems" in capsys.readouterr().err


# ---------------------------------------------------------------- real data/kb (slow)

@pytest.fixture(scope="module")
def real_chunks():
    chunks, _ = build_chunks(today=TODAY, log=lambda m: None)
    return chunks


@pytest.mark.slow
def test_real_kb_has_snf_and_appeal_sections(real_chunks):
    cits = {c.citation for c in real_chunks}
    for cit in ["42 CFR 409.31(b)", "42 CFR 409.32(a)", "42 CFR 409.33(c)", "42 CFR 409.34(a)",
                "42 CFR 409.35(a)", "42 CFR 422.568(k)", "42 CFR 422.582(b)", "42 CFR 422.584(a)"]:
        assert cit in cits, f"{cit} missing"
    by_id = {c.id: c for c in real_chunks}
    exp = by_id["ecfr_42cfr422_subpartM_2026-11-16::42 CFR 422.584(a)"]
    assert (exp.page_start, exp.method) == (18, "text")
    assert "expedite a reconsideration" in exp.text
    assert "does not include requests for payment of services already furnished" in " ".join(exp.text.split())
    std = [c for c in real_chunks if c.citation == "42 CFR 422.582(b)"]
    assert any("60 calendar days" in c.text for c in std)
    assert any(c.citation.startswith("BPM Ch. 8 §30.2") for c in real_chunks)
    assert len({c.id for c in real_chunks}) == len(real_chunks)


@pytest.mark.slow
def test_real_ecfr_has_no_running_headers(real_chunks):
    for c in real_chunks:
        if c.source_file.startswith("ecfr_"):
            body = c.text.split("\n", 1)[-1]  # skip our own "[citation] title" line
            for noise in ("up to date as of", "enhanced display", "authoritative but unofficial"):
                assert noise not in body, f"{c.id}: {noise}"
            assert not re.search(r"^page \d+ of \d+", body, re.M), c.id


# Case rules vs. KB citations (CFR and BPM) are checked per case by scripts/validate_cases.py
# (tests/test_validate_cases.py::test_real_cases_pass).
