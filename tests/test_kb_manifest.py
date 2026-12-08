"""data/kb must match sources.json exactly: every file there is listed, and every entry has its file.

This replaces name-based .gitignore rules: anything that lands in data/kb (a duplicate download, a personal
file, a stray CSV) fails here until it is listed in sources.json or removed. Only Noah changes data/kb.
"""

import json

from app.kb import KB_DIR

MANIFEST = KB_DIR / "sources.json"


def entries() -> list[dict]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def test_manifest_is_a_list_with_unique_files():
    files = [e["file"] for e in entries()]
    assert files, "sources.json lists no files"
    assert len(files) == len(set(files)), f"listed twice: {sorted({f for f in files if files.count(f) > 1})}"


def test_every_file_in_data_kb_is_listed_in_sources_json():
    listed = {e["file"] for e in entries()}
    on_disk = {p.name for p in KB_DIR.iterdir() if p.is_file() and p.name != "sources.json"}
    unlisted = sorted(on_disk - listed)
    assert not unlisted, f"files in data/kb not listed in sources.json (list them or remove them): {unlisted}"


def test_every_sources_json_entry_has_its_file():
    missing = sorted(e["file"] for e in entries() if not (KB_DIR / e["file"]).is_file())
    assert not missing, f"sources.json entries with no file in data/kb: {missing}"


def test_data_kb_has_no_subfolders():
    assert not [p.name for p in KB_DIR.iterdir() if p.is_dir()]
