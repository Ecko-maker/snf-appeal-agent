import re

import docx
import pytest

from app import export as ex
from app.models import SourcePassage
from app.pipeline.draft import Draft, DraftResult, TracedClaim
from app.pipeline.ingest import ingest
from app.pipeline.verify import ClaimResult, VerifiedDraft, Verification

P = {
    "kb::409.31b": SourcePassage(id="kb::409.31b", source="kb", citation="42 CFR 409.31(b)", title="", page_start=2,
                                 page_end=3, text="daily skilled services"),
    "notes:2": SourcePassage(id="notes:2", source="notes", citation="notes:2", title="PT EVALUATION (11/12/2026)",
                             page_start=1, page_end=1, text="PT 2x daily"),
    "letter:1": SourcePassage(id="letter:1", source="letter", citation="letter p.1", title="", page_start=1,
                              page_end=1, text="DENIED"),
}
TEXT = ("Re: Appeal for Fakey McTest — § 409.31\n\nThe therapist wrote: “PT 2x daily”.\n\n"
        + "Long paragraph word " * 400 + "\n\nThis letter was AI-assisted and is not legal advice.")


def make_draft(flags=None):
    claims = [TracedClaim(paragraph=0, role="opening", text="We appeal.", passage_ids=["letter:1"], citations=[]),
              TracedClaim(paragraph=1, role="rule", text="Daily skilled services are required.",
                          passage_ids=["kb::409.31b"], citations=[]),
              TracedClaim(paragraph=2, role="evidence", text='Notes say "PT 2x daily".',
                          passage_ids=["notes:2", "kb::409.31b"], citations=[]),
              TracedClaim(paragraph=3, role="request", text="Please reverse.", passage_ids=[], citations=[])]
    return Draft(document_type="appeal_letter", urgent=False, subject="s", claims=claims, flags=flags or [],
                 text=TEXT, passages=P)


def verification(bad=None):
    bad = bad or {}
    claims = [ClaimResult(index=i, text="", ok=i not in bad, reasons=bad.get(i, [])) for i in range(1, 5)]
    return Verification(passed=not bad, claims=claims, conflicts=["PT note vs nursing note on walking distance"])


def test_rows_carry_citations_pages_and_results():
    rows = ex.receipt_rows(make_draft(), verification({3: ["unsupported: wrong number"]}))
    assert rows[0].sources == ["Denial letter (p. 1)"]
    assert rows[1].sources == ["42 CFR 409.31(b) (pp. 2-3)"]
    assert rows[2].sources == ["Clinical notes: PT EVALUATION (11/12/2026) (p. 1)", "42 CFR 409.31(b) (pp. 2-3)"]
    assert rows[3].sources == [ex.NO_SOURCE]
    assert [r.result for r in rows] == ["verified", "verified", "FLAGGED: unsupported: wrong number", "verified"]


def test_unretrieved_id_is_marked_and_unverified_draft_says_not_checked():
    d = make_draft()
    d.claims[1].passage_ids = ["kb::made-up"]
    rows = ex.receipt_rows(d, None)
    assert rows[1].sources == ["kb::made-up (NOT RETRIEVED)"]
    assert {r.result for r in rows} == {"not checked"}


def test_receipt_page1_summary_lists_what_needs_review_and_appendix_has_every_claim():
    d = make_draft(["evidence missing: OT evaluation", "verifier: unresolved claim 3: unsupported: wrong number"])
    d.claims[1].passage_ids = ["kb::made-up"]
    r = ex.trust_receipt(d, verification({3: ["unsupported: wrong number"]}), "snf-999", rounds=1)
    page1, appendix = r.split(ex.PAGE_BREAK)
    assert page1.startswith("TRUST RECEIPT - snf-999")
    assert "Claims: 4   verified: 3   flagged: 1   not checked: 0   citing a passage that was not retrieved: 1" in page1
    assert "- Claim 3 [evidence]: Notes say \"PT 2x daily\".\n  Reason: unsupported: wrong number" in page1
    assert "- Claim 2 [rule]" in page1 and "never retrieved: kb::made-up" in page1
    assert "Claim 1 " not in page1 and "Claim 4 " not in page1  # verified claims only in the appendix
    assert "CONFLICTS BETWEEN NOTES\n- PT note vs nursing note" in page1
    assert "REVIEWER FLAGS\n- evidence missing: OT evaluation" in page1
    assert "unresolved claim 3" not in page1  # already listed under claims that need review
    assert "Redrafts after verification: 1" in page1
    assert appendix.startswith("APPENDIX - CLAIM TABLE - snf-999")
    assert appendix.count("   Check: ") == 4
    assert "Sources: Clinical notes: PT EVALUATION (11/12/2026) (p. 1); 42 CFR 409.31(b) (pp. 2-3)" in appendix


def test_receipt_summary_when_all_verified_or_not_checked():
    clean = ex.trust_receipt(make_draft(), Verification(passed=True, conflicts=[], claims=[
        ClaimResult(index=i, text="", ok=True, reasons=[]) for i in range(1, 5)]))
    assert "- None. Every claim was verified" in clean and "CONFLICTS BETWEEN NOTES\n- None found." in clean
    unchecked = ex.trust_receipt(make_draft(), None)
    assert "verifier has not run" in unchecked and "- Not checked." in unchecked


def test_long_claims_are_shortened_in_receipt():
    d = make_draft()
    d.claims[0].text = "x" * 500
    r = ex.trust_receipt(d, None, max_claim_chars=240)
    assert "x" * 237 + "..." in r.split(ex.PAGE_BREAK)[1]


def test_pdf_has_text_layer_keeps_special_characters_and_paginates(tmp_path):
    receipt = ex.trust_receipt(make_draft(), verification())
    pdf = ex.to_pdf(TEXT, tmp_path / "l.pdf", receipt)
    res = ingest(pdf)
    assert len(res.pages) >= 3 and {p.method for p in res.pages} == {"text"}
    for s in ["McTest - § 409.31", '"PT 2x daily"', "AI-assisted and is not legal advice", "TRUST RECEIPT"]:
        assert s in res.full_text
    # the receipt summary and its appendix each start on their own page
    starts = [p.text.lstrip()[:22] for p in res.pages]
    assert "TRUST RECEIPT" in [s[:13] for s in starts] and "APPENDIX - CLAIM TABLE" in starts
    assert starts.index("APPENDIX - CLAIM TABLE") == [s[:13] for s in starts].index("TRUST RECEIPT") + 1
    assert re.sub(r"\s+", " ", ex.pdf_safe(TEXT)) in re.sub(r"\s+", " ", " ".join(p.text for p in res.pages))


def test_pdf_refuses_characters_it_cannot_show(tmp_path):
    with pytest.raises(ValueError, match="cannot show"):
        ex.to_pdf("Patient 中", tmp_path / "x.pdf")


def test_wrap_respects_width():
    for line in ex.wrap("word " * 300):
        assert ex._font().text_length(line, fontsize=ex.FONT_SIZE) <= ex.PAGE_W - 2 * ex.MARGIN


NAMES = ["José Peña", "Zoë Fictional", "Łucja Dąbrowska", "Nguyễn Văn Testa",
         "Renée Müller-Østby", "Çağlar Şahin"]


def test_pdf_keeps_accented_names_exactly_and_embeds_the_font(tmp_path):
    import pymupdf

    text = "\n\n".join(f"Member: {n}. The physician wrote: “needs daily PT” — per note." for n in NAMES)
    pdf = ex.to_pdf(text, tmp_path / "names.pdf", "TRUST RECEIPT\n" + ", ".join(NAMES))
    got = ingest(pdf).full_text
    for n in NAMES:
        assert got.count(n) == 2, n  # letter + receipt, every letter unchanged
    assert '"needs daily PT" - per note' in got  # only quotes and dashes are normalized
    fonts = {f[3] for page in pymupdf.open(pdf) for f in page.get_fonts()}
    assert fonts and all(f.endswith("DejaVu Sans Book") and "+" in f for f in fonts)  # embedded subset
    assert pdf.stat().st_size < 150_000  # font is subset, not the whole 750 KB file


def test_pdf_safe_changes_only_typography():
    s = "José ‘x’ “y” a–b c—d e… Łøễ"
    assert ex.pdf_safe(s) == "José 'x' \"y\" a-b c-d e... Łøễ"


def test_font_and_license_are_in_repo():
    assert ex.FONT_FILE.exists() and (ex.FONT_FILE.parent / "LICENSE-DejaVu.txt").exists()


def test_docx_has_letter_then_receipt(tmp_path):
    path = ex.to_docx(TEXT, tmp_path / "l.docx", "TRUST RECEIPT\n\nsummary" + ex.PAGE_BREAK + "APPENDIX\n\n1. claim")
    paras = [p.text for p in docx.Document(str(path)).paragraphs]
    assert "APPENDIX" in paras and "\f" not in "".join(paras)
    assert len(docx.Document(str(path)).element.body.xpath(".//w:br[@w:type='page']")) == 2
    assert paras[0].startswith("Re: Appeal for Fakey McTest")
    assert "TRUST RECEIPT" in paras and paras.index("TRUST RECEIPT") > paras.index(
        "This letter was AI-assisted and is not legal advice.")


def test_audit_log_appends_and_hashes(tmp_path):
    ex.audit(tmp_path, "reviewer", "approve", "v1")
    ex.audit(tmp_path, "reviewer", "edit", "v2", {"note": "fixed date"})
    log = ex.read_audit(tmp_path)
    assert [e["action"] for e in log] == ["approve", "edit"]
    assert log[0]["text_sha256"] == ex.text_hash("v1") != log[1]["text_sha256"]
    assert log[1]["details"] == {"note": "fixed date"} and log[0]["ts"].endswith("+00:00")
    assert ex.read_audit(tmp_path / "missing") == []


def test_export_case_from_store(tmp_path):
    d = make_draft()
    vd = VerifiedDraft(draft=DraftResult(draft=d, warnings=[], call=None), verification=verification(), rounds=0,
                       history=[])
    (tmp_path / "06_verify.json").write_text(vd.model_dump_json(), encoding="utf-8")
    files = ex.export_case(tmp_path, TEXT + "\n\nEdited by reviewer.", "reviewer", case_label="snf-999")
    assert all(f.exists() for f in files.values())
    assert "Edited by reviewer." in ingest(files["pdf"]).full_text
    log = ex.read_audit(tmp_path)
    assert log[-1]["action"] == "export" and log[-1]["text_sha256"] == ex.text_hash(TEXT + "\n\nEdited by reviewer.")


def test_load_verified_missing_store_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        ex.load_verified(tmp_path)
