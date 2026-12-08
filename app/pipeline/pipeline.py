"""Run steps 1-5 on one case and log every step's output to a case store (CLAUDE.md section 4).

    result = run_pipeline(letter_pdf, notes_pdf, store_dir=Path("case_store/<id>"))

Steps: ingest (letter + notes) -> extract -> identity check -> classify -> retrieve -> draft. Notes pages that
belong to another patient are quarantined by the identity check (app/pipeline/identity.py, logged to
02_identity.json) and never reach classify, retrieve, defects or draft. Each step's output and
timing is written to store_dir/<nn>_<step>.json so any letter can be traced sentence by sentence.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

from pydantic import BaseModel

from app.llm import make_client
from app.models import IngestResult
from app.pipeline.classify import ClassifyResult, classify
from app.pipeline.draft import DraftResult, draft
from app.pipeline.extract import ExtractResult, extract
from app.pipeline.identity import IdentityCheck, check_identity, clean_notes
from app.pipeline.ingest import IngestError, ingest
from app.pipeline.retrieve import RetrieveResult, retrieve
from app.pipeline.defects import scan
from app.pipeline.evidence_kit import build_kit
from app.pipeline.verify import VerifiedDraft, verify_and_revise


MIN_WORDS = 20  # fewer words than this in a document means the scan could not be read


class PipelineResult(BaseModel):
    letter: IngestResult
    notes: IngestResult
    extract: ExtractResult
    classify: ClassifyResult
    retrieve: RetrieveResult
    draft: DraftResult | None
    verified: VerifiedDraft | None = None
    identity: IdentityCheck | None = None
    timings_s: dict[str, float]

    @property
    def cost_usd(self) -> float:
        calls = [self.extract.call, self.classify.call]
        calls += self.verified.calls if self.verified else ([self.draft.call] if self.draft and self.draft.call else [])
        return round(sum(c.cost_usd or 0 for c in calls if c), 6)


def _log(store_dir: Path | None, n: int, step: str, obj: Any) -> None:
    if store_dir is None:
        return
    store_dir.mkdir(parents=True, exist_ok=True)
    data = obj.model_dump(mode="json") if isinstance(obj, BaseModel) else obj
    (store_dir / f"{n:02d}_{step}.json").write_text(json.dumps(data, indent=1, default=str), encoding="utf-8")


def run_until_retrieve(letter_path: Path, notes_path: Path, client: Any = None, store_dir: Path | None = None,
                       kb_collection: Any = None, embedding_function: Any = None) -> dict:
    """Steps 1-4 (cheap). Returns the pieces draft() needs plus timings."""
    if client is None:
        client = make_client()
    t: dict[str, float] = {}

    def timed(name, fn):
        start = time.perf_counter()
        out = fn()
        t[name] = round(time.perf_counter() - start, 3)
        return out

    letter = timed("ingest_letter", lambda: ingest(letter_path))
    notes = timed("ingest_notes", lambda: ingest(notes_path))
    for doc, name in ((letter, "denial letter"), (notes, "clinical notes")):
        if len(re.findall(r"\w{2,}", doc.full_text)) < MIN_WORDS:  # blank or unreadable scan: stop before any model call
            raise IngestError(f"no readable text in the {name} (text layer and OCR found fewer than {MIN_WORDS} words)")
    _log(store_dir, 1, "ingest", {"letter": letter.model_dump(), "notes": notes.model_dump()})
    ex = timed("extract", lambda: extract(letter, client=client))
    _log(store_dir, 2, "extract", ex)
    idc = timed("identity", lambda: check_identity(letter, notes, ex.facts.member_name))
    _log(store_dir, 2, "identity", idc)
    usable = clean_notes(notes, idc)  # quarantined pages (another patient's) are never read past this point
    cl = timed("classify", lambda: classify(letter, usable, client=client))
    _log(store_dir, 3, "classify", cl)
    rt = timed("retrieve", lambda: retrieve(usable, cl.classification.denial_type, ex.facts.denial_reason,
                                            cl.classification.urgent, collection=kb_collection,
                                            embedding_function=embedding_function))
    _log(store_dir, 4, "retrieve", rt)
    df = timed("defects", lambda: scan(letter, rt.notes, ex.facts, cl.classification.denial_type,
                                       collection=kb_collection, client=client))
    _log(store_dir, 4, "defects", df)
    return {"letter": letter, "notes": notes, "identity": idc, "extract": ex, "classify": cl, "retrieve": rt, "defects": df,
            "timings": t}


def verify_step(dr: DraftResult, parts: dict, client: Any, store_dir: Path | None) -> VerifiedDraft:
    """Step 6 with the rewrite loop; logs the verification and the final draft."""
    vd = verify_and_revise(dr, parts["extract"].facts, parts["classify"].classification, parts["letter"],
                           parts["retrieve"], client=client, defects=parts["defects"].defects if parts.get("defects") else None)
    _log(store_dir, 6, "verify", vd)
    if store_dir is not None:
        (store_dir / "draft.txt").write_text(vd.draft.draft.text, encoding="utf-8")
    kit_step(vd.draft.draft, parts, store_dir)
    return vd


def kit_step(final: Any, parts: dict, store_dir: Path | None):
    """Missing-Evidence Kit for gap reports (no LLM)."""
    if final.document_type != "gap_report":
        return None
    kit = build_kit(final, parts["extract"].facts)
    _log(store_dir, 7, "evidence_kit", kit)
    if store_dir is not None:
        (store_dir / "evidence_kit.txt").write_text(kit.text, encoding="utf-8")
    return kit


def run_pipeline(letter_path: Path, notes_path: Path, client: Any = None, store_dir: Path | None = None,
                 kb_collection: Any = None, embedding_function: Any = None, verify: bool = True) -> PipelineResult:
    if client is None:  # one client for every step, built before step 1 so a missing key stops the run up front
        client = make_client()
    parts = run_until_retrieve(letter_path, notes_path, client, store_dir, kb_collection, embedding_function)
    start = time.perf_counter()
    dr = draft(parts["extract"].facts, parts["classify"].classification, parts["letter"], parts["retrieve"], client=client,
               defects=parts["defects"].defects)
    parts["timings"]["draft"] = round(time.perf_counter() - start, 3)
    _log(store_dir, 5, "draft", dr)
    if store_dir is not None:
        (store_dir / "draft.txt").write_text(dr.draft.text, encoding="utf-8")
    vd = None
    if verify:
        start = time.perf_counter()
        vd = verify_step(dr, parts, client, store_dir)
        parts["timings"]["verify"] = round(time.perf_counter() - start, 3)
    return PipelineResult(letter=parts["letter"], notes=parts["notes"], extract=parts["extract"],
                          classify=parts["classify"], retrieve=parts["retrieve"], draft=vd.draft if vd else dr,
                          verified=vd, identity=parts.get("identity"), timings_s=parts["timings"])
