"""Web UI (app/web/) and its read-only endpoints (app/web_data.py via app/api.py). No API calls: the pipeline
is FakeRunner, the client a fake."""

import json
import re
import shutil
import subprocess
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app import web_data as wd
from app.api import WEB_DIR, create_app
from app.cases import CaseStore
from fake_llm import FakeClient
from test_api import CASE, FakeRunner
from test_export import TEXT
from test_sample import sample_dir

PAGES = ["index.html", "new.html", "review.html", "letter.html", "library.html", "history.html", "settings.html"]
FULL_IDS = ["ZZ-100-111", "ZZ-998877", "ZZ-555-222"]


@pytest.fixture
def web(tmp_path):
    store = CaseStore(tmp_path / "store")
    sources = tmp_path / "sources.json"
    sources.write_text(json.dumps([
        {"file": "a.pdf", "title": "Rule A", "url": "https://example.invalid/a", "downloaded_on": "2026-11-16"},
        {"file": "b.pdf", "title": "Plan B metrics", "url": "https://example.invalid/b",
         "downloaded_on": "2024-01-02", "use": "scorecard"}]), encoding="utf-8")
    runs = tmp_path / "runs"
    runs.mkdir()
    api = TestClient(create_app(store, client_factory=lambda: FakeClient(lambda kw: None), runner=FakeRunner(),
                                sources_path=sources, runs_dir=runs, sample_dir=sample_dir(tmp_path)))
    return api, store, runs


def new_case(store, run=True):
    cid = store.create(("denial_letter.pdf", (CASE / "denial_letter.pdf").read_bytes()),
                       ("clinical_notes.pdf", (CASE / "clinical_notes.pdf").read_bytes()), True)
    if run:
        store.run(cid, runner=FakeRunner())
    return cid


def write_logs(store, cid, member_id, deadline=None, decision="2026-11-23", warnings=(), all_verified=False):
    d = store.dir(cid)
    deadline = deadline or (date.today() + timedelta(days=60)).isoformat()
    (d / "02_extract.json").write_text(json.dumps({
        "facts": {"plan": "Example Sample Plan", "member_name": "Fakey McTest", "member_id": member_id,
                  "claim_number": "EX-CR-1", "decision_date": decision, "appeal_deadline": deadline,
                  "quotes": [{"field": "claim_number", "page_number": 1, "quote": "Claim number: EX-CR-1"}]},
        "warnings": list(warnings)}), encoding="utf-8")
    (d / "01_ingest.json").write_text(json.dumps({
        "letter": {"pages": [{"page_number": 1, "text": "NOTICE\nYour request is DENIED.\nSYNTHETIC", "method": "text"}]},
        "notes": {"pages": [{"page_number": 1, "text": "PT EVALUATION (11/12/2026)\nPlan:  PT 2x\n daily, 5 days/week.",
                             "method": "text"}]}}), encoding="utf-8")
    if all_verified:
        vd = json.loads((d / "06_verify.json").read_text(encoding="utf-8"))
        for c in vd["verification"]["claims"]:
            c["ok"], c["reasons"] = True, []
        vd["draft"]["draft"]["flags"] = []
        (d / "06_verify.json").write_text(json.dumps(vd), encoding="utf-8")


# ------------------------------------------------------------------ pages
@pytest.mark.parametrize("page", PAGES)
def test_each_page_html_is_served_with_the_synthetic_badge(web, page):
    api, *_ = web
    r = api.get(f"/app/{page}")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    html = r.text
    assert "SYNTHETIC DATA" in html and 'src="common.js"' in html and 'href="app.css"' in html
    script = re.search(r'<script src="(\w+\.js)"></script>\s*</body>', html).group(1)
    assert (WEB_DIR / script).exists() and api.get(f"/app/{script}").status_code == 200
    assert "fonts.googleapis.com/css2?family=Inter" in html  # Inter, with a system fallback in app.css
    assert all(f'href="{p}"' in html for p in PAGES)  # every page links every other page


def test_app_index_assets_and_root_redirect(web):
    api, *_ = web
    assert "Triage queue" in api.get("/app/").text
    assert api.get("/app/app.css").status_code == 200 and "system-ui" in api.get("/app/app.css").text
    assert api.get("/app/common.js").status_code == 200
    r = api.get("/", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"] == "/app/"


def test_ui_never_inserts_server_text_as_html():
    for f in WEB_DIR.glob("*.js"):
        assert not re.search(r"\.(inner|outer)HTML\s*\+?=|insertAdjacentHTML|document\.write",
                             f.read_text(encoding="utf-8")), f.name


# ------------------------------------------------------------------ dashboard + masking
def test_dashboard_is_all_zeros_and_empty_on_an_empty_store(web):
    api, *_ = web
    d = api.get("/dashboard").json()
    assert d["counts"] == {"open": 0, "deadline_soon": 0, "ready_for_approval": 0, "needs_attention": 0}
    assert d["queue"] == [] and d["done"] == 0


def mixed(store):
    uploaded = new_case(store, run=False)
    soon = new_case(store)  # FakeRunner draft: one flagged claim + one evidence gap -> needs attention
    write_logs(store, soon, FULL_IDS[0], deadline=(date.today() + timedelta(days=10)).isoformat())
    ready = new_case(store)
    write_logs(store, ready, FULL_IDS[1], all_verified=True)
    exported = new_case(store)
    write_logs(store, exported, FULL_IDS[2], all_verified=True)
    store.review(exported, "approve", "Test Reviewer")
    store.export(exported, "Test Reviewer")
    return uploaded, soon, ready, exported


def test_dashboard_counts_and_queue_come_from_the_case_store(web):
    api, store, _ = web
    uploaded, soon, ready, exported = mixed(store)
    d = api.get("/dashboard").json()
    assert d["counts"] == {"open": 3, "deadline_soon": 1, "ready_for_approval": 1, "needs_attention": 1}
    assert d["done"] == 1
    ids = [r["case_id"] for r in d["queue"]]
    assert ids[0] == soon and exported not in ids and set(ids) == {uploaded, soon, ready}  # triage order
    by = {r["case_id"]: r for r in d["queue"]}
    assert by[soon]["member_id"] == "•••111" and by[ready]["member_id"] == "•••877"
    assert by[uploaded]["member_id"] == "" and by[uploaded]["status"] == {"key": "uploaded", "label": "Uploaded",
                                                                           "tone": "neutral"}
    assert by[soon]["gaps"] == 1 and by[soon]["needs_review"] == 1 and by[soon]["decision_date"] == "2026-11-23"


def test_ready_for_approval_and_needs_attention_never_overlap(web):
    api, store, _ = web
    cid = new_case(store)
    write_logs(store, cid, FULL_IDS[1], all_verified=True)
    assert api.get("/dashboard").json()["counts"]["ready_for_approval"] == 1
    vd = json.loads((store.dir(cid) / "06_verify.json").read_text(encoding="utf-8"))
    vd["draft"]["draft"]["flags"] = ["evidence missing: OT evaluation"]  # every claim verified, but a gap
    (store.dir(cid) / "06_verify.json").write_text(json.dumps(vd), encoding="utf-8")
    c = api.get("/dashboard").json()["counts"]
    assert (c["ready_for_approval"], c["needs_attention"]) == (0, 1)


def test_member_ids_are_masked_in_every_list_response(web):
    api, store, _ = web
    mixed(store)
    for path in ("/cases", "/queue", "/queue?include_done=true", "/dashboard", "/history"):
        body = api.get(path).text
        for full in FULL_IDS:
            assert full not in body, (path, full)
    assert "•••222" in api.get("/history").text and "•••111" in api.get("/dashboard").text


@pytest.mark.parametrize("value, masked", [("HSH-000-051", "•••051"), ("ABCD", "•••BCD"), ("ABC", "•••"),
                                           (None, ""), ("", "")])
def test_mask_id(value, masked):
    assert wd.mask_id(value) == masked


def test_status_badges_are_only_real_case_states():
    assert set(wd.STATUS) == {"uploaded", "running", "error", "drafted", "edited", "flagged", "approved", "exported"}


# ------------------------------------------------------------------ case detail / source / letter / progress
def test_detail_of_an_uploaded_case_has_no_draft(web):
    api, store, _ = web
    cid = new_case(store, run=False)
    d = api.get(f"/cases/{cid}/detail").json()
    assert d["drafted"] is False and d["synthetic"] is True and d["status"]["key"] == "uploaded"
    assert d["meta"]["uploads"] == {"denial_letter": "denial_letter.pdf", "clinical_notes": "clinical_notes.pdf"}
    assert api.get("/cases/case-000000000000/detail").status_code == 404


def test_detail_has_facts_with_source_page_claims_receipt_and_open_flags(web):
    api, store, _ = web
    cid = new_case(store)
    write_logs(store, cid, FULL_IDS[0], warnings=["claim_number: unclear"])
    (store.dir(cid) / "04_defects.json").write_text(json.dumps({"defects": [{
        "code": "late_decision", "description": "Decided late.", "evidence": [{"quote": "Date of notice", "source": "letter:1"}],
        "rules": [{"citation": "42 CFR 422.572(a)", "page_start": 3, "text": "long rule text"}]}]}), encoding="utf-8")
    store.review(cid, "flag", "Test Reviewer", note="check the date", claim=2)
    d = api.get(f"/cases/{cid}/detail").json()
    claim_no = next(f for f in d["facts"]["facts"] if f["field"] == "claim_number")
    assert claim_no == {"field": "claim_number", "label": "Claim number", "value": "EX-CR-1", "page": 1,
                        "quote": "Claim number: EX-CR-1"}
    assert d["facts"]["warnings"] == ["claim_number: unclear"] and d["facts"]["member_id_masked"] == "•••111"
    assert [c["result"] for c in d["claims"]] == ["verified", "verified", "flagged", "verified"]
    assert d["claims"][2]["reasons"] == ["unsupported: wrong number"]
    assert d["claims"][2]["sources"][0] == "Clinical notes: PT EVALUATION (11/12/2026) (p. 1)"
    assert d["receipt"] == {"claims": 4, "verified": 3, "flagged": 1, "not_checked": 0, "sources": 3, "rounds": 1,
                            "missing_passages": 0}
    assert d["gaps"] == ["evidence missing: OT evaluation"] and d["has_disclaimer"] is True
    assert d["defects"] == [{"code": "late_decision", "description": "Decided late.",
                             "evidence": [{"quote": "Date of notice", "source": "letter:1"}],
                             "rules": [{"citation": "42 CFR 422.572(a)", "page_start": 3}]}]
    assert d["open_reviewer_flags"][0]["note"] == "check the date" and d["approved"] is False
    assert d["status"]["key"] == "flagged"


def test_source_highlights_the_cited_passage_on_its_page(web):
    api, store, _ = web
    cid = new_case(store)
    write_logs(store, cid, FULL_IDS[0])
    s = api.get(f"/cases/{cid}/source", params={"pid": "notes:2", "claim": 3}).json()
    assert s["kind"] == "notes" and s["document"] == "Clinical notes" and s["page_start"] == 1
    page = s["pages"][0]
    a, b = page["highlights"][0]
    assert page["text"][a:b] == "PT 2x\n daily"  # the claim quotes "PT 2x daily"; found across the line break
    kb = api.get(f"/cases/{cid}/source", params={"pid": "kb::409.31b", "claim": 2}).json()
    assert kb["kind"] == "kb" and kb["citation"] == "42 CFR 409.31(b)" and kb["pages"][0]["highlights"] == [[0, 22]]
    assert api.get(f"/cases/{cid}/source", params={"pid": "kb::nope"}).status_code == 404


def test_letter_segments_carry_numbered_markers_and_the_fingerprint(web):
    api, store, _ = web
    cid = new_case(store)
    text = ("Dear plan,\n\nWe appeal. Daily skilled services are required.\n\nNotes say “PT 2x daily”.\n\n"
            "Please reverse.\n\nThis letter was AI-assisted and is not legal advice.")
    store.review(cid, "edit", "Test Reviewer", text=text)
    L = api.get(f"/cases/{cid}/letter").json()
    assert "".join(s["text"] for s in L["segments"]) == text  # display only: the text itself is unchanged
    marked = [(s["claim"], s["sources"]) for s in L["segments"] if s["claim"]]
    assert marked == [(1, [1]), (2, [2]), (3, [3, 2]), (4, [])]
    assert [(s["n"], s["citation"]) for s in L["sources"]] == [(1, "letter p.1"), (2, "42 CFR 409.31(b)"), (3, "notes:2")]
    assert L["claims_placed"] == 4 and L["edited"] is True and len(L["text_sha256"]) == 64


def test_progress_lists_the_step_logs_written_so_far(web):
    api, store, _ = web
    cid = new_case(store, run=False)
    p = api.get(f"/cases/{cid}/progress").json()
    assert p["status"] == "uploaded" and not any(s["done"] for s in p["steps"])
    (store.dir(cid) / "01_ingest.json").write_text("{}", encoding="utf-8")
    (store.dir(cid) / "02_extract.json").write_text("{}", encoding="utf-8")
    steps = api.get(f"/cases/{cid}/progress").json()["steps"]
    assert [s["done"] for s in steps] == [True, True, False, False, False, False, False]
    assert steps[-1]["step"] == "06_verify"


def test_find_span_ignores_whitespace_case_and_curly_quotes():
    assert wd.find_span("a  “PT 2x\n daily” b", '"pt 2x daily"') == (3, 17)
    assert wd.find_span("abc", "zzz") is None and wd.find_span("abc", "  ") is None
    assert wd.quotes_in('She wrote "I order transfer to a SNF." Then') == ["I order transfer to a SNF"]


# ------------------------------------------------------------------ library / history / eval / sample
def test_references_list_title_date_link_and_use(web):
    api, *_ = web
    refs = api.get("/references").json()
    assert [(r["title"], r["downloaded_on"], r["url"], r["use"]) for r in refs] == [
        ("Rule A", "2026-11-16", "https://example.invalid/a", "cite"),
        ("Plan B metrics", "2024-01-02", "https://example.invalid/b", "scorecard")]
    assert refs[1]["stale"] is True


def test_real_reference_library_has_every_kb_source():
    manifest = json.loads(wd.SOURCES_JSON.read_text(encoding="utf-8"))
    assert len(wd.references()) == len(manifest)


def test_history_lists_exported_cases_from_the_audit_log(web):
    api, store, _ = web
    *_, exported = mixed(store)
    rows = api.get("/history").json()
    assert [(r["case_id"], r["by"], r["approved_by"], r["exports"], r["status"]["key"]) for r in rows] == \
        [(exported, "Test Reviewer", "Test Reviewer", 1, "exported")]
    assert rows[0]["files"] == ["letter.docx", "letter.pdf", "trust_receipt.txt"]
    store.review(exported, "edit", "Test Reviewer", text=TEXT + "\n\nChanged.")
    assert api.get("/history").json()[0]["status"]["key"] == "edited"


def test_eval_scorecard_reads_the_stored_runs(web):
    api, _, runs = web
    assert api.get("/eval/scorecard").json() == {"bars": [], "passed": 0, "total": 0, "latest_run": None}
    d = runs / "20261128-205711-defects"
    d.mkdir()
    (d / "summary.json").write_text(json.dumps({"cases": 4, "defect_recall": 1.0, "false_positives": 0,
                                                "labelled_defects": 9}), encoding="utf-8")
    s = api.get("/eval/scorecard").json()
    bar = next(b for b in s["bars"] if b["bar"].startswith("Defect recall"))
    assert bar["status"] == "PASS" and bar["value"] == "100% / 0" and s["passed"] == 1
    assert s["total"] == len(s["bars"]) and s["latest_run"] == "20261128-205711-defects"
    assert s["latest_run_date"] == "2026-11-28"
    assert {b["status"] for b in s["bars"]} <= {"PASS", "NO DATA"}  # bars without a run say so, never a number


def test_load_sample_endpoint_adds_a_drafted_synthetic_case(web):
    api, store, _ = web
    r = api.post("/sample", json={"actor": "Demo Reviewer"})
    assert r.status_code == 201
    cid = r.json()["case_id"]
    d = api.get(f"/cases/{cid}/detail").json()
    assert d["drafted"] is True and d["meta"]["sample"] == "snf-001"
    assert [e["actor"] for e in store.audit_log(cid)] == ["Demo Reviewer", "Demo Reviewer"]


def test_existing_review_and_export_endpoints_still_gate_on_approval(web):
    api, store, _ = web
    cid = new_case(store)
    assert api.get(f"/cases/{cid}/export", params={"format": "pdf"}).status_code == 409
    api.post(f"/cases/{cid}/review", json={"action": "approve", "actor": "Test Reviewer", "note": "checked facts"})
    assert api.get(f"/cases/{cid}/detail").json()["approved"] is True
    assert store.audit_log(cid)[-1]["details"] == {"note": "checked facts"}
    r = api.get(f"/cases/{cid}/export", params={"format": "pdf", "actor": "Test Reviewer"})
    assert r.status_code == 200 and r.content.startswith(b"%PDF")


# ------------------------------------------------------------------ product name, preferences, settings
def test_product_name_is_one_constant_used_by_every_page():
    prefs = (WEB_DIR / "prefs.js").read_text(encoding="utf-8")
    assert prefs.count('"SNF Appeal Review"') == 1 and 'var PRODUCT_NAME = "SNF Appeal Review"' in prefs
    for f in [*WEB_DIR.glob("*.html"), *WEB_DIR.glob("*.js"), WEB_DIR / "app.css"]:
        if f.name != "prefs.js":
            assert "SNF Appeal Review" not in f.read_text(encoding="utf-8"), f.name
    for page in PAGES:
        html = (WEB_DIR / page).read_text(encoding="utf-8")
        head = html.split("</head>")[0]
        # prefs.js runs in <head>, before the stylesheet: theme and font size are set before the first paint
        assert head.index('<script src="prefs.js"></script>') < head.index('href="app.css"'), page
        assert "data-product-name" in html, page  # sidebar brand, filled from PRODUCT_NAME by common.js
    index = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert 'class="hero"' in index and "Welcome to <span data-product-name></span>" in index


def test_every_css_color_is_a_token_with_a_dark_theme_value():
    css = (WEB_DIR / "app.css").read_text(encoding="utf-8")
    rules = [ln for ln in css.splitlines() if not ln.lstrip().startswith("--")]
    leaks = [ln for ln in rules if re.search(r"#[0-9A-Fa-f]{3,8}\b|rgba?\(", ln.split("/*")[0])]
    assert leaks == []  # colors only in token definitions
    dark = css.split(':root[data-theme="dark"] {')[1].split("}")[0]
    for token in ("--bg: #0E1726", "--card: #16233A", "--border: #24344F", "--text: #E6ECF5", "--muted: #A9B8CE",
                  "--nav-bg: #0B1A30"):
        assert token in dark


NODE = shutil.which("node")
PREFS_HARNESS = r"""
const store = {};
let broken = false;
const fake = { getItem: k => { if (broken) throw new Error("blocked"); return k in store ? store[k] : null; },
               setItem: (k, v) => { if (broken) throw new Error("blocked"); store[k] = String(v); },
               removeItem: k => { delete store[k]; } };
Object.defineProperty(globalThis, "localStorage", { value: fake, configurable: true, writable: true });
const { PRODUCT_NAME, Prefs } = require(process.argv[1]);
const out = { name: PRODUCT_NAME, defaults: Prefs.load() };
store["appeal.prefs"] = JSON.stringify({ theme: "purple", fontSize: "huge", density: 7, reduceMotion: "yes",
  deadlineDays: 0, dateFormat: "dd.mm", defaultExport: "zip", reviewerName: 42, reviewerInitials: "a1b2c3d",
  extra: "dropped" });
out.invalid = Prefs.load();
store["appeal.prefs"] = "{not json";
out.garbage = Prefs.load();
store["appeal.prefs"] = JSON.stringify({ theme: "dark", fontSize: "xl", deadlineDays: "30", dateFormat: "numeric",
  defaultExport: "docx", reviewerName: "  Pat   Example ", reviewerTitle: "Admissions coordinator" });
out.valid = Prefs.load();
out.initials = Prefs.initials(out.valid);
delete store["appeal.prefs"];
store["appeal.reviewer"] = "Legacy Name";
out.legacy = Prefs.load().reviewerName;
out.saved = Prefs.save({ deadlineDays: 400, theme: "system" });
out.reset = Prefs.reset();
out.afterReset = Prefs.load();
broken = true;
out.blocked = Prefs.load();
out.blockedSave = Prefs.save({ theme: "dark" });
out.dates = [Prefs.formatDate("2026-11-06", "medium"), Prefs.formatDate("2026-11-06", "numeric"),
             Prefs.formatDate("2026-01-09T10:00:00+00:00", "medium"), Prefs.formatDate("soon", "medium")];
console.log(JSON.stringify(out));
"""


@pytest.fixture(scope="module")
def prefs_run():
    if not NODE:
        pytest.skip("node is not installed; the preference logic runs in the browser")
    r = subprocess.run([NODE, "-e", PREFS_HARNESS, str(WEB_DIR / "prefs.js")], capture_output=True, text=True,
                       timeout=30)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


DEFAULTS = {"theme": "light", "fontSize": "default", "density": "comfortable", "reduceMotion": False,
            "reviewerName": "", "reviewerTitle": "", "reviewerInitials": "", "deadlineDays": 45,
            "dateFormat": "medium", "defaultExport": "pdf"}


def test_settings_defaults(prefs_run):
    assert prefs_run["name"] == "SNF Appeal Review"
    assert prefs_run["defaults"] == DEFAULTS
    assert prefs_run["reset"] == DEFAULTS and prefs_run["afterReset"] == DEFAULTS


def test_invalid_stored_preferences_fall_back_to_defaults(prefs_run):
    assert prefs_run["invalid"] == {**DEFAULTS, "reviewerInitials": "ABC"}  # bad values -> defaults, junk dropped
    assert prefs_run["garbage"] == DEFAULTS  # unparseable JSON
    assert prefs_run["blocked"] == DEFAULTS and prefs_run["blockedSave"] is None  # storage throws
    assert prefs_run["saved"]["deadlineDays"] == 45 and prefs_run["saved"]["theme"] == "system"  # 400 is out of range


def test_valid_stored_preferences_are_kept(prefs_run):
    assert prefs_run["valid"] == {**DEFAULTS, "theme": "dark", "fontSize": "xl", "deadlineDays": 30,
                                  "dateFormat": "numeric", "defaultExport": "docx", "reviewerName": "Pat Example",
                                  "reviewerTitle": "Admissions coordinator"}
    assert prefs_run["initials"] == "PE"
    assert prefs_run["legacy"] == "Legacy Name"  # the name saved by the earlier Settings page carries over
    assert prefs_run["dates"] == ["Nov 6, 2026", "11/06/2026", "Jan 9, 2026", "soon"]


def test_deadline_window_changes_the_dashboard_count(web):
    api, store, _ = web
    for days, member in ((10, FULL_IDS[0]), (30, FULL_IDS[1]), (60, FULL_IDS[2])):
        write_logs(store, new_case(store), member, deadline=(date.today() + timedelta(days=days)).isoformat())

    def get(q=""):
        return api.get(f"/dashboard{q}").json()

    assert get()["counts"]["deadline_soon"] == 2 and get()["deadline_soon_days"] == 45  # default window
    assert get("?deadline_days=20")["counts"]["deadline_soon"] == 1
    assert get("?deadline_days=90")["counts"]["deadline_soon"] == 3
    assert get("?deadline_days=90")["deadline_soon_days"] == 90
    for bad in ("0", "366", "abc"):
        assert api.get(f"/dashboard?deadline_days={bad}").status_code == 422


def test_about_values_come_from_config_and_the_kb_manifest(web, monkeypatch):
    api, *_ = web
    monkeypatch.setenv("FAST_MODEL", "test-fast-model-x")
    monkeypatch.setenv("STRONG_MODEL", "test-strong-model-y")
    a = api.get("/about").json()
    assert (a["fast_model"], a["strong_model"]) == ("test-fast-model-x", "test-strong-model-y")
    assert a["version"] == wd.VERSION == "v0.1-mvp"
    assert a["kb"] == {"sources": 2, "cited": 1, "scorecard": 1, "oldest_download": "2024-01-02",
                       "oldest_title": "Plan B metrics"}  # from the fixture's sources.json
    monkeypatch.setenv("FAST_MODEL", "")
    assert api.get("/about").json()["fast_model"] is None  # not set: says so, never a made-up default


def test_eval_report_link(tmp_path):
    report = tmp_path / "REPORT.md"
    api = TestClient(create_app(CaseStore(tmp_path / "s"), eval_report=report, sources_path=tmp_path / "none.json"))
    assert api.get("/about").json()["eval_report"] is None and api.get("/eval/report").status_code == 404
    report.write_text("# Evaluation report\n8/8 bars pass", encoding="utf-8")
    assert api.get("/about").json()["eval_report"] == "/eval/report"
    assert api.get("/eval/report").text.startswith("# Evaluation report")
    assert api.get("/about").json()["kb"]["sources"] == 0
