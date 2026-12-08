from datetime import date

from app.models import DenialFacts, IngestResult, PageText, SourcePassage
from app.pipeline import draft as dm
from app.pipeline.defects import IndividualizedCheck, claim_text, scan
from fake_llm import FakeClient, fake_response
from test_draft import CLS, FACTS, LETTER, RET, out


class RuleKB:
    """Fake KB: get(where={'citation': X}) returns one chunk containing the key phrase."""

    TEXT = {"42 CFR 422.101(b)": "(6) internal coverage criteria ... when coverage criteria are not fully established",
            "42 CFR 422.101(c)": "the enrollee's medical history ... physician recommendations, and clinical notes",
            "42 CFR 409.35(a)": "practical matter determination",
            "42 CFR 422.566(d)": "physician or other appropriate health care professional",
            "42 CFR 422.568(b)": "7 calendar days after receiving the request",
            "42 CFR 422.572(a)": "no later than 72 hours after receiving the request"}

    def get(self, where, include):
        cit = where["citation"]
        if cit not in self.TEXT:
            return {"ids": [], "documents": [], "metadatas": []}
        return {"ids": [f"kb::{cit}"], "documents": [self.TEXT[cit]],
                "metadatas": [{"citation": cit, "page_start": 1, "page_end": 1}]}


def letter(reason, reviewer="J. Reviewer, MD, Medical Director", criteria="Plan guideline X-1 (synthetic reference)",
           extra=""):
    text = (f"Date of notice: November 23, 2026\nDate request received: November 13, 2026\n{extra}\nDECISION: DENIED\n\n"
            f"Reason for denial:\n{reason}\n\nThis decision was made by: {reviewer}\nCriteria used: {criteria}\n")
    return IngestResult(source_path="l.pdf", full_text=text, pages=[PageText(page_number=1, method="text", text=text)])


PHYS = SourcePassage(id="notes:5", source="notes", title="PHYSICIAN STATEMENT FOR SNF ADMISSION (11/12/2026)",
                     citation="c", page_start=2, page_end=2,
                     text="=== PHYSICIAN STATEMENT FOR SNF ADMISSION - 11/12/2026 ===\nBy: Dr. X, MD\n"
                          "She needs daily PT in a SNF. I order transfer to a skilled nursing facility.")


def facts(request=date(2026, 11, 20), decision=date(2026, 11, 23)):
    return FACTS.model_copy(update={"request_date": request, "decision_date": decision})


def client(specific: bool):
    return FakeClient(lambda kw: fake_response(IndividualizedCheck(specific=specific, quote=None)))


def test_all_letter_defects_detected_with_kb_rules_and_quotes():
    res = scan(letter("Needs can be met at home with home health.", reviewer="K. Nurse, RN"), [PHYS],
               facts(date(2026, 11, 13)), "medical_necessity", collection=RuleKB(), client=client(False))
    codes = {d.code for d in res.defects}
    assert codes == {"internal_criteria", "lower_setting_redirect", "reviewer_not_physician", "late_decision",
                     "no_individualized_review"}
    by = {d.code: d for d in res.defects}
    assert by["late_decision"].rules[0].citation == "42 CFR 422.568(b)"
    assert by["lower_setting_redirect"].evidence[1].quote == "I order transfer to a skilled nursing facility."
    assert all(d.rules for d in res.defects) and res.call is not None


def _phys(body: str) -> SourcePassage:
    return PHYS.model_copy(update={"text": "=== PHYSICIAN STATEMENT FOR SNF ADMISSION - 11/12/2026 ===\nBy: Dr. X, MD\n" + body})


def _redirect(phys: SourcePassage):
    res = scan(letter("Needs can be met with home health."), [phys], facts(), "medical_necessity",
               collection=RuleKB(), client=client(True))
    return next((d for d in res.defects if d.code == "lower_setting_redirect"), None)


def test_internal_criteria_quotes_the_kb_rule_sentence_verbatim():
    res = scan(letter("Needs can be met with home health."), [PHYS], facts(), "medical_necessity",
               collection=RuleKB(), client=client(True))
    text = claim_text(next(d for d in res.defects if d.code == "internal_criteria"))
    assert "only when" not in text
    assert text.endswith('Under 42 CFR 422.101(b)(6), "internal coverage criteria ... when coverage criteria are not '
                         'fully established"')


def test_physician_quote_survives_pdf_line_wraps_and_skips_the_synthetic_footer():
    d = _redirect(_phys("Home visits cannot help. Patient requires daily skilled services that can only be provided in\n"
                        "a skilled nursing facility: daily IV antibiotics; wound care. His wife\ncannot assist.\n\n"
                        "THIS IS A SYNTHETIC DOCUMENT. ALL ORGANIZATIONS ARE FICTIONAL."))
    assert d.evidence[1].quote == ("Patient requires daily skilled services that can only be provided in a skilled "
                                   "nursing facility: daily IV antibiotics; wound care.")
    assert 'the treating physician wrote: "Patient requires' in claim_text(d)


def test_title_is_the_snf_evidence_when_the_body_never_names_snf():
    d = _redirect(_phys("She needs PT 5 days/week to learn walking.\n\nALL NAMES AND ORGANIZATIONS ARE FICTIONAL."))
    assert [e.quote for e in d.evidence[1:]] == ["She needs PT 5 days/week to learn walking.",
                                                  "PHYSICIAN STATEMENT FOR SNF ADMISSION"]
    assert ('the treating physician\'s "PHYSICIAN STATEMENT FOR SNF ADMISSION" says: "She needs PT 5 days/week to '
            'learn walking."') in claim_text(d)
    assert "FICTIONAL" not in claim_text(d)


def test_no_redirect_defect_without_physician_snf_evidence():
    plain = PHYS.model_copy(update={"title": "PHYSICIAN ORDER (11/12/2026)",
                                    "text": "=== PHYSICIAN ORDER - 11/12/2026 ===\nBy: Dr. X, MD\nContinue PT."})
    assert _redirect(plain) is None


def test_dated_note_reason_is_individualized_without_a_model_call():
    calls = []
    fake = FakeClient(lambda kw: calls.append(kw) or fake_response(IndividualizedCheck(specific=False, quote=None)))
    res = scan(letter("The PT evaluation of 11/21/2026 recommends therapy 3 days a week."), [PHYS], facts(),
               "medical_necessity", collection=RuleKB(), client=fake)
    assert calls == [] and res.call is None
    assert "no_individualized_review" not in {d.code for d in res.defects}


def test_individualized_check_prompt_defines_specific_and_gets_the_service():
    calls = []
    fake = FakeClient(lambda kw: calls.append(kw) or fake_response(IndividualizedCheck(specific=True, quote="lives with")))
    res = scan(letter("The member lives with a family member who can provide care.",
                      extra="Service requested: Admission to a skilled nursing facility (SNF)."),
               [PHYS], facts(), "medical_necessity", collection=RuleKB(), client=fake)
    assert "no_individualized_review" not in {d.code for d in res.defects}
    sent = str(calls[0])
    assert "living situation or caregiver" in sent and "naming the requested service itself" in sent
    assert "Service requested: Admission to a skilled nursing facility (SNF)." in sent


def test_split_sentences_keeps_titles():
    from app.pipeline.defects import split_sentences
    assert split_sentences("Seen by Dr. Fake today. Needs SNF. I order transfer.") == [
        "Seen by Dr. Fake today.", "Needs SNF.", "I order transfer."]


def test_clean_letter_has_no_defects_and_medicare_criteria_are_fine():
    res = scan(letter("PT note of 11/12 shows walking 120 feet.", criteria="Medicare criteria, 42 CFR 409.30 to 409.36"),
               [PHYS], facts(), "medical_necessity", collection=RuleKB(), client=client(True))
    assert res.defects == []


def test_expedited_limit_and_admin_denials_skip_medical_checks():
    res = scan(letter("PT note of 11/12 shows walking.", extra="Request type: Expedited (72-hour) organization determination"),
               [], facts(date(2026, 11, 19), date(2026, 11, 24)), "medical_necessity", collection=RuleKB(), client=client(True))
    late = next(d for d in res.defects if d.code == "late_decision")
    assert late.rules[0].citation == "42 CFR 422.572(a)" and "72 hours" in late.description
    res = scan(letter("Wrong member ID.", reviewer="Clerk"), [], facts(), "admin_error", collection=RuleKB(), client=client(False))
    assert res.defects == [] and res.call is None


def test_defect_without_kb_source_is_dropped():
    class EmptyKB:
        def get(self, where, include):
            return {"ids": [], "documents": [], "metadatas": []}
    res = scan(letter("Home health is enough.", reviewer="K. Nurse, RN"), [PHYS], facts(), "medical_necessity",
               collection=EmptyKB(), client=client(False))
    assert res.defects == []


def test_letter_gets_procedural_defects_section_with_traced_citations():
    res = scan(letter("Needs can be met at home with home health.", reviewer="K. Nurse, RN"), [PHYS], facts(),
               "medical_necessity", collection=RuleKB(), client=client(True))
    _, short = dm.build_prompt(FACTS, CLS.model_copy(update={"urgent": False}), LETTER, RET)
    d = dm.finish(out(), FACTS, CLS.model_copy(update={"urgent": False}), short, None, res.defects).draft
    assert "Procedural defects:" in d.text
    defect_claims = [c for c in d.claims if c.role == "defect"]
    assert len(defect_claims) == len(res.defects)
    assert all(any(pid.startswith("kb::") for pid in c.passage_ids) for c in defect_claims)
    assert d.text.index("Procedural defects:") < d.text.index("Sincerely")
    for dft in res.defects:
        assert claim_text(dft)


class MemoKB(RuleKB):
    """RuleKB plus the CMS FAQ memo pages, each holding its quoted span amid other wording."""

    MEMO = {1: "determinations ... based on the circumstances of each specific individual, including the patient's\n"
               "medical history, physician recommendations, and clinical notes; and in line with all fully\n"
               "established Traditional Medicare coverage criteria. This includes",
            6: "Answer: No, if a patient is being discharged from an acute care hospital ... and/or redirect the care\n"
               "to a different setting. In the context of",
            10: "that decision - must be reviewed by a physician or other appropriate health care\nprofessional with"}

    def get(self, where, include):
        cit = where["citation"]
        for page, text in self.MEMO.items():
            if cit == f"CMS FAQ memo (Feb. 6, 2024), p. {page}":
                return {"ids": [f"memo::{cit}"], "documents": [text],
                        "metadatas": [{"citation": cit, "page_start": page, "page_end": page}]}
        return super().get(where, include)


def test_defects_cite_the_cms_memo_where_it_applies_with_its_exact_words():
    res = scan(letter("Needs can be met at home with home health.", reviewer="K. Nurse, RN"), [PHYS],
               facts(date(2026, 11, 13)), "medical_necessity", collection=MemoKB(), client=client(False))
    by = {d.code: d for d in res.defects}
    memo_pages = {c: [r.page_start for r in d.rules if r.citation.startswith("CMS FAQ memo")] for c, d in by.items()}
    assert memo_pages == {"internal_criteria": [1], "lower_setting_redirect": [6], "reviewer_not_physician": [10],
                          "late_decision": [], "no_individualized_review": [1]}
    assert by["internal_criteria"].rules[0].citation == "42 CFR 422.101(b)"  # the regulation stays first
    t = claim_text(by["lower_setting_redirect"])
    assert t.endswith('In its February 6, 2024 FAQ memo (p. 6), CMS has stated that "if a patient is being discharged '
                      'from an acute care hospital ... and/or redirect the care to a different setting".')
    assert ('"must be reviewed by a physician or other appropriate health care professional" before the plan issues it'
            in claim_text(by["reviewer_not_physician"]))
    assert ('"in line with all fully established Traditional Medicare coverage criteria"'
            in claim_text(by["internal_criteria"]))
    assert "(p. 1)" in claim_text(by["no_individualized_review"]) and "memo" not in claim_text(by["late_decision"])


def test_memo_page_without_the_span_is_not_cited():
    class Partial(MemoKB):
        MEMO = {6: "Answer: No, if a patient is being discharged from an acute care hospital ... (continues on next chunk)"}
    res = scan(letter("Needs can be met with home health."), [PHYS], facts(), "medical_necessity",
               collection=Partial(), client=client(True))
    d = next(d for d in res.defects if d.code == "lower_setting_redirect")
    assert not any(r.citation.startswith("CMS FAQ memo") for r in d.rules) and "memo" not in claim_text(d)
