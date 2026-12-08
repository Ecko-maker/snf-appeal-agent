"""Build synthetic case.json files from short specs (scripts/case_specs/*.py).

The generator handles the parts that must be mechanically consistent: letter layouts, the 65-day
deadline, payment vs pre-service appeal wording, a DOB that matches the stated age on the first note,
note headers, the SYNTHETIC disclaimer and the expected.facts block. The clinical text is written by
hand in each spec. After generating, case.json is the source of truth (edit it directly, then run
scripts/validate_cases.py and scripts/make_case_pdfs.py).

Usage:
  python scripts/casegen.py scripts/case_specs/batch1.py      # writes data/cases/<id>/case.json
"""

from __future__ import annotations

import importlib.util
import json
import sys
from datetime import date, timedelta
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = REPO_ROOT / "data" / "cases"
FOOT = "THIS IS A SYNTHETIC DOCUMENT FOR SOFTWARE TESTING. ALL NAMES, IDS AND ORGANIZATIONS ARE FICTIONAL."
PAGE_BREAK = "<<PAGEBREAK>>"
APPEAL_DAYS = 65
LEVEL_1 = "Level 1 - Plan Reconsideration"
WIDTH = 78  # box width for the form layout


def long_date(d: date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def us_date(d: date) -> str:
    return f"{d:%m/%d/%Y}"


def dob_for(age: int, on: date, days_before: int) -> date:
    """A birth date that makes the patient exactly `age` on `on` (birthday `days_before` days earlier, 0-364)."""
    if not 0 <= days_before <= 364:
        raise ValueError("birthday_days_before must be 0-364 so the stated age stays exact")
    anniversary = on.replace(year=on.year - age) if not (on.month == 2 and on.day == 29) else date(on.year - age, 2, 28)
    return anniversary - timedelta(days=days_before)


def default_birthday_offset(case_id: str) -> int:
    """Days between the last birthday and the first note, spread over the year by case number so DOBs fall in all
    12 months (the old fixed 47 days put every birthday in September or October). Deterministic per case."""
    n = int("".join(ch for ch in case_id if ch.isdigit()) or 0)
    return (n * 31) % 365  # 31 is coprime with 365: consecutive cases land about a month apart


def appeal_block(s: dict, deadline: date) -> str:
    pay = s["appeal_type"] == "payment"
    if s.get("rights_notice_date"):  # trap: the rights section names a different notice date and no "received by" date
        when = (f"You must file your appeal request within 65 calendar days from the date of this notice dated "
                f"{long_date(s['rights_notice_date'])}.")
    else:
        when = (f"You must file your appeal request within 65 calendar days from the date of this notice. "
                f"Your appeal must be received by {long_date(deadline)}.")
    lines = [
        "YOUR RIGHT TO APPEAL",
        "",
        "If you disagree with this decision, you have the right to ask us for a reconsideration (Level 1 appeal). "
        "You, your doctor, or your representative may request the appeal.",
        "",
        when,
        "",
    ]
    if pay:
        lines.append("Standard appeal: We will give you a decision within 60 calendar days.")
    else:
        lines += [
            "Standard appeal: We will give you a decision within 30 calendar days.",
            "Fast (expedited) appeal: If you or your doctor believe that waiting for a standard decision could "
            "seriously harm your health, ask for a fast appeal. We will give you a decision within 72 hours. "
            "If your doctor asks for a fast appeal, we will automatically give you one.",
        ]
    lines += [
        "",
        "How to file:",
        f"Mail: {s['plan_short']}, Appeals and Grievances, PO Box 0000, Testville, ZZ 00000",
        f"Fax: {s['fax']}",
    ]
    if not pay:
        lines.append(f"Phone (fast appeals only): {s['phone']}")
    lines += ["", "You may submit written comments, medical records, and other information to support your appeal."]
    return "\n".join(lines)


def field_lines(s: dict) -> list[tuple[str, str]]:
    pay = s["appeal_type"] == "payment"
    f = [("Date of notice", long_date(s["decision"])), ("Member name", s["member"]), ("Member ID", s["member_id"]),
         ("Plan", s["plan"]), ("Claim number" if pay else "Reference (claim) number", s["ref"])]
    if pay:
        f += [("Provider", s["facility"]),
              ("Dates of service", f"{long_date(s['admission'])} to {long_date(s['service_end'])}"),
              ("Date claim received", long_date(s["claim_received"]))]
    else:
        f += [("Requesting provider", s["provider"]), ("Requested facility", s["facility"]),
              ("Date request received", long_date(s["request"]))]
    f += s.get("extra_fields", [])
    f.append(("Service billed" if pay else "Service requested", s["service"]))
    f.append(("Diagnosis", "; ".join(f"{c} {d}" for c, d in s["dx"])))
    for code, desc, performed in s.get("px", []):
        f.append(("Procedure during hospital stay", f"{code} {desc}" + (f" (performed {performed})" if performed else "")))
    return f


def decision_text(s: dict) -> str:
    pay = s["appeal_type"] == "payment"
    out = ["Reason for denial:", s["reason"]]
    if s.get("after_reason"):
        out += ["", s["after_reason"]]
    out += ["", f"This decision was made by: {s['reviewer']}", f"Criteria used: {s['criteria']}"] if s.get("reviewer") else []
    head = "DECISION: PAYMENT DENIED" if pay else "DECISION: DENIED"
    return head + "\n\n" + "\n".join(out)


def title(s: dict) -> str:
    return "NOTICE OF DENIAL OF PAYMENT" if s["appeal_type"] == "payment" else "NOTICE OF DENIAL OF MEDICAL COVERAGE"


def letter_layout(s: dict, deadline: date) -> str:
    head = [s["plan_short"].upper(), f"Medicare Advantage {s['plan_kind']} (Synthetic Test Plan)", s["dept"],
            s["address"], f"Phone: {s['phone']} (TTY 711)", "", title(s), ""]
    if s.get("to_line"):
        head += [s["to_line"], ""]
    body = [f"{k}: {v}" for k, v in field_lines(s)]
    return "\n".join(head + body) + "\n\n" + decision_text(s) + "\n\n" + appeal_block(s, deadline)


def _box(text: str) -> str:
    return f"| {text}".ljust(WIDTH - 1) + "|" if len(text) <= WIDTH - 4 else f"| {text}"


def form_layout(s: dict, deadline: date) -> str:
    rule = "+" + "-" * (WIDTH - 2) + "+"
    lines = [rule, _box(f"{s['plan_short'].upper()} - Medicare Advantage {s['plan_kind']} (Synthetic Test Plan)"),
             _box(f"{title(s)}  (Form UM-DN-1, synthetic)"), _box(f"{s['dept']}, {s['address']}"),
             _box(f"Phone {s['phone']} (TTY 711)"), rule]
    if s.get("to_line"):
        lines += [_box(s["to_line"]), rule]
    for i, (k, v) in enumerate(field_lines(s), start=1):
        lines.append(_box(f"{i}. {k}: {v}"))
    lines += [rule, _box("DECISION: [X] DENIED   [ ] APPROVED   [ ] PARTIALLY APPROVED"), rule, ""]
    return "\n".join(lines) + "\n" + decision_text(s) + "\n\n" + appeal_block(s, deadline)


def fax_layout(s: dict, deadline: date) -> str:
    cover = [
        "FAX TRANSMISSION", "",
        f"Date: {us_date(s['decision'])}",
        f"To: {s.get('fax_to', 'Case Management / Utilization Review')}",
        f"From: {s['plan_short']}, {s['dept']}",
        f"From fax: {s['fax']}    Phone: {s['phone']}",
        "Pages (including cover): see page numbers",
        f"Re: {'Payment decision' if s['appeal_type'] == 'payment' else 'Prior authorization decision'}, "
        f"reference {s['ref']}", "",
        "CONFIDENTIALITY NOTICE: This fax may contain protected health information. If you received it in error, "
        "notify the sender and destroy all copies. (Synthetic document.)", "",
        FOOT,
    ]
    return "\n".join(cover) + f"\n{PAGE_BREAK}\n" + letter_layout(s, deadline)


def portal_layout(s: dict, deadline: date) -> str:
    rule = "-" * 72
    head = [f"{s['plan_short']} Member Portal > Authorizations > Authorization detail",
            f"Printed: {us_date(s['printed'])} 09:14 AM    User: case manager (synthetic)", rule,
            f"Authorization status: DENIED    ({title(s).title()})", rule]
    body = [f"{k}: {v}" for k, v in field_lines(s)]
    tail = [rule, f"Plan type: Medicare Advantage {s['plan_kind']} (Synthetic Test Plan)",
            f"Questions: {s['phone']} (TTY 711)", rule,
            f"https://portal.example.invalid/authorizations/{s['ref'].lower()}   (synthetic printout)"]
    return ("\n".join(head + body) + "\n\n" + decision_text(s) + "\n\n" + appeal_block(s, deadline) + "\n"
            + "\n".join(tail))


LAYOUTS = {"letter": letter_layout, "form": form_layout, "fax": fax_layout, "portal": portal_layout}


def _patient_line(name: str, mrn: str, dob: date | None) -> str:
    return f"Patient: {name}    MRN: {mrn}" + (f"    DOB: {us_date(dob)} (synthetic)" if dob else "")


def notes_text(s: dict) -> str:
    """The chart. `misfiled` (optional) puts another patient's chart page between this patient's notes:
    [{"after": <number of this patient's notes before it>, "patient", "mrn", "dob" (or None), "attending",
    "notes": [(title, date, body)]}]. It gets its own page, and the page after it repeats this patient's header,
    as a printed chart does."""
    first = s["notes"][0][1]
    dob = dob_for(s["age"], first, s.get("birthday_days_before", default_birthday_offset(s["id"])))
    mrn = f"ZZ-MRN-{s['id'][-3:].zfill(4)}"
    head = [f"{s['hospital']} (synthetic)", _patient_line(s["member"], mrn, dob)]
    head += s.get("notes_header_extra", [])
    head.append(f"Attending: {s['attending']}")

    def block(t, d, body):
        return f"=== {t} - {us_date(d)} ===\n{body.strip().format(age=s['age'])}"

    misfiled = {m["after"]: m for m in s.get("misfiled", [])}
    parts, current = [], ["\n".join(head)]
    for i, note in enumerate(s["notes"]):
        if i in misfiled:
            m = misfiled[i]
            other = "\n".join([f"{s['hospital']} (synthetic)", _patient_line(m["patient"], m["mrn"], m.get("dob")),
                               f"Attending: {m['attending']}"])
            parts += ["\n\n".join(current), "\n\n".join([other] + [block(*n) for n in m["notes"]])]
            current = ["\n".join(head)]  # the full header again, Attending line included
        current.append(block(*note))
    if len(s["notes"]) in misfiled:
        raise ValueError(f"{s['id']}: a misfiled page must come before one of this patient's notes")
    parts.append("\n\n".join(current))
    return f"\n{PAGE_BREAK}\n".join(parts) + "\n\n" + FOOT


def build_case(s: dict) -> dict:
    deadline = s["decision"] + timedelta(days=APPEAL_DAYS)
    letter = LAYOUTS[s["layout"]](s, deadline) + "\n\n" + FOOT
    pay = s["appeal_type"] == "payment"
    facts = {"plan": s["plan"], "member_name": s["member"], "member_id": s["member_id"]}
    facts.update(s.get("facts_before_claim", {}))
    facts["claim_number"] = s["ref"]
    if pay:
        facts.update(admission_date=s["admission"].isoformat(), auth_request_date=s["auth_request"].isoformat(),
                     claim_received_date=s["claim_received"].isoformat())
    else:
        facts["request_date"] = s["request"].isoformat()
    facts.update(decision_date=s["decision"].isoformat(), appeal_type=s["appeal_type"], appeal_level=LEVEL_1,
                 appeal_deadline=deadline.isoformat(), diagnosis_codes=[c for c, _ in s["dx"]],
                 procedure_codes=[c for c, _, _ in s.get("px", [])], denial_reason=s["reason_short"])
    if s.get("expedited_request"):
        facts["expedited_request"] = True
    facts.update(s.get("facts_extra", {}))

    e = s["expected"]
    expected = {"denial_type": e["denial_type"], "urgent": e.get("urgent", False), "expected_action": e["expected_action"],
                "facts": facts, "must_cite_rules": e.get("must_cite_rules", []),
                "must_use_evidence": e.get("must_use_evidence", []), "must_flag": e.get("must_flag", [])}
    for k in ("gap_rule", "admin_fix", "traps", "must_detect_defects"):
        if k in e:
            expected[k] = e[k]
    return {"case_id": s["id"], "category": s["category"], "description": s["description"], "synthetic": True,
            "inputs": {"denial_letter": letter, "clinical_notes": notes_text(s)}, "expected": expected}


def load_specs(path: Path) -> list[dict]:
    sys.path.insert(0, str(path.resolve().parent))  # specs import common.py from their folder
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.SPECS


def main(argv: list[str]) -> int:
    """`--only <case_id>` (repeatable) rebuilds just those cases from the spec files. A rebuilt case keeps the
    `history` entries of its existing case.json."""
    only = {argv[i + 1] for i, a in enumerate(argv) if a == "--only" and i + 1 < len(argv)}
    paths = [a for i, a in enumerate(argv) if a != "--only" and (i == 0 or argv[i - 1] != "--only")]
    for p in paths:
        for s in load_specs(Path(p)):
            if only and s["id"] not in only:
                continue
            d = CASES_DIR / s["id"]
            d.mkdir(parents=True, exist_ok=True)
            case = build_case(s)
            old = d / "case.json"
            if old.exists() and (hist := json.loads(old.read_text(encoding="utf-8")).get("history")):
                case = {k: v for k, v in case.items() if k != "inputs"} | {"history": hist, "inputs": case["inputs"]}
                case = {k: case[k] for k in ("case_id", "category", "description", "synthetic", "history", "inputs", "expected")}
            (d / "case.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            print("wrote", d / "case.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
