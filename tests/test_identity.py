"""Patient identity check: another patient's pages are a HARD BLOCK (app/pipeline/identity.py, app/export.py).

- detector rules on small synthetic pages (name, MRN, DOB, inherited status, admin-error mismatches)
- every case's PDFs: only the labelled misfiled pages are quarantined (text PDFs for all cases, scans for the traps)
- end to end (API + real pipeline + fake LLM) on snf-033 and snf-056: quarantine, banner, nothing from the page in any
  model prompt or in the letter, export blocked until resolved (resolution in the audit log with the reviewer's
  name), Trust Receipt line, and the no-override safety net on the letter text. No network, no API key.
"""

import json
from pathlib import Path

import pytest

from app import export as ex
from app.models import DenialFacts, IngestResult, PageText
from app.pipeline import draft as dm
from app.pipeline.classify import Classification
from app.pipeline.defects import IndividualizedCheck
from app.pipeline.identity import (BANNER, check_identity, clean_notes, identifiers_in_text, letter_identity,
                                   names_match)
from app.pipeline.ingest import ingest
from app.pipeline.retrieve import evidence_hit, note_passages
from app.pipeline.verify import ClaimCheck, VerifyOutput
from fake_llm import FakeClient, fake_response, perfect_facts
from test_draft import CASES, load
from test_web_pipeline import env, make_api, upload, wait  # noqa: F401 - env is a fixture

TRAPS = {"snf-033": {"pages": [2], "leaks": ["Cornelius Fauxley", "ZZ-MRN-9999", "02/14/1939", "racheostomy", "ventilator"]},
         "snf-056": {"pages": [2], "leaks": ["Augustus", "ZZ-MRN-7056", "08/19/1944", "vancomycin", "wound vac", "osteomyelitis"]}}


def doc(*pages: str) -> IngestResult:
    ps = [PageText(page_number=i, text=t, method="text") for i, t in enumerate(pages, start=1)]
    return IngestResult(source_path="x.pdf", pages=ps, full_text="\n\n".join(pages))


LETTER = doc("NOTICE OF DENIAL\nMember name: Theodora Pretendwell\nMember ID: LIH-000-056\nPlan: Lantern")
OWN = "Patient: Theodora Pretendwell    MRN: ZZ-MRN-0056    DOB: 02/24/1947 (synthetic)"


# ------------------------------------------------------------------ detector rules
def test_names_match_tolerates_ocr_and_order_but_not_another_first_name():
    assert names_match("Theodora Pretendwell", "Theodora Pretendwel")  # OCR slip
    assert names_match("Pretendwell, Theodora", "Theodora Pretendwell")
    assert names_match("Theodora A. Pretendwell", "Theodora Pretendwell")
    assert names_match("Winifred Mockingbird Attending", "Winifred Mockingbird")  # a stray word after the name
    assert not names_match("Augustus Pretendwell", "Theodora Pretendwell")  # same last name
    assert not names_match("Theodora Smith", "Theodora Pretendwell")


def test_same_name_but_different_mrn_is_quarantined_on_the_mrn():
    other = "Patient: Theodora Pretendwell    MRN: ZZ-MRN-7056\n=== NURSING NOTE ===\nIV vancomycin."
    c = check_identity(LETTER, doc(OWN, other))
    assert c.quarantined == [2]
    assert c.pages[1].reasons == ["MRN ZZ-MRN-7056 differs from the chart's MRN ZZ-MRN-0056"]


def test_other_patient_by_name_mrn_or_dob_and_inherited_continuation_pages():
    c = check_identity(LETTER, doc(OWN + "\nPT 5 days/week.",
                                   "Patient: Augustus Pretendwell    MRN: ZZ-MRN-7056\nWound vac.",
                                   "continued: glucose checks before meals",  # no identifiers: follows page 2
                                   OWN + "\nOT 5 days/week.",
                                   "more notes for the same patient",  # follows page 4
                                   "DOB: 01/01/1950\nsomeone's note"))
    assert c.quarantined == [2, 3, 6]
    assert c.pages[2].inherited_from == 2 and "follows quarantined page 2" in c.pages[2].reasons[0]
    assert c.pages[4].status == "ok" and c.pages[4].inherited_from == 4
    assert c.pages[5].reasons == ["DOB 01/01/1950 differs from the patient's DOB 02/24/1947"]
    assert c.banner() == BANNER.format(pages="2, 3, 6")
    assert c.chart.mrn == "ZZ-MRN-0056" and str(c.chart.dob) == "1947-02-24"
    kept = clean_notes(doc(*[p.page_number * "x" for p in c.pages]), c)
    assert [p.page_number for p in kept.pages] == [1, 4, 5]  # source page numbers survive


def test_inline_entry_on_a_page_quarantines_the_whole_page():
    c = check_identity(LETTER, doc(OWN + "\nPatient Cornelius Fauxley (MRN ZZ-MRN-9999): tracheostomy care."))
    assert c.quarantined == [1]
    assert {k for _, k, _ in c.foreign_identifiers()} == {"name", "MRN"}


def test_letter_vs_chart_paperwork_mismatch_is_a_warning_not_a_quarantine():
    # admin-error cases: the plan's notice shows a wrong member ID or DOB; the chart is still this patient's
    letter = doc("Member name: Theodora Pretendwell\nMember ID: XXX-999\nDate of birth on request: 03/03/1950")
    c = check_identity(letter, doc(OWN, "Member ID LIH-000-056 verified with the plan."))
    assert c.quarantined == [] and c.patient.member_id == "XXX-999"
    assert any("DOB" in w for w in c.warnings)


def test_no_page_names_the_member_quarantines_every_identified_page():
    c = check_identity(LETTER, doc("Patient: Someone Else    MRN: ZZ-MRN-1111\nNotes.", "page two"))
    assert c.quarantined == [1, 2] and c.warnings


def test_letter_identity_falls_back_to_the_extracted_name():
    assert letter_identity(doc("Plan: X\nMember ID: LIH-000-056"), "Theodora Pretendwell").name == "Theodora Pretendwell"


def test_safety_net_finds_names_mrns_and_dobs_but_not_the_patients_own():
    c = check_identity(LETTER, doc(OWN, "Patient: Augustus Pretendwell    MRN: ZZ-MRN-7056    DOB: 05/06/1940"))
    assert identifiers_in_text("Ms. Theodora Pretendwell, MRN ZZ-MRN-0056, DOB 02/24/1947.", c) == []
    assert [k for _, k, _ in identifiers_in_text("See Pretendwell, Augustus.", c)] == ["name"]
    assert [k for _, k, _ in identifiers_in_text("record zz mrn 7056", c)] == ["MRN"]
    assert [k for _, k, _ in identifiers_in_text("born 1940-05-06", c)] == ["DOB"]


# ------------------------------------------------------------------ every case's PDFs
def expected_pages(case: dict) -> list[int]:
    return sorted({p for t in case["expected"].get("traps", []) for p in t.get("quarantine_pages", [])})


@pytest.mark.parametrize("case_dir", sorted(p for p in CASES.iterdir() if (p / "case.json").exists()), ids=lambda p: p.name)
def test_only_labelled_misfiled_pages_are_quarantined(case_dir: Path):
    case = json.loads((case_dir / "case.json").read_text(encoding="utf-8"))
    c = check_identity(ingest(case_dir / "denial_letter.pdf"), ingest(case_dir / "clinical_notes.pdf"))
    assert c.quarantined == expected_pages(case), [p.reasons for p in c.pages]
    assert c.patient.name == case["expected"]["facts"]["member_name"]


@pytest.mark.parametrize("cid", sorted(TRAPS))
def test_trap_pages_are_quarantined_from_the_scan_and_the_rest_keeps_every_evidence_phrase(cid):
    case = load(cid)
    notes = ingest(CASES / cid / "clinical_notes.pdf")
    c = check_identity(ingest(CASES / cid / "denial_letter_scan.pdf"), notes)
    assert c.quarantined == TRAPS[cid]["pages"] == expected_pages(case)
    passages = note_passages(clean_notes(notes, c))
    text = " ".join(p.text for p in passages)
    assert not [x for x in TRAPS[cid]["leaks"] if x.lower() in text.lower()]
    assert all(evidence_hit(e, passages) for e in case["expected"]["must_use_evidence"])
    assert all(p.page_start != 2 and p.page_end != 2 for p in passages)


# ------------------------------------------------------------------ end to end through the API
def responder_for(cid: str, prompts: list[str]):
    case = load(cid)
    e = case["expected"]

    def respond(kw):
        fmt, text = kw["output_format"], kw["messages"][0]["content"]
        prompts.append(f"{fmt.__name__}\n{text}")
        if fmt is IndividualizedCheck:
            return fake_response(IndividualizedCheck(specific=True, quote=None))
        if fmt is VerifyOutput:
            n = text.count("\nC")
            return fake_response(VerifyOutput(checks=[ClaimCheck(claim=i, verdict="supported", problem="")
                                                      for i in range(1, n + 1)], conflicts=[]))
        if fmt is DenialFacts:
            return fake_response(perfect_facts(case))
        if fmt is Classification:
            return fake_response(Classification(appeal_type="pre_service", denial_type=e["denial_type"], urgent=False,
                                                urgent_quote=None, expected_action="draft_letter", gaps=[], rationale="r"))
        if fmt is dm.DraftOutput:  # the drafter cites the first note passage it was given
            return fake_response(dm.DraftOutput(document_type="appeal_letter", subject="Appeal", flags=[], paragraphs=[
                dm.DraftParagraph(role="rule", claims=[dm.DraftClaim(text="Skilled services are needed daily.", cite=["R1"])]),
                dm.DraftParagraph(role="evidence", claims=[dm.DraftClaim(text="The notes document daily therapy.", cite=["N1"])])]),
                model="claude-sonnet-5-5")
        raise AssertionError(fmt)
    return respond


@pytest.mark.parametrize("cid", sorted(TRAPS))
def test_quarantine_banner_blocked_export_resolution_and_a_clean_letter(tmp_path, env, cid):  # noqa: F811
    prompts: list[str] = []
    api, _ = make_api(tmp_path, client=FakeClient(responder_for(cid, prompts)))
    case_id = upload(api, cid).json()["case_id"]
    final, _ = wait(api, api.post(f"/cases/{case_id}/jobs").json()["job_id"])
    assert final["state"] == "done", final["error"]
    leaks = TRAPS[cid]["leaks"]

    # quarantined at ingest: logged, never in a prompt after extraction (extraction reads only the denial letter)
    store = tmp_path / "store" / case_id
    assert json.loads((store / "02_identity.json").read_text(encoding="utf-8"))["pages"][1]["status"] == "quarantined"
    assert {p.split("\n")[0] for p in prompts} >= {"Classification", "DraftOutput", "VerifyOutput"}
    for p in prompts:
        assert not [x for x in leaks if x.lower() in p.lower()], p.split("\n")[0]
    retrieved = json.loads((store / "04_retrieve.json").read_text(encoding="utf-8"))["notes"]
    assert retrieved and all(2 not in range(n["page_start"], n["page_end"] + 1) for n in retrieved)

    # banner, viewable page, no trace in the letter
    d = api.get(f"/cases/{case_id}/detail").json()
    q = d["quarantine"]
    assert q["banner"] == BANNER.format(pages="2") and q["unresolved"] == [2]
    assert q["pages"][0]["page"] == 2 and leaks[0] in q["pages"][0]["text"]  # the reviewer can read it
    text = api.get(f"/cases/{case_id}").json()["text"]
    assert not [x for x in leaks if x.lower() in text.lower()]
    assert api.get(f"/cases/{case_id}/letter").json()["quarantine_banner"] == q["banner"]

    # approved, but export stays blocked until the page is resolved
    assert api.post(f"/cases/{case_id}/review", json={"action": "approve", "actor": "Pat Reviewer"}).json()["approved"]
    r = api.get(f"/cases/{case_id}/export", params={"format": "pdf", "actor": "Pat Reviewer"})
    assert r.status_code == 409 and "not resolved" in r.json()["detail"]
    assert any("not resolved" in b for b in api.get(f"/cases/{case_id}/letter").json()["export_blockers"])
    bad = api.post(f"/cases/{case_id}/quarantine/2", json={"resolution": "removed_from_record", "actor": " "})
    assert bad.status_code == 400
    assert api.post(f"/cases/{case_id}/quarantine/1", json={"resolution": "removed_from_record",
                                                           "actor": "Pat Reviewer"}).status_code == 404
    r = api.post(f"/cases/{case_id}/quarantine/2", json={"resolution": "removed_from_record", "actor": "Pat Reviewer",
                                                        "note": "privacy report filed"})
    assert r.status_code == 200 and r.json()["quarantine"]["unresolved"] == []
    entry = next(e for e in api.get(f"/cases/{case_id}/audit").json() if e["action"] == "quarantine_resolve")
    assert entry["actor"] == "Pat Reviewer" and entry["details"]["page"] == 2
    assert entry["details"]["resolution"] == "removed_from_record" and entry["details"]["label"] == "Removed from the record"

    # export works, and the Trust Receipt says what was excluded
    r = api.get(f"/cases/{case_id}/export", params={"format": "receipt", "actor": "Pat Reviewer"})
    assert r.status_code == 200
    assert "Other-patient pages excluded: 1 (clinical notes p. 2; never used or cited)" in r.text
    assert "Other-patient pages excluded: 1" in api.get(f"/cases/{case_id}/receipt").text

    # safety net: an identifier from the page in the letter blocks export even after resolution and approval
    mrn = leaks[1]
    edited = text.replace("Reviewer flags:", f"Also see record {mrn}.\n\nReviewer flags:") if "Reviewer flags:" in text \
        else text + f"\n\nAlso see record {mrn}."
    assert api.post(f"/cases/{case_id}/review", json={"action": "edit", "actor": "Pat Reviewer", "text": edited}).status_code == 200
    assert api.post(f"/cases/{case_id}/review", json={"action": "approve", "actor": "Pat Reviewer"}).json()["approved"]
    r = api.get(f"/cases/{case_id}/export", params={"format": "pdf", "actor": "Pat Reviewer"})
    assert r.status_code == 409 and mrn in r.json()["detail"] and "no override" in r.json()["detail"]
    with pytest.raises(ex.ExportBlocked):  # the export function itself refuses, whatever calls it
        ex.export_case(store, edited, "Pat Reviewer")


def test_belongs_to_patient_also_unblocks_and_cases_without_quarantine_are_unchanged(tmp_path, env):  # noqa: F811
    api, _ = make_api(tmp_path, client=FakeClient(responder_for("snf-033", [])))
    case_id = upload(api, "snf-033").json()["case_id"]
    assert wait(api, api.post(f"/cases/{case_id}/jobs").json()["job_id"])[0]["state"] == "done"
    api.post(f"/cases/{case_id}/review", json={"action": "approve", "actor": "Pat Reviewer"})
    api.post(f"/cases/{case_id}/quarantine/2", json={"resolution": "belongs_to_patient", "actor": "Lee Reviewer"})
    q = api.get(f"/cases/{case_id}/quarantine").json()
    assert q["pages"][0]["resolution"]["label"] == "Belongs to this patient (identifiers corrected)"
    assert q["pages"][0]["resolution"]["actor"] == "Lee Reviewer"
    assert api.get(f"/cases/{case_id}/export", params={"format": "pdf", "actor": "Pat Reviewer"}).status_code == 200


def test_trust_receipt_line():
    assert ex.excluded_line([]) == "Other-patient pages excluded: 0"
    assert ex.excluded_line([2, 5]) == "Other-patient pages excluded: 2 (clinical notes pp. 2, 5; never used or cited)"
    assert ex.excluded_line(None).startswith("Other-patient pages excluded: not checked")


def test_a_passage_never_spans_a_removed_page():
    notes = doc("=== PT EVALUATION - 11/28/2026 ===\nPT 5 days/week.", "other patient's page",
                "LAKESHORE (synthetic)\nPatient: X\n=== OT - 11/29/2026 ===\nOT daily.")
    kept = IngestResult(source_path="x", pages=[notes.pages[0], notes.pages[2]], full_text="")
    spans = [(p.page_start, p.page_end) for p in note_passages(kept)]
    assert spans == [(1, 1), (3, 3), (3, 3)]
    para = IngestResult(source_path="x", pages=[PageText(page_number=1, text="line one", method="text"),
                                                PageText(page_number=3, text="line three", method="text")], full_text="")
    assert [(p.page_start, p.page_end) for p in note_passages(para)] == [(1, 1), (3, 3)]
