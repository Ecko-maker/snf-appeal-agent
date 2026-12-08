"""Step 7 outputs: Trust Receipt, DOCX / PDF export and the per-case audit log. No LLM.

Trust Receipt: one report per letter listing every claim, the sources it cites (citation + pages) and
the verifier's result, so a reviewer sees at a glance what was checked and what still needs a person.

Audit log: store_dir/audit.jsonl, append only. Each entry records who did what to which version of the
letter (sha256 of its text), so an exported file can be matched to the review that approved it.

Other-patient pages: export is blocked while any clinical-notes page the identity check quarantined is
unresolved, and always (no override) when the letter contains an identifier from such a page (export_blockers).
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

from pydantic import BaseModel

from app.models import IngestResult, PageText
from app.pipeline.draft import Draft
from app.pipeline.identity import RESOLUTIONS, IdentityCheck, check_identity, identifiers_in_text
from app.pipeline.verify import VerifiedDraft, Verification



def has_disclaimer(text: str) -> bool:
    """Every letter keeps the AI-assisted / not-legal-advice line (CLAUDE.md hard rule 5)."""
    t = " ".join(text.lower().split())
    return bool(re.search(r"\bai[\s-]assist", t)) and "not legal advice" in t


NO_SOURCE ="(no source cited: opening, request or closing)"


class ReceiptRow(BaseModel):
    n: int
    role: str
    claim: str
    sources: list[str]  # "42 CFR 409.31(b) (p. 2)", "Clinical notes: PT EVALUATION (p. 1)"
    result: str  # "verified" | "FLAGGED: <reasons>" | "not checked"


def pages(start: int, end: int) -> str:
    return f"p. {start}" if start == end else f"pp. {start}-{end}"


def source_label(draft: Draft, pid: str) -> str:
    p = draft.passages.get(pid)
    if p is None:
        return f"{pid} (NOT RETRIEVED)"
    name = {"kb": p.citation, "notes": f"Clinical notes: {p.title or p.citation}",
            "letter": "Denial letter"}.get(p.source, p.citation)
    return f"{name} ({pages(p.page_start, p.page_end)})"


def receipt_rows(draft: Draft, verification: Verification | None) -> list[ReceiptRow]:
    checked = {c.index: c for c in verification.claims} if verification else {}
    rows = []
    for i, c in enumerate(draft.claims, start=1):
        v = checked.get(i)
        result = "not checked" if v is None else "verified" if v.ok else "FLAGGED: " + "; ".join(v.reasons)
        rows.append(ReceiptRow(n=i, role=c.role, claim=c.text,
                               sources=[source_label(draft, pid) for pid in c.passage_ids] or [NO_SOURCE],
                               result=result))
    return rows


PAGE_BREAK = "\f"  # to_pdf / to_docx start a new page here


def _short(text: str, n: int) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 3] + "..."


def needs_review(r: ReceiptRow) -> list[str]:
    """Why a claim needs a person: verifier flags and cited passages that were never retrieved."""
    why = [r.result[len("FLAGGED: "):]] if r.result.startswith("FLAGGED") else []
    missing = [s.split(" (NOT RETRIEVED)")[0] for s in r.sources if s.endswith("(NOT RETRIEVED)")]
    if missing:
        why.append(f"cites passage(s) that were never retrieved: {', '.join(missing)}")
    return why


def excluded_line(excluded_pages: list[int] | None) -> str:
    if excluded_pages is None:
        return "Other-patient pages excluded: not checked (no identity check for this case)"
    if not excluded_pages:
        return "Other-patient pages excluded: 0"
    listed = ("p. " if len(excluded_pages) == 1 else "pp. ") + ", ".join(map(str, excluded_pages))
    return f"Other-patient pages excluded: {len(excluded_pages)} (clinical notes {listed}; never used or cited)"


def trust_receipt(draft: Draft, verification: Verification | None, case_label: str = "",
                  rounds: int | None = None, max_claim_chars: int = 240,
                  excluded_pages: list[int] | None = None) -> str:
    """Page 1: summary (counts, other-patient pages excluded, every claim that needs review with the reason,
    conflicts, flags). Appendix (new page): every claim with its sources and the verifier's result.
    `excluded_pages`: clinical-notes pages the identity check quarantined (None: no check ran)."""
    rows = receipt_rows(draft, verification)
    n_ok = sum(r.result == "verified" for r in rows)
    n_flag = sum(r.result.startswith("FLAGGED") for r in rows)
    n_unchecked = sum(r.result == "not checked" for r in rows)
    n_missing = sum(any(s.endswith("(NOT RETRIEVED)") for s in r.sources) for r in rows)
    review = [(r, needs_review(r)) for r in rows if needs_review(r)]

    page1 = [f"TRUST RECEIPT{' - ' + case_label if case_label else ''}",
             f"Document: {draft.document_type}" + (f"   Redrafts after verification: {rounds}" if rounds is not None else ""),
             "",
             f"Claims: {len(rows)}   verified: {n_ok}   flagged: {n_flag}   not checked: {n_unchecked}   "
             f"citing a passage that was not retrieved: {n_missing}",
             excluded_line(excluded_pages),
             "Sources are the knowledge base (data/kb) and this case's own documents. A person must check every "
             "claim listed below and approve the letter before it is sent.",
             "", "CLAIMS THAT NEED REVIEW"]
    if review:
        for r, why in review:
            page1 += [f"- Claim {r.n} [{r.role}]: {_short(r.claim, 160)}",
                      f"  Reason: {_short('; '.join(why), 300)}"]
    elif n_unchecked:
        page1.append("- The verifier has not run on this draft. Every claim needs review.")
    else:
        page1.append("- None. Every claim was verified against the passage it cites.")
    page1 += ["", "CONFLICTS BETWEEN NOTES"]
    conflicts = verification.conflicts if verification else []
    page1 += [f"- {_short(x, 300)}" for x in conflicts] or ["- None found." if verification else "- Not checked."]
    listed = {f"verifier: unresolved claim {r.n}:" for r, _ in review}  # already shown above
    flags = [f for f in draft.flags if not any(f.startswith(x) for x in listed)]
    if flags:
        page1 += ["", "REVIEWER FLAGS"] + [f"- {_short(f, 300)}" for f in flags]
    page1 += ["", "The full claim table (every claim, its sources with pages, the verifier result) is in the appendix."]

    appendix = [f"APPENDIX - CLAIM TABLE{' - ' + case_label if case_label else ''}", ""]
    for r in rows:
        appendix += [f"{r.n}. [{r.role}] {_short(r.claim, max_claim_chars)}", f"   Sources: {'; '.join(r.sources)}",
                     f"   Check: {r.result}", ""]
    return "\n".join(page1) + "\n" + PAGE_BREAK + "\n".join(appendix).rstrip() + "\n"


def load_verified(store_dir: Path) -> VerifiedDraft:
    """The final (verified) draft a pipeline run logged to store_dir/06_verify.json."""
    return VerifiedDraft.model_validate_json((store_dir / "06_verify.json").read_text(encoding="utf-8"))


# ---------------------------------------------------------------- DOCX / PDF

def to_docx(text: str, path: Path, receipt: str | None = None) -> Path:
    from docx import Document
    from docx.shared import Pt

    doc = Document()
    doc.styles["Normal"].font.name = "Calibri"
    doc.styles["Normal"].font.size = Pt(11)
    for i, part in enumerate([text] + (receipt.split(PAGE_BREAK) if receipt else [])):
        if i:
            doc.add_page_break()
        for block in part.strip().split("\n\n"):
            doc.add_paragraph(block)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    return path


PAGE_W, PAGE_H, MARGIN, FONT_SIZE, LEADING = 612, 792, 60, 10, 13
FONT_FILE = Path(__file__).parent / "fonts" / "DejaVuSans.ttf"  # free license: app/fonts/LICENSE-DejaVu.txt
FONT_NAME = "dejavu"

# Dashes and curly quotes are mapped to plain ones (the meaning of a quote does not change). Letters and
# words are never changed: a character the font has no glyph for raises instead of being dropped.
TYPOGRAPHY = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-",
                            "—": "-", "…": "...", " ": " ", "•": "-", "−": "-"})


@lru_cache(maxsize=1)
def _font():
    import pymupdf

    return pymupdf.Font(fontfile=str(FONT_FILE))


def pdf_safe(text: str) -> str:
    out = text.translate(TYPOGRAPHY)
    font = _font()
    bad = sorted({ch for ch in out if ch not in "\n\t" and not font.has_glyph(ord(ch))})
    if bad:
        raise ValueError(f"characters the PDF font cannot show: {bad}; export DOCX instead")
    return out


def wrap(text: str, width: float = PAGE_W - 2 * MARGIN) -> list[str]:
    """Word-wrap to the printable width using the embedded font's metrics."""
    font = _font()
    out = []
    for para in text.split("\n"):
        line = ""
        for word in para.split(" "):
            trial = f"{line} {word}" if line else word
            if line and font.text_length(trial, fontsize=FONT_SIZE) > width:
                out.append(line)
                line = word
            else:
                line = trial
        out.append(line)
    return out


def pdf_pages(text: str) -> int:
    """How many PDF pages this text takes."""
    per_page = int((PAGE_H - 2 * MARGIN) // LEADING)
    return -(-len(wrap(pdf_safe(text.strip()))) // per_page)


def to_pdf(text: str, path: Path, receipt: str | None = None) -> Path:
    """Letter (receipt summary and appendix each on a new page) as a PDF with a real text layer and an
    embedded Unicode font (subset to the characters used), so it can be checked by ingest()."""
    import pymupdf

    per_page = int((PAGE_H - 2 * MARGIN) // LEADING)
    doc = pymupdf.open()
    for part in [text] + (receipt.split(PAGE_BREAK) if receipt else []):
        lines = wrap(pdf_safe(part.strip()))
        for start in range(0, len(lines), per_page):
            page = doc.new_page(width=PAGE_W, height=PAGE_H)
            page.insert_font(fontname=FONT_NAME, fontfile=str(FONT_FILE))
            for k, line in enumerate(lines[start:start + per_page]):
                page.insert_text((MARGIN, MARGIN + FONT_SIZE + k * LEADING), line, fontname=FONT_NAME,
                                 fontsize=FONT_SIZE)
    doc.subset_fonts()
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path), garbage=3, deflate=True)
    doc.close()
    return path


# ---------------------------------------------------------------- audit log

AUDIT_FILE = "audit.jsonl"


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def audit(store_dir: Path, actor: str, action: str, text: str, details: dict | None = None) -> dict:
    """Append one entry. Never rewrites earlier entries."""
    entry = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "actor": actor, "action": action,
             "text_sha256": text_hash(text), "details": details or {}}
    store_dir.mkdir(parents=True, exist_ok=True)
    with (store_dir / AUDIT_FILE).open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry) + "\n")
    return entry


def read_audit(store_dir: Path) -> list[dict]:
    f = store_dir / AUDIT_FILE
    if not f.exists():
        return []
    return [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]


# ---------------------------------------------------------------- other-patient pages (app/pipeline/identity.py)

QUARANTINE_ACTION = "quarantine_resolve"


class ExportBlocked(ValueError):
    """Export refused: an unresolved quarantined page, or an identifier from one in the letter. No override."""


def load_identity(store_dir: Path) -> IdentityCheck | None:
    """The run's identity check (02_identity.json). Runs logged before the check existed: computed now from the
    ingest log (plain code, no model call), so the same export rules apply to them. None if nothing was ingested."""
    f = store_dir / "02_identity.json"
    if f.exists():
        return IdentityCheck.model_validate_json(f.read_text(encoding="utf-8"))
    ing = store_dir / "01_ingest.json"
    if not ing.exists():
        return None
    data = json.loads(ing.read_text(encoding="utf-8"))
    ext = store_dir / "02_extract.json"
    name = (json.loads(ext.read_text(encoding="utf-8")).get("facts") or {}).get("member_name") if ext.exists() else None

    def doc(key: str) -> IngestResult:  # only the pages are needed
        pages = [PageText.model_validate(p) for p in (data.get(key) or {}).get("pages", [])]
        return IngestResult(source_path=(data.get(key) or {}).get("source_path", ""), pages=pages,
                            full_text="\n\n".join(p.text for p in pages))

    return check_identity(doc("letter"), doc("notes"), name)


def quarantine_resolutions(store_dir: Path) -> dict[int, dict]:
    """The latest reviewer decision per quarantined page, from the audit log."""
    out: dict[int, dict] = {}
    for e in read_audit(store_dir):
        if e["action"] == QUARANTINE_ACTION:
            out[int(e["details"]["page"])] = e
    return out


def export_blockers(store_dir: Path, text: str) -> list[str]:
    """Why this text may not be exported, from the identity check alone (approval is checked by the case store)."""
    idc = load_identity(store_dir)
    if idc is None or not idc.quarantined:
        return []
    out = []
    done = quarantine_resolutions(store_dir)
    open_ = [p for p in idc.quarantined if p not in done]
    if open_:
        out.append(f"{len(open_)} quarantined page(s) not resolved (clinical notes page {', '.join(map(str, open_))}). "
                   f"For each, a reviewer confirms \"{RESOLUTIONS['removed_from_record']}\" or "
                   f"\"{RESOLUTIONS['belongs_to_patient']}\".")
    hits = identifiers_in_text(text, idc)
    if hits:
        found = "; ".join(f"{kind} {value} (page {page})" for page, kind, value in hits)
        out.append(f"The letter contains an identifier from a quarantined page: {found}. Remove it from the letter. "
                   "This check has no override.")
    return out


def export_case(store_dir: Path, text: str, actor: str, out_dir: Path | None = None,
                case_label: str = "") -> dict[str, Path]:
    """Write letter.docx / letter.pdf (each with the Trust Receipt appended) and trust_receipt.txt,
    and log the export. `text` is the reviewed letter (possibly edited by the reviewer).
    Raises ExportBlocked while a quarantined page is unresolved or the text names its patient (no override)."""
    blockers = export_blockers(store_dir, text)
    if blockers:
        raise ExportBlocked(" ".join(blockers))
    vd = load_verified(store_dir)
    idc = load_identity(store_dir)
    receipt = trust_receipt(vd.draft.draft, vd.verification, case_label, rounds=vd.rounds,
                            excluded_pages=idc.quarantined if idc else None)
    out_dir = out_dir or store_dir / "export"
    out_dir.mkdir(parents=True, exist_ok=True)
    files = {"receipt": out_dir / "trust_receipt.txt", "docx": out_dir / "letter.docx", "pdf": out_dir / "letter.pdf"}
    files["receipt"].write_text(receipt, encoding="utf-8")
    to_docx(text, files["docx"], receipt)
    to_pdf(text, files["pdf"], receipt)
    audit(store_dir, actor, "export", text, {k: v.name for k, v in files.items()})
    return files
