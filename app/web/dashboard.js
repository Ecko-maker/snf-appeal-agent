/* Dashboard: welcome hero, 4 counts (deadline window from Settings) and the triage queue (GET /dashboard), last eval run (GET /eval/scorecard). */
"use strict";
(() => {
  const { el, $, clear, api, badge, tag, notice, caseLink, fmtDate, due, reviewer, loadSample } = App;

  const name = reviewer();
  const days = App.prefs().deadlineDays;  // Settings > Workspace > deadline warning window
  clear($("#welcome"), name ? `Welcome back, ${name}` : ["Welcome. ", el("a", { href: "settings.html" }, "Set your reviewer name"), " to start."]);
  $("#load-sample").addEventListener("click", e => loadSample(e.currentTarget, $("#status")));

  function stat(label, value, hint) {
    return el("div", { class: "card stat" }, el("div", { class: "label" }, label),
              el("div", { class: "value" }, String(value)), el("div", { class: "hint" }, hint));
  }

  function queueTable(rows) {
    if (!rows.length) {
      return el("div", { class: "empty" }, el("p", {}, "No open cases."),
                el("p", { class: "small" }, "Start a new appeal, or load the synthetic sample case to see the full flow."),
                el("div", { class: "btn-row" }, el("a", { class: "btn primary", href: "new.html" }, "+ New appeal")));
    }
    const head = el("tr", {}, ["Case", "Member ID", "Plan", "Decision", "Appeal deadline", "Status", "Open items", ""]
      .map(h => el("th", { scope: "col" }, h || el("span", { class: "sr-only" }, "Actions"))));
    const body = rows.map(r => {
      const items = [];
      if (r.urgent) items.push(tag("Urgent (72 h)", "red"));
      if (r.defects) items.push(tag(`${r.defects} defect${r.defects > 1 ? "s" : ""}`, "violet"));
      if (r.gaps) items.push(tag(`${r.gaps} evidence gap${r.gaps > 1 ? "s" : ""}`, "amber"));
      if (r.needs_review) items.push(tag(`${r.needs_review} claim${r.needs_review > 1 ? "s" : ""} flagged`, "amber"));
      const drafted = !["uploaded", "running", "error"].includes(r.status.key);
      const open = drafted ? el("a", { class: "btn small", href: caseLink(r.case_id) }, "Review")
                           : el("a", { class: "btn small", href: `new.html?case=${encodeURIComponent(r.case_id)}` },
                                r.status.key === "error" ? "Retry" : "Draft");
      return el("tr", {},
        el("td", {}, el("span", { class: "mono" }, r.case_id), r.sample ? el("div", { class: "small muted" }, `sample (${r.sample})`) : null),
        el("td", { class: "mono" }, r.member_id || "—"),
        el("td", {}, r.plan || "—"),
        el("td", {}, fmtDate(r.decision_date)),
        el("td", {}, fmtDate(r.deadline), r.deadline ? el("div", { class: "small muted" }, due(r.days_left)) : null),
        el("td", {}, badge(r.status)),
        el("td", {}, el("div", { class: "btn-row" }, items.length ? items : el("span", { class: "muted small" }, "none"))),
        el("td", {}, open));
    });
    return el("div", { class: "table-wrap" }, el("table", {}, el("thead", {}, head), el("tbody", {}, body)));
  }

  function evalPanel(s) {
    if (!s.bars.length) {
      return el("p", { class: "muted" }, "No stored eval runs found in evals/runs. Run ",
                el("span", { class: "mono" }, "python evals/run_evals.py --scorecard"), " after an eval run.");
    }
    const list = el("ul", { class: "eval-bars" }, s.bars.map(b => el("li", {},
      el("span", {}, b.bar),
      tag(b.status === "PASS" ? "Pass" : b.status === "FAIL" ? "Fail" : "No data",
          b.status === "PASS" ? "green" : b.status === "FAIL" ? "red" : "neutral"),
      el("span", { class: "val" }, `${b.value} (target ${b.target})`))));
    return el("div", {},
      el("p", {}, el("strong", {}, `${s.passed} of ${s.total} bars pass`),
         s.latest_run_date ? el("span", { class: "muted small" }, ` · newest run ${s.latest_run_date}`) : null),
      list,
      el("p", { class: "muted small", style: "margin-top:0.625rem" }, "Measured on the synthetic test cases, not on real denials. Source: stored runs in evals/runs."));
  }

  api(`/dashboard?deadline_days=${encodeURIComponent(days)}`).then(d => {
    const c = d.counts;
    clear($("#counts"),
      stat("Open cases", c.open, `${d.done} exported case${d.done === 1 ? "" : "s"} not counted`),
      stat(`Deadline within ${d.deadline_soon_days} days`, c.deadline_soon,
           `Open cases due in ${d.deadline_soon_days} days or less, or overdue. Change the window in Settings.`),
      stat("Ready for approval", c.ready_for_approval, "Drafted, every claim verified, no gaps or flags"),
      stat("Needs attention", c.needs_attention, "Flagged claims, evidence gaps, reviewer flags or failed runs"));
    clear($("#queue"), queueTable(d.queue));
  }).catch(e => { clear($("#queue"), notice("error", e.message)); clear($("#counts")); });

  api("/eval/scorecard").then(s => clear($("#eval"), evalPanel(s)))
    .catch(e => clear($("#eval"), notice("error", e.message)));
})();
