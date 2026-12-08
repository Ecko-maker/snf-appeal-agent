"""Plan Scorecard data: each MA insurer's published prior-authorization metrics, per contract.

Sources are PDFs in data/kb/ listed in sources.json with "use": "scorecard" (Noah downloads them; the loader
never puts them in Chroma, so drafts cannot cite them). Each insurer publishes a different layout, so there is
one small parser per layout, picked from the document's own text. Every figure keeps the exact text it was
published as and its PDF page, so tests can check each value against the page it came from.

These are metrics for ALL medical items and services under prior authorization, not SNF admissions.

Build:  python scripts/build_plan_metrics.py      -> data/plan_metrics.json
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Callable

import pymupdf
from pydantic import BaseModel

from app.kb import KB_DIR, REPO_ROOT, KBError, is_stale, load_manifest

OUT = REPO_ROOT / "data" / "plan_metrics.json"
CAVEAT = ("These are each insurer's published calendar-year prior-authorization metrics for all medical items and "
          "services (excluding drugs), per Medicare Advantage contract. They are not SNF-specific, insurers count "
          "and label them differently, and they say nothing about any single case. Context only, never evidence "
          "in a letter.")
KEYS = {  # metric key -> short column name in the scorecard
    "total_requests": "Requests",
    "approved": "Approved",
    "denied": "Denied",
    "approved_after_appeal": "Approved after appeal",
    "approved_after_extension": "Approved after extension",
    "mean_days": "Mean time",
    "median_days": "Median time",
}
Line = tuple[int, str]  # (1-based page, stripped text)


class Metric(BaseModel):
    label: str  # the insurer's own wording
    value: str  # exactly as printed, e.g. "97.61%", "3.06 day(s)", "NaN", "N/A"
    page: int
    count: str | None = None  # "27" when the insurer prints a count
    out_of: str | None = None  # "43": the count's denominator, as printed

    @property
    def number(self) -> float | None:
        m = re.match(r"-?[\d,]*\.?\d+", self.value)
        return float(m.group().replace(",", "")) if m else None


class ContractMetrics(BaseModel):
    insurer: str
    contract: str
    period: str
    source_file: str
    standard: dict[str, Metric] = {}
    expedited: dict[str, Metric] = {}


class ParseError(Exception):
    pass


def read_lines(pdf: Path, sort: bool = False) -> list[Line]:
    """Non-empty stripped lines with their page. sort=True reads blocks top to bottom (some layouts store a
    table's heading after the table)."""
    with pymupdf.open(pdf) as doc:
        out: list[Line] = []
        for i, page in enumerate(doc, 1):
            if sort:  # whole blocks by position; PyMuPDF's own sort=True merges table rows into one line
                texts = [b[4] for b in sorted(page.get_text("blocks"), key=lambda b: (round(b[1]), b[0]))]
            else:
                texts = [page.get_text()]
            out += [(i, t) for text in texts for t in (ln.strip() for ln in text.splitlines()) if t]
        return out


def _after(lines: list[Line], i: int, n: int = 1) -> list[Line]:
    return lines[i + 1 : i + 1 + n]


# ---------------------------------------------------------------- Aetna: 2 pages per contract, percentages only

def parse_aetna(lines: list[Line], source_file: str) -> list[ContractMetrics]:
    out: list[ContractMetrics] = []
    period = next((t.split(":", 1)[1].strip() for _, t in lines if t.startswith("Reporting Period:")), "")
    cur: ContractMetrics | None = None
    section = "standard"
    times: list[Line] = []
    in_times = False  # after "Mean (Average) Time": the next values are mean/median pairs
    pct_labels = {"Request approved": "approved", "Request denied": "denied",
                  "Request approved after appeal": "approved_after_appeal"}
    for i, (page, t) in enumerate(lines):
        if t.startswith("Contract:"):
            cur = ContractMetrics(insurer="Aetna", contract=t.split(":", 1)[1].strip(), period=period,
                                  source_file=source_file)
            out.append(cur)
            section, times, in_times = "standard", [], False
        elif cur is None:
            continue
        elif t == "Mean (Average) Time":
            in_times = True
        elif t.startswith("Standard (non-urgent)"):
            section = "standard"
        elif t.startswith("Expedited (urgent)"):
            section = "expedited"
        elif t in pct_labels:
            (vp, v), = _after(lines, i)
            getattr(cur, section)[pct_labels[t]] = Metric(label=t, value=v, page=vp)
        elif t == "Request approved after time for review was extended":
            (vp, v), = _after(lines, i)
            cur.standard["approved_after_extension"] = Metric(label=t, value=v, page=vp)
        elif in_times and re.fullmatch(r"[\d.]+ day\(s\)|N/A", t):
            times.append((page, t))
            if len(times) in (2, 4):  # mean then median, standard first, then expedited
                target = cur.standard if len(times) == 2 else cur.expedited
                for key, (vp, v), label in zip(("mean_days", "median_days"), times[-2:],
                                               ("Mean (Average) Time", "Median (Middle) Time")):
                    target[key] = Metric(label=label, value=v, page=vp)
    return out


# ---------------------------------------------------------------- UnitedHealthcare: one table row per contract/type

UHC_COLUMNS = ["Total Cases", "Initial Approved", "Initial Approved %", "Initial Not Approved",
               "Initial Not Approved %", "Approved Post-Appeal", "Approved Post-Appeal % of Total Appeals",
               "Final Not Approved (Upheld)", "Final Not Approved % of Total Authorizations",
               "Time to Determination Mean (Days)", "Time to Determination Median (Days)"]
CELL = re.compile(r"[\d,]+(\.\d+)?%?|NaN|N/A")


def parse_uhc(lines: list[Line], source_file: str) -> list[ContractMetrics]:
    out: list[ContractMetrics] = []
    period = next((t.split()[-1] for _, t in lines if re.fullmatch(r"Calendar Year \d{4}", t)), "")
    cur: ContractMetrics | None = None
    for i, (page, t) in enumerate(lines):
        if re.fullmatch(r"[HR]\d{4}", t):
            cur = ContractMetrics(insurer="UnitedHealthcare", contract=t, period=period, source_file=source_file)
            out.append(cur)
        elif cur is not None and t in ("Standard", "Expedited"):
            cells = _after(lines, i, len(UHC_COLUMNS))
            if len(cells) < len(UHC_COLUMNS) or not all(CELL.fullmatch(v) for _, v in cells):
                raise ParseError(f"{source_file} p. {page}: {cur.contract} {t} row is not {len(UHC_COLUMNS)} cells")
            c = dict(zip(UHC_COLUMNS, cells))

            def m(col: str, count: str | None = None, out_of: str | None = None) -> Metric:
                p, v = c[col]
                return Metric(label=col, value=v, page=p, count=c[count][1] if count else None,
                              out_of=c[out_of][1] if out_of else None)

            getattr(cur, t.lower()).update({
                "total_requests": m("Total Cases"),
                "approved": m("Initial Approved %", "Initial Approved", "Total Cases"),
                "denied": m("Initial Not Approved %", "Initial Not Approved", "Total Cases"),
                "approved_after_appeal": m("Approved Post-Appeal % of Total Appeals", "Approved Post-Appeal"),
                "mean_days": m("Time to Determination Mean (Days)"),
                "median_days": m("Time to Determination Median (Days)"),
            })
    return out


# ---------------------------------------------------------------- Wellcare: count / out of / percentage rows

def parse_wellcare(lines: list[Line], source_file: str) -> list[ContractMetrics]:
    contract = next((t.split(":")[-1].strip() for _, t in lines if re.search(r"MA\)? Contract\s*:\s*[HR]\d{4}$", t)), "")
    if not contract:
        raise ParseError(f"{source_file}: no 'MA Contract: H....' line")
    period = next((m.group(1) for _, t in lines if (m := re.match(r"In (\d{4}),", t))), "")
    cur = ContractMetrics(insurer="Wellcare", contract=contract, period=period, source_file=source_file)
    rows = {"Requests Approved": "approved", "Requests Denied": "denied",
            "Request Approved Only After Appeal": "approved_after_appeal"}
    section = None
    for i, (page, t) in enumerate(lines):
        if t.startswith("Standard Prior Authorizations"):
            section = cur.standard
        elif t.startswith("Expedited Prior Authorizations"):
            section = cur.expedited
        elif section is None:
            continue
        elif t in rows or t == "Request Approved Only After Time for Review was":
            skip = 1 if t not in rows else 0  # that label wraps onto a second line ("extended")
            label = t + (" " + lines[i + 1][1] if skip else "")
            (_, n), (_, of), (vp, pct) = _after(lines, i + skip, 3)
            key = rows.get(t, "approved_after_extension")
            section[key] = Metric(label=label, value=pct, page=vp, count=n, out_of=of)
            if key == "approved":
                section["total_requests"] = Metric(label="Out of total requests", value=of, page=vp)
        elif re.match(r"(Standard \(non-urgent\)|Expedited \(urgent\)) Prior Authorization Requests$", t):
            (mp, mean), (dp, median) = _after(lines, i, 2)
            section["mean_days"] = Metric(label="Average Time", value=mean, page=mp)
            section["median_days"] = Metric(label="Median Time", value=median, page=dp)
            if section is cur.expedited:
                break  # the later pages repeat the same figures as prose
    return [cur]


# ---------------------------------------------------------------- Humana: one page per review type, read in position order

TIME = re.compile(r"[\d.]+ (day|hour)\(s\)|N/A")
NUM = re.compile(r"[\d,]+(\.\d+)?%?")


def parse_humana(lines: list[Line], source_file: str) -> list[ContractMetrics]:
    contract = next((t.split(":", 1)[1].strip() for _, t in lines if t.startswith("Contract Number:")), "")
    if not contract:
        raise ParseError(f"{source_file}: no 'Contract Number:' line")
    period = next((t.split(":", 1)[1].strip() for _, t in lines if t.startswith("Reporting Period:")), "")
    cur = ContractMetrics(insurer="Humana", contract=contract, period=period, source_file=source_file)
    rows = {"Request approved": "approved", "Request denied": "denied",
            "Request approved only after time for": "approved_after_extension",
            "Request approved only after appeal": "approved_after_appeal"}
    section = None
    for i, (page, t) in enumerate(lines):
        if t == "Standard (Non-Urgent) Prior Authorization Requests":
            section = cur.standard
        elif t == "Expedited (Urgent) Prior Authorization Requests":
            section = cur.expedited
        elif section is None:
            continue
        elif t in rows:
            label = t + (" review was extended" if t.endswith("time for") else "")
            (_, n), (_, of), (vp, pct) = [x for x in lines[i + 1 : i + 5] if NUM.fullmatch(x[1])][:3]
            section[rows[t]] = Metric(label=label, value=pct, page=vp, count=n, out_of=of)
            if t == "Request approved":
                section["total_requests"] = Metric(label="Out of total requests", value=of, page=vp)
        elif t in ("Standard (non-urgent) prior", "Expedited (urgent) prior"):
            target = cur.standard if t.startswith("Standard") else cur.expedited
            (mp, mean), (dp, median) = [x for x in lines[i + 1 : i + 5] if TIME.fullmatch(x[1])][:2]
            target["mean_days"] = Metric(label="Mean (average) time", value=mean, page=mp)
            target["median_days"] = Metric(label="Median (middle) time", value=median, page=dp)
            if target is cur.expedited:
                break  # later pages repeat the figures as prose
    return [cur]


# ---------------------------------------------------------------- Kaiser Permanente: one table per metric, a row per contract

KP_TIME = re.compile(r"\d+ Days \d+ Hours")


def parse_kaiser(lines: list[Line], source_file: str) -> list[ContractMetrics]:
    period = next((t for p, t in lines if p == 1 and re.fullmatch(r"\d{4}", t)), "")
    contracts: dict[str, ContractMetrics] = {}
    section: str | None = None
    table: str | None = None
    tables = {"Request Approved": "main", "Request approved within": None,
              "Request approved only after time for review": "approved_after_extension",
              "Request approved only after appeal": "approved_after_appeal", "Mean (Average) Time": "times"}
    for i, (page, t) in enumerate(lines):
        if "Standard(Non-Urgent) Prior Authorization Request" in t:
            section, table = "standard", None
        elif "Expedited(Urgent) Prior Authorization Request" in t:
            section, table = "expedited", None
        elif section is None:
            continue
        elif any(t.startswith(h) for h in tables):
            table = tables[next(h for h in tables if t.startswith(h))]
        elif re.fullmatch(r"[HR]\d{4}", t) and table:
            c = contracts.setdefault(t, ContractMetrics(insurer="Kaiser Permanente", contract=t, period=period,
                                                        source_file=source_file))
            target = getattr(c, section)
            if table == "times":
                cells = _after(lines, i, 2)
                if not all(KP_TIME.fullmatch(v) for _, v in cells):
                    raise ParseError(f"{source_file} p. {page}: {t} time row is not 2 cells")
                (mp, mean), (dp, median) = cells
                target["mean_days"] = Metric(label="Mean (Average) Time", value=mean, page=mp)
                target["median_days"] = Metric(label="Median (Middle) Time", value=median, page=dp)
                continue
            cells = _after(lines, i, 6)
            if len(cells) < 6 or not all(NUM.fullmatch(v) for _, v in cells):
                raise ParseError(f"{source_file} p. {page}: {t} row is not 6 cells")
            (_, n), (_, of), (vp, pct), (_, dn), (_, dof), (dp, dpct) = cells
            if table == "main":
                target["total_requests"] = Metric(label="Out of Total Request", value=of, page=vp)
                target["approved"] = Metric(label="Request Approved", value=pct, page=vp, count=n, out_of=of)
                target["denied"] = Metric(label="Request Denied", value=dpct, page=dp, count=dn, out_of=dof)
            else:
                label = ("Request approved only after time for review was extended" if table.endswith("extension")
                         else "Request approved only after appeal")
                target[table] = Metric(label=label, value=pct, page=vp, count=n, out_of=of)
    return list(contracts.values())


PARSERS: list[tuple[str, Callable[[list[Line], str], list[ContractMetrics]]]] = [
    ("Aetna", parse_aetna), ("UnitedHealthcare", parse_uhc), ("Wellcare", parse_wellcare), ("Humana", parse_humana),
    ("Kaiser Permanente", parse_kaiser)]
SORTED = {"Humana"}  # layouts read in position order


def detect(lines: list[Line]) -> str:
    head = " ".join(t for p, t in lines if p <= 1)
    found = [name for name, _ in PARSERS if name in head]
    if len(found) != 1:
        raise ParseError(f"cannot tell the insurer from page 1 (found {found or 'none'})")
    return found[0]


def parse(pdf: Path) -> list[ContractMetrics]:
    lines = read_lines(pdf)
    name = detect(lines)
    if name in SORTED:
        lines = read_lines(pdf, sort=True)
    contracts = dict(PARSERS)[name](lines, pdf.name)
    if not contracts:
        raise ParseError(f"{pdf.name}: no contracts found")
    for c in contracts:  # every contract must have its core figures, or the layout changed
        if "approved" not in c.standard:
            raise ParseError(f"{pdf.name}: {c.contract} has no standard approval rate")
    return contracts


def build(kb_dir: Path = KB_DIR, today: date | None = None) -> dict:
    today = today or date.today()
    sources = [s for s in load_manifest(kb_dir) if s.use == "scorecard"]
    if not sources:
        raise KBError('no sources.json entries with "use": "scorecard"')
    srcs, contracts = [], []
    for s in sources:
        cs = parse(kb_dir / s.file)
        srcs.append({"file": s.file, "title": s.title, "url": s.url, "downloaded_on": s.downloaded_on.isoformat(),
                     "stale": is_stale(s.downloaded_on, today), "insurer": cs[0].insurer, "period": cs[0].period,
                     "contracts": len(cs)})
        contracts += [{"plan": f"{c.insurer} {c.contract}", **c.model_dump(), "source_url": s.url,
                       "downloaded_on": s.downloaded_on.isoformat()} for c in cs]
    return {"built_on": today.isoformat(), "caveat": CAVEAT, "sources": srcs, "contracts": contracts}


def load(path: Path = OUT) -> dict | None:
    if not path.is_file():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def table(contract: dict) -> list[dict]:
    """Rows for the scorecard: one per review type, values as published (percentages and days)."""
    rows = []
    for kind in ("standard", "expedited"):
        ms = contract.get(kind) or {}
        if not ms:
            continue
        row = {"Review": kind}
        for key, col in KEYS.items():
            m = ms.get(key)
            row[col] = "" if m is None else (m["value"] + (f" ({m['count']} of {m['out_of']})" if m.get("count")
                                                            and m.get("out_of") else ""))
        rows.append(row)
    return rows
