"""Load data/kb/ (listed in sources.json) into the persistent Chroma collection at chroma_db/.

Rebuilds the collection from scratch each run. OCR text is cached in chroma_db/ingest_cache/,
so only the first run is slow. Flags sources downloaded more than 12 months ago.

Usage:
  python scripts/load_kb.py
  python scripts/load_kb.py --query "daily skilled services" --query "expedite a reconsideration" -k 3
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.kb import KBError, load_kb, open_collection  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--query", action="append", default=[], help="after loading, search for this text (repeatable)")
    parser.add_argument("-k", type=int, default=3, help="results per query (default 3)")
    args = parser.parse_args(argv)

    try:
        report = load_kb()
    except KBError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    print(f"\n{'file':48} {'chunks':>6}  {'read by':7}  downloaded")
    for r in report:
        flag = "  STALE (>12 months): re-download" if r.stale else ""
        print(f"{r.file:48} {r.chunks:>6}  {r.method:7}  {r.downloaded_on}{flag}")
    print(f"total chunks: {sum(r.chunks for r in report)}")
    ocr = [r.file for r in report if r.method != "text"]
    if ocr:
        print("\nNOTE: read by OCR (no text layer); check quoted text against the official source:")
        for f in ocr:
            print(f"  {f}")

    if args.query:
        col = open_collection()
        for q in args.query:
            res = col.query(query_texts=[q], n_results=args.k)
            print(f"\nquery: {q!r}")
            for rank, (doc, meta, dist) in enumerate(zip(res["documents"][0], res["metadatas"][0], res["distances"][0]), 1):
                pages = f"p. {meta['page_start']}" + (f"-{meta['page_end']}" if meta["page_end"] != meta["page_start"] else "")
                body = " ".join(doc.split("\n", 1)[-1].split())  # drop our "[citation] title" line
                print(f"  {rank}. {meta['citation']}  ({pages}, {meta['source_file']}, distance {dist:.3f})")
                print(f"     {body[:200]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
