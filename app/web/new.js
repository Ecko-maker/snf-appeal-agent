/* New appeal: upload both documents (POST /cases, which runs the synthetic and identifier checks), then "Draft and
   verify" starts the real pipeline as a background job (POST /cases/{id}/jobs). The page polls GET /jobs/{job_id}
   and shows each step as it finishes, then opens the case review page.
   ?case=<id> resumes a case (an upload not drafted yet, a failed run, or a run in progress); &job=<id> its job. */
"use strict";
(() => {
  const { el, $, clear, api, notice, reviewer, caseLink, loadSample } = App;
  const form = $("#upload-form"), status = $("#status");
  const enc = encodeURIComponent;
  const POLL_MS = 1000;
  let caseId = App.param("case");

  /* What the reviewer should do about each kind of failure (the message itself comes from the server). */
  const HINT = {
    api_key: "Add ANTHROPIC_API_KEY to .env and restart the server (uvicorn), then try again.",
    spend_cap: "No model call was made. The project owner decides whether to raise the cap.",
    ocr: "Upload a clearer scan, or a PDF with a text layer, as a new appeal.",
    identifier_check: "Only synthetic test documents are accepted. Use documents marked SYNTHETIC.",
    synthetic: "Tick the box to confirm the documents are synthetic test data.",
    network: "Check the internet connection, then try again.",
    model_busy: "Wait a minute, then try again.",
  };
  const failure = (e, prefix) => el("div", {}, notice("error", `${prefix || ""}${e.message}`),
    HINT[e.kind] ? el("p", { class: "small muted" }, HINT[e.kind]) : null);

  $("#load-sample").addEventListener("click", e => loadSample(e.currentTarget, status));
  for (const id of ["denial_letter", "clinical_notes"]) {
    $(`#${id}`).addEventListener("change", e => {
      const f = e.target.files[0];
      $(`#${id}-name`).textContent = f ? `${f.name} (${Math.max(1, Math.round(f.size / 1024))} KB)` : "";
    });
  }

  form.addEventListener("submit", async e => {
    e.preventDefault();
    clear(status);
    const letter = $("#denial_letter").files[0], notes = $("#clinical_notes").files[0];
    if (!letter || !notes) { status.append(notice("error", "Add both files: the denial letter and the clinical notes.")); return; }
    if (!$("#synthetic_only").checked) {
      status.append(failure({ message: "Confirm that these are synthetic test documents.", kind: "synthetic" })); return;
    }
    const fd = new FormData();
    fd.append("denial_letter", letter);
    fd.append("clinical_notes", notes);
    fd.append("synthetic_only", "true");
    fd.append("actor", reviewer() || "uploader");
    const btn = $("#upload-btn");
    btn.disabled = true; btn.textContent = "Uploading…";
    try {
      const r = await api("/cases", { method: "POST", body: fd });
      caseId = r.case_id;
      history.replaceState(null, "", `new.html?case=${enc(caseId)}`);
      form.hidden = true;
      await start();
    } catch (err) {
      status.append(failure(err, "Upload refused. "));
    } finally {
      btn.disabled = false; btn.textContent = "Draft and verify";
    }
  });

  /* ------------------------------------------------------------ the run card */
  function runCard() {
    $("#run-card").hidden = false;
    return $("#run-body");
  }

  function stepsList(steps) {
    const mark = { done: "✓", running: "…", failed: "!", waiting: "" };
    const said = { done: "done", running: "in progress", failed: "failed", waiting: "waiting" };
    return el("ol", { class: "steps" }, steps.map((s, i) => el("li", { class: s.state === "running" ? "current" : s.state },
      el("span", { class: "dot", "aria-hidden": "true" }, mark[s.state] || String(i + 1)),
      el("span", { class: "step-name" }, s.label, el("span", { class: "sr-only" }, ` (${said[s.state]})`)),
      s.seconds !== null && s.seconds !== undefined ? el("span", { class: "secs" }, `${s.seconds.toFixed(1)} s`) : null)));
  }

  /* Upload done (or resuming): start the job. */
  async function start() {
    const body = runCard();
    clear(body, caseLine(), el("p", { class: "loading" }, "Starting…"));
    try {
      const job = await api(`/cases/${enc(caseId)}/jobs`, { method: "POST" });
      history.replaceState(null, "", `new.html?case=${enc(caseId)}&job=${enc(job.job_id)}`);
      follow(job.job_id);
    } catch (e) {
      clear(body, caseLine(), failure(e, "Could not start drafting. "), retryButton());
    }
  }

  function caseLine() {
    return el("p", {}, el("span", { class: "badge tone-amber" }, "SYNTHETIC"), " ", el("span", { class: "mono" }, caseId));
  }

  function retryButton(label) {
    const b = el("button", { type: "button", class: "btn primary" }, label || "Try again");
    b.addEventListener("click", () => { b.disabled = true; start(); });
    return el("div", { class: "btn-row", style: "margin-top:0.75rem" }, b);
  }

  /* Poll the job; show each step as it finishes; open the review page when done. */
  async function follow(jobId) {
    const body = runCard();
    const live = el("div", { "aria-live": "polite" });
    const total = el("p", { class: "small muted" });
    clear(body, caseLine(), el("p", {}, "Reading both documents, extracting the facts, classifying the denial, finding the rules and matching notes, scanning the notice for procedural defects, drafting, and checking every claim against its source. This takes 30 seconds to 2 minutes."),
          live, total);
    let lastDone = -1;
    for (;;) {
      let j;
      try {
        j = await api(`/jobs/${enc(jobId)}`);
      } catch (e) {
        if (e.status === 404) { await showCase(); return; }  // server restarted: the case says what happened
        clear(live, failure(e)); await sleep(POLL_MS * 3); continue;
      }
      const done = j.steps.filter(s => s.state === "done").length;
      clear(live, stepsList(j.steps), done !== lastDone ? el("span", { class: "sr-only" }, `${done} of ${j.steps.length} steps done`) : null);
      lastDone = done;
      total.textContent = `Elapsed ${j.seconds.toFixed(0)} s`;
      if (j.state === "done") {
        total.textContent = `Done in ${j.seconds.toFixed(0)} s` + (j.cost_usd != null ? ` · model cost $${j.cost_usd.toFixed(3)}` : "") + ". Opening the case review…";
        setTimeout(() => { location.href = `${caseLink(caseId)}&fresh=1`; }, 900);
        return;
      }
      if (j.state === "error") {
        const step = j.steps.find(s => s.state === "failed");
        total.textContent = `Stopped after ${j.seconds.toFixed(0)} s${step ? ` at ${step.label}` : ""}.`;
        body.append(failure({ message: j.error.message, kind: j.error.kind }), retryButton("Try drafting again"));
        return;
      }
      await sleep(POLL_MS);
    }
  }
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  /* Resume from ?case=: drafted -> review page; running -> follow its job; otherwise offer to draft. */
  async function showCase() {
    const d = await api(`/cases/${enc(caseId)}/detail`);
    form.hidden = true;
    if (d.drafted) { location.replace(caseLink(caseId)); return; }
    const jobParam = App.param("job");
    const job = await api(`/cases/${enc(caseId)}/job`);
    if (job.state === "running") { follow(job.job_id); return; }
    const body = runCard();
    const up = d.meta.uploads || {};
    const parts = [caseLine(),
      el("p", { class: "small muted" }, `Denial letter: ${up.denial_letter || "?"} · Clinical notes: ${up.clinical_notes || "?"}`)];
    if (job.state === "none" && job.interrupted) {
      parts.push(notice("warn", "The last run was interrupted (the server restarted while drafting). Nothing was lost; draft again."));
    } else if (d.meta.error) {
      parts.push(failure({ message: `Last run failed: ${d.meta.error}`, kind: job.error && job.error.kind }));
    } else if (jobParam && job.state === "none") {
      parts.push(notice("warn", "That drafting job is no longer known to the server (it restarted). Draft again."));
    }
    parts.push(el("p", {}, "Drafting calls the model (about $0.17 per case) and checks every claim against its source."),
               retryButton(d.meta.error || job.interrupted ? "Try drafting again" : "Draft and verify"));
    clear(body, parts);
  }

  if (caseId) showCase().catch(e => { status.append(failure(e)); });
})();
