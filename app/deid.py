"""De-identification gate for uploads (beta): refuse documents that look like real patient records.

Every uploaded file is read (text layer, OCR fallback, as in step 1) in a temporary folder, before anything is
stored. If it contains patient identifiers - a name after "Patient:" / "Member name:", a member ID, a date of
birth, an MRN or an SSN - and the file is not explicitly marked synthetic, the upload is refused. The message
names the kinds of identifiers found, never their values.

"Marked synthetic" means an explicit marker such as "SYNTHETIC" (upper case), "(synthetic)", or "synthetic
test/data/document/case". The lower-case word on its own ("synthetic graft") does not count. This check is
extra to the uploader's confirmation checkbox, not a replacement, and it is not a full de-identification
review. A file that cannot be read is refused, because it cannot be checked.
"""

from __future__ import annotations

import re
import tempfile
from pathlib import Path

PATTERNS: dict[str, re.Pattern] = {
    "patient name": re.compile(
        r"(?i:\b(?:patient|member|resident|beneficiary|enrollee)(?:\s+name)?|\bname)\s*:\s*"
        r"[A-Z][a-zA-Z'\-]+(?:\s+[A-Z]\.)?\s+[A-Z][a-zA-Z'\-]+"),
    "member ID": re.compile(
        r"(?i:\b(?:member|subscriber|insurance|medicare|medicaid|plan|health\s+plan)\s*(?:id|#|number|no\.?)"
        r"|\bMBI)\s*[:#]?\s*[A-Z0-9][A-Z0-9\-]{4,}"),
    "date of birth": re.compile(
        r"(?i:\b(?:DOB|D\.O\.B\.?|date\s+of\s+birth|birth\s*date))\s*[:#]?\s*"
        r"(?:\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{4}-\d{2}-\d{2}|(?i:[a-z]{3,9})\.?\s+\d{1,2},?\s+\d{4})"),
    "MRN": re.compile(r"(?i:\bMRN|\bmedical\s+record\s*(?:number|no\.?|#))\s*[:#]?\s*[A-Z0-9][A-Z0-9\-]{3,}"),
    "SSN": re.compile(r"\b\d{3}-\d{2}-\d{4}\b"),
}
SYNTHETIC_MARK = re.compile(r"\bSYNTHETIC\b|(?i:\(synthetic\)|\bsynthetic\s+(?:test|data|document|case|record))")


class DeidError(Exception):
    """The upload looks like real patient data, or could not be read to check."""


def identifiers(text: str) -> list[str]:
    """Kinds of patient identifiers found in the text (no values)."""
    return [kind for kind, pat in PATTERNS.items() if pat.search(text)]


def marked_synthetic(text: str) -> bool:
    return bool(SYNTHETIC_MARK.search(text))


def problem(text: str) -> list[str]:
    """Identifier kinds that block this text: empty when there are none or the text is marked synthetic."""
    found = identifiers(text)
    return [] if not found or marked_synthetic(text) else found


def read_text(name: str, data: bytes) -> str:
    from app.pipeline.ingest import ingest

    ext = Path(name or "").suffix.lower()
    tmp = Path(tempfile.mkdtemp(prefix="deid-"))
    path = tmp / f"upload{ext}"
    failed, text = None, ""
    try:
        path.write_bytes(data)
        try:
            text = ingest(path).full_text
        except Exception as e:  # noqa: BLE001 - any read failure means the file cannot be checked
            failed = type(e).__name__  # keep only the name: the exception's frames hold the open PDF on Windows
    finally:
        _remove(tmp, path)
    if failed:
        raise DeidError(f"could not be read to check for patient identifiers ({failed})")
    return text


def _remove(tmp: Path, path: Path) -> None:
    """Delete the temporary copy. On Windows a failed PDF open can hold the file until the handle is collected."""
    import gc
    import time

    for attempt in range(5):
        if not tmp.exists():
            return
        try:
            path.unlink(missing_ok=True)
            tmp.rmdir()
            return
        except OSError:
            gc.collect()
            time.sleep(0.05 * (attempt + 1))
    raise DeidError(f"could not delete the temporary copy of an upload: {tmp}")


def check_upload(kind: str, name: str, data: bytes, reader=read_text) -> None:
    """Raise DeidError if this upload must be refused."""
    text = reader(name, data)
    found = problem(text)
    if found:
        raise DeidError(f"{kind}: looks like a real patient record ({', '.join(found)} found) and is not marked "
                        f"SYNTHETIC. Upload refused: real patient data is not accepted until HIPAA safeguards exist.")
