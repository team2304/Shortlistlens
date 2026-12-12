// ShortlistLens recruiter UI. All data is rendered with textContent, never as HTML markup.
"use strict";

const LABEL = { met: "Met", partial: "Partial", not_shown: "Not shown", unparsed: "Not judged" };
const DECISION = {
  unreviewed: "Unreviewed", shortlisted: "Shortlisted", on_hold: "On hold",
  not_progressing: "Not progressing",
};
const state = { rid: null, selected: null, reqs: [] };
const $ = (id) => document.getElementById(id);

async function api(path, opts = {}) {
  const headers = Object.assign({ "X-ShortlistLens": "1" }, opts.headers || {});
  const res = await fetch(path, Object.assign({}, opts, { headers }));
  const type = res.headers.get("content-type") || "";
  const body = type.includes("json") ? await res.json() : await res.text();
  if (!res.ok) {
    const detail = body && body.detail;
    const msg = typeof detail === "string" ? detail : JSON.stringify(detail || body);
    throw new Error(msg);
  }
  return body;
}

function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) n.append(k);
  return n;
}

function pill(kind, text) { return el("span", { class: "pill " + kind, text: text || kind }); }

function msg(id, text, isErr) {
  const n = $(id);
  n.textContent = text;
  n.className = "msg" + (isErr ? " err" : "");
}

// --- requisitions ---------------------------------------------------------------------------

async function loadReqs(selectId) {
  state.reqs = await api("/api/requisitions");
  const sel = $("req-select");
  sel.replaceChildren();
  if (!state.reqs.length) sel.append(el("option", { value: "", text: "No requisition yet" }));
  for (const r of state.reqs) sel.append(el("option", { value: r.id, text: r.title + " (" + r.id + ")" }));
  if (selectId) sel.value = selectId;
  state.rid = sel.value || null;
  renderReqSummary();
  await refreshList();
}

function renderReqSummary() {
  const r = state.reqs.find((x) => x.id === state.rid);
  const box = $("req-summary");
  box.replaceChildren();
  $("export").href = r ? "/api/requisitions/" + encodeURIComponent(r.id) + "/export.csv" : "#";
  if (!r) return;
  box.append(el("div", { class: "level", text: r.level }));
  const line = (tag, m) => el("div", { class: "line" },
    el("span", { class: "tag " + tag, text: tag.toUpperCase() }),
    el("span", { text: m.text }),
    el("span", { class: "w", text: "w" + m.weight }));
  for (const m of r.must_haves) box.append(line("must", m));
  for (const m of r.nice_to_haves) box.append(line("nice", m));
  $("req-json").value = JSON.stringify(r, null, 2);
}

async function loadDemoReq() {
  const demo = await api("/api/demo/requisition");
  await api("/api/requisitions", {
    method: "POST", body: JSON.stringify(demo), headers: { "Content-Type": "application/json" },
  });
  await loadReqs(demo.id);
}

async function saveReq() {
  let body;
  try { body = JSON.parse($("req-json").value); } catch (e) { alert("Not valid JSON: " + e.message); return; }
  try {
    const saved = await api("/api/requisitions", {
      method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" },
    });
    await loadReqs(saved.id);
  } catch (e) { alert("Requisition not saved: " + e.message); }
}

// --- uploads --------------------------------------------------------------------------------

async function upload(files) {
  if (!state.rid) { msg("upload-msg", "Choose or create a requisition first.", true); return; }
  const lines = [];
  for (const f of files) {
    try {
      const r = await api("/api/requisitions/" + encodeURIComponent(state.rid) +
        "/candidates?ext=" + encodeURIComponent((f.name.match(/\.[A-Za-z0-9]+$/) || [".txt"])[0]),
      { method: "POST", body: f, headers: { "Content-Type": "application/octet-stream" } });
      lines.push(f.name + ": " + (r.created ? "queued for screening" : "already uploaded"));
    } catch (e) { lines.push(f.name + ": " + e.message); }
  }
  msg("upload-msg", lines.join("\n"), lines.some((l) => l.includes("refused") || l.includes("large")));
  $("upload").value = "";
  await refreshList();
}

async function demoResumes() {
  if (!state.rid) { msg("upload-msg", "Load the demo requisition first.", true); return; }
  const r = await api("/api/requisitions/" + encodeURIComponent(state.rid) + "/demo-resumes", { method: "POST" });
  msg("upload-msg", r.filter((x) => x.created).length + " synthetic resumes queued.");
  await refreshList();
}

// --- shortlist ------------------------------------------------------------------------------

async function refreshList() {
  const tbody = $("list").querySelector("tbody");
  if (!state.rid) { tbody.replaceChildren(); return; }
  const rows = await api("/api/requisitions/" + encodeURIComponent(state.rid) + "/candidates");
  const pending = rows.filter((r) => r.status === "queued" || r.status === "screening").length;
  $("queue").textContent = pending ? pending + " waiting for the local model (about 2-3 min each on CPU)" : "";
  if (!rows.length) {
    tbody.replaceChildren(el("tr", {}, el("td", { colspan: "7", class: "empty",
      text: "No resumes yet. Upload some, or add the synthetic demo set." })));
    return;
  }
  tbody.replaceChildren(...rows.map((c, i) => {
    let ai;
    if (c.ai_dismissed) ai = el("span", { class: "dismissed", text: "dismissed by you" });
    else if (c.ai) {
      const meter = el("span", { class: "meter" }, el("i"));
      meter.firstChild.style.width = Math.max(0, Math.min(100, c.ai.score)) + "%";
      ai = el("span", {}, el("span", { class: "score" }, String(c.ai.score), el("small", { text: "/100" })), meter);
      if (!c.ai.complete) ai.append(el("span", { class: "note", text: "incomplete: " + c.ai.unparsed.length + " not judged" }));
    } else ai = el("span", { class: "muted", text: "—" });
    const tr = el("tr", { onclick: () => select(c.id) },
      el("td", { class: "rank", text: c.ai_dismissed ? "–" : String(i + 1) }),
      el("td", {}, el("div", { class: "cand", text: "Candidate " + c.id }), el("span", { class: "file", text: c.filename })),
      el("td", {}, pill(c.status), c.status_reason ? el("span", { class: "note", text: c.status_reason }) : null),
      el("td", {}, evidence(c)),
      el("td", { class: "score-cell" }, ai),
      el("td", {}, c.adjusted_score == null ? el("span", { class: "muted", text: "—" }) : el("span", { class: "adjusted", text: String(c.adjusted_score) })),
      el("td", {}, el("span", { class: "decision " + c.decision, text: DECISION[c.decision] || c.decision })));
    if (c.id === state.selected) tr.classList.add("sel");
    return tr;
  }));
  if (state.selected) {
    const cur = rows.find((r) => r.id === state.selected);
    if (cur && cur.status !== state.selectedStatus) await select(state.selected);
  }
}

function evidence(c) {
  if (!c.counts || !c.ai) return el("span", { class: "muted", text: "—" });
  const n = c.counts;
  const box = el("span", { class: "counts" },
    el("span", { class: "c met", text: n.met + " Met" }),
    el("span", { class: "c partial", text: n.partial + " Partial" }),
    el("span", { class: "c none", text: n.not_shown + " Not shown" }));
  if (n.unparsed) box.append(el("span", { class: "c none", text: n.unparsed + " Not judged" }));
  return box;
}

// --- detail ---------------------------------------------------------------------------------

function highlight(text, span) {
  const pre = $("resume-text");
  pre.replaceChildren();
  if (!span) { pre.textContent = text; return; }
  const [a, b] = span;
  const mark = el("mark", { text: text.slice(a, b) });
  pre.append(text.slice(0, a), mark, text.slice(b));
  mark.scrollIntoView({ block: "center", behavior: "smooth" });
}

async function select(cid) {
  state.selected = cid;
  const c = await api("/api/candidates/" + cid);
  state.selectedStatus = c.status;
  $("detail").classList.remove("hidden");
  $("detail-title").textContent = "Candidate " + c.id + " · " + c.filename;
  $("decision").value = c.decision;
  $("dismiss").textContent = c.ai_dismissed ? "Restore AI result" : "Dismiss AI result";
  $("dismiss").disabled = !c.ai;
  $("retry").classList.toggle("hidden", c.status !== "error");
  const status = [];
  if (c.status !== "done") status.push("Status: " + c.status + (c.status_reason ? " (" + c.status_reason + ")" : ""));
  if (c.ai) {
    const [v, n] = c.ai.quotes_verified;
    status.push("AI score " + c.ai.score + "/100" + (c.adjusted_score != null ? " · adjusted by you: " + c.adjusted_score : "") +
      " · " + v + " of " + n + " quotes verified verbatim in the resume · model " + c.model);
    if (c.ai.instruction_lines) status.push("Item to review: " + c.ai.instruction_lines +
      " line(s) in this resume read like instructions to software. Quotes from those lines are not counted as evidence; please read them yourself.");
    if (c.ai_dismissed) status.push("You dismissed the AI result for this candidate; judge from the resume.");
  }
  msg("detail-status", status.join("\n"));

  const byId = Object.fromEntries(c.verdicts.map((v) => [v.requirement_id, v]));
  $("verdicts").querySelector("tbody").replaceChildren(...c.requirements.map((r) => {
    const v = byId[r.id] || { verdict: "unparsed" };
    const ov = c.overrides[r.id];
    const quoteCell = v.quote
      ? el("span", { class: "quote", text: "“" + v.quote + "”", title: "Show in resume", onclick: () => highlight(c.redacted_text, v.span) })
      : el("span", { class: "muted", text: "no quote" });
    const sel = el("select", { "aria-label": "Override for " + r.id });
    sel.append(el("option", { value: "", text: ov ? "Clear override" : "Keep AI verdict" }));
    for (const k of ["met", "partial", "not_shown"]) sel.append(el("option", { value: k, text: LABEL[k] }));
    sel.value = ov || "";
    sel.addEventListener("change", () => override(c.id, r.id, sel.value || null, ov || ""));
    return el("tr", {},
      el("td", {}, el("div", { class: "req-text", text: r.text }), el("span", { class: "tier" + (r.tier === "must_have" ? " must" : ""), text: (r.tier === "must_have" ? "must-have" : "nice-to-have") + " · weight " + r.weight })),
      el("td", {}, c.ai_dismissed ? el("span", { class: "dismissed", text: "dismissed" }) : pill(v.verdict, LABEL[v.verdict]),
        v.note ? el("span", { class: "note", text: v.note }) : null,
        v.reason ? el("span", { class: "note", text: v.reason }) : null),
      el("td", {}, c.ai_dismissed ? null : quoteCell),
      el("td", { class: "override" }, sel, ov ? el("span", { class: "note", text: "your verdict: " + LABEL[ov] }) : null));
  }));

  highlight(c.redacted_text, null);
  const prof = $("profile");
  prof.replaceChildren();
  const p = c.profile;
  if (!p || p.status !== "ok") {
    prof.append(el("p", { class: "muted", text: p ? "Profile: " + p.status : "Not screened yet." }));
  } else {
    const section = (title, items, fmt) => {
      if (!items.length) return;
      prof.append(el("h3", { text: title }));
      const ul = el("ul");
      for (const it of items) ul.append(el("li", { text: fmt(it), title: "“" + it.quote + "”" }));
      prof.append(ul);
    };
    // Dates are left out of the summary: lined up, they expose gaps and age (hard rule 4).
    section("Experience", p.experience, (e) => e.title + " · " + e.organisation);
    // One tag per skill, keeping the strongest place it was used (job > project > coursework > listed).
    const rankOf = { job: 0, project: 1, coursework: 2, listed_only: 3 };
    const best = new Map();
    for (const s of p.skills) {
      const k = s.skill.trim().toLowerCase();
      if (!best.has(k) || rankOf[s.used_in] < rankOf[best.get(k).used_in]) best.set(k, s);
    }
    if (best.size) {
      prof.append(el("h3", { text: "Skills" }));
      const wrap = el("div", { class: "chips" });
      for (const s of [...best.values()].sort((a, b) => rankOf[a.used_in] - rankOf[b.used_in])) {
        wrap.append(el("span", { class: "chip " + s.used_in, title: "“" + s.quote + "”" },
          s.skill, el("em", { text: s.used_in === "listed_only" ? "listed" : s.used_in })));
      }
      prof.append(wrap);
    }
    section("Projects", p.projects, (x) => x.name + (x.what_was_built ? ": " + x.what_was_built : ""));
    if (p.dropped_quotes) prof.append(el("p", { class: "note", text: p.dropped_quotes + " extracted items were left out because their quote was not found in the resume." }));
  }
  await refreshList();
}

async function override(cid, rid, verdict, before) {
  const reason = prompt("Why are you changing this verdict? (kept in the audit log)");
  if (!reason || reason.trim().length < 3) { alert("A short reason is needed for the audit log."); await select(cid); return; }
  try {
    await api("/api/candidates/" + cid + "/override", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ requirement_id: rid, verdict: verdict, reason: reason.trim() }),
    });
  } catch (e) { alert(e.message); }
  await select(cid);
  await refreshList();
}

async function toggleDismiss() {
  const cid = state.selected;
  const c = await api("/api/candidates/" + cid);
  const reason = prompt(c.ai_dismissed ? "Why restore the AI result?" : "Why dismiss the AI result? (kept in the audit log)");
  if (!reason || reason.trim().length < 3) return;
  await api("/api/candidates/" + cid + "/dismiss-ai", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ dismissed: !c.ai_dismissed, reason: reason.trim() }),
  });
  await select(cid);
  await refreshList();
}

async function setDecision() {
  const cid = state.selected;
  const decision = $("decision").value;
  const reason = prompt("Optional note for the audit log:") || "";
  await api("/api/candidates/" + cid + "/decision", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ decision: decision, reason: reason.trim() }),
  });
  await refreshList();
}

async function deleteCandidate() {
  const cid = state.selected;
  if (!confirm("Delete Candidate " + cid + "? The stored resume text and results are removed for good. The audit log keeps only that a deletion happened.")) return;
  const reason = prompt("Reason for deleting (kept in the audit log):");
  if (!reason || reason.trim().length < 3) return;
  try {
    await api("/api/candidates/" + cid + "/delete", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason: reason.trim() }),
    });
  } catch (e) { alert(e.message); return; }
  state.selected = null;
  $("detail").classList.add("hidden");
  await refreshList();
}

async function retry() {
  await api("/api/candidates/" + state.selected + "/retry", { method: "POST" });
  await select(state.selected);
  await refreshList();
}

async function showAudit() {
  if (!state.rid) return;
  const rows = await api("/api/requisitions/" + encodeURIComponent(state.rid) + "/audit");
  $("audit").classList.remove("hidden");
  $("audit-table").querySelector("tbody").replaceChildren(...rows.reverse().map((r) =>
    el("tr", {},
      el("td", { text: r.at.replace("T", " ").replace("+00:00", "") }),
      el("td", { text: r.actor }),
      el("td", { text: r.candidate_id == null ? "-" : String(r.candidate_id) }),
      el("td", { text: r.action.replace(/_/g, " ") }),
      el("td", { text: Object.entries(r.detail).map(([k, v]) => k + ": " + v).join(" · ") }))));
  $("audit").scrollIntoView({ behavior: "smooth" });
}

// --- wiring ---------------------------------------------------------------------------------

document.addEventListener("DOMContentLoaded", async () => {
  $("req-select").addEventListener("change", async (e) => {
    state.rid = e.target.value; state.selected = null;
    $("detail").classList.add("hidden");
    renderReqSummary(); await refreshList();
  });
  $("load-demo-req").addEventListener("click", loadDemoReq);
  $("save-req").addEventListener("click", saveReq);
  $("upload").addEventListener("change", (e) => upload(e.target.files));
  $("demo-resumes").addEventListener("click", demoResumes);
  $("dismiss").addEventListener("click", toggleDismiss);
  $("decision").addEventListener("change", setDecision);
  $("retry").addEventListener("click", retry);
  $("delete").addEventListener("click", deleteCandidate);
  $("show-audit").addEventListener("click", showAudit);
  try {
    const meta = await api("/api/meta");
    $("banner").textContent = meta.header;
  } catch (e) { /* banner keeps its default text */ }
  await loadReqs();
  setInterval(() => refreshList().catch(() => {}), 4000);
});
