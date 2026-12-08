import hashlib
import re
import sys
from pathlib import Path

import pytest
from chromadb.api.types import Documents, EmbeddingFunction, Embeddings

from app.models import IngestResult, PageText, SourcePassage
from app.pipeline import retrieve as rv

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "evals"))
import run_evals as ev  # noqa: E402


class FakeEF(EmbeddingFunction[Documents]):
    def __init__(self) -> None:
        pass

    def __call__(self, input: Documents) -> Embeddings:
        out = []
        for doc in input:
            v = [0.0] * 128
            for w in re.findall(r"[a-z]+", doc.lower()):
                v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 128] += 1.0
            n = sum(x * x for x in v) ** 0.5 or 1.0
            out.append([x / n for x in v])
        return out

    @staticmethod
    def name() -> str:
        return "test-fake-hash-retrieve"

    def get_config(self) -> dict:
        return {}

    @staticmethod
    def build_from_config(config: dict) -> "FakeEF":
        return FakeEF()


class FakeKB:
    """Stands in for the Chroma KB collection: answers anchor queries by section, semantic queries
    with a fixed list. Records every call."""

    def __init__(self, semantic: list[tuple[str, str]]):
        self.semantic = semantic  # (id, citation)
        self.calls: list[dict] = []

    def query(self, query_texts, n_results, where=None):
        self.calls.append({"query_texts": query_texts, "n_results": n_results, "where": where})
        if where:
            section = where["$and"][0]["section"]
            hits = [(f"kb::{section}({c})", f"42 CFR {section}({c})") for c in "ab"][:n_results]
            return {"ids": [[h[0] for h in hits]], "documents": [[f"text {h[1]}" for h in hits]],
                    "metadatas": [[{"citation": h[1], "page_start": 1, "page_end": 1, "section_title": "t"} for h in hits]]}
        per = [self.semantic[:n_results] for _ in query_texts]
        return {"ids": [[i for i, _ in p] for p in per], "documents": [[f"text {c}" for _, c in p] for p in per],
                "metadatas": [[{"citation": c, "page_start": 2, "page_end": 3} for _, c in p] for p in per]}


NOTES = IngestResult(source_path="notes.pdf", full_text="", pages=[
    PageText(page_number=1, method="text", text="CLINIC (synthetic)\nPatient: Fake\n\n=== HISTORY AND PHYSICAL - 11/01/2026 ===\n"
             "Lives alone with 14 steps.\n\n=== PHYSICAL THERAPY EVALUATION - 11/02/2026 ===\nTransfers: 2-person assist.\n"
             "Recommendation: PT 5 days/week."),
    PageText(page_number=2, method="text", text="continues on page 2: gait 10 feet.\n\n=== PHYSICIAN NOTE - 11/03/2026 ===\n"
             "I am requesting an expedited appeal.\n\nTHIS IS A SYNTHETIC DOCUMENT FOR SOFTWARE TESTING."),
])


def test_note_passages_split_by_header_with_pages():
    ps = rv.note_passages(NOTES)
    assert [p.title for p in ps] == ["Header", "HISTORY AND PHYSICAL (11/01/2026)",
                                     "PHYSICAL THERAPY EVALUATION (11/02/2026)", "PHYSICIAN NOTE (11/03/2026)"]
    pt = ps[2]
    assert (pt.page_start, pt.page_end) == (1, 2) and "gait 10 feet" in pt.text
    assert pt.citation == "Clinical notes, PHYSICAL THERAPY EVALUATION (11/02/2026), p. 1-2"
    assert [p.id for p in ps] == ["notes:1", "notes:2", "notes:3", "notes:4"]
    assert all("SYNTHETIC DOCUMENT" not in p.text for p in ps)


def test_page_footer_inside_a_note_is_removed():
    ing = IngestResult(source_path="n.pdf", full_text="", pages=[
        PageText(page_number=1, method="text", text="=== PHYSICIAN NOTE - 11/03/2026 ===\nHis wife cannot assist with\nPage 1 of 2"),
        PageText(page_number=2, method="text", text="transfers and his bedroom is upstairs.\nPage 2 of 2")])
    (p,) = rv.note_passages(ing)
    assert "Page 1 of 2" not in p.text and (p.page_start, p.page_end) == (1, 2)
    assert "cannot assist with transfers" in " ".join(p.text.split())


def test_note_passages_without_headers_use_paragraphs_and_split_long():
    long = "\n".join(f"line {i} " + "x" * 90 for i in range(40))
    ing = IngestResult(source_path="n.pdf", full_text="", pages=[
        PageText(page_number=1, method="ocr", text=f"First paragraph.\n\nSecond paragraph.\n\n{long}")])
    ps = rv.note_passages(ing)
    assert ps[0].text == "First paragraph." and ps[1].text == "Second paragraph."
    assert len(ps) > 3 and all(len(p.text) <= rv.MAX_NOTE_CHARS + 100 for p in ps)


def test_retrieve_rules_anchors_by_denial_type_and_urgent():
    kb = FakeKB(semantic=[("bpm::30.7", "BPM Ch. 8 §30.7"), ("kb::409.31(a)", "42 CFR 409.31(a)")])
    rules = rv.retrieve_rules(kb, "medical_necessity", "needs can be met at home with home health", urgent=True)
    cits = [p.citation for p in rules]
    for sec in rv.ANCHORS["medical_necessity"] + rv.URGENT_ANCHORS:
        assert f"42 CFR {sec}(a)" in cits
    assert "BPM Ch. 8 §30.7" in cits
    assert len(cits) == len(set(p.id for p in rules))  # no duplicates
    assert [p.rank for p in rules] == list(range(1, len(rules) + 1))
    semantic = [c for c in kb.calls if c["where"] is None][0]["query_texts"]
    assert any("practical matter" in q for q in semantic)  # 'home health' trigger added a query

    kb2 = FakeKB(semantic=[])
    rv.retrieve_rules(kb2, "missing_auth", "no prior authorization on file", urgent=False)
    anchored = [c["where"]["$and"][0]["section"] for c in kb2.calls if c["where"]]
    assert anchored == rv.ANCHORS["missing_auth"]
    assert rv.retrieve_rules(FakeKB(semantic=[]), "admin_error", "wrong ID", urgent=False) == []


def test_maintenance_trigger():
    kb = FakeKB(semantic=[])
    rv.retrieve_rules(kb, "medical_necessity", "member has plateaued, no potential for improvement", urgent=False)
    semantic = [c for c in kb.calls if c["where"] is None][0]["query_texts"]
    assert any("maintenance program" in q for q in semantic)


def test_retrieve_notes_keeps_all_within_budget_else_top_k():
    ef = FakeEF()
    all_notes = rv.retrieve_notes(NOTES, "home health is enough", urgent=True, embedding_function=ef)
    assert {p.id for p in all_notes} == {p.id for p in rv.note_passages(NOTES)}
    assert [p.rank for p in all_notes] == list(range(1, len(all_notes) + 1))
    cut = rv.retrieve_notes(NOTES, "home health is enough", urgent=True, embedding_function=ef, max_notes=2, char_budget=10)
    assert len(cut) == 2


def test_hits():
    ps = [SourcePassage(id="k", source="kb", citation="42 CFR 409.31(b)", page_start=1, page_end=1, text="x"),
          SourcePassage(id="n", source="notes", citation="c", page_start=1, page_end=1, text="PT  5 days/week here")]
    assert rv.rule_hit("42 CFR 409.31", ps) and not rv.rule_hit("42 CFR 409.3", ps)
    assert rv.evidence_hit("pt 5 days/week", ps) and not rv.evidence_hit("42 CFR", ps)


def test_retrieve_eval_scores_recall(tmp_path):
    cases = REPO / "data" / "cases"
    kb = FakeKB(semantic=[("bpm::30.4.1.2", "BPM Ch. 8 §30.4.1.2")])
    summary = ev.run_retrieve_eval([cases / "snf-008", cases / "snf-003"], collection=kb, embedding_function=FakeEF(),
                                   out_dir=tmp_path, log=lambda m: None)
    assert summary["cases"] == 1  # snf-003 (admin) has nothing to retrieve
    assert summary["rule_recall"] == 1.0 and summary["evidence_recall"] == 1.0
    assert summary["cost_usd"] == 0.0 and (tmp_path / "summary.json").exists()
