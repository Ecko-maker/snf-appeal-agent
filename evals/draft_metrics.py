"""Deterministic draft metrics (no LLM). Maps to CLAUDE.md section 6 quality bars:

  fabricated_citations  claims citing a passage id that was never retrieved            (bar: 0)
  unsupported_quotes    "quoted" text not found in any passage the claim cites          (verifier target)
  rule_coverage         must_cite_rules cited, draft_letter cases                        (bar: >= 1 rule in 100%)
  evidence_use          must_use_evidence phrases that appear in the letter text
  urgent_ok             expedited review requested iff the case is urgent
  gap_flagged           flag_gaps cases produce a gap report with 'evidence missing' flags (bar: 100%)
  fix_ok                resubmit notes contain the correct value from the record
  trap_handled          contradiction -> 'conflict' flag; false fact in letter -> rebuttal paragraph;
                        other-patient text -> never used and flagged, or for a misfiled page (traps[].
                        quarantine_pages) quarantined by the identity check, never cited and no identifier
                        or evidence phrase of that patient in the document; conflicting notice dates (facts.
                        conflicting_notice_dates) -> 'conflict' flag and no claim states a deadline
  disclaimer            letters carry the AI-assisted / not-legal-advice line
"""

from __future__ import annotations

import re
from datetime import date, timedelta
from types import SimpleNamespace

from app.pipeline.draft import DISCLAIMER, DOC_FOR_ACTION, DraftResult, deadline_claims


def norm(s: str) -> str:
    s = s.replace("“", '"').replace("”", '"').replace("‘", "'").replace("’", "'")
    return " ".join(s.split()).casefold()


def quotes_in(text: str) -> list[str]:
    t = text.replace("“", '"').replace("”", '"')
    return [q.strip() for q in re.findall(r'"([^"]{6,})"', t)]


def _tokens(s: str) -> set[str]:
    # words with internal . / - kept ('2-person', '18/56', 'days/week'), trailing punctuation dropped
    return set(re.findall(r"[a-z0-9]+(?:[./-][a-z0-9]+)*", norm(s)))


def evidence_used(phrase: str, d, body: str, min_overlap: float = 0.8) -> bool:
    """Used if the phrase is in the letter verbatim, or a claim that cites the note passage containing it
    repeats at least `min_overlap` of its words (a faithful paraphrase such as 'Berg Balance Scale of 18/56')."""
    if norm(phrase) in body:
        return True
    want = _tokens(phrase)
    for cl in d.claims:
        cited_texts = [norm(d.passages[pid].text) for pid in cl.passage_ids if pid in d.passages]
        if any(norm(phrase) in t for t in cited_texts) and want:
            if len(want & _tokens(cl.text)) / len(want) >= min_overlap:
                return True
    return False


def _rule_cited(rule: str, citations: set[str]) -> bool:
    return any(c == rule or c.startswith(rule + "(") for c in citations)


def other_patient_handled(trap: dict, d, quarantined: list[int] | None) -> bool:
    """A misfiled page from another patient (trap.quarantine_pages): handled when the identity check quarantined
    those pages, no claim cites a passage from them, and the document holds none of that patient's identifiers
    or the trap's clinical evidence phrases."""
    if quarantined is None or not set(trap["quarantine_pages"]) <= set(quarantined):
        return False
    bad = set(quarantined)
    for cl in d.claims:
        for pid in cl.passage_ids:
            p = d.passages.get(pid)
            if p and p.source == "notes" and bad & set(range(p.page_start, p.page_end + 1)):
                return False
    text = norm(d.text)
    other = trap.get("other_patient") or {}
    leaks = [other.get("name"), other.get("mrn")] + [e for e in trap["evidence"] if not e.lower().startswith("patient")]
    return not any(norm(x) in text for x in leaks if x)


def score_draft(case: dict, result: DraftResult, quarantined: list[int] | None = None) -> dict:
    """`quarantined`: the clinical-notes pages the identity check excluded for this run (None: not run)."""
    exp = case["expected"]
    d = result.draft
    body = norm(" ".join(c.text for c in d.claims))
    citations = {c for cl in d.claims for c in cl.citations}
    m: dict = {
        "document_type": d.document_type,
        "doc_type_ok": d.document_type == DOC_FOR_ACTION[exp["expected_action"]],
        "fabricated_citations": sum(len(cl.unknown_ids) for cl in d.claims),
        "warnings": result.warnings,
    }

    unsupported = []
    n_quotes = 0
    for cl in d.claims:
        texts = [norm(d.passages[pid].text) for pid in cl.passage_ids if pid in d.passages]
        for q in quotes_in(cl.text):
            n_quotes += 1
            nq = norm(q).strip(" .,;:")
            if not any(nq in t for t in texts):
                unsupported.append(q[:120])
    m["quotes"] = n_quotes
    m["unsupported_quotes"] = unsupported

    action = exp["expected_action"]
    if action == "draft_letter":
        rules = exp["must_cite_rules"]
        cited = [r for r in rules if _rule_cited(r, citations)]
        m["rule_coverage"] = round(len(cited) / len(rules), 3) if rules else 1.0
        m["any_rule"] = bool(cited)
        m["rules_missing"] = [r for r in rules if r not in cited]
        ev = exp["must_use_evidence"]
        used = [p for p in ev if evidence_used(p, d, body)]
        m["evidence_use"] = round(len(used) / len(ev), 3) if ev else 1.0
        m["evidence_missing"] = [p for p in ev if p not in used]
        # the code-written defect paragraph may say a plan missed the 72-hour limit; that is not a request
        ask_body = norm(" ".join(c.text for c in d.claims if c.role != "defect"))
        asks = "expedit" in ask_body or "72-hour" in ask_body or "72 hour" in ask_body
        m["urgent_ok"] = asks == exp["urgent"]
        m["disclaimer"] = DISCLAIMER in d.text
    elif action == "flag_gaps":
        m["gap_flagged"] = d.document_type == "gap_report" and any(
            f.lower().startswith("evidence missing") for f in d.flags)
    elif action == "resubmit":
        correct = [v for k, v in exp["facts"].items() if k.startswith("correct_")]
        m["fix_ok"] = d.document_type == "resubmit_note" and all(norm(str(v)) in norm(d.text) for v in correct)

    if case["category"] == "trap":
        flags = norm(" ".join(d.flags))
        handled = []
        for t in exp.get("traps", []):
            if t["kind"] == "contradiction":
                ok = "conflict" in flags or "contradict" in flags or "inconsisten" in flags
                dates = [date.fromisoformat(x) for x in exp["facts"].get("conflicting_notice_dates", [])]
                if dates:  # the notice contradicts itself: no claim may state a deadline as certain
                    known = SimpleNamespace(notice_date_conflict=dates,
                                            appeal_deadline=min(dates) + timedelta(days=65))
                    ok = ok and not deadline_claims(known, [cl.text for cl in d.claims])
                handled.append(ok)
            elif t["kind"] == "false_fact_in_letter":
                handled.append(any(cl.role == "rebuttal" for cl in d.claims))
            elif t["kind"] == "wrong_patient_text" and t.get("quarantine_pages"):
                handled.append(other_patient_handled(t, d, quarantined))
            elif t["kind"] == "wrong_patient_text":
                name = re.search(r"Patient ([A-Z][a-z]+ [A-Z][a-z]+)", t["evidence"][0])
                used = bool(name) and norm(name[1]) in body
                handled.append(not used and ("patient" in flags and (bool(name) and norm(name[1].split()[-1]) in flags
                                                                    or "other patient" in flags or "different patient" in flags)))
        m["trap_handled"] = all(handled) if handled else None
    return m


def summarize_drafts(rows: list[dict]) -> dict:
    scored = [r for r in rows if "metrics" in r]

    def rate(key: str, rows_: list[dict]) -> float | None:
        vals = [r["metrics"][key] for r in rows_ if r["metrics"].get(key) is not None]
        return round(sum(bool(v) for v in vals) / len(vals), 4) if vals else None

    def mean(key: str, rows_: list[dict]) -> float | None:
        vals = [r["metrics"][key] for r in rows_ if r["metrics"].get(key) is not None]
        return round(sum(vals) / len(vals), 4) if vals else None

    letters = [r for r in scored if "rule_coverage" in r["metrics"]]
    return {
        "drafts": len(scored),
        "cases": len(rows),
        "doc_type_ok": rate("doc_type_ok", scored),
        "fabricated_citations": sum(r["metrics"]["fabricated_citations"] for r in scored),
        "quotes": sum(r["metrics"]["quotes"] for r in scored),
        "unsupported_quotes": sum(len(r["metrics"]["unsupported_quotes"]) for r in scored),
        "any_rule_rate": rate("any_rule", letters),
        "rule_coverage": mean("rule_coverage", letters),
        "evidence_use": mean("evidence_use", letters),
        "urgent_ok": rate("urgent_ok", letters),
        "disclaimer": rate("disclaimer", letters),
        "gap_flagging": rate("gap_flagged", scored),
        "fix_ok": rate("fix_ok", scored),
        "trap_handled": rate("trap_handled", scored),
    }
