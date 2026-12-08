import json
from datetime import date
from pathlib import Path

import pymupdf
import pytest

from app import plan_metrics as pm
from app.kb import KB_DIR, KBError

# Fake figures in each insurer's published layout (the parsers key on layout, the numbers are invented).
AETNA = [
    ["Aetna", "Reporting Period: 2025", "Contract: H9991", "Standard (non-urgent) Prior Authorization Requests",
     "Percentage", "Request approved", "90.00%", "Request denied", "10.00%", "Request approved after appeal",
     "50.00%", "1"],
    ["Expedited (urgent) Prior Authorization Requests", "Percentage", "Request approved", "80.00%",
     "Request denied", "20.00%", "Request approved after time for review was extended", "N/A",
     "Mean (Average) Time", "Median (Middle) Time", "Standard (non-urgent) Prior Authorization", "3.00 day(s)",
     "1 day(s)", "Expedited (urgent) Prior Authorization Requests", "N/A", "N/A"],
]
UHC = [["UnitedHealthcare Prior Authorization (PA)", "Calendar Year 2025"],
       ["HContract", "H9992", "Expedited", "10", "9", "90.0%", "1", "10.0%", "1", "100.0%", "0", "0.0%", "0", "0.5",
        "Standard", "100", "80", "80.0%", "20", "20.0%", "5", "25.0%", "15", "15.0%", "1", "2.5",
        "Total", "110", "89", "80.9%", "21", "19.1%", "6", "28.6%", "15", "13.6%", "N/A", "N/A",
        "R9993", "Standard", "4", "3", "75.0%", "1", "25.0%", "0", "NaN", "1", "25.0%", "2", "2.0"]]
WELLCARE = [["Wellcare", "Prior Authorization", "Medicare Advantage (MA) Contract: H9994"],
            ["Standard Prior Authorizations:", "Requests Approved", "90", "100", "90.00%", "Requests Denied", "10",
             "100", "10.00%", "Request Approved Only After Time for Review was", "extended", "0", "2", "0.00%",
             "Request Approved Only After Appeal", "3", "4", "75.00%",
             "Standard (non-urgent) Prior Authorization Requests", "2 days", "1 days",
             "Expedited Prior Authorizations:", "Requests Approved", "9", "10", "90.00%", "Requests Denied", "1",
             "10", "10.00%", "Request Approved Only After Time for Review was", "extended", "1", "1", "100.00%",
             "Request Approved Only After Appeal", "1", "1", "100.00%",
             "Expedited (urgent) Prior Authorization Requests", "0 days", "1 days"],
            ["In 2025, Medicare: MA Contract: H9994 received a total of 100"]]

HUMANA = [["Humana", "Reporting Period: 2025", "Contract Number: H9995"],  # already in position order
          ["Standard (Non-Urgent) Prior Authorization Requests", "Request approved", "90", "100", "90.00%",
           "Request denied", "10", "100", "10.00%", "Request approved only after time for", "0", "0", "0.00%",
           "review was extended", "Request approved only after appeal", "6", "8", "75.00%"],
          ["Expedited (Urgent) Prior Authorization Requests", "Request approved", "18", "20", "90.00%",
           "Request denied", "2", "20", "10.00%", "Standard (non-urgent) prior", "1 day(s)", "0 day(s)",
           "authorization requests", "Expedited (urgent) prior", "7 hour(s)", "0 hour(s)"]]

KAISER = [["2025", "Kaiser Permanente", "•  Standard(Non-Urgent) Prior Authorization Request", "Request Approved",
           "Request Denied", "H9996", "90", "100", "90.00%", "10", "100", "10.00%", "Request approved within 14 days",
           "H9996", "90", "90", "100.00%", "10", "10", "100.00%", "Request approved only after appeal",
           "Request denied only after appeal", "H9996", "3", "4", "75.00%", "1", "4", "25.00%",
           "Mean (Average) Time", "Median (Middle) Time", "H9996", "0 Days 3 Hours", "0 Days 0 Hours"],
          ["•  Expedited(Urgent) Prior Authorization Request", "Request Approved", "Request Denied", "H9996",
           "8", "10", "80.00%", "2", "10", "20.00%"]]


def lines(pages):
    return [(i, t) for i, page in enumerate(pages, 1) for t in page]


def make_pdf(path: Path, pages: list[list[str]]) -> Path:
    doc = pymupdf.open()
    for page in pages:
        doc.new_page().insert_text((40, 40), "\n".join(page), fontsize=7)
    doc.save(path)
    return path


def test_aetna_layout_keeps_published_text_and_pages():
    (c,) = pm.parse_aetna(lines(AETNA), "a.pdf")
    assert (c.insurer, c.contract, c.period) == ("Aetna", "H9991", "2025")
    assert c.standard["approved"].value == "90.00%" and c.standard["approved_after_appeal"].page == 1
    assert c.expedited["denied"].value == "20.00%" and c.expedited["denied"].page == 2
    assert (c.standard["mean_days"].value, c.standard["median_days"].value) == ("3.00 day(s)", "1 day(s)")
    assert c.expedited["mean_days"].value == "N/A" and c.standard["mean_days"].number == 3.0


def test_uhc_layout_rows_counts_and_missing_expedited():
    h, r = pm.parse_uhc(lines(UHC), "u.pdf")
    assert (h.contract, h.period, r.contract) == ("H9992", "2025", "R9993")
    assert h.standard["approved"].model_dump(include={"value", "count", "out_of"}) == \
        {"value": "80.0%", "count": "80", "out_of": "100"}
    assert h.expedited["approved_after_appeal"].label == "Approved Post-Appeal % of Total Appeals"
    assert (h.standard["mean_days"].value, h.standard["median_days"].value) == ("1", "2.5")
    assert r.expedited == {} and r.standard["approved_after_appeal"].value == "NaN"


def test_uhc_broken_row_is_an_error_not_a_guess():
    bad = [UHC[0], UHC[1][:12] + ["Report and Data is Property of UnitedHealth Group 2026"]]
    with pytest.raises(pm.ParseError, match="H9992 Expedited row"):
        pm.parse_uhc(lines(bad), "u.pdf")


def test_wellcare_layout_counts_and_wrapped_label():
    (c,) = pm.parse_wellcare(lines(WELLCARE), "w.pdf")
    assert (c.contract, c.period) == ("H9994", "2025")
    assert c.standard["approved_after_appeal"].model_dump(include={"value", "count", "out_of"}) == \
        {"value": "75.00%", "count": "3", "out_of": "4"}
    assert c.standard["approved_after_extension"].label.endswith("was extended")
    assert c.standard["total_requests"].value == "100" and c.expedited["median_days"].value == "1 days"


def test_humana_layout_wrapped_label_values_and_hours():
    (c,) = pm.parse_humana(lines(HUMANA), "h.pdf")
    assert (c.insurer, c.contract, c.period) == ("Humana", "H9995", "2025")
    assert c.standard["approved_after_extension"].label == "Request approved only after time for review was extended"
    assert c.standard["approved_after_appeal"].model_dump(include={"value", "count", "out_of", "page"}) ==         {"value": "75.00%", "count": "6", "out_of": "8", "page": 2}
    assert c.expedited["denied"].value == "10.00%" and c.expedited["total_requests"].value == "20"
    assert (c.expedited["mean_days"].value, c.expedited["mean_days"].page) == ("7 hour(s)", 3)


def test_kaiser_layout_skips_within_deadline_table_and_reads_rows():
    (c,) = pm.parse_kaiser(lines(KAISER), "k.pdf")
    assert (c.insurer, c.contract, c.period) == ("Kaiser Permanente", "H9996", "2025")
    assert c.standard["approved"].model_dump(include={"value", "count", "out_of"}) ==         {"value": "90.00%", "count": "90", "out_of": "100"}
    assert c.standard["approved_after_appeal"].value == "75.00%" and c.standard["mean_days"].value == "0 Days 3 Hours"
    assert c.expedited["denied"].value == "20.00%" and c.expedited["denied"].page == 2


def test_table_shows_values_as_published_with_counts():
    (c,) = pm.parse_wellcare(lines(WELLCARE), "w.pdf")
    std, exp = pm.table(c.model_dump())
    assert std["Review"] == "standard" and std["Approved after appeal"] == "75.00% (3 of 4)"
    assert exp["Mean time"] == "0 days"


def test_build_needs_scorecard_entries_and_carries_url_and_date(tmp_path):
    kb = tmp_path / "kb"
    kb.mkdir()
    make_pdf(kb / "metrics.pdf", WELLCARE)
    make_pdf(kb / "rule.pdf", [["Fake rule text"]])
    entry = {"file": "rule.pdf", "title": "Fake rule", "url": "https://example.invalid/r", "downloaded_on": "2026-11-28"}
    (kb / "sources.json").write_text(json.dumps([entry]), encoding="utf-8")
    with pytest.raises(KBError, match="scorecard"), pytest.warns(UserWarning, match="metrics.pdf"):
        pm.build(kb)
    sc = {"file": "metrics.pdf", "title": "Fake metrics", "url": "https://example.invalid/m",
          "downloaded_on": "2025-01-01", "use": "scorecard"}
    (kb / "sources.json").write_text(json.dumps([entry, sc]), encoding="utf-8")
    data = pm.build(kb, today=date(2026, 11, 28))
    assert data["caveat"] == pm.CAVEAT and "not SNF-specific" in data["caveat"]
    (s,) = data["sources"]
    assert (s["insurer"], s["url"], s["downloaded_on"], s["stale"]) == ("Wellcare", sc["url"], "2025-01-01", True)
    (c,) = data["contracts"]
    assert (c["plan"], c["source_file"], c["source_url"], c["downloaded_on"]) ==         ("Wellcare H9994", "metrics.pdf", sc["url"], "2025-01-01")
    assert c["standard"]["approved"]["page"] == 2 and c["standard"]["approved"]["value"] == "90.00%"


def test_unknown_layout_is_refused(tmp_path):
    with pytest.raises(pm.ParseError, match="cannot tell the insurer"):
        pm.parse(make_pdf(tmp_path / "x.pdf", [["Some other plan's report"]]))


# ---------------------------------------------------------------- the real downloaded reports (skip if absent)

REAL = {"Aetna": "2025_PA_Metric_Report.pdf", "UnitedHealthcare": "CMS-Interoperability-Medicare-Advantage-2025.pdf",
        "Wellcare": "CA_Prov_UM_2026_CMS0057_Metrics_H5087_R.pdf",
        "Humana": "Humana_H0028_Prior_Auth_Metrics_PlanYear2025.pdf",
        "Kaiser Permanente": "prior-authorization-metrics-report-mas-en.pdf"}


@pytest.mark.parametrize("insurer, file", REAL.items())
def test_every_real_figure_is_printed_on_its_cited_page(insurer, file):
    pdf = KB_DIR / file
    if not pdf.is_file():
        pytest.skip(f"{file} not in data/kb")
    contracts = pm.parse(pdf)
    with pymupdf.open(pdf) as doc:
        page_lines = [{ln.strip() for ln in p.get_text().splitlines()} for p in doc]
    checked = 0
    for c in contracts:
        assert c.insurer == insurer and c.period == "2025"
        for m in [*c.standard.values(), *c.expedited.values()]:
            on_page = page_lines[m.page - 1]
            assert m.value in on_page, (c.contract, m)
            assert m.count is None or m.count in on_page, (c.contract, m)
            checked += 1
    assert checked > 5 * len(contracts)


def test_real_uhc_counts_add_up():
    pdf = KB_DIR / REAL["UnitedHealthcare"]
    if not pdf.is_file():
        pytest.skip("UnitedHealthcare report not in data/kb")
    num = lambda s: int(s.replace(",", ""))  # noqa: E731
    for c in pm.parse(pdf):
        for ms in (c.standard, c.expedited):
            if ms:
                assert num(ms["approved"].count) + num(ms["denied"].count) == num(ms["total_requests"].value), c
