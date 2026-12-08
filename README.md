# SNF Denial Appeal Agent

Turns a **Medicare Advantage prior-authorization denial for a skilled nursing facility (SNF) admission** into a
cited, review-ready appeal letter in one to two minutes. Every sentence in the letter is linked to the passage it
comes from: a Medicare rule or the treating clinician's own notes. A person checks it and approves the exact text
before anything can be exported.

**Results on 50 synthetic cases:** all 8 quality bars pass. 0 fabricated citations, 54/54 planted errors caught by
the verifier, 100% denial-type accuracy, 0 silent paperwork errors, and a median of 70 s from upload to verified
draft. Details in [Eval results](#eval-results-50-synthetic-cases) and [evals/REPORT.md](evals/REPORT.md).

![Case review: clicking a sentence shows its source passage with the quoted words highlighted](docs/screenshots/review.png)

## Important notices

> **AI-assisted, not legal advice.** Letters, gap reports and resubmission notes are drafted with AI. They are not
> legal advice and not medical judgment: the letters quote the treating clinicians and the published rules, and a
> qualified person must review and approve every document before it is used. Every generated document carries a
> line saying it was AI-assisted and is not legal advice.
>
> **Synthetic data only.** Every case, name, member ID, NPI, plan and organization in this repo is fictional and
> marked SYNTHETIC. No real patient data was used to build or test it. The app refuses uploads unless the uploader
> confirms the files are synthetic. Do not use it with real patient data: it has no HIPAA safeguards.

## Why

In June 2024, Medicare Advantage organizations denied 12 percent of requests for SNF admission. Only **18 percent**
of those denials were appealed, and when they were, the plans overturned **95 percent** of them
(HHS OIG, *Medicare Advantage Organizations Overturned Nearly All Appealed Prior Authorization Denials for Skilled
Nursing Facility Admission*, OEI-09-24-00331, June 2026). Most denials that would be overturned are never
challenged. The bottleneck is the staff time it takes to write a good appeal, not the merit of the case.

## What it does

Input: the plan's denial notice and the clinical notes (born-digital PDF, scanned PDF, or image).
Output, depending on the denial:

| Denial | Output |
|---|---|
| Medical necessity ("can be cared for at a lower level") | **Appeal letter**: one rule per argument, the treating clinicians quoted, every claim cited |
| Missing prior authorization | **Appeal letter**: the authorization facts, then the skilled-care argument |
| Weak or missing evidence | **Gap report** plus a **Missing-Evidence Kit** (a checklist of documents to request and a physician letter template with blanks for the physician's own words). No letter: the record does not support one yet |
| Admin error (wrong member ID, NPI, code, dates...) | **Resubmission note**: what is wrong and the correct value from the record. No letter |

It also scans the denial notice for **procedural defects**: the plan used its own criteria where Medicare's are
fully established, redirected the patient to a lower setting that the physician did not order, gave a generic
reason with no sign of individualized review, did not identify the reviewer as a physician, or decided too late.
Each defect is cited to the regulation and, where it applies, to CMS's February 6, 2024 FAQ memo on coverage
criteria.

Every document comes with a **Trust Receipt**: page 1 summarizes the claim counts and lists every claim that needs
review; the appendix lists each claim, its sources with page numbers, and the verifier's result. It also states
how many chart pages were excluded because they belong to another patient.

![Letter page: the draft with numbered source markers, export locked until a reviewer approves the exact text](docs/screenshots/letter.png)

## Architecture

A fixed pipeline, not a free-roaming agent loop. Each step's input and output is saved to the case store
(`NN_step.json`), so any sentence in a letter can be traced back to its source.

```mermaid
flowchart LR
    IN["Denial letter +<br/>clinical notes<br/>PDF, scan, image"]

    subgraph PIPE["Fixed pipeline: every step saved to the case store"]
        direction LR
        S1["1 INGEST<br/>text layer,<br/>OCR fallback"]
        S2["2 EXTRACT<br/>facts, dates,<br/>codes, deadline"]
        S2B["2b IDENTITY<br/>other-patient pages<br/>quarantined"]
        S3["3 CLASSIFY<br/>denial type,<br/>urgent flag"]
        S4["4 RETRIEVE<br/>rules + note<br/>passages"]
        S4B["4b DEFECTS<br/>procedural<br/>violations"]
        S5["5 DRAFT<br/>claims citing<br/>passage ids"]
        S6{"6 VERIFY<br/>each claim vs<br/>its source"}
        S1 --> S2 --> S2B --> S3 --> S4 --> S4B --> S5 --> S6
        S6 -- "unsupported:<br/>redraft, max 2" --> S5
    end

    KB[("Knowledge base<br/>official CMS + eCFR<br/>Chroma")]
    KB -. "rules + pages" .-> S4
    KB -. "rule text" .-> S4B

    IN --> S1

    S6 -- "medical necessity /<br/>missing auth" --> OUT1["Appeal letter"]
    S6 -- "weak evidence" --> OUT2["Gap report +<br/>Evidence Kit"]
    S6 -- "admin error" --> OUT3["Resubmission note"]

    OUT1 --> S7
    OUT2 --> S7
    OUT3 --> S7

    S7["7 HUMAN REVIEW<br/>click a claim to see its source<br/>approve, edit, flag"]
    S7 --> EXP["Export<br/>PDF + DOCX +<br/>Trust Receipt<br/>+ audit log"]

    classDef model fill:#e8f0fe,stroke:#4a6fa5,color:#1a1a1a
    classDef human fill:#fff4e5,stroke:#c27c0e,color:#1a1a1a
    classDef out fill:#eaf6ec,stroke:#3c8d50,color:#1a1a1a
    class S2,S3,S4B,S5,S6 model
    class S7 human
    class OUT1,OUT2,OUT3,EXP out
```

Blue: model steps. Orange: human review. Green: outputs.

<details><summary>Text version</summary>

```
  denial letter + clinical notes (PDF / scan / image)
        |
  1 INGEST      text layer per page, Tesseract OCR fallback;            no model
        |       stops here if a document has no readable text
        |
  2 EXTRACT     plan, member, claim no., dates, codes, deadline         FAST_MODEL  -> DenialFacts
        |
  2b IDENTITY   name, MRN and DOB on every notes page vs the letter;    no model
        |       another patient's pages are quarantined: never
        |       retrieved or cited, export blocked until resolved
        |
  3 CLASSIFY    medical_necessity / admin_error / missing_auth,         FAST_MODEL  -> Classification
        |       urgent (72-hour) flag, action, evidence gaps
        |
  4 RETRIEVE    Medicare SNF rules + MA rules from Chroma (data/kb),    local embeddings
        |       matching clinical-note passages; ids + pages kept
        |
  4b DEFECTS    procedural defects in the denial notice (late          FAST_MODEL + code checks
        |       decision, no physician reviewer, generic reason, ...)
        |
  5 DRAFT       letter / gap report / resubmission note as claims,      STRONG_MODEL -> Draft
        |       each citing passage ids; code adds header, expedited
        |       line, defects paragraph, signature placeholder,
        |       AI-assisted line
        |
  6 VERIFY      every claim checked against its cited passages;         FAST_MODEL + code checks
        |       failures go back to step 5 (max 2 redrafts);
        |       unresolved claims and conflicts are flagged, never hidden
        |
  7 REVIEW      web UI (FastAPI + app/web): click a claim to see its    no model
                source, approve / edit / flag, export PDF + DOCX +
                Trust Receipt; append-only audit log with text hashes;
                export only after approval of the exact current text
```

</details>

### Design choices

- **Citations are ids, not text.** The drafting model sees retrieved passages labelled `R1`, `N3`, `L2` and must
  cite them by id. Code maps the ids back to the real source and page. A citation to anything that was not
  retrieved counts as fabricated, so the model has no way to cite a rule from memory.
- **A second model checks every sentence.** The verifier compares each claim with the passages it cites. Quotes
  are also checked word for word in code. Unsupported claims go back to the drafter, at most twice;
  whatever is still unsupported is flagged for the reviewer instead of being dropped silently.
- **Missing evidence is flagged, not argued.** If the notes don't document what a rule requires, the output says
  `evidence missing: ...`, and a weak case gets a gap report instead of a letter. The model never fills in a
  clinical fact.
- **Another patient's pages are a hard block, not a flag.** A misfiled chart page is common in real records. Code
  (no model) compares the name, MRN and DOB on every notes page with the patient in the denial letter.
  Mismatched pages are quarantined before any model sees the chart, so they can never be quoted or cited. The
  case shows a red banner. Export stays blocked until a reviewer records each page as removed from the record or
  as belonging to this patient. A last scan of the letter for that patient's identifiers blocks export with no
  override.
- **Legal-sounding text is written by code.** The procedural-defects paragraph, header, expedited-review line and
  AI disclaimer come from templates filled with extracted facts and exact quotes, not from the model.
- **The human approves a hash.** Approval is bound to the exact text. Any edit or flag after approval cancels it,
  and export is refused until the current text is approved again. Each action goes into an append-only audit log.
- **Every step is testable without the API.** Each LLM step takes an injected client; the whole pipeline runs in
  the tests with a fake one. The app enforces a spend cap and logs the cost of every live run.

## Eval results (50 synthetic cases)

The full pipeline ran on all 50 gate cases (run `20261128-151603-pipeline`, Batch API for first drafts, verifier
on). The full report, including two earlier 50-case runs, per-case costs, unresolved claims and limitations, is in
[evals/REPORT.md](evals/REPORT.md).

| Quality bar | Target | Result | |
|---|---|---|---|
| Fabricated citations | 0 | 0 (1 of 814 quotes shortened with "..." flagged to the reviewer) | PASS |
| Planted errors caught by the verifier | >= 95% | 54/54 (trap cases 6/6) | PASS |
| Denial-type accuracy | >= 90% | 100% | PASS |
| Paperwork fields correct or flagged | 100%, 0 silent errors | 100%, 0 silent errors | PASS |
| >= 1 rule answering the denial, per letter | 100% | 100% | PASS |
| Weak-evidence cases flagged instead of argued | 100% | 100% | PASS |
| Procedural defects (recall / false positives) | 100% / 0 | 100% / 0 | PASS |
| Upload to verified draft | < 5 min | median 70 s, max 119 s (34 live cases) | PASS |

Also:
- 50/50 drafts, all of the right document type; 98.9% of all required rules cited.
- 46/50 verified clean; 4 cases end with 5 flagged claims for the reviewer.
- $0.08 per case through the Batch API, about $0.17 for a live run.
- A live run through the web UI (snf-051, 2026-11-30) took 117 s from start to verified draft, with Verify the
  longest step at 84 s.
- Six more cases were added after the gate run: 4 procedural-defect cases (snf-051 to 054) and 2 traps. In
  snf-055 the notice states two different notice dates. In snf-056 the chart holds a misfiled page for a patient
  with the same last name. In snf-055 the deadline is counted from the earlier date and flagged (checked by replaying
  live model outputs through the fixed code; a fresh live letter is not measured yet). In snf-056 a live run
  quarantined the other patient's page, and nothing from it appears in the letter.
- The entire build, including every eval run, used under $25 of API calls (`evals/cost_log.csv`).

The cases are built from specs in `scripts/case_specs/` by `scripts/casegen.py` and cover medical necessity, weak
evidence, admin errors, urgent cases, procedural defects and traps. The denial notices come in four layouts: letter,
form, fax and portal printout. Each case has a born-digital PDF and a scanned version for OCR. Trap cases plant
contradictory notes, false facts in the denial, another patient's pages in the chart (one with the same last
name; the identity check quarantines them and export stays blocked until a reviewer resolves them), and a notice that states two
different notice dates (the deadline is then counted from the earlier one, and the conflict is flagged).

## How to run (Windows, PowerShell)

Requirements: Python 3.13, [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) for scanned documents, and
an Anthropic API key for live drafting.

```powershell
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt      # exact versions: requirements.lock.txt
python scripts/load_kb.py            # build the Chroma KB from data/kb (rebuildable, gitignored)
uvicorn app.api:app                  # open http://127.0.0.1:8000/app/  (API docs at /docs)
```

`.env` in the repo root (never commit it):

```
ANTHROPIC_API_KEY=...
FAST_MODEL=claude-haiku-5-5          # extract, classify, defects, verify
STRONG_MODEL=claude-sonnet-5-5       # draft
TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
SPEND_CAP_USD=30                     # optional; the app refuses a run that could pass it
```

**No API key?** Click **Load sample case** on the dashboard. It opens a stored, verified draft of synthetic case
snf-051 with no model call, and every review step works on it: click a sentence, view defects, approve, export.
[DEMO.md](DEMO.md) is a 10-minute demo script.

```powershell
pytest -q                                                     # ~520 tests, no API calls (fake clients)
python scripts/validate_cases.py                              # check every synthetic case
python evals/run_evals.py --scorecard                         # every quality bar from stored runs, no API calls
python evals/run_evals.py --step pipeline --batch --verify    # full pipeline on all cases (costs money)
```

## Repository layout

| Path | What |
|---|---|
| `app/pipeline/` | the steps: `ingest`, `extract`, `identity`, `classify`, `retrieve`, `defects`, `draft`, `verify`, `evidence_kit`, `pipeline` |
| `app/llm.py`, `app/config.py` | structured-output calls validated by pydantic, cost tracking; model names from env |
| `app/kb.py`, `scripts/load_kb.py` | KB loader: section-level chunks with citation and page metadata |
| `app/cases.py` | case store behind the API and the web UI; review rules, triage queue, demo sample |
| `app/jobs.py`, `app/spend.py` | background pipeline runs with per-step progress; spend cap and cost log |
| `app/deid.py` | upload gate: refuses files with patient identifiers unless marked SYNTHETIC |
| `app/export.py` | Trust Receipt, PDF and DOCX export, audit log |
| `app/api.py`, `app/web/`, `app/web_data.py` | FastAPI endpoints and the web UI |
| `app/plan_metrics.py`, `data/plan_metrics.json` | Plan Scorecard: insurers' published prior-auth metrics, with source URL, page and date |
| `data/kb/` | public rule documents with download dates (`sources.json`) |
| `data/cases/` | 56 synthetic cases (`case.json` + born-digital and scanned PDFs) |
| `data/demo/` | the stored sample case behind **Load sample case** |
| `evals/` | evals per step, full-pipeline eval, gate scorecard, report, cost log |
| `review_pack/` | 10 drafts with Trust Receipts and a 1-5 rating form for human reviewers |
| `tests/` | pytest suite, including end-to-end web tests with a fake LLM |

## Knowledge base

Letters cite only documents in `data/kb/`, listed in [`data/kb/sources.json`](data/kb/sources.json) with URL
and download date:
- 42 CFR 409 Subpart D, the SNF level-of-care rules (eCFR);
- 42 CFR 422.101 and 422.138, and 42 CFR 422 Subpart M, the MA appeal rules (eCFR);
- Medicare Benefit Policy Manual, Chapter 8 (CMS);
- the CMS Feb. 6, 2024 FAQ memo on coverage criteria and utilization management;
- the CMS MA appeals flowchart and the CMS-1696 form;
- the HHS OIG SNF prior-authorization report and highlights.

The loader flags sources older than 12 months. The Plan Scorecard shows each insurer's published prior-auth metrics
as context only, never as evidence in a letter. Only the extracted values are published, in
`data/plan_metrics.json`. The insurers' own reports are not redistributed.

## Known limitations

- Synthetic data only; nothing has been tested on real records.
- Some bars rest on small labelled sets: defects on 4 cases, timing on 34 live cases, other-patient pages on 2 cases.
- The identity check reads printed names, MRNs and DOBs. A page with no identifiers takes the status of the page
  before it, so a misfiled page with no header at all would not be caught.
- 4 of 50 drafts end with claims flagged for review (a rule example stated as a rule, a plan read as treatment
  given, a comparison in the letter's own words, one shortened quote).
- The upload check for patient identifiers (`app/deid.py`) is a pattern check, not a full de-identification review.
- Published plan prior-auth metrics cover all services, not SNF admissions specifically.
- The KB covers only the sources above. Plan-specific medical policies are not included yet.
- Out of scope: legal advice, medical judgment, and submitting appeals by fax or mail.

Details: [evals/REPORT.md](evals/REPORT.md#known-limitations).

## License

No license has been chosen yet, so all rights are reserved for now. Third-party components keep their own
licenses. In particular, [PyMuPDF](https://pymupdf.readthedocs.io/) is AGPL-3.0 (or commercial), and that
applies to anyone who distributes this app or runs it as a service. The bundled DejaVu Sans font is under its own
permissive license (`app/fonts/LICENSE-DejaVu.txt`).
