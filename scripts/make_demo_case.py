"""Build the demo-mode sample case (data/demo/sample_case/) from one synthetic case and a stored pipeline run.

Copies the case's two born-digital PDFs and the run's step logs (NN_*.json) for that case, and writes
sample.json (source case, run, time, cost). "Load sample case" in the review screen then opens a drafted case
with no upload and no model call. Rebuild it after a pipeline change so the demo shows current output.

Usage:
  python scripts/make_demo_case.py --run 20261128-xxxxxx-pipeline [--case snf-001]
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "demo" / "sample_case"


ABSOLUTE = re.compile(r'[A-Za-z]:(?:\\\\|/)|"/(?:home|Users)/')


def relative_paths(text: str) -> str:
    """Make the logs' file paths repo-relative so no local folder (or user name) is committed."""
    for root in (json.dumps(str(ROOT))[1:-1], ROOT.as_posix()):
        for sep in ("\\\\", "/"):
            text = text.replace(root + sep, "")
    if ABSOLUTE.search(text):
        raise SystemExit("an absolute path is left in the step logs; not writing the sample")
    return text


def build(run: str, case: str = "snf-001", out: Path = OUT) -> Path:
    case_dir = ROOT / "data" / "cases" / case
    if not json.loads((case_dir / "case.json").read_text(encoding="utf-8")).get("synthetic"):
        raise SystemExit(f"{case} is not marked synthetic; the demo uses synthetic cases only")
    store = ROOT / "evals" / "runs" / run / "store" / case
    logs = sorted(store.glob("[0-9][0-9]_*.json"))
    if not (store / "06_verify.json").exists():
        raise SystemExit(f"{store} has no 06_verify.json (run the pipeline with --verify)")
    row = next(json.loads(l) for l in open(ROOT / "evals" / "runs" / run / "results.jsonl", encoding="utf-8")
               if json.loads(l)["case_id"] == case)
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    for name in ("denial_letter.pdf", "clinical_notes.pdf"):
        shutil.copy2(case_dir / name, out / name)
    for f in logs:
        (out / f.name).write_text(relative_paths(f.read_text(encoding="utf-8")), encoding="utf-8")
    timings = row.get("timings") or {}
    live = "draft" in timings  # batch runs time everything except the first draft
    info = {"source_case": case, "run": run, "synthetic": True,
            "seconds": round(sum(timings.values()), 1) if live else None, "timings": timings if live else None,
            "cost_usd": round(sum((c or {}).get("cost_usd") or 0 for c in row.get("calls", [])), 4),
            "note": "Synthetic sample for demo mode. Built by scripts/make_demo_case.py; do not edit by hand."}
    (out / "sample.json").write_text(json.dumps(info, indent=1), encoding="utf-8")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True)
    ap.add_argument("--case", default="snf-001")
    a = ap.parse_args()
    out = build(a.run, a.case)
    print(f"wrote {out.relative_to(ROOT)}: {', '.join(sorted(p.name for p in out.iterdir()))}")


if __name__ == "__main__":
    main()
