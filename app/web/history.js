/* Appeal history: exported cases from the audit logs, via GET /history. */
"use strict";
(() => {
  const { el, $, clear, api, badge, notice, caseLink, fmtTs } = App;
  api("/history").then(rows => {
    if (!rows.length) {
      clear($("#content"), el("div", { class: "empty" }, el("p", {}, "No exported appeals yet."),
        el("p", { class: "small" }, "A case appears here once its approved letter is exported.")));
      return;
    }
    clear($("#content"), el("div", { class: "table-wrap" }, el("table", {},
      el("thead", {}, el("tr", {}, ["Case", "Member ID", "Plan", "Last export", "By", "Approved by", "Fingerprint", "Status", ""]
        .map(h => el("th", { scope: "col" }, h || el("span", { class: "sr-only" }, "Actions"))))),
      el("tbody", {}, rows.map(r => el("tr", {},
        el("td", {}, el("span", { class: "mono" }, r.case_id), el("div", {}, el("span", { class: "badge tone-amber" }, "SYNTHETIC"))),
        el("td", { class: "mono" }, r.member_id || "—"),
        el("td", {}, r.plan || "—"),
        el("td", { class: "small" }, fmtTs(r.exported), el("div", { class: "muted" }, `${r.exports} export${r.exports === 1 ? "" : "s"}`)),
        el("td", {}, r.by), el("td", {}, r.approved_by || "—"),
        el("td", { class: "mono" }, (r.text_sha256 || "").slice(0, 12)),
        el("td", {}, badge(r.status)),
        el("td", {}, el("a", { class: "btn small", href: caseLink(r.case_id, "letter") }, "Letter"))))))));
  }).catch(e => clear($("#content"), notice("error", e.message)));
})();
