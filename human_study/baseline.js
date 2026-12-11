"use strict";
const app = document.querySelector("#app");
const budgetBadge = document.querySelector("#budget");
const params = new URLSearchParams(location.search);
let sessionId = params.get("session");
let session;
let config;
let busy = false;
let poll;
let renderedRequests = "";
let studyAccess = null;
let accessUnavailable = false;
let accessDeadline = Infinity;
let accessPoll;
let accessClock;
let accessChecking = false;
let accessEnded = false;
let workspaceLoading = false;
const escape = value => String(value ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const key = kind => `paper2learn-baseline:${sessionId}:${kind}`;
function stored(kind) { try { return JSON.parse(localStorage.getItem(key(kind)) || "null"); } catch { return null; } }
function save(kind, value) { try { value === null ? localStorage.removeItem(key(kind)) : localStorage.setItem(key(kind), JSON.stringify(value)); } catch {} }
function returnToStudy() {
  try {
    const url = new URL(studyAccess?.return_url);
    if (url.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)
        && url.port && !url.username && !url.password && !url.search && !url.hash && url.pathname === "/") return url.href;
  } catch {}
  return null;
}
function canLearn() {
  return !sessionId || Boolean(studyAccess && !accessUnavailable && (!studyAccess.bound || (studyAccess.active && !accessEnded && performance.now() < accessDeadline)));
}
function timeLeft() {
  const seconds = Math.max(0, Math.ceil((accessDeadline - performance.now()) / 1000));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
}
function lockLearning() {
  clearInterval(poll);
  const ended = accessEnded || ["expired", "finished"].includes(studyAccess?.reason);
  const returnUrl = returnToStudy();
  app.innerHTML = `<section class="card" role="status"><h1>${ended ? "Your learning time has ended." : studyAccess?.reason === "not_started" ? "Start this session from the study." : "Checking your learning session…"}</h1><p>${ended ? "The paper and chat are now closed. Returning to your questions…" : accessUnavailable || studyAccess?.reason === "unavailable" ? "We can’t confirm your learning time right now. Keep the launcher running; this page will check again automatically." : "Your paper will appear when the study confirms that learning has started."}</p>${returnUrl ? `<a href="${escape(returnUrl)}">Return to study</a>` : ""}</section>`;
  if (ended && returnUrl) location.replace(returnUrl);
}
function tickStudy() {
  if (!studyAccess?.bound || !studyAccess.active || accessEnded) return;
  if (performance.now() >= accessDeadline) {
    accessEnded = true;
    lockLearning();
    return;
  }
  const clock = document.querySelector("#learning-countdown");
  if (clock) clock.textContent = timeLeft();
}
async function loadWorkspace() {
  if (!canLearn() || workspaceLoading) return;
  workspaceLoading = true;
  try {
    const next = await api(`/api/sessions/${encodeURIComponent(sessionId)}`);
    if (!canLearn()) return;
    session = next;
    workspace();
  } catch (error) {
    if (!canLearn()) return;
    app.innerHTML = `<section class="card"><h1>Could not open this session.</h1><p class="error">${escape(error.message)}</p><p>Keep the launcher running, then reload.</p></section>`;
  } finally { workspaceLoading = false; }
}
async function checkStudyAccess() {
  if (!sessionId || accessChecking || accessEnded) return;
  accessChecking = true;
  const requestedAt = performance.now();
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 4000);
  try {
    const response = await fetch(`/api/sessions/${encodeURIComponent(sessionId)}/study-status`, {cache:"no-store", signal:controller.signal});
    if (!response.ok) throw new Error("Study status unavailable");
    const next = await response.json();
    if (typeof next.bound !== "boolean" || typeof next.active !== "boolean" || (next.bound && next.active && (typeof next.remaining_seconds !== "number" || !Number.isFinite(next.remaining_seconds)))) throw new Error("Study status invalid");
    if (accessEnded) return;
    studyAccess = next;
    accessUnavailable = false;
    if (next.bound && next.active) accessDeadline = Math.min(accessDeadline, requestedAt + Math.max(0, next.remaining_seconds) * 1000);
    if (next.bound && ["expired", "finished"].includes(next.reason)) accessEnded = true;
    if (!canLearn()) lockLearning();
    else if (!document.querySelector("#composer")) await loadWorkspace();
    tickStudy();
  } catch {
    if (!accessEnded) { accessUnavailable = true; lockLearning(); }
  } finally {
    clearTimeout(timeout);
    accessChecking = false;
    if (!accessEnded && studyAccess?.bound !== false) accessPoll = setTimeout(checkStudyAccess, 1000);
  }
}
function beginAccessChecks() {
  clearTimeout(accessPoll);
  clearInterval(accessClock);
  studyAccess = null; accessUnavailable = false; accessDeadline = Infinity; accessEnded = false;
  lockLearning();
  void checkStudyAccess();
  accessClock = setInterval(tickStudy, 200);
}
function recheckAfterWake() {
  if (!sessionId || document.visibilityState === "hidden" || studyAccess?.bound === false || accessEnded) return;
  accessUnavailable = true;
  lockLearning();
  clearTimeout(accessPoll);
  void checkStudyAccess();
}
window.addEventListener("focus", recheckAfterWake);
window.addEventListener("pageshow", recheckAfterWake);
document.addEventListener("visibilitychange", recheckAfterWake);
async function api(path, options) {
  const response = await fetch(path, options);
  let data;
  try { data = await response.json(); } catch { throw new Error("The server response could not be read. Refresh to check the saved request."); }
  if (!response.ok) {
    const error = new Error(typeof data.detail === "string" ? data.detail : "This request could not be accepted.");
    error.status = response.status;
    throw error;
  }
  return data;
}
function showError(text) {
  const area = document.querySelector("#error");
  if (area) { area.textContent = text; area.hidden = false; }
}
async function refreshBudget() {
  try {
    const data = await api("/api/budget" + (sessionId ? "?session_id=" + encodeURIComponent(sessionId) : ""));
    if (data.mock) { budgetBadge.textContent = "Mock · no model charges"; return; }
    const money = n => "$" + Number(n || 0).toFixed(2);
    budgetBadge.textContent = data.limit_usd === null ? `Session charges ${money(data.session_spent_usd)}` : `Shared charges ${money(data.spent_usd)} / ${money(data.limit_usd)}`;
    budgetBadge.title = `Session: ${money(data.session_spent_usd)}. Pending reservations: ${money(data.reserved_usd)}. Available: ${data.remaining_usd === null ? "uncapped" : money(data.remaining_usd)}. Shared with Paper2Learn.`;
  } catch { budgetBadge.textContent = "Usage unavailable · refresh to retry"; }
}
function mockNotice() { return config.mock || session?.mock ? '<p class="notice mock"><strong>Mock mode.</strong> Fake replies for rehearsal only. No model is called.</p>' : ""; }
function uploadPage() {
  app.innerHTML = `${mockNotice()}<section class="card"><h1>Talk through a research paper.</h1><p>Upload a paper, then ask questions in a conversation.</p><p class="subtle">This study condition provides paper Q&A. It does not generate visualizations, quizzes, or a learning guide.</p><form id="upload"><div class="field"><label for="paper">Research paper PDF</label><input id="paper" type="file" accept="application/pdf,.pdf" required><p class="subtle">Selectable text · up to 30 pages · up to 20 MB</p></div><div class="field"><label for="background">Your background (optional)</label><textarea id="background" maxlength="1000" placeholder="For example: I know basic statistics but have not studied language models."></textarea></div><p class="subtle">Your paper, background, and messages are sent to OpenRouter and its model provider when you ask a question. Local records include the PDF and conversation. Avoid personal information.</p><p class="error" id="error" hidden></p><button type="submit">Open paper conversation</button></form></section>`;
  document.querySelector("#upload").addEventListener("submit", async event => {
    event.preventDefault(); if (busy) return;
    const file = document.querySelector("#paper").files[0];
    if (!file || file.size > 20 * 1024 * 1024) { showError("Choose a PDF of at most 20 MB."); return; }
    busy = true; const button = event.target.querySelector("button"); button.disabled = true; button.textContent = "Reading PDF…";
    const form = new FormData(); form.append("file", file); form.append("background", document.querySelector("#background").value);
    try {
      session = await api("/api/sessions", {method:"POST", body:form}); sessionId = session.id;
      history.replaceState(null, "", "?session=" + sessionId); beginAccessChecks();
    } catch (error) { showError(error.message); }
    finally { busy = false; button.disabled = false; button.textContent = "Open paper conversation"; }
  });
}
function workspace() {
  if (!canLearn()) { lockLearning(); return; }
  clearInterval(poll); renderedRequests = "";
  const returnUrl = returnToStudy();
  const studyBar = studyAccess?.bound ? `<div class="study-timer-bar"><span>Learning time remaining <strong id="learning-countdown" role="timer">${timeLeft()}</strong></span>${returnUrl ? `<a href="${escape(returnUrl)}">Return to study / finish early</a>` : ""}</div>` : "";
  const paperControl = studyAccess?.bound ? '<button type="button" class="secondary" id="read-study-paper">Read PDF</button>' : `<a class="link-button secondary" href="${escape(session.pdf_url)}" target="_blank" rel="noopener noreferrer">Read PDF ↗</a><a href="/">New paper</a>`;
  app.innerHTML = `${studyBar}${mockNotice()}<div class="row spread"><div><h1>Paper conversation</h1><p class="paper-title">${escape(session.filename)}</p></div><div class="row">${paperControl}</div></div><section id="study-paper" hidden><button type="button" class="secondary" id="close-study-paper">Close PDF</button><div id="study-paper-frame"></div></section><p class="subtle">${escape(session.model_name)} · Ask about the paper’s ideas, methods, evidence, or limitations.</p><section id="messages" class="messages" aria-label="Conversation" aria-live="polite"></section><form id="composer"><label for="question">Your question</label><textarea id="question" maxlength="10000" required placeholder="What is the paper’s main idea?"></textarea><p class="error" id="error" hidden></p><div id="delivery"></div><div class="row spread"><span class="subtle" id="status">Replies are saved with this session.</span><button id="send" type="submit">Send question</button></div></form>`;
  document.querySelector("#read-study-paper")?.addEventListener("click", () => {
    if (!canLearn()) { lockLearning(); return; }
    document.querySelector("#study-paper").hidden = false;
    document.querySelector("#study-paper-frame").innerHTML = `<iframe title="Study paper PDF" src="${escape(session.pdf_url)}#toolbar=0"></iframe>`;
  });
  document.querySelector("#close-study-paper")?.addEventListener("click", () => {
    document.querySelector("#study-paper").hidden = true;
    document.querySelector("#study-paper-frame").replaceChildren();
  });
  document.querySelector("#question").value = stored("draft") || "";
  document.querySelector("#question").addEventListener("input", event => save("draft", event.target.value));
  document.querySelector("#composer").addEventListener("submit", event => {
    event.preventDefault(); if (busy) return;
    const pending = stored("delivery");
    if (pending) { sendRequest(pending); return; }
    const text = document.querySelector("#question").value.trim();
    if (text) sendRequest({request_id:crypto.randomUUID(), text});
  });
  renderMessages(); refreshBudget(); poll = setInterval(refreshSession, 1200);
}
function renderMessages() {
  if (!canLearn() || !document.querySelector("#messages")) return;
  const signature = JSON.stringify(session.requests);
  if (signature !== renderedRequests) {
    const retried = new Set(session.requests.map(r => r.retry_of).filter(Boolean));
    document.querySelector("#messages").innerHTML = session.requests.filter(r => !retried.has(r.request_id)).map(row => `<article class="message user"><span class="role">You</span>${escape(row.text)}</article><article class="message assistant"><span class="role">Paper assistant</span>${row.status === "complete" ? escape(row.answer) : row.status === "pending" ? "Preparing a reply…" : `<div class="error">${escape(row.error)}</div><button class="secondary retry" data-request="${escape(row.request_id)}" type="button">Retry · new model request</button>`}</article>`).join("") || '<p class="empty">Your paper is ready. Ask a question to begin.</p>';
    document.querySelectorAll(".retry").forEach(button => button.addEventListener("click", () => {
      if (busy || session.requests.some(r => r.status === "pending") || stored("delivery")) return;
      const row = session.requests.find(r => r.request_id === button.dataset.request);
      sendRequest({request_id:crypto.randomUUID(), text:row.text, retry_of:row.request_id});
    }));
    renderedRequests = signature;
  }
  const delivery = stored("delivery");
  const pending = session.requests.some(r => r.status === "pending");
  document.querySelector("#send").disabled = busy || pending;
  document.querySelector("#question").disabled = busy || pending || !!delivery;
  document.querySelector("#send").textContent = delivery ? "Retry delivery safely" : "Send question";
  document.querySelector("#status").textContent = pending ? "Waiting for a reply. You can reload this page safely." : "Replies are saved with this session.";
  document.querySelector("#delivery").textContent = delivery ? "The delivery outcome is not confirmed yet. Checking status; retrying delivery uses the same request ID and will not start a second model call." : "";
}
async function sendRequest(payload) {
  if (busy || !canLearn()) return;
  busy = true; save("delivery", payload); renderMessages();
  document.querySelector("#error").hidden = true;
  try {
    const next = await api(`/api/sessions/${sessionId}/chat`, {method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify(payload)});
    save("delivery", null);
    if (!canLearn()) return;
    session = next;
    if (!payload.retry_of) { document.querySelector("#question").value = ""; save("draft", null); }
  } catch (error) {
    // A definite validation/conflict rejection did not schedule this request.
    // Keep uncertain network/server outcomes for idempotent redelivery.
    if (error.status >= 400 && error.status < 500) save("delivery", null);
    showError(error.message + " Your question is kept; check the saved status before trying again.");
  }
  finally { busy = false; renderMessages(); refreshBudget(); }
}
async function refreshSession() {
  if (busy || !canLearn()) return;
  try {
    const next = await api(`/api/sessions/${sessionId}`);
    if (!canLearn()) return;
    session = next;
    const error = document.querySelector("#error");
    if (error?.textContent.startsWith("Connection interrupted.")) error.hidden = true;
    const delivery = stored("delivery");
    if (delivery && session.requests.some(r => r.request_id === delivery.request_id)) {
      save("delivery", null);
      if (!delivery.retry_of) { save("draft", null); document.querySelector("#question").value = ""; }
    }
    const wasPending = renderedRequests.includes('"pending"');
    renderMessages();
    if (wasPending && !session.requests.some(r => r.status === "pending")) refreshBudget();
  } catch (error) { showError("Connection interrupted. Saved replies remain on the server; reconnect and reload. " + error.message); }
}
async function start() {
  try {
    config = await api("/api/config");
    if (sessionId) { beginAccessChecks(); }
    else { uploadPage(); refreshBudget(); }
  } catch (error) { app.innerHTML = `<section class="card"><h1>Could not open this session.</h1><p class="error">${escape(error.message)}</p><p>Check the server and session link, then reload.</p><a href="/">Start a fresh session</a></section>`; }
}
start();
