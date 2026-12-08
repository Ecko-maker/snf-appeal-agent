/* Letter: the current letter with numbered source markers and the sources list (GET /cases/{id}/letter), the
   audit log with text fingerprints (GET /cases/{id}/audit), letter edit (POST /cases/{id}/review, action edit),
   and export (GET /cases/{id}/export, only after approval of the exact current text). */
"use strict";
(() => {
  const { el, $, clear, api, postJSON, badge, notice, reviewer, caseLink, fmtTs } = App;
  const cid = App.param("case");
  const content = $("#content"), status = $("#status"), head = $("#head");
  const enc = encodeURIComponent;
  /* The document's kind: an appeal letter, an evidence gap report or a resubmission note (web_data.OUTCOME). */
  let O = { noun: "letter", title: "Appeal letter" }, kit = null;

  async function pickCase() {
    clear(head, el("div", { class: "page-head" }, el("div", {}, el("h1", {}, "Letter"),
      el("p", { class: "disclaimer" }, "Pick a case to see its letter."))));
    const d = await api("/dashboard");
    const drafted = d.queue.filter(r => !["uploaded", "running", "error"].includes(r.status.key));
    clear(content, el("section", { class: "card" }, drafted.length
      ? el("ul", {}, drafted.map(r => el("li", {}, el("a", { href: caseLink(r.case_id, "letter") }, r.case_id), ` · ${r.plan || "plan not read"} · `, badge(r.status))))
      : el("div", { class: "empty" }, el("p", {}, "No drafted cases yet. Exported cases are in Appeal history."))));
  }

  async function load() {
    const [L, detail, audit] = await Promise.all([api(`/cases/${enc(cid)}/letter`), api(`/cases/${enc(cid)}/detail`),
                                                  api(`/cases/${enc(cid)}/audit`)]);
    if (detail.outcome) O = detail.outcome;
    kit = detail.evidence_kit || null;
    clear(head, el("div", { class: "page-head" },
      el("div", {}, el("h1", {}, L.subject || cid),
        el("div", { class: "btn-row" }, el("span", { class: "mono small" }, cid), el("span", { class: "badge tone-amber" }, "SYNTHETIC"),
          badge(detail.status), el("span", { class: "small muted" }, L.document_type.replace(/_/g, " ")))),
      el("div", { class: "btn-row" }, el("a", { class: "btn", href: caseLink(cid) }, "Back to case review"))));
    clear(content, L.quarantine_banner ? notice("error", L.quarantine_banner) : null, el("div", { class: "letter-grid" },
      el("div", {}, letterCard(L), editCard(L)),
      el("div", {}, exportCard(L), sourcesCard(L), auditCard(audit, L))));
  }

  function letterCard(L) {
    const body = el("div", { class: "letter-body" }, L.segments.map(s => {
      if (!s.claim) return s.text;
      return el("span", { class: "claim-seg", id: `seg-${s.claim}` }, s.text,
        s.sources.map(k => el("span", { class: "marker" },
          el("a", { href: `#src-${k}`, "aria-label": `Source ${k}`, title: `Source ${k}` }, `[${k}]`))));
    }));
    const missing = L.claims_total - L.claims_placed;
    return el("section", { class: "card", "aria-labelledby": "lt-h" }, el("h2", { id: "lt-h" }, O.title),
      L.document_type !== "appeal_letter" ? notice("info", O.summary) : null,
      el("p", { class: "small muted" }, `Numbers in brackets point to the sources list. They are shown here only; the exported ${O.noun} is the text below without markers, with the Trust Receipt attached.`),
      L.edited ? notice("info", "This is the reviewer's edited text.") : null,
      missing > 0 ? notice("warn", `${missing} drafted claim(s) are no longer in the text word for word (edited), so they have no markers.`) : null,
      body);
  }

  function editCard(L) {
    const name = reviewer();
    const ta = el("textarea", { id: "letter-text", "aria-label": "Letter text" }, L.text);
    const msg = el("div", { "aria-live": "polite" });
    const save = el("button", { type: "button", class: "btn", disabled: !name }, "Save edit");
    save.addEventListener("click", async () => {
      clear(msg);
      try {
        await postJSON(`/cases/${enc(cid)}/review`, { action: "edit", actor: name, text: ta.value });
        await load();
      } catch (e) { msg.append(notice("error", e.message)); }
    });
    return el("details", { class: "card" }, el("summary", {}, `Edit the ${O.noun} text`),
      el("div", { style: "margin-top:0.625rem" },
        el("p", { class: "small muted" }, `Saving cancels any approval. The AI-assisted / not-legal-advice line must stay in the ${O.noun}.`),
        ta, el("div", { class: "btn-row", style: "margin-top:0.5rem" }, save),
        name ? null : el("p", { class: "small muted" }, "Set your reviewer name in ", el("a", { href: "settings.html" }, "Settings"), " to edit."), msg));
  }

  async function download(format, btn, msg) {
    clear(msg); btn.disabled = true;
    try {
      const r = await fetch(`/cases/${enc(cid)}/export?format=${format}&actor=${enc(reviewer())}`);
      if (!r.ok) {
        const b = await r.json().catch(() => ({}));
        throw new Error(b.detail || `Export failed (${r.status})`);
      }
      const blob = await r.blob();
      const cd = r.headers.get("content-disposition") || "";
      const m = /filename="?([^";]+)"?/.exec(cd);
      const a = el("a", { href: URL.createObjectURL(blob), download: m ? m[1] : `${cid}-${format}` });
      document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 5000);
      msg.append(notice("ok", "Exported; the export is recorded in the audit log."));
      const audit = await api(`/cases/${enc(cid)}/audit`);
      const L = await api(`/cases/${enc(cid)}/letter`);
      $("#audit-card").replaceWith(auditCard(audit, L));
    } catch (e) { msg.append(notice("error", e.message)); }
    finally { btn.disabled = false; }
  }

  /* The default export chosen in Settings comes first and is the primary button. */
  function exportButtons(b) {
    const pdf = ["pdf", `Download PDF (${O.noun} + Trust Receipt)`], docx = ["docx", `Download DOCX (${O.noun} + Trust Receipt)`];
    const order = App.prefs().defaultExport === "docx" ? [docx, pdf] : [pdf, docx];
    return [b(order[0][0], order[0][1], true), b(order[1][0], order[1][1]), b("receipt", "Download Trust Receipt (text)")];
  }

  function exportCard(L) {
    const name = reviewer();
    const msg = el("div", { "aria-live": "polite" });
    const blocked = (L.export_blockers || []).filter(b => !/^Approve the current text/.test(b));  // other-patient pages
    const ok = L.approved && !!name && !blocked.length;
    const b = (format, label, primary) => {
      const btn = el("button", { type: "button", class: `btn block${primary ? " primary" : ""}`, disabled: !ok }, label);
      btn.addEventListener("click", () => download(format, btn, msg));
      return btn;
    };
    return el("section", { class: "card", "aria-labelledby": "ex-h" }, el("h2", { id: "ex-h" }, "Export"),
      L.approved ? notice("ok", "Approved: the export uses exactly this text.")
                 : notice("warn", "Not approved. Export is possible only after a reviewer approves the exact current text."),
      blocked.map(x => notice("error", `Export blocked: ${x}`)),
      blocked.length ? el("a", { class: "btn block", href: caseLink(cid), style: "margin-bottom:0.5rem" }, "Resolve on the case review page") : null,
      el("div", { class: "grid", style: "gap:0.5rem" }, exportButtons(b),
        kit ? el("a", { class: "btn block", href: kit.download, download: "" }, "Download the Missing-Evidence Kit (text)") : null),
      L.approved ? null : el("a", { class: "btn block", href: caseLink(cid), style: "margin-top:0.5rem" }, "Review and approve"),
      L.approved && !name ? el("p", { class: "small muted" }, "Set your reviewer name in Settings to export.") : null,
      el("p", { class: "small muted", style: "margin-top:0.5rem" }, `Faxing, mailing or resubmitting stays with you. The ${O.noun} says it was prepared with AI assistance and is not legal advice.`),
      msg);
  }

  function sourcesCard(L) {
    return el("section", { class: "card", "aria-labelledby": "so-h" }, el("h2", { id: "so-h" }, `Sources (${L.sources.length})`),
      L.sources.length ? el("ol", { class: "sources-list" }, L.sources.map(s => el("li", { id: `src-${s.n}`, value: s.n },
        s.missing ? el("span", { style: "color:var(--red-fg)" }, `${s.pid}: never retrieved`) :
          [el("strong", {}, s.citation), ` · ${s.document || ""}`,
           /\bpp?\. \d/.test(s.citation) ? null : el("span", { class: "muted" }, ` · ${s.page_start === s.page_end ? `p. ${s.page_start}` : `pp. ${s.page_start}–${s.page_end}`}`)])))
        : el("p", { class: "muted small" }, "This document cites no sources."));
  }

  function auditCard(entries, L) {
    const short = h => (h || "").slice(0, 12);
    return el("section", { class: "card", id: "audit-card", "aria-labelledby": "au-h" }, el("h2", { id: "au-h" }, "Audit log"),
      el("p", { class: "small" }, "Current text fingerprint (SHA-256): ", el("span", { class: "mono" }, short(L.text_sha256))),
      el("div", { class: "table-wrap" }, el("table", {},
        el("thead", {}, el("tr", {}, ["When", "Action", "By", "Text fingerprint"].map(h => el("th", { scope: "col" }, h)))),
        el("tbody", {}, entries.slice().reverse().map(e => el("tr", {},
          el("td", { class: "small" }, fmtTs(e.ts)), el("td", {}, e.action,
            Object.keys(e.details || {}).length ? el("div", { class: "small muted" },
              Object.entries(e.details).map(([k, v]) => `${k}: ${Array.isArray(v) ? v.join(", ") : v}`).join(" · ")) : null),
          el("td", {}, e.actor),
          el("td", {}, el("span", { class: "mono" }, short(e.text_sha256)),
            e.text_sha256 === L.text_sha256 ? el("div", { class: "small muted" }, "= current text") : null)))))));
  }

  if (!cid) pickCase().catch(e => status.append(notice("error", e.message)));
  else load().catch(e => { clear(content); status.append(notice("error", e.message)); });
})();
