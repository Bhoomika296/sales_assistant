"use strict";
/* Sales Operations Assistant UI.
 * Security note: model output and record notes are untrusted. Everything is inserted with
 * text nodes and createElement; no HTML-string APIs are used for dynamic data. */

const $ = (id) => document.getElementById(id);
const state = { history: [], busy: false, cards: new Map() };   // cards: proposal_id -> [update fns]

// ---------- helpers ----------------------------------------------------------------
function h(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return node;
}

async function api(path, options) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  let body = null;
  try { body = await res.json(); } catch { /* non-JSON error body */ }
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    if (body && typeof body.detail === "string") msg = body.detail;
    else if (body && Array.isArray(body.detail)) msg = "The request was not valid.";
    const err = new Error(msg);
    err.status = res.status;
    throw err;
  }
  return body;
}

const money = (v) => (v === null || v === undefined ? "–" : Number(v).toLocaleString("en-US"));
const dash = (v) => (v === null || v === undefined || v === "" ? "–" : v);

// ---------- text rendering (tiny, safe markdown subset) ---------------------------------
function inline(text) {
  const out = [];
  text.split(/\*\*(.+?)\*\*/g).forEach((part, i) => { if (part) out.push(i % 2 ? h("strong", null, part) : part); });
  return out;
}

function renderAnswer(text) {
  const box = h("div", { class: "answer" });
  let body = text || "";
  const sim = body.match(/^\[SIMULATED[^\]]*\]\s*/);
  if (sim) {
    box.append(h("span", { class: "sim-label" }, sim[0].trim().slice(1, -1)));
    body = body.slice(sim[0].length);
  }
  let list = null;
  for (const raw of body.split("\n")) {
    const line = raw.replace(/\s+$/, "");
    if (!line.trim()) { list = null; continue; }
    if (/^\s{2,}\S/.test(line)) { list = null; box.append(h("div", { class: "sub" }, inline(line.trim()))); continue; }
    const bullet = line.match(/^[-*]\s+(.*)$/);
    if (bullet) {
      if (!list) { list = h("ul"); box.append(list); }
      list.append(h("li", null, inline(bullet[1])));
    } else {
      list = null;
      box.append(h("p", null, inline(line)));
    }
  }
  return box;
}

// ---------- evidence, references, trace ----------------------------------------------------
function evidenceTable(rows) {
  const cols = ["Record", "Customer", "Owner", "Stage", "Value (INR)", "Last interaction", "Follow-up", "Flags"];
  const tbody = h("tbody");
  for (const r of rows) {
    const flags = (r.flags || []).map((f) => h("span", { class: "flag", title: f }, f.split(":")[0].replace(/_/g, " ").toLowerCase()));
    tbody.append(h("tr", { class: r.cited_in_answer ? "" : "uncited" },
      h("td", { class: "id" }, r.record_id),
      h("td", null, dash(r.customer_name)),
      h("td", null, r.owner_name ? r.owner_name : (r.owner_id === null ? "Unassigned" : "–")),
      h("td", null, dash(r.deal_stage)),
      h("td", { class: "num" }, money(r.deal_value_inr)),
      h("td", null, dash(r.last_interaction_date)),
      h("td", null, r.next_follow_up_date === null ? "not recorded" : dash(r.next_follow_up_date)),
      h("td", null, flags.length ? flags : "")));
  }
  return h("div", { class: "table-wrap" },
    h("table", { class: "evidence" }, h("thead", null, h("tr", null, cols.map((c) => h("th", null, c)))), tbody));
}

function section(title, count, open, ...content) {
  return h("details", { class: "section", open }, h("summary", null, title, " ", h("span", { class: "count" }, `(${count})`)), content);
}

function renderSources(res) {
  const frag = document.createDocumentFragment();
  if (res.evidence.length) {
    const cited = res.evidence.filter((r) => r.cited_in_answer).length;
    frag.append(section(`Records used`, `${cited} cited of ${res.evidence.length} retrieved`, true, evidenceTable(res.evidence)));
  }
  if (res.playbook_refs.length) {
    const refs = res.playbook_refs.map((p) => h("details", { class: "ref" + (p.cited_in_answer ? " cited" : "") },
      h("summary", null, h("span", { class: "sec" }, `Playbook ${p.section}`), p.title, p.cited_in_answer ? "" : " (retrieved, not cited)"),
      h("p", null, p.text)));
    frag.append(section("Playbook sections", res.playbook_refs.length, true, h("div", { class: "refs" }, refs)));
  }
  if (res.tool_trace.length) {
    const lines = res.tool_trace.map((t) => h("div", null, `${t.tool}(${JSON.stringify(t.arguments)})${t.error ? " → error: " + t.error : ""}`));
    frag.append(section("How this was computed", res.tool_trace.length, false,
      h("p", { class: "fineprint" }, "Every figure comes from these tool calls, not from the model's arithmetic."), h("div", { class: "trace" }, lines)));
  }
  return frag;
}

// ---------- approval cards -----------------------------------------------------------------------
function approvalCard(p) {
  let current = p;
  const pill = h("span", { class: "pill" });
  const result = h("div", { class: "approval-result", role: "status" });
  const approveBtn = h("button", { class: "btn btn-ok", type: "button" }, "Approve change");
  const rejectBtn = h("button", { class: "btn", type: "button" }, "Reject");
  const actions = h("div", { class: "approval-actions" }, approveBtn, rejectBtn);
  const card = h("div", { class: "approval" },
    h("div", { class: "approval-head" }, h("span", null, "Proposed follow-up date change"), pill),
    h("dl", { class: "change" },
      h("dt", null, "Record"), h("dd", { class: "id" }, `${p.record_id}`, h("span", { style: "font-family:inherit;font-weight:400" }, ` – ${p.customer_name}`)),
      h("dt", null, "Current date"), h("dd", { class: "old" }, p.old_date || "not recorded"),
      h("dt", null, "Proposed date"), h("dd", { class: "new" }, p.new_date),
      p.reason ? [h("dt", null, "Reason"), h("dd", null, p.reason)] : null),
    actions, result);

  function paint(status, message, ok) {
    current = { ...current, status };
    card.className = `approval is-${status}`;
    pill.className = `pill pill-${status}`;
    pill.textContent = status;
    actions.hidden = status !== "pending";
    result.textContent = message || "";
    result.className = "approval-result" + (message ? (ok ? " ok" : " bad") : "");
  }
  paint(p.status, "", true);

  async function decide(kind) {
    approveBtn.disabled = rejectBtn.disabled = true;
    try {
      const out = await api(`/api/approvals/${encodeURIComponent(p.proposal_id)}/${kind}`, { method: "POST" });
      const date = out.record.next_follow_up_date || "not recorded";
      broadcast(p.proposal_id, out.proposal.status,
        kind === "approve" ? `Applied. ${p.record_id} follow-up date is now ${date}.`
                           : `Rejected. ${p.record_id} is unchanged (follow-up date still ${date}).`, true);
    } catch (e) {
      // Usually 409: it was already decided or superseded elsewhere. Re-sync from the server.
      try {
        const all = await api("/api/approvals");
        const fresh = all.find((x) => x.proposal_id === p.proposal_id);
        if (fresh && fresh.status !== "pending") { broadcast(p.proposal_id, fresh.status, e.message, false); return; }
      } catch { /* fall through */ }
      paint("pending", e.message, false);
      approveBtn.disabled = rejectBtn.disabled = false;
    }
  }
  approveBtn.addEventListener("click", () => decide("approve"));
  rejectBtn.addEventListener("click", () => decide("reject"));

  if (!state.cards.has(p.proposal_id)) state.cards.set(p.proposal_id, []);
  state.cards.get(p.proposal_id).push(paint);
  return card;
}

function broadcast(id, status, message, ok) {
  // Every card for this proposal (in the chat and in the pending panel) updates together.
  (state.cards.get(id) || []).forEach((paint) => paint(status, message, ok));
}

async function refreshPending() {
  try {
    const pending = await api("/api/approvals?status=pending");
    $("pending-list").replaceChildren(...pending.map(approvalCard));
    $("pending-panel").hidden = pending.length === 0;
  } catch { /* panel is a convenience; ignore */ }
}

// ---------- messages --------------------------------------------------------------------------------
function scrollDown() { window.scrollTo({ top: document.body.scrollHeight, behavior: "smooth" }); }

function addUser(text) {
  $("welcome").hidden = true;
  $("chat").append(h("div", { class: "msg msg-user" }, text));
  scrollDown();
}

function addBot(res) {
  const msg = h("div", { class: "msg msg-bot" }, renderAnswer(res.answer));
  if (res.warnings.length) {
    msg.append(h("div", { class: "notice notice-warn" }, h("strong", null, "Please check: "),
      h("ul", null, res.warnings.map((w) => h("li", null, w)))));
  }
  res.proposals.forEach((p) => msg.append(approvalCard(p)));
  msg.append(renderSources(res));
  $("chat").append(msg);
  scrollDown();
}

function addError(text) {
  $("chat").append(h("div", { class: "msg msg-error", role: "alert" }, text));
  scrollDown();
}

async function send(question) {
  if (state.busy || !question.trim()) return;
  state.busy = true;
  $("send-btn").disabled = true;
  addUser(question);
  const thinking = h("div", { class: "msg msg-bot thinking" }, "Looking at the records");
  $("chat").append(thinking);
  scrollDown();
  try {
    const res = await api("/api/chat", { method: "POST", body: JSON.stringify({ question, history: state.history.slice(-10) }) });
    thinking.remove();
    addBot(res);
    state.history.push({ role: "user", content: question }, { role: "assistant", content: res.answer });
  } catch (e) {
    thinking.remove();
    addError(e.status === 503 || e.status === 502 ? `The model is unavailable: ${e.message}` : `Something went wrong: ${e.message}`);
  } finally {
    state.busy = false;
    $("send-btn").disabled = false;
    $("question").focus();
  }
}

// ---------- wiring ------------------------------------------------------------------------------------
async function loadConfig() {
  const badge = $("mode-badge");
  try {
    const cfg = await api("/api/config");
    if (cfg.error) { badge.className = "badge badge-error"; badge.textContent = "Model not configured"; badge.title = cfg.error; }
    else if (cfg.simulated) { badge.className = "badge badge-sim"; badge.textContent = "DEMO – simulated model"; badge.title = "No AI model is used. Answers are template-based over real tool results."; }
    else { badge.className = "badge badge-live"; badge.textContent = `${cfg.provider} · ${cfg.model}`; }
    if (cfg.default_reference_date) {
      const d = new Date(cfg.default_reference_date + "T00:00:00");
      $("ref-date").textContent = d.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric" });
    }
  } catch {
    badge.className = "badge badge-error"; badge.textContent = "Backend unreachable";
  }
}

function autosize(el) { el.style.height = "auto"; el.style.height = Math.min(el.scrollHeight, 160) + "px"; }

function init() {
  const q = $("question");
  $("ask-form").addEventListener("submit", (e) => { e.preventDefault(); const v = q.value; q.value = ""; autosize(q); send(v); });
  q.addEventListener("input", () => autosize(q));
  q.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); $("ask-form").requestSubmit(); } });
  $("examples").addEventListener("click", (e) => { const b = e.target.closest("[data-q]"); if (b) send(b.dataset.q); });
  $("clear-btn").addEventListener("click", () => {
    state.history = [];
    [...$("chat").children].forEach((c) => { if (c.id !== "welcome") c.remove(); });
    $("welcome").hidden = false;
  });
  loadConfig();
  refreshPending();
  q.focus();
}

init();
