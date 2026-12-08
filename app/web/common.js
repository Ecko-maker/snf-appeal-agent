/* Shared helpers for every page: API calls, safe DOM building, reviewer name, badges. No framework.
   All text from the server is inserted with textContent (never innerHTML), so case text can't inject markup. */
"use strict";

const App = (() => {
  /* Reviewer name, title and initials come from the browser preferences (prefs.js, Settings page). */
  function reviewer() { return Prefs.load().reviewerName; }
  function setReviewer(name) { return !!Prefs.save({ reviewerName: name }); }
  function prefs() { return Prefs.load(); }
  function smooth() { return document.documentElement.dataset.motion === "reduce" ? "auto" : "smooth"; }

  async function api(path, opts = {}) {
    let r;
    try { r = await fetch(path, opts); } catch (e) { throw new Error("The server did not answer. Is uvicorn running?"); }
    const ct = r.headers.get("content-type") || "";
    const body = ct.includes("application/json") ? await r.json() : await r.text();
    if (!r.ok) {
      let msg = typeof body === "string" ? body : body && body.detail;
      if (msg && typeof msg !== "string") msg = JSON.stringify(msg);
      const err = new Error(msg || `Request failed (${r.status})`);
      err.status = r.status;
      err.kind = body && typeof body === "object" ? body.kind : undefined;  // api_key, spend_cap, identifier_check…
      throw err;
    }
    return body;
  }
  const postJSON = (path, data) => api(path, { method: "POST", headers: { "Content-Type": "application/json" },
                                               body: JSON.stringify(data) });

  /* el("div", {class: "x", onclick: fn}, "text", childNode, ...) */
  function el(tag, attrs, ...children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") node.className = v;
      else if (k.startsWith("on") && typeof v === "function") node.addEventListener(k.slice(2), v);
      else if (k === "dataset") Object.assign(node.dataset, v);
      else node.setAttribute(k, v === true ? "" : String(v));
    }
    for (const c of children.flat()) {
      if (c === null || c === undefined || c === false) continue;
      node.append(c instanceof Node ? c : document.createTextNode(String(c)));
    }
    return node;
  }
  const $ = (sel, root = document) => root.querySelector(sel);
  function clear(node, ...children) { node.replaceChildren(...children.flat().filter(Boolean)); return node; }

  function badge(status) {  // status: {key, label, tone} from the server (app/web_data.py STATUS)
    return el("span", { class: `badge tone-${status.tone}`, "data-status": status.key }, status.label);
  }
  function tag(text, tone) { return el("span", { class: `badge tone-${tone}` }, text); }
  function notice(kind, text) { return el("div", { class: `notice ${kind}`, role: kind === "error" ? "alert" : "status" }, text); }
  function param(name) { return new URLSearchParams(location.search).get(name); }
  /* Dates in the format chosen in Settings ("Nov 6, 2026" or "11/06/2026"). */
  function fmtDate(iso) { return iso ? Prefs.formatDate(iso, Prefs.load().dateFormat) : "—"; }
  function fmtTs(ts) {
    if (!ts) return "—";
    const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?(\+00:00|Z)?/.exec(ts);
    return m ? `${fmtDate(m[1])} ${m[2]}${m[3] ? " UTC" : ""}` : ts;
  }
  function due(daysLeft) {
    if (daysLeft === null || daysLeft === undefined) return "";
    if (daysLeft < 0) return `overdue ${-daysLeft} d`;
    return daysLeft === 0 ? "due today" : `${daysLeft} d left`;
  }
  function caseLink(cid, page = "review") { return `${page}.html?case=${encodeURIComponent(cid)}`; }

  /* Product name, current page in the nav, reviewer chip in the header, avatar in the sidebar. */
  function initShell() {
    document.querySelectorAll("[data-product-name]").forEach(n => { n.textContent = PRODUCT_NAME; });
    const p = Prefs.load();
    const chip = $("#reviewer-chip");
    if (chip) {
      clear(chip, p.reviewerName ? ["Reviewer: ", el("strong", {}, p.reviewerName), " · ", el("a", { href: "settings.html" }, "change")]
                                 : [el("a", { href: "settings.html" }, "Set your reviewer name")]);
    }
    const user = $("#nav-user");
    if (user) {
      const ini = Prefs.initials(p);
      clear(user, p.reviewerName
        ? [el("span", { class: "avatar", "aria-hidden": "true" }, ini || "?"),
           el("span", { class: "who" }, el("strong", {}, p.reviewerName), el("span", {}, p.reviewerTitle || "Reviewer"))]
        : [el("span", { class: "avatar", "aria-hidden": "true" }, "?"),
           el("span", { class: "who" }, el("a", { href: "settings.html" }, "Set your reviewer name"))]);
    }
    const page = document.body.dataset.page;
    document.querySelectorAll(".sidenav a[data-page]").forEach(a => {
      if (a.dataset.page === page) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
    });
  }

  async function loadSample(button, statusNode) {
    if (button) button.disabled = true;
    try {
      const r = await postJSON("/sample", { actor: reviewer() || "demo" });
      location.href = caseLink(r.case_id);
    } catch (e) {
      if (statusNode) clear(statusNode, notice("error", `Could not load the sample case: ${e.message}`));
      if (button) button.disabled = false;
    }
  }

  // common.js loads at the end of <body>, so the shell exists already: fill it now, before the first paint.
  initShell();
  return { reviewer, setReviewer, prefs, smooth, api, postJSON, el, $, clear, badge, tag, notice, param, fmtDate, fmtTs, due,
           caseLink, loadSample, initShell };
})();
