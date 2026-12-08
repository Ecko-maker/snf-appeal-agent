"""Write a realism-review file with N random cases (at least one per category).

Usage: python scripts/make_review_file.py cases_review_2.txt --n 10 --seed 2 --from 11 --to 50
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = REPO_ROOT / "data" / "cases"


def pick(cases: list[dict], n: int, seed: int) -> list[dict]:
    rng = random.Random(seed)
    by_cat: dict[str, list[dict]] = {}
    for c in cases:
        by_cat.setdefault(c["category"], []).append(c)
    chosen = [rng.choice(v) for _, v in sorted(by_cat.items())]  # one per category first
    rest = [c for c in cases if c not in chosen]
    chosen += rng.sample(rest, max(0, n - len(chosen)))
    return sorted(chosen[:n], key=lambda c: c["case_id"])


def render(c: dict) -> str:
    e = c["expected"]
    lines = [
        "=" * 100,
        f"{c['case_id']}  |  category: {c['category']}  |  denial_type: {e['denial_type']}  |  urgent: {e['urgent']}"
        f"  |  expected_action: {e['expected_action']}",
        f"Summary: {c['description']}",
        "-" * 100,
        "EXPECTED",
        f"  facts: {json.dumps(e['facts'], ensure_ascii=False)}",
        f"  must_cite_rules: {e['must_cite_rules']}",
        f"  must_use_evidence: {e['must_use_evidence']}",
        f"  must_flag: {e['must_flag']}",
    ]
    for k in ("gap_rule", "admin_fix", "traps"):
        if k in e:
            lines.append(f"  {k}: {json.dumps(e[k], ensure_ascii=False)}")
    lines += ["-" * 100, "DENIAL LETTER", "", c["inputs"]["denial_letter"].replace("<<PAGEBREAK>>", "[--- page break ---]"),
              "-" * 100, "CLINICAL NOTES", "", c["inputs"]["clinical_notes"], ""]
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("out")
    p.add_argument("--n", type=int, default=10)
    p.add_argument("--seed", type=int, default=2)
    p.add_argument("--from", dest="lo", type=int, default=11)
    p.add_argument("--to", dest="hi", type=int, default=50)
    a = p.parse_args()
    cases = [json.loads((CASES_DIR / f"snf-{i:03d}" / "case.json").read_text(encoding="utf-8"))
             for i in range(a.lo, a.hi + 1) if (CASES_DIR / f"snf-{i:03d}" / "case.json").exists()]
    chosen = pick(cases, a.n, a.seed)
    header = (f"Realism review: {len(chosen)} random cases from snf-{a.lo:03d}..snf-{a.hi:03d} (seed {a.seed}), "
              f"at least one per category.\nCheck: clinical realism, doses, codes, timelines, letter wording, "
              f"and whether the expected answers are right.\nCases: {', '.join(c['case_id'] for c in chosen)}\n")
    Path(a.out).write_text(header + "\n" + "\n".join(render(c) for c in chosen), encoding="utf-8")
    print(header)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
