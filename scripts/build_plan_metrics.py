"""Build data/plan_metrics.json for the Plan Scorecard from the insurers' published PA-metrics PDFs.

The PDFs live in data/kb/ and must be listed in data/kb/sources.json with "use": "scorecard" (plus file, title,
url, downloaded_on). No model calls.

Usage:  python scripts/build_plan_metrics.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import plan_metrics as pm  # noqa: E402
from app.kb import KBError  # noqa: E402


def main() -> int:
    try:
        data = pm.build()
    except (KBError, pm.ParseError) as e:
        print(f"ERROR: {e}")
        return 1
    pm.OUT.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
    for s in data["sources"]:
        print(f"{s['insurer']:18} {s['period']:6} {s['contracts']:3} contracts  {s['file']}"
              + ("  (STALE: over 12 months old)" if s["stale"] else ""))
    print(f"wrote {pm.OUT.relative_to(pm.REPO_ROOT)}: {len(data['contracts'])} contracts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
