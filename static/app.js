"use strict";
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, options = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Request failed (${res.status})`);
  return data;
}

/* Tabs */
document.querySelectorAll("#tabs button").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("active", b === btn));
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t.id === `tab-${btn.dataset.tab}`));
    refresh();
  });
});

/* File inputs (PDF, DOCX, TXT, Markdown) are sent to /api/extract; the
   extracted text fills the textarea for review before saving. */
function toBase64(buffer) {
  const bytes = new Uint8Array(buffer);
  let binary = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    binary += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  }
  return btoa(binary);
}
document.querySelectorAll("input[type=file][data-fill]").forEach((input) => {
  input.addEventListener("change", async () => {
    const file = input.files[0];
    if (!file) return;
    const form = input.closest("form");
    const status = form.querySelector("[data-upload-status]");
    if (file.size > 10 * 1024 * 1024) {
      if (status) status.textContent = "That file is over the 10 MB upload limit.";
      return;
    }
    if (status) status.textContent = `Extracting text from ${file.name}…`;
    try {
      const result = await api("/api/extract", { method: "POST", body: {
        filename: file.name,
        content_base64: toBase64(await file.arrayBuffer()),
      }});
      form.elements[input.dataset.fill].value = result.text;
      if (status) status.textContent =
        `Extracted ${result.characters.toLocaleString()} characters from ${file.name} — please check the text below, then save.`;
    } catch (err) {
      if (status) status.textContent = err.message;
    }
  });
});

let lastSaved = null; // {kind, id} of the record saved most recently

function listCard(title, meta, id, kind) {
  const saved = lastSaved && lastSaved.kind === kind && lastSaved.id === id;
  return `<div class="card${saved ? " saved" : ""}" data-card="${kind}-${id}"><strong>${esc(title)}</strong>${saved ? '<span class="saved-badge">Saved \u2713</span>' : ""}
    <div class="small">${esc(meta)}</div>
    <p><button class="btn secondary" data-delete="${kind}/${id}">Delete</button></p></div>`;
}

async function refresh() {
  const [roles, candidates, analyses, queue, monitor] = await Promise.all([
    api("/api/roles"), api("/api/candidates"), api("/api/analyses"),
    api("/api/review-queue"), api("/api/monitor"),
  ]);

  $("#roles-list").innerHTML = roles.map((r) =>
    listCard(r.title, r.description.slice(0, 160) + "…", r.id, "roles")).join("") || "<p class='small'>No roles yet.</p>";
  $("#candidates-list").innerHTML = candidates.map((c) =>
    listCard(c.name, c.cv_text.slice(0, 160) + "…", c.id, "candidates")).join("") || "<p class='small'>No candidates yet.</p>";

  const prevRole = $("#role-select").value, prevCandidate = $("#candidate-select").value;
  $("#role-select").innerHTML = roles.map((r) => `<option value="${r.id}">${esc(r.title)}</option>`).join("");
  $("#candidate-select").innerHTML = candidates.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("");
  if (roles.some((r) => String(r.id) === prevRole)) $("#role-select").value = prevRole;
  if (candidates.some((c) => String(c.id) === prevCandidate)) $("#candidate-select").value = prevCandidate;

  $("#analyses-list").innerHTML = analyses.map((a) =>
    `<div class="card"><strong>${esc(a.candidate_name)}</strong> for ${esc(a.role_title)}
     — score <strong>${a.score}/100</strong><div class="small">${esc(a.summary)}</div>
     <p class="row"><button class="btn secondary" data-report="${a.id}">View report</button>
     <a class="btn secondary" href="/api/analyses/${a.id}/report.md">Download Markdown</a></p></div>`
  ).join("") || "<p class='small'>No reports yet.</p>";

  $("#review-badge").textContent = queue.length ? `(${queue.length})` : "";
  $("#review-list").innerHTML = queue.map((i) => `
    <div class="card">
      <strong>${esc(i.skill)}</strong> — <span class="verdict ${esc(i.verdict)}">${esc(i.verdict)}</span>
      <span class="small">confidence ${(i.confidence * 100).toFixed(0)}% · ${esc(i.candidate_name)} for ${esc(i.role_title)}</span>
      <blockquote>Job description: “${esc(i.jd_evidence || "—")}”</blockquote>
      <blockquote>CV: “${esc(i.cv_evidence || "not mentioned")}”</blockquote>
      <p>${esc(i.explanation)}</p>
      <div class="row">
        <button class="btn" data-confirm="${i.id}">Confirm AI verdict</button>
        <select id="override-${i.id}" style="width:auto">
          <option value="met">met</option><option value="partial">partial</option>
          <option value="gap">gap</option><option value="uncertain">uncertain</option>
        </select>
        <button class="btn secondary" data-override="${i.id}">Override</button>
      </div>
    </div>`).join("") || "<p class='small'>Nothing waiting for review.</p>";

  const pct = (v) => (v === null || v === undefined ? "—" : `${(v * 100).toFixed(0)}%`);
  $("#monitor-cards").innerHTML = [
    ["Analysis runs", monitor.runs],
    ["Avg response time", `${Math.round(monitor.avg_duration_ms)} ms`],
    ["p95 response time", `${Math.round(monitor.p95_duration_ms || 0)} ms`],
    ["LLM fallback runs", monitor.fallback_runs || 0],
    ["Alerts (critical / warning)",
      `${(monitor.alert_counts || {}).critical || 0} / ${(monitor.alert_counts || {}).warning || 0}`],
    ["Avg confidence", pct(monitor.avg_confidence)],
    ["Reviewer agreement (accuracy)", pct(monitor.reviewer_agreement)],
    ["Pending reviews", monitor.pending_review_items],
    ["Reviewer feedback", monitor.feedback_count || 0],
    ["Avg feedback rating", monitor.feedback_avg_rating ?? "—"],
    ["Est. tokens", monitor.total_tokens],
    ["Est. cost (USD)", `$${Number(monitor.total_cost_usd).toFixed(4)}`],
    ["Characters processed", monitor.total_input_chars],
  ].map(([label, value]) => `<div class="card"><div class="value">${esc(value)}</div><div class="small">${esc(label)}</div></div>`).join("");

  $("#monitor-alerts").innerHTML = (monitor.recent_alerts || []).length ? `
    <h3>Recent alerts</h3>${monitor.recent_alerts.map((a) => `
      <div class="card"><strong>${esc(a.severity)}</strong> · ${esc(a.rule)}
      <div>${esc(a.message)}</div>
      <div class="small">${esc(a.created_at)}${a.trace_id ? ` · trace ${esc(a.trace_id.slice(0, 12))}…` : ""}</div></div>`).join("")}` : "";

  $("#monitor-runs").innerHTML = monitor.recent_runs.length ? `
    <h3>Recent runs</h3><table><thead><tr>
      <th>When</th><th>Engine</th><th>Model</th><th>Time</th><th>Confidence</th><th>Tokens</th><th>Est. cost</th><th>Trace</th>
    </tr></thead><tbody>${monitor.recent_runs.map((r) => `<tr>
      <td>${esc(r.created_at)}</td><td>${esc(r.engine)}</td><td>${esc(r.model)}</td>
      <td>${r.duration_ms} ms</td><td>${pct(r.mean_confidence)}</td>
      <td>${r.estimated_tokens}</td><td>$${Number(r.estimated_cost_usd).toFixed(4)}</td>
      <td>${r.trace_id ? esc(r.trace_id.slice(0, 12)) + "…" : "—"}</td></tr>`).join("")}
    </tbody></table>` : "";
}

function renderReport(a) {
  $("#report").innerHTML = `
    <div class="card">
      <div class="score">${a.score}/100</div>
      <p><strong>${esc(a.candidate_name)}</strong> for <strong>${esc(a.role_title)}</strong></p>
      <p>${esc(a.summary)}</p>
      <p><strong>Strengths:</strong> ${esc(a.strengths.join(", ") || "—")}<br>
         <strong>Gaps / partial:</strong> ${esc(a.gaps.join(", ") || "—")}</p>
      ${a.run ? `<p class="small">Engine: ${esc(a.run.engine)} (${esc(a.run.model)}) ·
        ${a.run.duration_ms} ms · mean confidence ${(a.run.mean_confidence * 100).toFixed(0)}%${a.trace_id ? ` · trace ${esc(a.trace_id.slice(0, 12))}…` : ""}</p>` : ""}
      <p><a class="btn" href="/api/analyses/${a.id}/report.md">Download report (Markdown)</a></p>
    </div>
    ${a.items.map((i) => `
      <div class="card">
        <strong>${esc(i.skill)}</strong> <span class="small">(${esc(i.category)})</span> —
        <span class="verdict ${esc(i.reviewer_verdict || i.verdict)}">${esc(i.reviewer_verdict || i.verdict)}</span>
        <span class="small">confidence ${(i.confidence * 100).toFixed(0)}%${i.needs_review ? " · flagged for human review" : ""}</span>
        <blockquote>Job description: “${esc(i.jd_evidence || "—")}”</blockquote>
        <blockquote>CV: “${esc(i.cv_evidence || "not mentioned in the CV")}”</blockquote>
        <p>${esc(i.explanation)}</p>
      </div>`).join("")}
    <div class="card"><h3>Suggested interview probes</h3>
      <ul>${a.probes.map((p) => `<li>${esc(p)}</li>`).join("") || "<li>None.</li>"}</ul></div>
    <div class="card"><h3>Reviewer feedback</h3>
      <p class="small">Was this report useful and fair? Your rating helps
      evaluate the system; it does not change the candidate's result.</p>
      <label>Rating (1–5)
        <select id="feedback-rating">
          <option value="5">5 — very useful</option><option value="4">4</option>
          <option value="3">3</option><option value="2">2</option>
          <option value="1">1 — not useful</option>
        </select></label>
      <label>Your role (optional)
        <input id="feedback-role" placeholder="e.g. recruiter, hiring manager"></label>
      <label>Comment (optional)
        <textarea id="feedback-comment" rows="3"
          placeholder="What was accurate, missing or unfair?"></textarea></label>
      <p class="row"><button class="btn" data-feedback="${a.id}">Send feedback</button>
      <span class="form-status" id="feedback-status" role="status"></span></p>
    </div>`;
}

/* Unsaved form text is kept as a local draft, so switching tabs or
   reloading never loses a pasted job description or CV. */
function wireDraft(form) {
  const key = `rsa-draft-${form.id}`;
  try {
    const draft = JSON.parse(localStorage.getItem(key) || "null");
    if (draft) for (const [name, value] of Object.entries(draft)) {
      if (form.elements[name]) form.elements[name].value = value;
    }
  } catch { /* drafts are best-effort */ }
  form.addEventListener("input", () => {
    try { localStorage.setItem(key, JSON.stringify(Object.fromEntries(new FormData(form)))); } catch {}
  });
  return () => { try { localStorage.removeItem(key); } catch {} };
}

async function saveRecord(form, kind, label, clearDraft) {
  const status = form.querySelector("[data-save-status]");
  const button = form.querySelector('button[type="submit"]');
  const original = button.textContent;
  button.disabled = true; button.textContent = "Saving\u2026";
  if (status) { status.textContent = ""; status.className = "form-status"; }
  try {
    const created = await api(`/api/${kind}`, { method: "POST",
      body: Object.fromEntries(new FormData(form)) });
    lastSaved = { kind, id: created.id };
    form.reset(); clearDraft();
    await refresh();
    if (status) { status.textContent = `${label} saved \u2713`; status.className = "form-status success"; }
    const card = document.querySelector(`[data-card="${kind}-${created.id}"]`);
    if (card) card.scrollIntoView({ behavior: "smooth", block: "center" });
  } catch (err) {
    // Keep the form text (and its draft) so nothing typed is lost.
    if (status) { status.textContent = `Could not save: ${err.message}`; status.className = "form-status error"; }
  } finally {
    button.disabled = false; button.textContent = original;
  }
}

/* Forms + actions (event delegation for dynamically rendered buttons) */
for (const [formId, kind, label] of [["role-form", "roles", "Role"],
                                     ["candidate-form", "candidates", "Candidate"]]) {
  const form = document.getElementById(formId);
  const clearDraft = wireDraft(form);
  form.addEventListener("submit", (e) => { e.preventDefault(); saveRecord(form, kind, label, clearDraft); });
}
let analysing = false;
$("#analyse-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (analysing) return; // one run at a time; a second click changes nothing
  analysing = true;
  const status = $("#analyse-status"), banner = $("#analyse-banner");
  const button = e.target.querySelector('button[type="submit"]');
  const original = button.textContent, started = Date.now();
  button.disabled = true; button.textContent = "Analysing\u2026";
  const tick = () => {
    const secs = Math.round((Date.now() - started) / 1000);
    banner.hidden = false;
    banner.textContent = `Analysing\u2026 ${secs}s elapsed. Long CVs can take a minute or more \u2014 you can switch tabs, this banner stays visible.`;
    status.textContent = `Analysing\u2026 ${secs}s elapsed`;
  };
  tick();
  const timer = setInterval(tick, 1000);
  try {
    const body = Object.fromEntries(new FormData(e.target));
    const analysis = await api("/api/analyses", { method: "POST", body: {
      role_id: Number(body.role_id), candidate_id: Number(body.candidate_id) } });
    renderReport(analysis);
    await refresh();
    const secs = Math.round((Date.now() - started) / 1000);
    status.textContent = `Analysis complete \u2713 (${secs}s)`;
    $("#report").scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (err) {
    status.textContent = `Analysis failed: ${err.message}`;
  } finally {
    clearInterval(timer);
    banner.hidden = true;
    button.disabled = false; button.textContent = original;
    analysing = false;
  }
});
document.addEventListener("click", async (e) => {
  const del = e.target.dataset.delete, report = e.target.dataset.report;
  const confirm = e.target.dataset.confirm, override = e.target.dataset.override;
  const feedback = e.target.dataset.feedback;
  if (feedback) {
    const status = $("#feedback-status"), button = e.target;
    button.disabled = true; button.textContent = "Sending\u2026";
    status.textContent = ""; status.className = "form-status";
    try {
      await api("/api/feedback", { method: "POST", body: {
        analysis_id: Number(feedback),
        rating: Number($("#feedback-rating").value),
        reviewer_role: $("#feedback-role").value,
        comment: $("#feedback-comment").value,
      } });
      status.textContent = "Feedback saved \u2713 thank you.";
      status.className = "form-status success";
      button.textContent = "Feedback sent";
    } catch (err) {
      status.textContent = `Could not send: ${err.message}`;
      status.className = "form-status error";
      button.disabled = false; button.textContent = "Send feedback";
    }
  }
  if (del) { await api(`/api/${del}`, { method: "DELETE" }); refresh(); }
  if (report) { renderReport(await api(`/api/analyses/${report}`)); window.scrollTo({ top: 0, behavior: "smooth" }); }
  if (confirm) { await api(`/api/items/${confirm}/review`, { method: "POST", body: { decision: "confirm" } }); refresh(); }
  if (override) {
    await api(`/api/items/${override}/review`, { method: "POST", body: {
      decision: "override", verdict: $(`#override-${override}`).value } });
    refresh();
  }
});

refresh().catch((err) => { document.querySelector("main").insertAdjacentHTML("afterbegin", `<p>${esc(err.message)}</p>`); });
