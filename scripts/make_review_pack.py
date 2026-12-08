"""Build the human rating pack (review_pack/) from a stored pipeline run: letters + Trust Receipts + rating form.

Each document is written as one PDF: a banner (synthetic, unapproved draft, for rating only), the drafted
letter / gap report / resubmit note exactly as the pipeline produced it, then its Trust Receipt (every claim,
its source and page, the verifier's result). Reviewers rate each document 1-5 on the rating form (PDF to print,
CSV to fill in). No model calls.

Usage:
  python scripts/make_review_pack.py --run 20261128-xxxxxx-pipeline snf-001 snf-016 ...
  python scripts/make_review_pack.py --run <run> snf-001 snf-012@<later run> ...   # one case from another run
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import export as ex  # noqa: E402

OUT = ROOT / "review_pack"
CRITERIA = [
    ("accuracy", "Accuracy: the facts (patient, dates, services, clinical findings) match the record"),
    ("citations", "Citations correct: each rule and note cited says what the document claims it says"),
    ("persuasive", "Persuasiveness: the argument would move a plan reviewer (for gap reports / resubmit notes: "
                   "the guidance is clear and actionable)"),
    ("ready", "Ready to sign with light edits (under 10 minutes of editing)"),
    ("overall", "Overall quality"),
]
SCALE = "1 = poor, 2 = weak, 3 = acceptable, 4 = good, 5 = excellent"
DOC_LABEL = {"appeal_letter": "Appeal letter", "gap_report": "Gap report (no letter)",
             "resubmit_note": "Resubmit note (no letter)"}


def banner(n: int, case_id: str, category: str, doc_type: str) -> str:
    return (f"REVIEW PACK - DOCUMENT {n:02d}   ({case_id}, {category.replace('_', ' ')}, "
            f"{DOC_LABEL.get(doc_type, doc_type)})\n"
            "SYNTHETIC TEST CASE. ALL NAMES, IDS AND ORGANIZATIONS ARE FICTIONAL.\n"
            "AI-drafted and NOT approved: shown exactly as the pipeline produced it, for rating only. Do not send.\n"
            "The Trust Receipt after the document lists every claim, its source and page, and the verifier's result.\n"
            + "=" * 80 + "\n\n")


def form_text(docs: list[dict]) -> str:
    lines = ["RATING FORM - SNF denial appeal drafts (synthetic test cases)", "",
             "Reviewer name: ______________________   Role: ______________________   Date: ____________", "",
             f"Rate each document on each line. Scale: {SCALE}.",
             "Use the Trust Receipt to check citations. Comments: anything wrong, missing or that you would change.",
             "Fill in this PDF by hand, or rating_form.csv in a spreadsheet.", ""]
    for d in docs:
        lines += ["-" * 100, f"DOCUMENT {d['n']:02d}  {d['file']}  ({DOC_LABEL.get(d['document_type'])})", ""]
        lines += [f"  [ 1  2  3  4  5 ]  {text}" for _, text in CRITERIA]
        lines += ["", "  Comments: ________________________________________________________________________",
                  "  __________________________________________________________________________________", ""]
    lines += ["-" * 100, "Thank you. These are synthetic cases: no real patient data is involved.",
              "Drafts are AI-assisted and not legal advice."]
    return "\n".join(lines)


def build(run: str, case_ids: list[str], out: Path = OUT, runs_root: Path = ROOT / "evals" / "runs") -> list[dict]:
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    docs = []
    for n, item in enumerate(case_ids, 1):
        cid, _, case_run = item.partition("@")  # "snf-012@<run>" takes that case from another run
        run_dir = runs_root / (case_run or run)
        case = json.loads((ROOT / "data" / "cases" / cid / "case.json").read_text(encoding="utf-8"))
        if not case.get("synthetic"):
            raise SystemExit(f"{cid} is not marked synthetic")
        vd = ex.load_verified(run_dir / "store" / cid)
        d = vd.draft.draft
        receipt = ex.trust_receipt(d, vd.verification, f"{cid} (review pack document {n:02d})", rounds=vd.rounds)
        name = f"{n:02d}_{cid}_{d.document_type}.pdf"
        ex.to_pdf(banner(n, cid, case["category"], d.document_type) + d.text, out / name, receipt=receipt)
        rr = ex.receipt_rows(d, vd.verification)
        docs.append({"n": n, "file": name, "case_id": cid, "run": case_run or run, "category": case["category"],
                     "denial_type": case["expected"]["denial_type"], "document_type": d.document_type,
                     "claims": len(rr), "need_review": sum(r.result != "verified" for r in rr),
                     "verified_clean": bool(vd.verification and vd.verification.passed)})
    ex.to_pdf(form_text(docs), out / "rating_form.pdf")
    with open(out / "rating_form.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["reviewer", "document", "file"] + [k for k, _ in CRITERIA] + ["comments"])
        for d in docs:
            w.writerow(["", f"{d['n']:02d}", d["file"]] + [""] * len(CRITERIA) + [""])
    (out / "manifest.json").write_text(json.dumps({"run": run, "scale": SCALE, "criteria": dict(CRITERIA),
                                                   "documents": docs}, indent=1), encoding="utf-8")
    (out / "README.txt").write_text(
        "REVIEW PACK (synthetic test cases only)\n\n"
        f"{len(docs)} AI-drafted documents from pipeline run {run} (manifest.json lists any taken from a later run),\n"
        "each with its Trust Receipt, plus a rating form.\n"
        "1. Read each NN_*.pdf. The Trust Receipt at the end shows every claim's source and page.\n"
        "2. Rate each document on rating_form.pdf (print) or rating_form.csv (spreadsheet).\n"
        "   Criteria: accuracy, citations correct, persuasiveness, ready to sign with light edits, overall (1-5),\n"
        "   plus comments.\n"
        "3. Return the form. Do not send any document to a plan: they are unapproved drafts of fictional cases.\n\n"
        "Every document is AI-assisted and not legal advice. All names, IDs and organizations are fictional.\n"
        "Built by scripts/make_review_pack.py; manifest.json lists each document's case, type and claim counts.\n",
        encoding="utf-8")
    return docs


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True)
    ap.add_argument("case_ids", nargs="+")
    a = ap.parse_args()
    docs = build(a.run, a.case_ids)
    for d in docs:
        print(f"{d['n']:02d} {d['case_id']} {d['category']:24} {d['document_type']:14} claims={d['claims']} "
              f"need_review={d['need_review']}")


if __name__ == "__main__":
    main()
