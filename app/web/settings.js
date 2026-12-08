/* Settings: appearance, reviewer and workspace preferences (this browser only, via prefs.js), the fixed safeguards,
   About (GET /about) and Reset. Every change is saved and applied at once. */
"use strict";
(() => {
  const { el, $, clear, api, notice, fmtDate } = App;
  const form = $("#settings-form"), status = $("#status");

  function fill(p) {
    for (const k of ["theme", "fontSize", "density", "dateFormat", "defaultExport"]) {
      form.querySelectorAll(`input[name="${k}"]`).forEach(r => { r.checked = r.value === p[k]; });
    }
    $("#reduceMotion").checked = p.reduceMotion;
    $("#reviewerName").value = p.reviewerName;
    $("#reviewerTitle").value = p.reviewerTitle;
    $("#reviewerInitials").value = p.reviewerInitials;
    $("#deadlineDays").value = String(p.deadlineDays);
    preview(p);
  }

  function preview(p) {
    const ini = Prefs.initials(p);
    clear($("#avatar-preview"), el("div", { class: "nav-user preview" },
      el("span", { class: "avatar", "aria-hidden": "true" }, ini || "?"),
      el("span", { class: "who" }, el("strong", {}, p.reviewerName || "No name set"), el("span", {}, p.reviewerTitle || "Reviewer"))));
  }

  function read() {
    const v = name => { const r = form.querySelector(`input[name="${name}"]:checked`); return r ? r.value : undefined; };
    return { theme: v("theme"), fontSize: v("fontSize"), density: v("density"), dateFormat: v("dateFormat"),
             defaultExport: v("defaultExport"), reduceMotion: $("#reduceMotion").checked,
             reviewerName: $("#reviewerName").value, reviewerTitle: $("#reviewerTitle").value,
             reviewerInitials: $("#reviewerInitials").value, deadlineDays: $("#deadlineDays").value };
  }

  function save() {
    clear(status);
    const changes = read();
    const days = Number(changes.deadlineDays);
    const daysOk = /^\d+$/.test(String(changes.deadlineDays).trim()) && days >= Prefs.DEADLINE_MIN && days <= Prefs.DEADLINE_MAX;
    $("#deadlineDays").setAttribute("aria-invalid", daysOk ? "false" : "true");
    if (!daysOk) delete changes.deadlineDays;  // keep the saved window; say why below
    const saved = Prefs.save(changes);
    const p = saved || Prefs.sanitize(Object.assign(Prefs.load(), changes));
    Prefs.apply(p);
    App.initShell();
    preview(p);
    if (!daysOk) status.append(notice("error", `The deadline window must be a whole number from ${Prefs.DEADLINE_MIN} to ${Prefs.DEADLINE_MAX}. Kept ${Prefs.load().deadlineDays} days.`));
    else if (!saved) status.append(notice("error", "This browser blocks local storage, so settings apply to this page only and are lost when you leave it."));
    else status.append(notice("ok", "Saved in this browser."));
  }

  form.addEventListener("change", save);
  form.addEventListener("submit", e => { e.preventDefault(); save(); });

  /* Reset, with a confirm dialog (native <dialog>: focus moves into it, Escape cancels). */
  const dialog = $("#reset-dialog");
  $("#reset-btn").addEventListener("click", () => {
    if (typeof dialog.showModal === "function") { dialog.showModal(); $("#reset-cancel").focus(); }
    else if (window.confirm("Reset all preferences to their defaults?")) doReset();
  });
  $("#reset-cancel").addEventListener("click", () => { dialog.close(); $("#reset-btn").focus(); });
  $("#reset-confirm").addEventListener("click", () => { dialog.close(); doReset(); $("#reset-btn").focus(); });
  function doReset() {
    const p = Prefs.reset();
    Prefs.apply(p);
    App.initShell();
    fill(p);
    clear(status, notice("ok", "Preferences reset to their defaults."));
  }

  /* About: version, model names and knowledge-base facts from the server (config and data/kb/sources.json). */
  function row(k, ...v) { return el("div", {}, el("div", { class: "k" }, k), el("div", { class: "v" }, ...v)); }
  api("/about").then(a => {
    const model = m => m ? el("span", { class: "mono" }, m) : el("span", { class: "muted" }, "not set in .env");
    const kb = a.kb;
    clear($("#about"), el("div", { class: "kv" },
      row("Version", a.version),
      row("Fast model (extract, classify, verify)", model(a.fast_model)),
      row("Drafting model", model(a.strong_model)),
      row("Knowledge-base sources", `${kb.sources}`, el("div", { class: "small muted" },
        `${kb.cited} cited in letters, ${kb.scorecard} Plan Scorecard only`)),
      row("Oldest download", kb.oldest_download ? fmtDate(kb.oldest_download) : "—",
        kb.oldest_title ? el("div", { class: "small muted" }, kb.oldest_title) : null),
      row("Evaluation report", a.eval_report
        ? el("a", { href: a.eval_report, target: "_blank", rel: "noopener" }, "evals/REPORT.md",
             el("span", { class: "sr-only" }, " (opens in a new tab)"))
        : el("span", { class: "muted" }, "not found"))));
  }).catch(e => clear($("#about"), notice("error", e.message)));

  fill(Prefs.load());
})();
