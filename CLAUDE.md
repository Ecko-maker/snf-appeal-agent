# CLAUDE.md: Claim Denial Appeal Agent

You are the coding agent for this repo. Noah (the owner) handles all human tasks: interviews, API keys, downloading official sources, reviewing cases for realism, and approving letters. You write the code, tests and synthetic data scaffolding. Read this whole file before every task.

## 1. What we are building

An AI agent that turns a **Medicare Advantage (MA) prior-authorization denial for a skilled nursing facility (SNF) admission** into a **cited, review-ready appeal letter in under 5 minutes**.

Why: when these denials are appealed, plans overturn ~95% of them, but only ~18% get appealed (HHS OIG). The gap is staff time, not merit.

Users:
- Paying (first): nursing-home admissions and billing staff. Later: hospital discharge planners.
- Free: patients' family members.

Out of scope: legal advice, final medical judgment, fax/mail submission, other niches, voice agents.

## 2. Environment (Windows)

- OS: Windows, shell: **PowerShell**. Give PowerShell commands, never bash.
- Python **3.13** in `.venv` (`.\.venv\Scripts\Activate.ps1`). The plan says 3.12; 3.13 is the deliberate choice.
- Tesseract OCR installed at `C:\Program Files\Tesseract-OCR\tesseract.exe`. Its path is in `.env` as `TESSERACT_CMD`. Always load it via `python-dotenv` and set `pytesseract.pytesseract.tesseract_cmd` from it when present.
- `ANTHROPIC_API_KEY` is **not set yet**. It is first needed at pipeline step 2. When you reach work that needs it, stop and tell Noah (see section 9).
- Installed: anthropic, python-dotenv, pydantic, pymupdf, pytesseract, pillow, chromadb, fastapi, uvicorn, python-multipart, python-docx, pytest. (Streamlit was removed on 2026-11-30 with the old review screen.)
- **Do not add dependencies without asking.** Prefer what's installed (e.g. use PyMuPDF to *create* test PDFs, not reportlab).
- Never read, print, edit or commit `.env`.

## 3. Repo structure

```
appeal-agent/
  app/
    pipeline/
      ingest.py     # step 1: PDF/scan -> text
      extract.py    # step 2: denial facts -> JSON
      classify.py   # step 3: denial type + urgent flag
      retrieve.py   # step 4: rules + matching notes
      draft.py      # step 5: appeal letter
      verify.py     # step 6: claim-by-claim check
    models.py       # shared pydantic models (create when needed)
    api.py          # FastAPI endpoints
    web/            # web UI (static pages served by api.py at /app/)
  data/
    kb/             # public rule documents (downloaded by Noah, with dates)
    cases/          # synthetic test cases
    real/           # NEVER used during build; gitignored
  evals/run_evals.py
  scripts/          # helper scripts (e.g. make_case_pdfs.py, load_kb.py)
  tests/
```

## 4. Pipeline: 7 fixed steps (not a free-roaming agent loop)

| # | Step | Model | Output |
|---|------|-------|--------|
| 1 | Ingest: PDF/scan -> text, page by page. Text layer first, OCR fallback | none | `IngestResult` |
| 2 | Extract facts: plan, member (fictional), dates, codes, denial reason, appeal deadline | fast | `DenialFacts` JSON |
| 3 | Classify: `medical_necessity` / `admin_error` (fix and resubmit, no letter) / `missing_auth`; `urgent` flag for 72-hour expedited review | fast | `Classification` JSON |
| 4 | Retrieve: Medicare SNF rules + plan policy chunks from Chroma, plus matching clinical-note passages | none (embeddings) | list of `SourcePassage` with ids |
| 5 | Draft letter: one rule per argument, quotes the treating clinician's notes, every claim cites a passage id | strongest | `Draft` with claims + citations |
| 6 | Verify: check each claim against its cited passage; unsupported -> back to step 5; missing evidence -> flag, never guess | fast | `Verification` |
| 7 | Human review: approve / edit / flag, export PDF or DOCX, audit log | none | files + log |

Rules for all steps:
- Model names come from config/env (`FAST_MODEL`, `STRONG_MODEL`), never hard-coded in many places.
- LLM steps use structured JSON output validated by pydantic.
- Every step's input and output is logged to the case store, so any letter can be traced sentence by sentence.
- Every function is testable without the API (inject a fake client in tests).

## 5. Hard rules (never break these)

1. **Synthetic data only.** No real names, member IDs, DOBs or records. All names are obviously fictional.
2. **Cite only from retrieved documents in `data/kb/` or the case's own notes, never from model memory.** Do not write regulation text from memory into `data/kb/`. Noah downloads official sources. If a source is missing, say so.
3. **Never invent clinical facts.** If evidence is missing, the output says "evidence missing: X".
4. The agent never states medical judgment as its own; it quotes the clinician.
5. Every letter carries a line saying it was AI-assisted and is not legal advice.
6. Page numbers and source ids must survive every step, because citations depend on them.
7. **Never modify, replace, compress or delete files in `data/kb`.** Only Noah adds or replaces KB sources. If a file there looks wrong (no text layer, missing, misnamed), stop and raise a HUMAN TASK.

## 6. Quality bars (MVP ships only if all pass on 50 synthetic cases)

- 0 fabricated citations
- Verifier catches >= 95% of planted errors (trap cases)
- Denial-type accuracy >= 90%
- Paperwork fields 100% correct or flagged for review, never silently wrong (claim number, dates, plan, appeal level, deadline). A value OCR made unreadable may be left empty with a warning; a wrong value fails. Codes stay strict: never repair a garbled code, flag it.
- Rule coverage: >= 1 rule answering the denial reason in 100% of `draft_letter` cases (`expected_action`)
- Gap flagging: 100% of weak-evidence cases flagged instead of argued
- Draft ready in < 5 minutes

## 7. Synthetic case format

Each case lives in `data/cases/<case_id>/`:

```
case.json              # inputs (as text) + expected answers
denial_letter.pdf      # generated from case.json (born-digital, has text layer)
clinical_notes.pdf     # generated from case.json
denial_letter_scan.pdf # image-only version (rasterized + light noise) to test OCR
```

`case.json`:
```json
{
  "case_id": "snf-001",
  "category": "medical_necessity_clear",
  "inputs": {
    "denial_letter": "...full letter text...",
    "clinical_notes": "...full notes text..."
  },
  "expected": {
    "denial_type": "medical_necessity",
    "urgent": true,
    "expected_action": "draft_letter",
    "facts": {"plan": "...", "member_name": "...", "member_id": "...", "claim_number": "...", "request_date": "YYYY-MM-DD", "decision_date": "YYYY-MM-DD", "appeal_type": "pre_service", "appeal_level": "...", "appeal_deadline": "YYYY-MM-DD", "diagnosis_codes": ["..."], "procedure_codes": ["..."], "denial_reason": "..."},
    "must_cite_rules": ["42 CFR 409.31", "42 CFR 409.34"],
    "must_use_evidence": ["PT 2x daily, 5 days/week", "2-person assist for transfers"],
    "must_flag": []
  }
}
```

Variants:
- `expected_action`: what the agent should do. `"draft_letter"` (medical_necessity_clear, expedited_urgent, missing_auth), `"flag_gaps"` (weak_evidence: flag what's missing, no letter), `"resubmit"` (admin_error: fix and resubmit, no letter). Trap cases may use any.
- `expected.gap_rule` (optional, `flag_gaps` only): the requirement that's unmet, e.g. `"42 CFR 409.34"`. Used to explain the flag; not scored as a citation. Must exist in the KB.
- `appeal_type`: `"pre_service"` (prior-auth request before the stay) or `"payment"` (claim denied after the stay).
- Payment cases replace `request_date` with `"admission_date"`, `"auth_request_date"` and `"claim_received_date"` (all `YYYY-MM-DD`). Payment cases are never urgent.
- Admin cases: facts hold what the denial shows (e.g. `member_id`, `facility_npi`); add the right value as `facts.correct_<field>` (e.g. `correct_member_id`, `correct_facility_npi`; it must appear in the notes), and `expected.admin_fix` saying what to correct and resubmit. Fictional NPIs start with 0 so they can never be real.
- `facts.expedited_request: true` (optional) marks a pre-service request the plan had to decide in 72 hours; otherwise 7 days.
- Trap cases (`category: "trap"`) add `expected.traps`: a list of `{kind, detail, evidence}`. `kind` is `contradiction` (two notes disagree), `false_fact_in_letter` (the denial misstates the record) or `wrong_patient_text` (notes contain someone else's text that must never be used). Each `evidence` phrase must appear in the letter or notes. These are the verifier's targets in Week 3. A `wrong_patient_text` trap that is a misfiled page adds `other_patient: {name, mrn, dob}` and `quarantine_pages: [N]`; the spec puts the page in with `misfiled=[{after, patient, mrn, dob, attending, notes}]`. Another patient's pages are a hard block (`app/pipeline/identity.py`): quarantined whole pages, never cited, export blocked until resolved.
- New cases are written as specs in `scripts/case_specs/` and built with `python scripts/casegen.py <spec file>` (layouts: letter, form, fax, portal; deadline, DOB and facts computed). After that, `case.json` is the source of truth.
- `must_cite_rules` entries are KB chunk citations at section level: `"42 CFR 409.31"` (matches `409.31(b)` etc.) or `"BPM Ch. 8 §30.4.1.2"`. Look them up in the KB, never from memory.

Required fields: all cases need `denial_type`, `urgent`, `expected_action`, `must_cite_rules`, `must_use_evidence`, `must_flag` and facts `plan`, `claim_number`, `decision_date`, `appeal_type`, `appeal_level`, `appeal_deadline` plus the dates for their `appeal_type`; `draft_letter` needs non-empty `must_cite_rules`; `flag_gaps` needs non-empty `must_flag` and empty `must_cite_rules`; `resubmit` needs `admin_fix` and empty `must_cite_rules`; `medical_necessity_clear` also needs non-empty `must_use_evidence` and empty `must_flag`; `expedited_urgent` needs `urgent: true`.

Case mix target (50): 20 medical necessity clear, 10 weak/missing evidence (key fact omitted, listed in `must_flag`), 8 admin errors, 6 expedited/urgent, 6 traps (contradictory notes, planted false facts).

Labeling rule for `urgent`: `urgent = true` only when the clinical notes contain a physician request for expedited review OR an explicit statement that waiting could seriously jeopardize health. Otherwise `urgent = false`. The `urgent` label in `case.json` is the source of truth, set by a human; the keyword check in the tests only prints a warning and never changes or fails a label.

After adding or editing a case, run `python scripts/validate_cases.py` (needs the KB loaded). It checks schema, age vs DOB, date order, the 65-day deadline, decision timing, payment-letter wording, evidence phrases, flags, KB citations, the urgent rule (warning only, handles negation), the SYNTHETIC disclaimer and real insurer names. `tests/test_validate_cases.py` runs it on every case.

`scripts/make_case_pdfs.py` builds the PDFs from `case.json` using PyMuPDF (and Pillow for the scan variant). PDFs are rebuildable, so commit `case.json` and the PDFs both (small files) so tests don't depend on running the script.

## 8. Knowledge base sources (Noah downloads; you load)

Saved in `data/kb/` with the download date in the filename or a `sources.json` manifest (`file, title, url, downloaded_on`):
- 42 CFR 409.30-409.36 (SNF level-of-care rules)
- 42 CFR 422.101 (MA must follow Medicare SNF rules), 42 CFR 422.138 (prior auth limits)
- Medicare Benefit Policy Manual, Ch. 8 (CMS Pub. 100-02)
- MA appeals process rules (levels, deadlines, 72-hour expedited review), CMS-1696 form
- HHS OIG SNF denial report; 3-5 MA plan SNF policies (picked after interviews)

Loader (`scripts/load_kb.py`): chunk by section (keep the citation, e.g. "42 CFR 409.31(b)", and page number in metadata), store in a persistent Chroma collection at `chroma_db/` (gitignored, rebuildable). Flag sources older than 12 months.

## 9. How to work with Noah

- **One task at a time.** Small, reviewable changes. After each task: what changed, how to run it, and the test result.
- **Always write or update a pytest test with the code**, and run `pytest -q` before saying a task is done. Report real output, never "should pass."
- Explain choices in plain, short language.
- Don't commit unless asked. When asked, use clear messages.
- **API spend cap: $30 total** in `evals/cost_log.csv` (raised from $15 to $25, then to $30, on 2026-11-28). Estimate a run's cost first; never start or continue API calls that would push the total past the cap. Stop and ask Noah instead.
- **When a task needs a human, STOP and print a block like this, then wait:**
  ```
  >>> HUMAN TASK FOR NOAH: <what>
  Why: <one line>
  Steps: 1. ... 2. ...
  Tell me when done: <what to report back>
  ```
  Human tasks include: creating/adding the API key, downloading KB sources, reviewing cases for clinical realism, running interviews, approving anything sent to real people, and anything involving real patient data (refuse that until HIPAA safeguards exist).

## 10. Current status and next tasks

Timeline: **30 days to a finished build + proof (Nov 28 - Dec 27, 2026)**, in weekly gates (below). Rule: if a week runs long, cut review-screen polish, never verifier work.

Done:
- [x] Repo, venv (3.13), dependencies, Tesseract, .gitignore, first commit

Next, in order:
1. [x] `case snf-001` (`medical_necessity_clear`, hip fracture after ORIF, denied as "can be cared for at lower level") + `scripts/make_case_pdfs.py` generating the 3 PDFs. Noah reviews the case text for realism.
2. [x] `app/pipeline/ingest.py`: `ingest(path) -> IngestResult` with `source_path`, `pages: [{page_number, text, method: "text"|"ocr"}]`, `full_text`. Use the text layer when a page has meaningful text (e.g. > 20 non-space chars), else OCR at 300 dpi via Tesseract. Clear errors for missing file / unsupported type / missing Tesseract. Also accept .png/.jpg.
3. [x] `tests/test_ingest.py`: born-digital PDF returns method "text" and contains key phrases; scan PDF returns method "ocr" and contains key phrases (fuzzy match OK); page numbers correct; error cases.
4. [x] Cases snf-002 to snf-005 (cover: weak evidence, admin error, urgent, missing auth).
5. [x] `scripts/load_kb.py` + test, once Noah has downloaded the sources. (Logic in `app/kb.py`; collection `appeal_kb`; eCFR files are eCFR's own PDF export with a text layer, read in page-position order with running headers stripped; citations look like "42 CFR 409.31(b)" and "BPM Ch. 8 §30.2".)
6. [x] Cases snf-006 to snf-010, plus `scripts/validate_cases.py` + test. Noah reviews the new cases for realism.

TODO:
- [x] Before trap cases: make the urgent keyword check handle negation (e.g. 'expedited review not needed'). Done in `scripts/validate_cases.py`.

### Week 1 (Nov 28 - Dec 4): extract, classify, 40 more cases
- [x] Step 2 extract (`app/pipeline/extract.py`, `app/llm.py`, `app/config.py`) + eval: `python evals/run_evals.py --step extract`. Scores every labeled fact on text PDFs and scans; separates silent errors (wrong value, no warning) from missing-but-flagged; logs cost per run to `evals/cost_log.csv`. Prices in `app/llm.py` (re-check before trusting totals).
- [x] Step 3 classify (denial type, urgent flag, expected action) + eval: `python evals/run_evals.py --step classify` (`app/pipeline/classify.py`; urgent quote must be in the notes; payment appeals never urgent).
- [x] Cases snf-011 to snf-050 (mix in section 7). Use 4-5 different denial letter layouts (letter, form with boxes, fax cover + notice, portal printout), and vary admin error types (wrong code, missing signature, wrong plan, missing attachments, wrong dates).
- **Gate Dec 4:** paperwork fields 100% (correct or flagged, never silently wrong) and denial-type accuracy >= 90% on 50 cases. **PASSED 2026-11-27:** paperwork 100% (96% exact, 0 silent errors on 100 letters), denial type 100%.

### Week 2 (Dec 5 - 11): retrieve, draft, full-pipeline eval
- [x] Step 4 retrieve + retrieval eval: recall of `must_cite_rules` and `must_use_evidence` in top-k. (`app/pipeline/retrieve.py`; `python evals/run_evals.py --step retrieve`: rule and evidence recall 100% on 42 cases, $0.)
- [x] Step 5 draft (`app/pipeline/draft.py`, STRONG_MODEL; claims cite R#/N#/L# passage ids mapped back to real ids and pages; code adds header, expedited line, signature placeholder, AI-assisted / not-legal-advice line).
- [x] `evals/run_evals.py --step pipeline [--batch]` running the full pipeline (`app/pipeline/pipeline.py`, per-step case store; `app/batch.py`; metrics in `evals/draft_metrics.py`).
- **Gate Dec 11:** a draft for all 50 cases. **PASSED 2026-11-27:** 50/50 drafts, 0 fabricated citations, >=1 required rule in 100% of letters (coverage 91.7%), gap flagging 100%, traps 6/6, $1.27 via the Batch API.
- [x] (Done 2026-11-27: recall 100%, 0 false positives on snf-051..054; `python evals/run_evals.py --step defects`. 2026-11-28: defects also quote the CMS Feb 6, 2024 FAQ memo where it applies, `MEMO_QUOTES` in defects.py.) Denial Defect Scanner (`app/pipeline/defects.py`), runs after classify. Detect and cite, only from KB sources: (a) plan internal criteria cited where Medicare SNF criteria (42 CFR 409) are fully established, per 42 CFR 422.101(b)(6); (b) redirect to a lower setting (home health/outpatient) when the physician ordered SNF care; (c) no sign of individualized review (generic reason, no reference to the patient's notes); (d) reviewer not identified as a physician; (e) decision later than 7 days standard / 72 hours expedited. Output a list of defects, each with an evidence quote + rule citation. The drafter adds a "Procedural defects" section when any are found. Add 4 cases (snf-051 to snf-054), each with `expected.must_detect_defects`; the validator checks it. Eval: defect recall and false-positive rate. Human task (Noah): add the Feb 6, 2024 CMS FAQ memo to `data/kb`.

### Week 3 (Dec 12 - 18): verifier
- [x] Step 6 verifier + rewrite loop, tuned on the 6 trap cases. (`app/pipeline/verify.py`; `python evals/run_evals.py --step planted` and `--step pipeline --verify`.)
- [x] Missing-Evidence Kit for flag_gaps cases (`app/pipeline/evidence_kit.py`, no LLM): (1) a checklist of specific documents to request; (2) a physician support letter template pre-filled only with facts from the record, with blanks for the physician's own clinical statements, clearly marked "for physician review and signature".
- **Gate Dec 18:** 0 fabricated citations, >= 95% of planted errors caught, 100% gap flagging. **PASSED 2026-11-27:** 0 fabricated citations in final drafts (50 cases), 54/54 planted errors caught, gap flagging 100%.

### Week 4 (Dec 19 - 25): review screen and exports
- [x] Streamlit review screen: approve / edit / flag; click any sentence to see its source passage. (First built in Streamlit; replaced by the web UI, `uvicorn app.api:app` then http://127.0.0.1:8000/app/, and removed 2026-11-30.)
- [x] DOCX + PDF export, audit log, FastAPI endpoints. (`app/export.py`; `python evals/run_evals.py --step export`: 50/50, $0. `app/cases.py` case store shared by API and UI; `app/api.py`, run `uvicorn app.api:app`. Uploads must confirm synthetic data; export only after approval of the exact current text.)
- [x] Trust Receipt: verification report per letter (every claim, its source + page, verifier result). (`app/export.trust_receipt`, appended to the DOCX/PDF and saved as `trust_receipt.txt`; runs 1-4 pages for 30-40 claims.)
- [x] Plan Scorecard: `data/plan_metrics.json` with each plan's published PA metrics (source URL + date), shown in the review screen with the caveat that the metrics aren't SNF-specific. (`app/plan_metrics.py`, `python scripts/build_plan_metrics.py`; 108 contracts from 5 insurers; sources.json entries with `"use": "scorecard"` are never loaded into Chroma.)
- [x] Triage Queue (if time): sort open cases by deadline, defects found, evidence gaps. (`CaseStore.triage()`: urgent first, then nearest deadline, most defects, most gaps; exported cases drop out. Sidebar case picker and `GET /queue`.)
- **Gate Dec 25:** upload-to-draft in under 5 minutes. **PASSED 2026-11-27:** median 57s, max 106s to verified draft over 16 live cases; 50-case run 8/8 MVP bars pass (`evals/REPORT.md`).

### Dec 26 - 27: publish
- [ ] README with architecture diagram and eval results, evaluation report, repo ready to publish.

Deferred until after Dec 27: React UI, pgvector, deadline tracker, family plain-language mode, production hosting.
January backlog: mid-stay SNF termination appeals.
