/* Case review: source viewer (GET /cases/{id}/source), claims (GET /cases/{id}/detail), Trust Receipt summary,
   defects, approval checklist, reviewer note and Approve (POST /cases/{id}/review). Claim edits replace that
   sentence in the current letter text (GET /cases/{id}) and save it with the existing edit action. */
"use strict";
(() => {
  const { el, $, clear, api, postJSON, badge, tag, notice, reviewer, caseLink, fmtDate } = App;
  const cid = App.param("case");
  const content = $("#content"), status = $("#status"), head = $("#head");
  const enc = encodeURIComponent;
  let detail = null, letterText = "", selected = null;

  const hasPage = c => /\bpp?\. \d/.test(c || "");  // notes and memo citations already carry their page
  const RESULT = { verified: ["Verified", "green"], flagged: ["Flagged by verifier", "amber"], not_checked: ["Not checked", "neutral"] };

  async function pickCase() {
    clear(head, el("div", { class: "page-head" }, el("div", {}, el("h1", {}, "Case review"),
      el("p", { class: "disclaimer" }, "Pick a case from the triage queue."))));
    const d = await api("/dashboard");
    const drafted = d.queue.filter(r => !["uploaded", "running", "error"].includes(r.status.key));
    clear(content, el("section", { class: "card" }, drafted.length
      ? el("ul", {}, drafted.map(r => el("li", {}, el("a", { href: caseLink(r.case_id) }, r.case_id), ` · ${r.plan || "plan not read"} · `, badge(r.status))))
      : el("div", { class: "empty" }, el("p", {}, "No drafted cases to review."),
           el("div", { class: "btn-row" }, el("a", { class: "btn primary", href: "new.html" }, "+ New appeal")))));
  }

  async function load() {
    detail = await api(`/cases/${enc(cid)}/detail`);
    if (!detail.drafted) {
      clear(head, el("h1", {}, cid));
      clear(content, el("section", { class: "card" }, el("p", {}, "This case has no draft yet."),
        el("a", { class: "btn primary", href: `new.html?case=${enc(cid)}` }, "Go to drafting")));
      return;
    }
    letterText = (await api(`/cases/${enc(cid)}`)).text;
    renderHead();
    renderBody();
    const fromHash = parseInt((location.hash.match(/^#claim-(\d+)$/) || [])[1], 10);
    const first = fromHash || (detail.claims.find(c => c.result !== "verified") || detail.claims.find(c => c.passage_ids.length) || {}).n;
    if (first) select(first, false);
  }

  function renderHead() {
    const d = detail;
    clear(head, el("div", { class: "page-head" },
      el("div", {},
        el("h1", {}, d.subject || cid),
        el("div", { class: "btn-row" }, el("span", { class: "mono small" }, cid), el("span", { class: "badge tone-amber" }, "SYNTHETIC"),
          badge(d.status), d.urgent ? tag("Expedited (72 h) requested", "red") : null,
          el("span", { class: "small muted" }, d.document_type.replace(/_/g, " ")),
          d.meta.sample ? el("span", { class: "small muted" }, `sample from ${d.meta.sample}, stored draft (no model call)`) : null)),
      el("div", { class: "btn-row" },
        el("a", { class: "btn", href: `/cases/${enc(cid)}/receipt`, target: "_blank", rel: "noopener" }, "Trust Receipt (text)"),
        el("a", { class: "btn primary", href: caseLink(cid, "letter") }, `Open ${noun()}`))),
      runInfo());
  }

  const noun = () => (detail.outcome || {}).noun || "letter";

  /* How long the run took, what it cost, and how many redrafts the verifier asked for. */
  function runInfo() {
    const m = detail.meta;
    if (m.sample) return null;
    const bits = [];
    if (m.seconds != null) bits.push(`Drafted in ${Math.round(m.seconds)} s`);
    if (m.cost_usd != null) bits.push(`model cost $${Number(m.cost_usd).toFixed(3)}`);
    bits.push(`${detail.rounds} redraft${detail.rounds === 1 ? "" : "s"} after verification`);
    return el("p", { class: "small muted", style: "margin:-0.5rem 0 1rem" }, bits.join(" · "));
  }

  /* The three outcomes: an appeal letter, an evidence gap report (no letter; Missing-Evidence Kit), or a
     resubmission note (no letter; the paperwork fix). */
  function outcomeCard() {
    const d = detail, o = d.outcome;
    if (!o || d.document_type === "appeal_letter") return null;
    const parts = [el("h2", { id: "oc-h" }, `${o.title}: no appeal letter`), el("p", {}, o.summary)];
    if (d.document_type === "gap_report") {
      parts.push(d.gaps.length
        ? el("div", {}, el("h3", {}, "What is missing"), el("ul", { class: "kit-list" }, d.gaps.map(g => el("li", {}, g.replace(/^evidence missing:\s*/i, "")))))
        : notice("warn", "The report states no \"evidence missing\" item. Read it before acting."));
      const k = d.evidence_kit;
      if (k) {
        parts.push(el("h3", {}, "Missing-Evidence Kit"),
          el("p", { class: "small muted" }, "Built from the record only (no model call): what to request, and a physician support letter template with blanks for the physician's own clinical statements."),
          el("ol", { class: "kit-list", "aria-label": "Documents to request" }, k.checklist.map(c => el("li", {}, c))),
          el("details", {}, el("summary", {}, "Physician support letter template (for physician review and signature)"),
            el("div", { class: "doc-text", tabindex: "0", "aria-label": "Physician support letter template" }, k.physician_letter)),
          el("div", { class: "btn-row", style: "margin-top:0.75rem" },
            el("a", { class: "btn", href: k.download, download: "" }, "Download the kit (text)")));
      } else {
        parts.push(notice("warn", "No Missing-Evidence Kit was stored for this case."));
      }
    } else if (d.document_type === "resubmit_note") {
      parts.push(el("h3", {}, "What to fix and resubmit"),
        el("p", { class: "small muted" }, "Each statement below cites the denial (what is wrong) or the record (the correct value). Check them in the Source panel before resubmitting."),
        el("ul", { class: "kit-list" }, d.claims.filter(c => c.passage_ids.length).map(c => el("li", {}, c.text))),
        el("details", {}, el("summary", {}, "Full resubmission note"), el("div", { class: "doc-text", tabindex: "0", "aria-label": "Resubmission note" }, letterText)));
    }
    return el("section", { class: `card outcome ${d.document_type}`, "aria-labelledby": "oc-h", style: "margin-bottom:1rem" }, parts);
  }

  function factsBox() {
    const f = detail.facts;
    return el("details", { class: "card", style: "margin-bottom:1rem", open: App.param("fresh") === "1" },
      el("summary", {}, `Extracted facts (${f.facts.length}), read from the denial letter`),
      el("div", { style: "margin-top:0.75rem" },
        f.warnings.map(w => notice("warn", `Check this: ${w}`)),
        el("div", { class: "kv" }, f.facts.map(x => el("div", {}, el("div", { class: "k" }, x.label), el("div", { class: "v" }, x.value),
          el("div", { class: "src" }, x.page ? `Letter p. ${x.page}: “${x.quote}”` : "no source line recorded"))))));
  }

  function renderBody() {
    const d = detail;
    const left = el("section", { class: "card panel left", "aria-labelledby": "src-h" },
      el("h2", { id: "src-h" }, "Source"), el("div", { id: "source", "aria-live": "polite" },
        el("p", { class: "muted" }, "Select a claim to see the passage it cites.")));
    const center = el("section", { class: "card panel center", "aria-labelledby": "claims-h" },
      el("h2", { id: "claims-h" }, "Claims"),
      el("p", { class: "small muted" }, "Each claim is one sentence the AI drafted. Select it to see the passage it cites, highlighted, in the Source panel."),
      d.edited ? notice("info", "The letter was edited after drafting. These claims are from the verified draft; check that edits did not change what a claim says.") : null,
      claimsList());
    const right = el("div", { class: "panel right" }, receiptCard(), defectsCard(), approvalCard());
    clear(content, quarantineCard(), outcomeCard(), factsBox(), el("div", { class: "review-grid" }, left, center, right), scorecardCard());
  }

  /* ------------------------------------------------------------ other-patient pages (hard block) */
  /* Pages of the clinical notes whose identifiers belong to another patient were excluded before drafting. The
     reviewer can read them here but never cite them; export stays blocked until each page is resolved. */
  function quarantineCard() {
    const q = detail.quarantine;
    if (!q || !q.pages || !q.pages.length) return null;
    const name = reviewer();
    const msg = el("div", { "aria-live": "polite" });
    const pageBox = p => {
      const parts = [el("h3", {}, `Clinical notes page ${p.page}`),
        el("ul", { class: "small" }, p.reasons.map(r => el("li", {}, r))),
        el("details", {}, el("summary", { class: "small" }, `View page ${p.page} (excluded: it cannot be cited)`),
          el("div", { class: "doc-text", tabindex: "0", "aria-label": `Quarantined page ${p.page}` }, p.text || "(no text was read from this page)"))];
      if (p.resolution) {
        parts.push(notice("ok", `Resolved: ${p.resolution.label}, by ${p.resolution.actor} (${App.fmtTs(p.resolution.ts)})${p.resolution.note ? ` · ${p.resolution.note}` : ""}. Recorded in the audit log.`));
      } else {
        const note = el("textarea", { id: `q-note-${p.page}`, "aria-label": `Note for page ${p.page} (optional)`, placeholder: "Optional: what you did (e.g. privacy report number)" });
        const btn = (choice, primary) => {
          const b = el("button", { type: "button", class: `btn small${primary ? " primary" : ""}`, disabled: !name }, q.choices[choice]);
          b.addEventListener("click", async () => {
            clear(msg); b.disabled = true;
            try {
              await postJSON(`/cases/${enc(cid)}/quarantine/${p.page}`, { resolution: choice, actor: name, note: note.value });
              detail = await api(`/cases/${enc(cid)}/detail`);
              $("#quarantine-card").replaceWith(quarantineCard() || el("div"));
              const right = document.querySelector(".panel.right");
              if (right) clear(right, receiptCard(), defectsCard(), approvalCard());
            } catch (e) { msg.append(notice("error", e.message)); b.disabled = false; }
          });
          return b;
        };
        parts.push(el("div", { class: "field", style: "margin-top:0.5rem" }, note),
          el("div", { class: "btn-row", style: "margin-top:0.375rem" }, btn("removed_from_record", true), btn("belongs_to_patient")),
          name ? null : el("p", { class: "small muted" }, "Set your reviewer name in ", el("a", { href: "settings.html" }, "Settings"), " to resolve this page."));
      }
      return el("div", { class: "defect" }, parts);
    };
    return el("section", { class: "card", id: "quarantine-card", "aria-labelledby": "q-h", style: "margin-bottom:1rem" },
      el("h2", { id: "q-h" }, "Pages from another patient"),
      notice("error", q.banner),
      q.unresolved.length
        ? el("p", { class: "small" }, `Export is blocked until every page below is resolved (${q.unresolved.length} open). Your choice and your name go to the audit log.`)
        : el("p", { class: "small" }, "Every page is resolved. The pages stay out of this draft either way."),
      q.blockers.filter(b => /identifier from a quarantined page/.test(b)).map(b => notice("error", b)),
      q.pages.map(pageBox), msg);
  }

  function claimsList() {
    const groups = [];
    for (const c of detail.claims) {
      if (!groups.length || groups[groups.length - 1].p !== c.paragraph) groups.push({ p: c.paragraph, role: c.role, items: [] });
      groups[groups.length - 1].items.push(c);
    }
    return el("div", { id: "claims" }, groups.map(g => el("div", { class: "para" },
      el("div", { class: "para-head" }, `Paragraph ${g.p} · ${g.role.replace(/_/g, " ")}`),
      g.items.map(c => el("div", { id: `claim-wrap-${c.n}` },
        el("button", { type: "button", class: `claim r-${c.result}`, id: `claim-${c.n}`, "aria-pressed": "false",
                       onclick: () => select(c.n, true) },
          el("span", { class: "ai-tag" }, "AI-drafted"), " ", c.text,
          el("span", { class: "meta" }, tag(RESULT[c.result][0], RESULT[c.result][1]),
            el("span", {}, `Claim ${c.n}`),
            c.passage_ids.length ? c.sources.map(s => el("span", { class: "cite" }, s)) : el("span", {}, "no source cited")),
          c.result === "flagged" && c.reasons.length ? el("span", { class: "meta", style: "color:var(--amber-fg)" }, `Verifier: ${c.reasons.join("; ")}`) : null),
        el("div", { class: "claim-slot" }))))));
  }

  function select(n, focusSource) {
    selected = n;
    document.querySelectorAll(".claim").forEach(b => b.setAttribute("aria-pressed", b.id === `claim-${n}` ? "true" : "false"));
    document.querySelectorAll(".claim-slot").forEach(s => clear(s));
    const c = detail.claims[n - 1];
    if (!c) return;
    history.replaceState(null, "", `#claim-${n}`);
    const slot = $(`#claim-wrap-${n} .claim-slot`);
    if (slot) slot.append(claimActions(c));
    showSources(c);
    if (focusSource && window.matchMedia("(max-width: 900px)").matches) $("#source").scrollIntoView({ behavior: App.smooth() });
  }

  /* ------------------------------------------------------------ source viewer */
  function showSources(c) {
    const box = $("#source");
    if (!c.passage_ids.length) { clear(box, el("p", { class: "muted" }, `Claim ${c.n} cites no source (opening, request or closing).`)); return; }
    const view = el("div", {});
    const tabs = el("div", { class: "source-tabs", role: "group", "aria-label": "Passages this claim cites" },
      c.passage_ids.map((pid, i) => el("button", { type: "button", class: "btn small", "aria-pressed": i === 0 ? "true" : "false",
        onclick: e => { tabs.querySelectorAll("button").forEach(b => b.setAttribute("aria-pressed", "false"));
                        e.currentTarget.setAttribute("aria-pressed", "true"); loadPassage(view, pid, c.n); } }, c.sources[i] || pid)));
    clear(box, el("p", { class: "small muted" }, `Claim ${c.n} cites ${c.passage_ids.length} passage${c.passage_ids.length > 1 ? "s" : ""}.`),
          c.passage_ids.length > 1 ? tabs : null, view);
    loadPassage(view, c.passage_ids[0], c.n);
  }

  function highlighted(text, spans) {
    const sorted = spans.map(s => [s[0], s[1]]).sort((a, b) => a[0] - b[0]);
    const merged = [];
    for (const s of sorted) {
      if (merged.length && s[0] <= merged[merged.length - 1][1]) merged[merged.length - 1][1] = Math.max(merged[merged.length - 1][1], s[1]);
      else merged.push(s);
    }
    const out = [];
    let at = 0;
    for (const [a, b] of merged) {
      if (a > at) out.push(text.slice(at, a));
      out.push(el("mark", {}, text.slice(a, b)));
      at = b;
    }
    out.push(text.slice(at));
    return out;
  }

  async function loadPassage(view, pid, n) {
    clear(view, el("p", { class: "loading" }, "Loading the passage…"));
    try {
      const s = await api(`/cases/${enc(cid)}/source?pid=${enc(pid)}&claim=${n}`);
      const pages = hasPage(s.citation) ? "" : s.page_start === s.page_end ? ` · p. ${s.page_start}` : ` · pp. ${s.page_start}–${s.page_end}`;
      clear(view,
        el("h3", {}, s.document),
        el("p", { class: "small" }, el("strong", {}, s.citation), pages,
          s.kind === "kb" && s.url ? [" · ", el("a", { href: s.url, target: "_blank", rel: "noopener" }, "official source")] : null,
          s.kind === "kb" && s.downloaded_on ? el("span", { class: "muted" }, ` · downloaded ${s.downloaded_on}`) : null),
        el("p", { class: "small muted" }, s.kind === "kb"
          ? "Knowledge-base passage, verbatim. Highlighted: the words the claim quotes, or the whole cited passage."
          : "The case's own document, verbatim. Highlighted: the words the claim quotes, or the cited passage."),
        s.pages.map(p => el("div", {}, s.pages.length > 1 || s.kind !== "kb" ? el("div", { class: "small muted", style: "margin:0.5rem 0 0.25rem" }, `Page ${p.page}`) : null,
          el("div", { class: "source-text", tabindex: "0", "aria-label": `${s.document}, page ${p.page}` },
            highlighted(p.text, p.highlights)),
          p.highlights.length ? null : el("p", { class: "small muted" }, "The cited words weren't found on this page word for word; read the page."))));
      const m = view.querySelector("mark");  // scroll inside the source box only, never the page
      if (m) { const box = m.closest(".source-text"); box.scrollTop = Math.max(0, m.offsetTop - 60); }
    } catch (e) {
      clear(view, notice("error", e.status === 404 ? `This passage (${pid}) was never retrieved. The claim needs review.` : e.message));
    }
  }

  /* ------------------------------------------------------------ actions on the selected claim */
  function claimActions(c) {
    const name = reviewer();
    const at = letterText.indexOf(c.text);
    const box = el("div", { class: "claim-actions" });
    const msg = el("div", { "aria-live": "polite" });
    const parts = [];
    if (c.result === "flagged") {
      parts.push(el("p", { class: "small" }, el("strong", {}, "Verifier: "), c.reasons.join("; ") || "flagged"),
                 el("p", { class: "small muted" }, "The verifier gives no suggested rewording. Edit the sentence yourself, or flag it."));
    }
    if (at >= 0) {
      const ta = el("textarea", { id: `edit-${c.n}`, "aria-label": `Text of claim ${c.n}` }, c.text);
      const save = el("button", { type: "button", class: "btn small", disabled: !name }, "Save edited sentence");
      save.addEventListener("click", async () => {
        clear(msg);
        const text = letterText.slice(0, at) + ta.value + letterText.slice(at + c.text.length);
        try {
          await postJSON(`/cases/${enc(cid)}/review`, { action: "edit", actor: name, text, note: `edited claim ${c.n}`, claim: c.n });
          letterText = text;
          msg.append(notice("ok", "Saved to the letter. Any approval is cancelled; approve the new text again."));
          await refresh();
        } catch (e) { msg.append(notice("error", e.message)); }
      });
      parts.push(el("details", {}, el("summary", { class: "small" }, "Edit this sentence"),
        el("div", { style: "margin-top:0.5rem" }, ta, el("div", { class: "btn-row", style: "margin-top:0.375rem" }, save))));
    } else {
      parts.push(el("p", { class: "small muted" }, "This sentence isn't in the current letter word for word (the letter was edited). Edit it on the ",
        el("a", { href: caseLink(cid, "letter") }, "Letter page"), "."));
    }
    const note = el("textarea", { id: `flag-${c.n}`, "aria-label": `What is wrong with claim ${c.n}`, placeholder: "What is wrong with this claim?" });
    const flag = el("button", { type: "button", class: "btn small danger", disabled: !name }, "Flag this claim");
    flag.addEventListener("click", async () => {
      clear(msg);
      try {
        await postJSON(`/cases/${enc(cid)}/review`, { action: "flag", actor: name, note: note.value, claim: c.n });
        msg.append(notice("ok", `Claim ${c.n} flagged in the audit log.`));
        await refresh();
      } catch (e) { msg.append(notice("error", e.message)); }
    });
    parts.push(el("details", {}, el("summary", { class: "small" }, "Flag this claim"),
      el("div", { style: "margin-top:0.5rem" }, note, el("div", { class: "btn-row", style: "margin-top:0.375rem" }, flag))));
    if (!name) parts.push(el("p", { class: "small muted" }, "Set your reviewer name in ", el("a", { href: "settings.html" }, "Settings"), " to edit or flag."));
    return clear(box, parts, msg);
  }

  async function refresh() {
    detail = await api(`/cases/${enc(cid)}/detail`);
    renderHead();
    const right = document.querySelector(".panel.right");
    if (right) clear(right, receiptCard(), defectsCard(), approvalCard());
  }

  /* ------------------------------------------------------------ right panel */
  function receiptCard() {
    const r = detail.receipt;
    return el("section", { class: "card", "aria-labelledby": "rc-h" }, el("h2", { id: "rc-h" }, "Trust Receipt summary"),
      el("ul", { class: "checklist" },
        el("li", {}, el("span", { class: "mark" }, String(r.claims)), `claims in the ${noun()}`),
        el("li", { class: "yes" }, el("span", { class: "mark" }, String(r.verified)), "verified against their source"),
        el("li", { class: r.flagged ? "no" : "" }, el("span", { class: "mark" }, String(r.flagged)), "flagged by the verifier"),
        el("li", { class: r.not_checked ? "no" : "" }, el("span", { class: "mark" }, String(r.not_checked)), "not checked"),
        el("li", {}, el("span", { class: "mark" }, String(r.sources)), "source passages cited"),
        el("li", {}, el("span", { class: "mark" }, String(r.rounds)), `redraft round${r.rounds === 1 ? "" : "s"} after verification`)),
      detail.conflicts.length ? notice("warn", `Conflicts in the record: ${detail.conflicts.join("; ")}`) : null,
      el("p", { class: "small muted", style: "margin-top:0.5rem" }, "The full receipt (every claim, its source and page, the verifier's result) is attached to every export."));
  }

  function defectsCard() {
    const ds = detail.defects;
    const label = src => { const m = /^(letter|notes):(\d+)/.exec(src || ""); return m ? `${m[1] === "letter" ? "Denial letter" : "Clinical notes"}, passage ${m[2]}` : src; };
    return el("section", { class: "card", "aria-labelledby": "df-h" }, el("h2", { id: "df-h" }, `Defects found (${ds.length})`),
      ds.length ? ds.map(d => el("div", { class: "defect" }, el("strong", {}, d.description),
          d.evidence.map(e => el("blockquote", {}, `“${e.quote}” (${label(e.source)})`)),
          el("div", { class: "small muted" }, "Cites: ", d.rules.map(r => r.citation + (r.page_start && !hasPage(r.citation) ? `, p. ${r.page_start}` : "")).join("; "))))
        : el("p", { class: "muted small" }, "The Defect Scanner found no procedural defects in the plan's notice."));
  }

  function approvalCard() {
    const d = detail, name = reviewer(), r = d.receipt;
    const allChecked = r.flagged === 0 && r.not_checked === 0 && r.missing_passages === 0;
    const item = (ok, text) => el("li", { class: ok ? "yes" : "no" }, el("span", { class: "mark", "aria-hidden": "true" }, ok ? "✓" : "!"),
                                  el("span", {}, el("span", { class: "sr-only" }, ok ? "Done: " : "Check: "), text));
    const q = d.quarantine || { pages: [], unresolved: [] };
    const list = el("ul", { class: "checklist" },
      item(!!name, name ? `Reviewer: ${name}` : "Set your reviewer name in Settings (required)"),
      q.pages.length ? item(q.unresolved.length === 0, q.unresolved.length
        ? `${q.unresolved.length} page(s) from another patient not resolved (export blocked)`
        : `${q.pages.length} page(s) from another patient excluded and resolved`) : null,
      item(allChecked, allChecked ? "Every claim verified against its source" : `${r.flagged + r.not_checked} claim(s) need your review`),
      item(d.gaps.length === 0, d.gaps.length ? `${d.gaps.length} evidence gap(s) stated as "evidence missing"` : "No evidence gaps"),
      item(d.open_reviewer_flags.length === 0, d.open_reviewer_flags.length ? `${d.open_reviewer_flags.length} reviewer flag(s) since the last approval` : "No open reviewer flags"),
      item(d.facts.warnings.length === 0, d.facts.warnings.length ? `${d.facts.warnings.length} extraction warning(s) to check` : "No extraction warnings"),
      item(d.has_disclaimer, d.has_disclaimer ? "AI-assisted / not-legal-advice line present" : "AI-assisted / not-legal-advice line missing"));
    const gaps = d.gaps.length ? el("details", {}, el("summary", { class: "small" }, "Evidence gaps"), el("ul", { class: "small" }, d.gaps.map(g => el("li", {}, g)))) : null;
    const flags = d.open_reviewer_flags.length ? el("ul", { class: "small" }, d.open_reviewer_flags.map(f =>
      el("li", {}, `${f.actor}: ${f.note || ""}${f.claim ? ` (claim ${f.claim})` : ""}`))) : null;
    const note = el("textarea", { id: "approve-note", placeholder: "Optional: what you checked, or anything for the audit log" });
    const flagNote = el("textarea", { id: "flag-note", placeholder: "What is wrong? (a fact, the outcome, anything)" });
    const flagBtn = el("button", { type: "button", class: "btn danger", disabled: !name }, `Flag a problem with the ${noun()}`);
    flagBtn.addEventListener("click", async () => {
      clear(msg);
      if (!flagNote.value.trim()) { msg.append(notice("error", "Say what is wrong before flagging.")); return; }
      try {
        await postJSON(`/cases/${enc(cid)}/review`, { action: "flag", actor: name, note: flagNote.value });
        await refresh();
        $("#ap-msg").append(notice("ok", "Flag recorded in the audit log. Any approval is cancelled."));
      } catch (e) { msg.append(notice("error", e.message)); }
    });
    const msg = el("div", { "aria-live": "polite", id: "ap-msg" });
    const btn = el("button", { type: "button", class: "btn primary block", disabled: !name || d.approved }, d.approved ? "Approved" : "Approve this text");
    btn.addEventListener("click", async () => {
      clear(msg); btn.disabled = true;
      try {
        await postJSON(`/cases/${enc(cid)}/review`, { action: "approve", actor: name, note: note.value });
        await refresh();
      } catch (e) { msg.append(notice("error", e.message)); btn.disabled = false; }
    });
    return el("section", { class: "card", "aria-labelledby": "ap-h" }, el("h2", { id: "ap-h" }, "Approval"),
      list, gaps, flags,
      el("div", { class: "field", style: "margin-top:0.75rem" }, el("label", { for: "approve-note" }, "Reviewer note"), note),
      el("div", { style: "margin-top:0.625rem" }, btn),
      d.approved ? notice("ok", "Approved: exports use exactly this text. Any edit or flag cancels the approval.") : null,
      el("p", { class: "small muted", style: "margin-top:0.5rem" }, "The app's approval rule: a named reviewer approves the exact current text; export is only possible after that. The checklist is for your judgement and does not block approval."),
      d.approved ? el("a", { class: "btn block", href: caseLink(cid, "letter"), style: "margin-top:0.5rem" }, "Go to export") : null,
      el("details", { style: "margin-top:0.75rem" }, el("summary", { class: "small" }, `Flag a problem with the whole ${noun()}`),
        el("div", { class: "field", style: "margin-top:0.5rem" }, el("label", { for: "flag-note" }, "What is wrong"), flagNote),
        el("div", { class: "btn-row", style: "margin-top:0.375rem" }, flagBtn)),
      msg);
  }

  /* ------------------------------------------------------------ Plan Scorecard (GET /plan-metrics) */
  function scorecardCard() {
    const box = el("div", { style: "margin-top:0.75rem" }, el("p", { class: "loading" }, "Loading…"));
    const card = el("details", { class: "card", style: "margin-top:1rem", id: "scorecard" },
      el("summary", {}, "Plan Scorecard: the plan's published prior-authorization metrics"), box);
    let loaded = false;
    card.addEventListener("toggle", () => { if (card.open && !loaded) { loaded = true; fillScorecard(box); } });
    return card;
  }

  async function fillScorecard(box) {
    try {
      const s = await api("/plan-metrics");
      if (!s.contracts.length) {
        clear(box, notice("info", "No plan metrics yet. They are built from the insurers' published PDFs in data/kb/ (sources.json entries with \"use\": \"scorecard\") by: python scripts/build_plan_metrics.py"));
        return;
      }
      const plan = ((detail.facts.facts.find(f => f.field === "plan") || {}).value || "").toLowerCase();
      const guess = s.insurers.find(i => plan.includes(i.toLowerCase())) || s.insurers[0];
      const ins = el("select", { id: "sc-insurer" }, s.insurers.map(i => el("option", { value: i, selected: i === guess }, i)));
      const con = el("select", { id: "sc-contract" });
      const out = el("div", { "aria-live": "polite" });
      const show = () => {
        const c = s.contracts.find(x => x.insurer === ins.value && x.contract === con.value);
        if (!c) { clear(out); return; }
        const cols = c.rows.length ? Object.keys(c.rows[0]) : [];
        const where = c.pages.length === 0 ? "" : c.pages.length === 1 ? `, p. ${c.pages[0]}` : `, pp. ${c.pages[0]}–${c.pages[c.pages.length - 1]}`;
        clear(out,
          el("p", {}, el("strong", {}, `${c.insurer} ${c.contract}`), `, reporting period ${c.period || "not stated"}`),
          el("div", { class: "table-wrap" }, el("table", { class: "score" },
            el("thead", {}, el("tr", {}, cols.map(k => el("th", { scope: "col" }, k)))),
            el("tbody", {}, c.rows.map(r => el("tr", {}, cols.map(k => el("td", {}, r[k] || "—"))))))),
          c.approved_after_appeal_labels.length ? el("p", { class: "small muted" }, `"Approved after appeal" is published by ${c.insurer} as: ${c.approved_after_appeal_labels.join("; ")}.`) : null,
          el("p", { class: "small muted" }, `Source: ${c.source.title || "insurer report"}${where}. `,
            c.source.url ? el("a", { href: c.source.url, target: "_blank", rel: "noopener" }, "official source") : null,
            ` (downloaded ${c.source.downloaded_on || "?"}${c.source.stale ? "; over 12 months old, check for a newer report" : ""}).`));
      };
      const fillContracts = () => {
        clear(con, s.contracts.filter(c => c.insurer === ins.value).map(c => el("option", { value: c.contract }, c.contract)));
        show();
      };
      ins.addEventListener("change", fillContracts);
      con.addEventListener("change", show);
      clear(box, notice("warn", s.caveat),
        el("div", { class: "row-2", style: "margin-top:0.75rem" },
          el("div", { class: "field" }, el("label", { for: "sc-insurer" }, "Insurer"), ins),
          el("div", { class: "field" }, el("label", { for: "sc-contract" }, "MA contract (H or R + 4 digits)"), con)),
        out);
      fillContracts();
    } catch (e) { clear(box, notice("error", e.message)); }
  }

  if (!cid) pickCase().catch(e => status.append(notice("error", e.message)));
  else load().catch(e => { clear(content); status.append(notice("error", e.message)); });
})();
