# Demo script (10 minutes)

For: anyone running a live demo for nursing-home admissions or billing staff, or for a reviewer.
Everything shown is **synthetic**, and every draft is **AI-assisted and not legal advice**. Say both at the start.

The demo case is **snf-051**: a 79-year-old after surgery for a distal femur fracture. The plan denied the SNF
admission with "needs can be met at home with home health". The notice has four procedural defects.
**Load sample case** opens the same case with a stored, verified draft from run `20261128-210948-pipeline`:
36 claims, all verified, drafted in 108 s for $0.17. So the demo works even with no API at all.
A live run through the web UI on 2026-11-30 took 117 s and cost $0.17 (33 claims, 2 redraft rounds, 1 claim left
flagged for the reviewer).

## Before the demo (5 minutes, not on screen)

```powershell
cd path\to\your\clone                               # the repo folder
.\.venv\Scripts\Activate.ps1
$env:CASE_STORE = "$env:TEMP\appeal_demo_store"     # empty store, so the queue starts clean
Remove-Item -Recurse -Force $env:CASE_STORE -ErrorAction SilentlyContinue
uvicorn app.api:app
```

- Open http://127.0.0.1:8000/app/ in the browser. Zoom to 125% so the claims are readable on a shared screen
  (or use **Settings > Appearance > Font size > Large**).
- **Settings > Reviewer**: type your name now; approve, flag, edit and export need it.
- Keep a File Explorer window open on `data\cases\snf-051\`, showing `denial_letter.pdf` and `clinical_notes.pdf`.
- Live drafting needs `ANTHROPIC_API_KEY` in `.env`. One live run costs about $0.17 and is added to the spend log
  `evals\cost_log.csv`; the app refuses to start a run that could pass the $30 cap.
- Keep the uvicorn window visible to you (not on screen): if a run fails, the details are there, never in the UI.
- Close other tabs. Never open `.env` or any real patient file while sharing your screen.

## The script

| Time | Do | Say |
|---|---|---|
| 0:00 | Show the dashboard ("Welcome to SNF Appeal Review"). | "When Medicare Advantage plans deny a skilled nursing admission, HHS OIG found that only 18 percent of denials are appealed, and plans overturn 95 percent of those appeals. The gap is staff time, not merit. This tool turns a denial into a cited, review-ready appeal letter in a couple of minutes. Everything you'll see is synthetic test data, and the letter is AI-assisted; a person reviews and signs it." |
| 0:45 | **Upload.** Click **New appeal**. Add `denial_letter.pdf` and `clinical_notes.pdf` from `snf-051`. Tick "These are synthetic test documents". Click **Draft and verify**. | "I upload the plan's denial notice and the clinical notes, exactly as the facility has them. Scans work too; it falls back to OCR. Uploads are blocked if they contain patient identifiers (name, member ID, date of birth) and aren't marked synthetic." |
| 1:00 | **Progress.** The steps tick off one by one with their times: Read, Extract, Classify, Retrieve, Defects, Draft, Verify. | "It reads both documents, pulls out the claim number, dates and deadline, classifies the denial, finds the Medicare rules and the matching clinical notes, scans the notice for procedural defects, drafts the letter, and then a second model checks every sentence against its source." Keep talking while it runs (next row). |
| 1:20 | (While drafting; Verify is the longest step) | "It's a fixed pipeline, not a free-roaming agent. The rules come only from documents in the knowledge base: the CFR, the Medicare Benefit Policy Manual and CMS guidance. Never from model memory. If evidence is missing, it says 'evidence missing' rather than guessing." |
| 3:00 | The **Case review** page opens by itself. Point at the line under the title (drafted in N s, model cost, redrafts) and the **Trust Receipt summary** on the right. | "Thirty-some claims. Each one is a sentence in the letter, and each is checked against what it cites. The extracted facts are at the top, each with the line of the letter it came from." |
| 3:15 | **Click a sentence.** In the **Claims** column, in the first **evidence** paragraph, click a claim that quotes the physician (in the sample: *Dr. Simulacrum wrote "I order transfer to a skilled nursing facility."*; a live draft may word it differently). | "Click any sentence and the Source panel shows exactly where it comes from: the physician's note, the page, the words highlighted. The letter never states medical judgment of its own; it quotes the treating clinician." |
| 3:45 | Click a **rule** claim (e.g. the one citing 42 CFR 422.101(c)). | "Rules are quoted from the regulation text itself, with section and page, and a link to the official source." |
| 4:15 | **Defect Scanner.** Point at **Defects found (4)** on the right, then click the defect claim that begins *"The plan points to a lower level of care"*. | "This paragraph is written by plain code, not the model. It found four defects in the plan's notice. Here, the plan redirected her to home health although her physician ordered SNF care. It cites 42 CFR 422.101(c), 409.35(a) and CMS's February 6, 2024 FAQ memo, page 6, which says a plan 'cannot deny admission to that post-acute setting and/or redirect the care to a different setting' when the physician orders it and the patient meets the Medicare criteria. That's the memo's exact wording, highlighted on the left." |
| 5:15 | Click the other defect claims briefly: plan's own criteria (memo p. 1), reviewer not a physician (memo p. 10), no individualized review (memo p. 1). | "Plan's own criteria where Medicare's are fully established; a nurse signing a medical-necessity denial; a generic reason. Each one gets the regulation and the CMS memo." |
| 6:00 | **Trust Receipt (text)** button at the top. | "This is what goes with the letter: every claim, its source and page, and the verifier's result. If anyone asks 'where does this sentence come from', the answer is on paper." |
| 6:30 | (Optional, 30 s) Open **Plan Scorecard** at the bottom of the page: pick an insurer and contract. | "For context, each insurer's published prior-authorization numbers, with source and page. They cover all services, not SNF, so they're context only and never evidence in a letter." |
| 7:00 | **Approve.** In the **Approval** card, read the checklist, then click **Approve this text**. | "Nothing leaves the tool until a person approves this exact text. If I edit it or flag a problem afterwards, the approval is cancelled and I have to approve again." |
| 7:30 | **Export.** Click **Go to export** (or **Open letter**). Click **Download PDF (letter + Trust Receipt)** and open it. Show **Download DOCX** and the **Audit log** card. | "PDF or Word, with the Trust Receipt attached, and an audit log of who uploaded, approved and exported, and when. The letter carries a line saying it was prepared with AI assistance and is not legal advice. Faxing or mailing it stays with you." |
| 8:15 | (Optional, 30 s) Mention the other two outcomes. | "Not every denial gets a letter. If the record doesn't support an appeal yet, you get an evidence gap report and a Missing-Evidence Kit: what to request, and a physician letter template with blanks for the physician's own words. If it's a paperwork error, you get a resubmission note with the correct value from the record." |
| 8:45 | Close. | "On 50 synthetic test cases: no fabricated citations, the verifier caught all 54 planted errors, denial type right every time, and a draft in about a minute or two. What would stop you from using this on your next denial?" Then stop talking and listen. |

## Fallback: the API is slow or down

Use this if the draft hasn't finished by **3:00**, the page shows an error, or there's no key or network.
The page says what went wrong in plain words ("API key not found, check .env", "Spend cap reached", "OCR
failed: ...") and offers **Try drafting again**; the technical details are only in the uvicorn window.

1. Say: *"While that runs, here's the same case drafted earlier by the same pipeline."*
2. Click **Dashboard**, then **Load sample case** in the welcome band (or **Or load the sample case** on the New
   appeal page). It opens snf-051 with its stored draft, with no upload and no model call. The header reads
   "sample from snf-051, stored draft (no model call)".
3. Continue from **3:15**. Every step after that (click a sentence, defects, Trust Receipt, approve, export) works
   the same on the sample. In the sample, the four defect claims are claims 31-34 (paragraph 15).
4. If the live draft finishes later, leave it in the queue; don't switch back mid-demo.

If the web UI itself won't start, open a letter PDF and its Trust Receipt from the rating pack in `review_pack\`
(for example `01_snf-001_appeal_letter.pdf`), or show the stored draft in `data\demo\sample_case\`.

## Don't

- Don't say it gives legal advice, decides medical necessity, or submits appeals. It drafts; staff review and send.
- Don't upload anything real. The tool blocks uploads that look like real patient data, but don't test that in a
  demo.
- Don't promise accuracy on real cases. The results are on synthetic cases only.

## After the demo

- Write down where they hesitated and the exact answer to the last question.
- Reset for the next demo: `Remove-Item -Recurse -Force $env:CASE_STORE`. Or use a fresh `CASE_STORE` folder.
