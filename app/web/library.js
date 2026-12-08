/* Reference library: data/kb/sources.json via GET /references. */
"use strict";
(() => {
  const { el, $, clear, api, tag, notice } = App;
  api("/references").then(refs => {
    if (!refs.length) { clear($("#content"), el("p", { class: "empty" }, "No sources listed: data/kb/sources.json is missing.")); return; }
    clear($("#content"), el("div", { class: "table-wrap" }, el("table", {},
      el("thead", {}, el("tr", {}, ["Title", "Downloaded", "Used for", "Link"].map(h => el("th", { scope: "col" }, h)))),
      el("tbody", {}, refs.map(r => el("tr", {},
        el("td", {}, r.title),
        el("td", {}, r.downloaded_on || "—", r.stale ? el("div", {}, tag("Over 12 months old", "amber")) : null),
        el("td", {}, r.use === "scorecard" ? tag("Plan Scorecard only", "neutral") : tag("Cited in letters", "blue")),
        el("td", {}, r.url ? el("a", { href: r.url, target: "_blank", rel: "noopener" }, "Open source",
                                el("span", { class: "sr-only" }, ` for ${r.title} (opens in a new tab)`)) : "—")))))));
  }).catch(e => clear($("#content"), notice("error", e.message)));
})();
