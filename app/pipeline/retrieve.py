"""Step 4: find the rules and the clinical-note passages an appeal needs (no LLM; local embeddings).

Rules (from the Chroma KB built by scripts/load_kb.py):
  1. Anchored sections per denial type: the rules that always apply (e.g. 42 CFR 409.31-409.35 and
     422.101 for a medical-necessity SNF denial, plus 422.584 when the appeal is urgent). For each
     anchor section the chunks that best match the denial reason are returned.
  2. Semantic search on the plan's stated denial reason, plus trigger queries for common denial
     arguments (e.g. "plateau / no potential for improvement" -> maintenance therapy guidance).

Clinical notes: split into one passage per note (header "=== TITLE - MM/DD/YYYY ===") or per
paragraph when there are no headers, with page numbers kept (a passage never spans a page the identity check
removed); embedded in a temporary in-memory
collection and searched with the denial reason and standard skilled-need queries.

Every passage keeps its id and page range so later steps can cite it.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from pydantic import BaseModel

from app.models import IngestResult, SourcePassage

# Sections that always apply, by denial type. Section numbers refer to the KB's own chunk metadata.
ANCHORS: dict[str, list[str]] = {
    "medical_necessity": ["409.31", "409.32", "409.33", "409.34", "409.35", "422.101"],
    "missing_auth": ["409.31", "409.33", "422.138"],
    "admin_error": [],
}
URGENT_ANCHORS = ["422.584"]
PER_ANCHOR = 3  # chunks per anchor section
# What we need from each anchor section, used as its search query (so the right paragraph of a long
# section is found, not just any paragraph that resembles the denial reason). These are search
# descriptions, not rule text.
ANCHOR_QUERIES: dict[str, str] = {
    "409.31": "level of care requirement: skilled services needed on a daily basis, practical matter inpatient SNF",
    "409.32": "criteria for skilled services; restoration potential is not the deciding factor",
    "409.33": "examples of skilled nursing and skilled rehabilitation services, observation and assessment, management of care plan",
    "409.34": "criteria for daily basis: skilled services 7 days a week or rehabilitation at least 5 days a week",
    "409.35": "practical matter determination: patient condition, availability and feasibility of alternatives",
    "422.101": "MA organization must comply with Traditional Medicare coverage rules and may not use more restrictive coverage criteria",
    "422.138": "prior authorization: approved services may not be denied later; coverage criteria",
    "422.584": "expedited reconsideration when a physician indicates the standard timeframe could seriously jeopardize life, health or ability to regain maximum function",
}

# (pattern in the denial reason, extra KB query)
RULE_TRIGGERS: list[tuple[str, str]] = [
    (r"plateau|improv|maintenance|custodial|restor|potential", "skilled therapy to establish or perform a safe and effective maintenance program to prevent or slow decline"),
    (r"home health|home infusion|outpatient|lower level|at home", "skilled services that as a practical matter can only be provided on an inpatient basis in a SNF; availability of alternatives"),
    (r"stable|daily|skilled need|not require", "skilled nursing or skilled rehabilitation services needed on a daily basis"),
    (r"authori[sz]ation|prior auth", "prior authorization requirements and coverage decisions"),
    (r"supervision|observation", "observation and assessment of the patient's condition as a skilled service"),
]
SEMANTIC_PER_QUERY = 4
MAX_RULES = 24

NOTE_QUERIES = [
    "physical therapy and occupational therapy frequency days per week",
    "transfers and walking assist level, balance, distance walked",
    "physician statement of daily skilled services in a skilled nursing facility",
    "IV antibiotics, injections, wound care, catheter, oxygen, insulin, skilled nursing need",
    "lives alone, caregiver at home, stairs, unable to manage at home",
    "swallow study, dysphagia, aspiration, diet texture, speech therapy",
    "weight bearing restrictions, precautions, operative procedure and orders",
    "medication doses, insulin, anticoagulation, lab values that need monitoring",
]
# Notes that fit this budget are all kept (ordered by relevance); longer records are cut to the top-k.
NOTES_CHAR_BUDGET = 16_000
URGENT_NOTE_QUERY = "physician requests an expedited appeal; waiting could seriously jeopardize health"
NOTES_PER_QUERY = 4
MAX_NOTES = 12
NOTE_HEADER = re.compile(r"^=== (.+?) - (\d{2}/\d{2}/\d{4})\b.*===\s*$")
MAX_NOTE_CHARS = 1500
DISCLAIMER_START = "THIS IS A SYNTHETIC DOCUMENT"  # test-data footer; never a clinical passage
# PDF page footers ("Page 1 of 2") land mid-sentence when a note crosses a page; they would break quotes.
PAGE_FOOTER = re.compile(r"^page\s+\d+\s+of\s+\d+$", re.I)


class RetrieveResult(BaseModel):
    rules: list[SourcePassage]
    notes: list[SourcePassage]

    @property
    def all(self) -> list[SourcePassage]:
        return self.rules + self.notes


# ---------------------------------------------------------------- clinical notes

def note_passages(notes: IngestResult, doc_id: str = "notes") -> list[SourcePassage]:
    """Split clinical notes into passages with page numbers. One per dated note, else per paragraph."""
    lines = [(p.page_number, line) for p in notes.pages for line in p.text.splitlines()
             if not line.strip().startswith(DISCLAIMER_START) and not PAGE_FOOTER.match(line.strip())]
    has_headers = any(NOTE_HEADER.match(line.strip()) for _, line in lines)
    blocks: list[tuple[str, list[tuple[int, str]]]] = []
    if has_headers:
        current: list[tuple[int, str]] = []
        title = "Header"
        for pn, line in lines:
            m = NOTE_HEADER.match(line.strip())
            if m:
                if current:
                    blocks.append((title, current))
                title, current = f"{m[1]} ({m[2]})", [(pn, line)]
            elif current and pn > current[-1][0] + 1:  # a page between was removed (quarantined): never span it
                blocks.append((title, current))
                current = [(pn, line)]
            else:
                current.append((pn, line))
        if current:
            blocks.append((title, current))
    else:  # paragraphs separated by blank lines
        current = []
        for pn, line in lines + [(lines[-1][0] if lines else 1, "")]:
            if line.strip() and current and pn > current[-1][0] + 1:  # removed page between: close the paragraph
                blocks.append(("Paragraph", current))
                current = []
            if line.strip():
                current.append((pn, line))
            elif current:
                blocks.append(("Paragraph", current))
                current = []

    out: list[SourcePassage] = []
    for title, blines in blocks:
        # long notes are cut at line boundaries
        parts: list[list[tuple[int, str]]] = [[]]
        size = 0
        for pn, line in blines:
            if parts[-1] and size + len(line) > MAX_NOTE_CHARS:
                parts.append([])
                size = 0
            parts[-1].append((pn, line))
            size += len(line) + 1
        for part in parts:
            text = "\n".join(l for _, l in part).strip()
            if not text:
                continue
            pages = [pn for pn, _ in part]
            idx = len(out) + 1
            out.append(SourcePassage(
                id=f"{doc_id}:{idx}", source="notes", title=title, page_start=min(pages), page_end=max(pages),
                citation=f"Clinical notes, {title}, p. {min(pages)}" + (f"-{max(pages)}" if max(pages) != min(pages) else ""),
                text=text, source_file=notes.source_path,
            ))
    return out


def _fuse(ranked_lists: list[list[str]], limit: int) -> list[str]:
    """Reciprocal-rank fusion of several ranked id lists."""
    scores: dict[str, float] = {}
    for ranked in ranked_lists:
        for r, pid in enumerate(ranked):
            scores[pid] = scores.get(pid, 0.0) + 1.0 / (60 + r)
    return [pid for pid, _ in sorted(scores.items(), key=lambda kv: -kv[1])][:limit]


def retrieve_notes(notes: IngestResult, denial_reason: str, urgent: bool, embedding_function: Any = None,
                   max_notes: int = MAX_NOTES, char_budget: int = NOTES_CHAR_BUDGET) -> list[SourcePassage]:
    """Rank note passages by relevance. If all passages fit `char_budget`, keep them all (ranked first,
    then the rest in document order); otherwise keep the top `max_notes`."""
    import chromadb

    passages = note_passages(notes)
    if not passages:
        return []
    client = chromadb.EphemeralClient()
    name = f"notes_{uuid.uuid4().hex[:12]}"
    kwargs = {"embedding_function": embedding_function} if embedding_function is not None else {}
    col = client.create_collection(name, **kwargs)
    try:
        col.add(ids=[p.id for p in passages], documents=[p.text for p in passages])
        queries = [denial_reason] + NOTE_QUERIES + ([URGENT_NOTE_QUERY] if urgent else [])
        n = min(NOTES_PER_QUERY, len(passages))
        res = col.query(query_texts=queries, n_results=n)
        order = _fuse(res["ids"], len(passages))
    finally:
        client.delete_collection(name)
    order += [p.id for p in passages if p.id not in order]
    if sum(len(p.text) for p in passages) > char_budget:
        order = order[:max_notes]
    by_id = {p.id: p for p in passages}
    return [by_id[pid].model_copy(update={"rank": i}) for i, pid in enumerate(order, start=1)]


# ---------------------------------------------------------------- rules

def _kb_passage(cid: str, doc: str, meta: dict, rank: int) -> SourcePassage:
    return SourcePassage(id=cid, source="kb", citation=meta["citation"], title=meta.get("section_title", ""),
                         page_start=meta["page_start"], page_end=meta["page_end"], text=doc,
                         source_file=meta.get("source_file", ""), rank=rank)


def retrieve_rules(collection: Any, denial_type: str, denial_reason: str, urgent: bool,
                   max_rules: int = MAX_RULES) -> list[SourcePassage]:
    anchors = list(ANCHORS.get(denial_type, [])) + (URGENT_ANCHORS if urgent else [])
    found: dict[str, SourcePassage] = {}
    order: list[str] = []

    for section in anchors:
        res = collection.query(query_texts=[ANCHOR_QUERIES.get(section, denial_reason)], n_results=PER_ANCHOR,
                               where={"$and": [{"section": section}, {"citation": {"$ne": ""}}]})
        for cid, doc, meta in zip(res["ids"][0], res["documents"][0], res["metadatas"][0]):
            if cid not in found and meta["citation"].startswith("42 CFR"):
                found[cid] = _kb_passage(cid, doc, meta, len(order) + 1)
                order.append(cid)

    queries = [denial_reason] + [q for pat, q in RULE_TRIGGERS if re.search(pat, denial_reason, re.I)]
    res = collection.query(query_texts=queries, n_results=SEMANTIC_PER_QUERY)
    by_id = {}
    for ids, docs, metas in zip(res["ids"], res["documents"], res["metadatas"]):
        for cid, doc, meta in zip(ids, docs, metas):
            by_id[cid] = (doc, meta)
    for cid in _fuse(res["ids"], max_rules):
        if cid not in found and len(order) < max_rules:
            doc, meta = by_id[cid]
            found[cid] = _kb_passage(cid, doc, meta, len(order) + 1)
            order.append(cid)
    return [found[c] for c in order]


def retrieve(notes: IngestResult, denial_type: str, denial_reason: str, urgent: bool,
             collection: Any = None, embedding_function: Any = None) -> RetrieveResult:
    """Step 4. `collection` defaults to the persistent KB collection (app.kb.open_collection())."""
    if collection is None:
        from app.kb import open_collection

        collection = open_collection(embedding_function=embedding_function)
    return RetrieveResult(
        rules=retrieve_rules(collection, denial_type, denial_reason, urgent),
        notes=retrieve_notes(notes, denial_reason, urgent, embedding_function),
    )


def rule_hit(rule: str, passages: list[SourcePassage]) -> bool:
    """A must_cite_rules entry like '42 CFR 409.31' is covered by '42 CFR 409.31' or '42 CFR 409.31(b)'."""
    return any(p.source == "kb" and (p.citation == rule or p.citation.startswith(rule + "(")) for p in passages)


def evidence_hit(phrase: str, passages: list[SourcePassage]) -> bool:
    norm = " ".join(phrase.split()).casefold()
    return any(norm in " ".join(p.text.split()).casefold() for p in passages if p.source == "notes")
