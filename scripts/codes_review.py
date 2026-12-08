"""List every diagnosis and procedure code in the synthetic cases for human review (ICD-10-CM / CPT check).

Descriptions are copied from each case's own denial letter text (the line that carries the code), never written
from memory, so the reviewer checks the code against what the case says. Codes that appear in expected.facts but
not in the letter are listed with "(not in letter text)". Admin cases with a corrected code also list
facts.correct_<field> values. Rows in NOTES carry a question for the reviewer.

Usage:
  python scripts/codes_review.py                      # snf-011..snf-056 -> codes_review.txt
  python scripts/codes_review.py --from 1 --to 54 --out codes_review_all.txt
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "data" / "cases"

# Open questions from the realism review (2026-12-07), printed next to the row.
NOTES = {
    ("snf-033", "S42.232A"): "verify in codes review: was S42.202A; H&P now says displaced 3-part fracture, surgical neck",
    ("snf-056", "S32.591A"): "coder question: S32.59- per ramus vs S32.81- multiple pelvic fractures",
}


def description(code: str, *texts: str) -> str:
    """The text after the code on the first line that contains it, in the letter (then the notes)."""
    for text in texts:
        for line in text.splitlines():
            i = line.find(code)
            if i < 0:
                continue
            rest = line[i + len(code):].strip(" :-;,|()")
            rest = re.split(r";\s*(?=[A-Z]\d{2}|\d{5})", rest)[0].strip()  # stop at the next code on the line
            rest = re.split(r"\s*\(performed\b", rest)[0].strip()
            if rest:
                return rest
    return "(not in letter text)"


def rows_for(case: dict) -> list[tuple[str, str, str, str]]:
    facts = case["expected"]["facts"]
    letter, notes = case["inputs"]["denial_letter"], case["inputs"]["clinical_notes"]
    out = []
    for kind, key in (("diagnosis (ICD-10-CM)", "diagnosis_codes"), ("procedure (CPT/HCPCS)", "procedure_codes")):
        for code in facts.get(key) or []:
            out.append((case["case_id"], kind, code, description(code, letter, notes)))
    for k, v in facts.items():
        if k.startswith("correct_") and isinstance(v, str) and re.fullmatch(r"[A-Z]\d{2}\.?\w*|\d{5}", v):
            line = next((l.strip() for l in notes.splitlines() if v in l), "(not in notes text)")
            out.append((case["case_id"], f"{k} (admin fix)", v, f"notes: {line}"))
    return out


def build(first: int, last: int) -> str:
    rows = []
    for n in range(first, last + 1):
        f = CASES / f"snf-{n:03d}" / "case.json"
        if f.exists():
            rows += rows_for(json.loads(f.read_text(encoding="utf-8")))
    w = [max(len(r[i]) for r in rows) for i in range(3)]
    head = (f"CODES REVIEW: snf-{first:03d} to snf-{last:03d} (SYNTHETIC test cases)\n"
            "Descriptions are copied from each case's denial letter, not looked up. Check that each code exists, is\n"
            "current, and matches its description and the clinical story. Mark each row OK / WRONG (+ correct code).\n"
            f"{len(rows)} codes in {len({r[0] for r in rows})} cases.\n\n")
    lines = [f"{'case':{w[0]}}  {'type':{w[1]}}  {'code':{w[2]}}  description (as written in the case)  | review"]
    lines.append("-" * 110)
    lines += [f"{r[0]:{w[0]}}  {r[1]:{w[1]}}  {r[2]:{w[2]}}  {r[3]}  | ____"
              + (f"  NOTE: {NOTES[r[0], r[2]]}" if (r[0], r[2]) in NOTES else "") for r in rows]
    return head + "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--from", dest="first", type=int, default=11)
    ap.add_argument("--to", dest="last", type=int, default=56)
    ap.add_argument("--out", default="codes_review.txt")
    a = ap.parse_args()
    text = build(a.first, a.last)
    (ROOT / a.out).write_text(text, encoding="utf-8")
    print(f"wrote {a.out}: {text.splitlines()[3]}")


if __name__ == "__main__":
    main()
