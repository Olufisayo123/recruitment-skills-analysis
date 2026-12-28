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

function listCard(title, meta, id, kind) {
  return `<div class="card"><strong>${esc(title)}</strong>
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

  $("#role-select").innerHTML = roles.map((r) => `<option value="${r.id}">${esc(r.title)}</option>`).join("");
  $("#candidate-select").innerHTML = candidates.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("");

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
    ["Avg confidence", pct(monitor.avg_confidence)],
    ["Reviewer agreement (accuracy)", pct(monitor.reviewer_agreement)],
    ["Pending reviews", monitor.pending_review_items],
    ["Est. tokens", monitor.total_tokens],
    ["Est. cost (USD)", `$${Number(monitor.total_cost_usd).toFixed(4)}`],
    ["Characters processed", monitor.total_input_chars],
  ].map(([label, value]) => `<div class="card"><div class="value">${esc(value)}</div><div class="small">${esc(label)}</div></div>`).join("");

  $("#monitor-runs").innerHTML = monitor.recent_runs.length ? `
    <h3>Recent runs</h3><table><thead><tr>
      <th>When</th><th>Engine</th><th>Model</th><th>Time</th><th>Confidence</th><th>Tokens</th><th>Est. cost</th>
    </tr></thead><tbody>${monitor.recent_runs.map((r) => `<tr>
      <td>${esc(r.created_at)}</td><td>${esc(r.engine)}</td><td>${esc(r.model)}</td>
      <td>${r.duration_ms} ms</td><td>${pct(r.mean_confidence)}</td>
      <td>${r.estimated_tokens}</td><td>$${Number(r.estimated_cost_usd).toFixed(4)}</td></tr>`).join("")}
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
        ${a.run.duration_ms} ms · mean confidence ${(a.run.mean_confidence * 100).toFixed(0)}%</p>` : ""}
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
      <ul>${a.probes.map((p) => `<li>${esc(p)}</li>`).join("") || "<li>None.</li>"}</ul></div>`;
}

/* Forms + actions (event delegation for dynamically rendered buttons) */
$("#role-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await api("/api/roles", { method: "POST", body: Object.fromEntries(new FormData(e.target)) });
  e.target.reset(); refresh();
});
$("#candidate-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  await api("/api/candidates", { method: "POST", body: Object.fromEntries(new FormData(e.target)) });
  e.target.reset(); refresh();
});
$("#analyse-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const status = $("#analyse-status");
  status.textContent = "Analysing…";
  try {
    const body = Object.fromEntries(new FormData(e.target));
    const analysis = await api("/api/analyses", { method: "POST", body: {
      role_id: Number(body.role_id), candidate_id: Number(body.candidate_id) } });
    renderReport(analysis);
    status.textContent = "Done.";
    refresh();
  } catch (err) { status.textContent = err.message; }
});
document.addEventListener("click", async (e) => {
  const del = e.target.dataset.delete, report = e.target.dataset.report;
  const confirm = e.target.dataset.confirm, override = e.target.dataset.override;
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
