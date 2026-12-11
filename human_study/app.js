"use strict";

const app = document.querySelector("#app");
const environment = document.querySelector("#environment");
const saveStatus = document.querySelector("#save-status");
const LEGACY_TOKEN_KEY = "paper2learn-human-study-token-v1";
let TOKEN_KEY;
let ENROLL_KEY;
let legacyCheckedKey;
let compatibilityTokenKey;
let initializationEpoch = 0;
let startupNotice = "";
const FEATURES = {
  guide: "Paper guide", chat: "Conversation with the chatbot", glossary: "Glossary",
  visuals: "Visualizations", practice_quiz: "Practice quizzes", equation: "Equations",
  picture: "Big picture", primer: "Primers", linkup: "Linkup", paper: "Original paper / PDF",
};
const RATING_LABELS = {
  confidence: ["Not at all confident", "Slightly confident", "Moderately confident", "Very confident", "Extremely confident"],
  clarity: ["Very unclear", "Somewhat unclear", "Neither clear nor unclear", "Somewhat clear", "Very clear"],
  ease: ["Very difficult", "Somewhat difficult", "Neither difficult nor easy", "Somewhat easy", "Very easy"],
  enjoyment: ["Not at all enjoyable", "Slightly enjoyable", "Moderately enjoyable", "Very enjoyable", "Extremely enjoyable"],
  reuse: ["Very unlikely", "Somewhat unlikely", "Neither likely nor unlikely", "Somewhat likely", "Very likely"],
  background_fit: ["Not at all well", "Slightly well", "Moderately well", "Very well", "Extremely well"],
};
const STAGE_NAMES = {
  paper_intro: "Before you begin", pre: "Before learning", ready: "Get ready",
  learning: "Learning time", learning_notes: "Learning finished", post: "After learning",
  application: "Apply what you learned", survey: "Your experience", final: "One last reflection",
};
const QUIZ_STAGES = ["pre", "post", "application"];
let config;
let state;
let busy = false;
let timerInterval;
let localStorageAvailable = true;
let lastTimerExpired = false;
let preparationEpoch = 0;
let preparationTimer;
let preparationReady = false;
let downloading = false;
let deadlineRefresh = false;
let serverClockOffset = 0;

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch]);
}

function readLocal(key, fallback = null) {
  try { const raw = localStorage.getItem(key); return raw ? JSON.parse(raw) : fallback; }
  catch { localStorageAvailable = false; return fallback; }
}

function writeLocal(key, value) {
  try { if (value === null) localStorage.removeItem(key); else localStorage.setItem(key, JSON.stringify(value)); }
  catch { localStorageAvailable = false; }
}

function draftKey() {
  return state ? `paper2learn-human-draft:${state.token}:${state.revision}` : ENROLL_KEY;
}

function draft() { return readLocal(draftKey(), {}); }
function checked(current, expected) { return current === expected ? " checked" : ""; }
function selected(current, expected) { return current === expected ? " selected" : ""; }
function numberOrNull(value) { return value === "" || value === null ? null : Number(value); }
function conditionName() { return state?.condition_label || (state?.condition === "baseline" ? "Paper chatbot" : "Paper2Learn"); }
function availableFeatures() { return state?.condition === "baseline" ? { chat: FEATURES.chat, paper: FEATURES.paper } : FEATURES; }
function paperContext() { return `<p class="paper-title">${escapeHtml(state.paper.title)}<br /><strong>Learning approach: ${escapeHtml(conditionName())}</strong></p>`; }

async function request(path, body) {
  let response;
  try {
    response = await fetch(path, {
      method: body === undefined ? "GET" : "POST",
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
  } catch {
    throw new Error("The study server could not be reached. Keep this page open and ask the facilitator to reconnect it. Your draft is still here.");
  }
  let data;
  try { data = await response.json(); }
  catch { throw new Error("The server returned an unreadable response. Your draft has not been cleared. Please try again."); }
  if (!response.ok) {
    if (response.status === 409 && data.state) {
      state = data.state;
      if (state.token) writeLocal(TOKEN_KEY, state.token);
      render();
      throw new Error("This step was already saved in another request or tab. The latest saved step is now shown.");
    }
    const error = new Error(data.error || "This step could not be saved. Please try again.");
    error.status = response.status;
    throw error;
  }
  return data;
}

function showError(message) {
  const error = document.querySelector("#form-error");
  if (error) { error.hidden = false; error.textContent = message; error.scrollIntoView({ block: "nearest", behavior: "auto" }); }
}

function setBusy(value) {
  busy = value;
  document.querySelectorAll("button[type=submit], #confirm-stop").forEach((button) => { button.disabled = value; });
  if (config?.self_serve && state?.stage === "ready" && !preparationReady) {
    const submit = document.querySelector("button[type=submit]");
    if (submit) submit.disabled = true;
  }
  app.setAttribute("aria-busy", String(value));
  if (!value && state?.stage === "learning") tick();
}

function button(label) { return `<div class="actions"><button class="primary" type="submit">${escapeHtml(label)} <span aria-hidden="true">→</span></button></div>`; }
function errorSlot() { return '<p id="form-error" class="error" role="alert" hidden></p>'; }
function optional() { return '<span class="optional">Optional</span>'; }

function selectField(name, label, values, current, hint = "", required = false) {
  return `<div class="field"><label for="${name}">${escapeHtml(label)} ${required ? '<span class="optional">Required</span>' : optional()}</label><select id="${name}" name="${name}"${required ? " required" : ""}><option value="">${required ? "Choose an answer" : "Prefer not to answer"}</option>${values.map(([value, text]) => `<option value="${escapeHtml(value)}"${selected(String(current ?? ""), String(value))}>${escapeHtml(text)}</option>`).join("")}</select>${hint ? `<p class="hint">${escapeHtml(hint)}</p>` : ""}</div>`;
}

function textArea(name, label, current, hint = "") {
  return `<div class="field"><label for="${name}">${escapeHtml(label)} ${optional()}</label><textarea id="${name}" name="${name}" rows="3" maxlength="2000">${escapeHtml(current)}</textarea>${hint ? `<p class="hint">${escapeHtml(hint)}</p>` : ""}</div>`;
}

function rating(name, question, current, required = false) {
  return `<fieldset class="rating"><legend>${escapeHtml(question)} ${required ? '<span class="optional">Required</span>' : optional()}</legend><div class="scale-row">${RATING_LABELS[name].map((label, index) => `<label class="scale-option"><span>${index + 1}</span><input type="radio" name="${name}" value="${index + 1}"${required ? " required" : ""}${checked(Number(current || 0), index + 1)} aria-label="${index + 1} — ${escapeHtml(label)}" /><span class="scale-label">${escapeHtml(label)}</span></label>`).join("")}</div>${required ? "" : `<button class="clear-rating" type="button" data-clear="${name}">Clear / skip this question</button>`}</fieldset>`;
}

function renderEnvironment() {
  const notices = [];
  if (startupNotice) notices.push(`<div class="environment" role="status">${escapeHtml(startupNotice)}</div>`);
  if (config?.demo || state?.demo) notices.push('<div class="environment"><strong>Practice run.</strong> Answers here won’t count toward the study.</div>');
  if (config && !config.ready) notices.push('<div class="environment"><strong>For the team:</strong> review the draft paper questions and answer keys before sessions.</div>');
  if (!localStorageAvailable) notices.push('<div class="environment">This browser cannot save a resume link. Keep this tab open; submitted answers are still saved by the study server.</div>');
  environment.innerHTML = notices.join("");
}

function progressMarkup() {
  if (!state || ["complete", "stopped"].includes(state.stage)) return "";
  const phase = state.stage === "final" ? 3 : ["paper_intro", "pre"].includes(state.stage) ? 0 : state.stage === "ready" || state.stage === "learning" ? 1 : ["learning_notes", "post", "application"].includes(state.stage) ? 2 : 3;
  return `<div class="stage-bar"><span><span class="session-code">${escapeHtml(state.participant_id)}</span> <strong>${state.stage === "final" ? "Both papers finished" : `Paper ${state.paper_index + 1} of ${state.paper_count || 2}`}</strong></span><button type="button" id="stop-study">Stop study</button></div><div class="progress" aria-label="${escapeHtml(STAGE_NAMES[state.stage] || state.stage)}">${[0, 1, 2, 3].map((n) => `<span class="${n < phase ? "done" : n === phase ? "current" : ""}"></span>`).join("")}</div>`;
}

function enrollMarkup(values) {
  const background = values.background || {};
  const experience = [[0, "None"], [1, "Introductory exposure"], [2, "Coursework or regular use"], [3, "Advanced study or work"]];
  return `<p class="eyebrow">Welcome · About 45–55 minutes</p><h1 tabindex="-1">Thanks for trying this with us.</h1><p class="intro">You’ll try a paper chatbot for one paper and Paper2Learn for another, then tell us how it went. Honest feedback—including what was confusing or didn’t work—will help us improve the project.</p>
    <ol class="steps"><li><span class="step-no">01</span><strong>Before</strong> A few short questions</li><li><span class="step-no">02</span><strong>Explore</strong> 10 minutes per paper</li><li><span class="step-no">03</span><strong>Reflect</strong> Questions and feedback</li></ol>
    <div class="notice"><p><strong>Join in if you’d like.</strong> ${config.require_complete_quizzes ? "Choose an answer for each quiz question; you can stop whenever you want." : "You can skip questions or stop whenever you want."} “I don’t know” is completely fine.</p><p>We’ll save your answers, timing, and feedback on this computer under a code, and may share results without names in our class report or presentation. No name or email is needed, and we don’t record audio or video. Both chatbots send the paper, your messages, and any background you give them to OpenRouter and its model providers. This questionnaire doesn’t use a model. Just ask us if you’d like your study responses deleted.</p></div>
    <form id="study-form">
    <div class="field"><label for="participant_id">Your code</label><select id="participant_id" name="participant_id" required><option value="">Choose the code we gave you</option>${(config.participants || []).map((id) => `<option value="${escapeHtml(id)}"${selected(values.participant_id, id)}>${escapeHtml(id)}</option>`).join("")}</select><p class="hint">Use the number assigned by the person who invited you. At the end, download your results and send the ZIP back to them.</p></div>
    <label class="checkline"><input name="consent" type="checkbox" required${values.consent ? " checked" : ""} /><span>I’ve read the above and I’m happy to take part.</span></label>
    <label class="checkline"><input name="quote_permission" type="checkbox"${values.quote_permission ? " checked" : ""} /><span>You may quote my feedback without my name in the course report or presentation. ${optional()}</span></label>
    <hr class="divider" /><h2>A little about your background</h2><p class="small">All background questions are optional.</p>
    ${selectField("field", "Which area best describes your background?", [["computer_science", "Computer science / AI"], ["nontechnical", "No technical background"], ["other", "Another background"]], background.field)}
    ${selectField("cs_experience", "Computer science / AI experience", experience, background.cs_experience)}
    ${selectField("ai_frequency", "How often do you use AI tools to learn?", [[0, "Never"], [1, "Occasionally"], [2, "Weekly"], [3, "Daily or almost daily"]], background.ai_frequency)}
    ${errorSlot()}${button("Begin study")}</form>`;
}

function introMarkup(values) {
  return `<p class="eyebrow">${state.paper_index ? "Your second paper" : "Your first paper"}</p><h1 tabindex="-1">Before you begin</h1>${paperContext()}<p class="intro">First, a few questions about what you already know. Please keep the paper and learning tools closed for now.</p><form id="study-form">
    ${selectField("prior_familiarity", "How familiar are you with this paper’s topic?", [[0, "0 · Not at all"], [1, "1 · Heard of it"], [2, "2 · Know some basics"], [3, "3 · Fairly familiar"], [4, "4 · Very familiar"]], values.prior_familiarity)}
    ${selectField("read_before", "Have you read this paper before?", [["no", "No"], ["yes", "Yes"], ["unsure", "Not sure"]], values.read_before)}
    ${rating("confidence", "How confident are you that you can explain this paper’s main idea?", values.confidence)}
    ${errorSlot()}${button("Continue to questions")}</form>`;
}

function quizMarkup(values) {
  const after = state.stage === "post";
  const application = state.stage === "application";
  const minutes = application ? Math.max(1, (state.paper.questions || []).length) : 3;
  const answers = values.answers || {};
  const heading = application ? "Apply what you learned" : after ? "What do you take away?" : "What do you know so far?";
  const instructions = application ? "These questions describe new situations. Use what you learned about the paper to choose the best answer."
    : after ? "You’ll see the same questions as before; no answers were shown in between." : "You are not expected to know every answer.";
  const next = application ? "Save answers and give feedback" : after ? "Save answers and continue" : "Save answers and get ready";
  return `<p class="eyebrow">${application ? "New situations" : after ? "After learning" : "Before learning"} · About ${minutes} minutes</p><h1 tabindex="-1">${heading}</h1>${paperContext()}<div class="notice"><strong>Please close the learning tools, the paper, and your notes.</strong> Answer on your own without other tools. ${config.require_complete_quizzes ? "Please answer every question; “I don’t know” is a valid answer." : "It’s fine to choose “I don’t know” or skip."} ${instructions}</div><form id="study-form">
    ${(state.paper.questions || []).map((q, index) => `<fieldset class="quiz-question"><legend><span class="question-number">Question ${index + 1} of ${state.paper.questions.length}</span>${escapeHtml(q.prompt)}</legend>${q.options.map((option) => `<label class="choice"><input type="radio" name="answer_${escapeHtml(q.id)}" value="${escapeHtml(option.id)}"${config.require_complete_quizzes ? " required" : ""}${checked(answers[q.id], option.id)} /><span>${escapeHtml(option.text)}</span></label>`).join("")}<label class="choice"><input type="radio" name="answer_${escapeHtml(q.id)}" value="dont_know"${config.require_complete_quizzes ? " required" : ""}${checked(answers[q.id], "dont_know")} /><span>I don’t know</span></label>${config.require_complete_quizzes ? "" : `<label class="choice skip"><input type="radio" name="answer_${escapeHtml(q.id)}" value=""${answers[q.id] === null ? " checked" : ""} /><span>Skip this question</span></label>`}</fieldset>`).join("")}
    <p class="small">${config.require_complete_quizzes ? "Every question needs an answer before continuing." : "Unanswered questions are saved as skipped."} Your score won’t be shown during the study.</p>${errorSlot()}${button(next)}</form>`;
}

function readyMarkup(values) {
  const baseline = state.condition === "baseline";
  const baseUrl = (config.conditions?.[state.condition]?.base_url || `http://localhost:${baseline ? "8768" : "5173"}`).replace(/\/$/, "");
  const preparation = baseline ? "the paper to finish loading" : "the paper’s guide to load";
  const tools = baseline ? "For this paper, use the chatbot and original PDF." : "Use any of the learning tools, the chat, or the original PDF. Choose tools and color lets you add or hide tools whenever you like.";
  if (config.self_serve) {
    return `<p class="eyebrow">Get ready to explore</p><h1 tabindex="-1">We’re preparing your learning page.</h1>${paperContext()}<p class="intro">Your paper is already selected. Preparation may take a few minutes; it does not use your ten minutes of learning time.</p><div class="notice"><strong>Your task:</strong> understand this paper’s main idea, how it works, what it found, and a limitation. Explore in the way that works for you using the assigned learning approach.<p>${tools}</p></div><div id="preparation-status" class="notice" role="status" aria-live="polite">Connecting to your learning page…</div><div class="actions" id="preparation-retry" hidden><button type="button" class="secondary" id="retry-preparation">Try again</button></div><form id="study-form"><input type="hidden" id="app_url" name="app_url" value="" /><div id="prepared-controls" hidden><p class="small">Start learning opens your page and starts the timer together. The page locks and returns here when time is up.</p>${button("Start learning")}</div>${errorSlot()}</form>`;
  }
  return `<p class="eyebrow">Get ready to explore</p><h1 tabindex="-1">Your learning time starts when you’re ready.</h1>${paperContext()}<p class="intro">We’ll give you your ${escapeHtml(conditionName())} link. Open it and wait for ${preparation}, then return here to start the timer.</p><div class="notice"><strong>Your task:</strong> understand this paper’s main idea, how it works, what it found, and a limitation. Explore in the way that works for you using the assigned learning approach.<p>${tools}</p></div><form id="study-form">
    <div class="field"><label for="app_url">Your ${escapeHtml(conditionName())} session link</label><input type="url" id="app_url" name="app_url" required value="${escapeHtml(values.app_url || state.app_url || "")}" placeholder="${escapeHtml(baseUrl)}/?session=…" autocomplete="off" spellcheck="false" /><p class="hint">Facilitator: use a fresh ${escapeHtml(conditionName())} session for this participant and this paper. Finish ${baseline ? "paper preparation" : "upload and guide preparation"} before starting the timer.</p></div>
    <div class="actions"><button type="button" id="open-app" class="secondary">Open learning page <span aria-hidden="true">↗</span></button></div>
    <label class="checkline"><input id="page-ready" type="checkbox" required${values.page_ready ? " checked" : ""} /><span>The learning page is open and ready.</span></label>
    ${errorSlot()}${button(`Start ${Math.round(state.learning_seconds / 60)}-minute learning period`)}</form>`;
}

function learningMarkup(values) {
  const safeUrl = safeLocalUrl(state.app_url);
  return `<p class="eyebrow">Learning time</p><h1 tabindex="-1">Explore at your own pace.</h1>${paperContext()}<p class="intro">${config.self_serve ? "Your learning time is running." : `Use ${escapeHtml(conditionName())} in your other tab.`} ${state.condition === "baseline" ? "Ask questions in the chatbot and read the original PDF." : "Try whichever learning tools work for you, chat, or read the original PDF. You can change your tools and color at any time."} ${config.enforce_learning_deadline ? "The learning page locks and returns here automatically when time is up." : "Return here when your time is up."} The timer continues if you switch tabs or reload this page.</p>
    <div class="timer-wrap" id="timer-wrap"><div class="timer-label">Time remaining</div><div class="timer" id="timer" role="timer" aria-live="off">10:00</div><div class="timer-subtitle" id="timer-subtitle">${Math.round(state.learning_seconds / 60)} minutes with ${escapeHtml(conditionName())}</div></div>
    ${safeUrl ? `<div class="actions"><a class="button secondary" href="${escapeHtml(safeUrl)}"${config.self_serve ? "" : ' target="_blank" rel="noopener noreferrer"'}>Return to learning page <span aria-hidden="true">↗</span></a></div>` : ""}
    <p id="time-finished" class="notice warning" role="status" hidden>Your learning time is up. Please close the learning page and the paper, then continue to the questions.</p>
    <form id="study-form"><details id="early-details"${values.early_reason ? " open" : ""}><summary>Need to finish before the timer ends?</summary><div class="field"><label for="early_reason">Briefly tell us why</label><textarea id="early_reason" name="early_reason" rows="2" maxlength="2000">${escapeHtml(values.early_reason)}</textarea><p class="hint">For example, a technical problem or needing to leave. We will record the actual time.</p></div></details>
    ${errorSlot()}${button("Finish learning")}</form>`;
}

function learningNotesMarkup(values) {
  return `<p class="eyebrow">Learning finished</p><h1 tabindex="-1">A quick note before the questions</h1>${paperContext()}<div class="notice"><strong>${config.enforce_learning_deadline && config.self_serve ? "Your learning session is now locked." : "Please close or hide the learning tools and the paper."}</strong> Your learning time has been recorded. Time on this page does not count toward learning.</div><form id="study-form">${textArea("interruptions", "Were there any interruptions or technical problems?", values.interruptions, "If there were none, leave this blank.")}${errorSlot()}${button("Continue to questions")}</form>`;
}

function surveyMarkup(values) {
  return `<p class="eyebrow">Your experience · About 2 minutes</p><h1 tabindex="-1">How was learning this paper?</h1>${paperContext()}<p class="intro">Tell us about the learning approach you just used. ${config.require_ratings ? "Please answer all six ratings. Feature choices and written comments are optional." : "All questions on this page are optional."}</p><form id="study-form">
    ${rating("confidence", "How confident are you that you can explain this paper’s main idea?", values.confidence, config.require_ratings)}
    ${rating("clarity", "How clear was the learning material?", values.clarity, config.require_ratings)}
    ${rating("ease", "How easy was it to find the information you needed?", values.ease, config.require_ratings)}
    ${rating("enjoyment", "How enjoyable was this experience?", values.enjoyment, config.require_ratings)}
    ${rating("reuse", "How likely are you to use this learning approach for another unfamiliar paper?", values.reuse, config.require_ratings)}
    ${rating("background_fit", "How well did this learning approach match your background?", values.background_fit, config.require_ratings)}
    <hr class="divider" /><fieldset><legend>Which features did you use? ${optional()}</legend><div class="feature-grid">${Object.entries(availableFeatures()).map(([value, text]) => `<label class="choice"><input type="checkbox" name="features" value="${value}"${(values.features || []).includes(value) ? " checked" : ""} /><span>${escapeHtml(text)}</span></label>`).join("")}</div><p class="hint">Select all that apply. Leave empty if you did not use any.</p></fieldset>
    <div class="field"><label for="most_helpful">Which feature helped you most? ${optional()}</label><select id="most_helpful" name="most_helpful"><option value="">Skip this question</option><option value="none"${selected(values.most_helpful, "none")}>None / not sure</option>${Object.entries(availableFeatures()).map(([value, text]) => `<option value="${value}"${selected(values.most_helpful, value)}${(values.features || []).includes(value) ? "" : " disabled"}>${escapeHtml(text)}</option>`).join("")}</select></div>
    ${textArea("confusing", "Was anything confusing or possibly incorrect? Give an example.", values.confusing)}
    ${textArea("adaptation", "What would you change about this learning approach?", values.adaptation)}
    ${errorSlot()}${button(state.paper_index + 1 < (state.paper_count || 2) ? "Save feedback and continue to paper 2" : "Save feedback and finish up")}</form>`;
}

function finalMarkup(values) {
  return `<p class="eyebrow">One last reflection</p><h1 tabindex="-1">Looking across both learning approaches</h1><p class="intro">You’ve used the paper chatbot for one paper and Paper2Learn for the other. ${config.require_final_preference ? "Please choose a preference; “No preference” or “Not sure” is fine. Written comments are optional." : "These final questions are optional."}</p><form id="study-form">${selectField("preferred_approach", "Which approach would you choose for another unfamiliar paper?", [["paper2learn", "Paper2Learn"], ["baseline", "Paper chatbot"], ["same", "No preference"], ["unsure", "Not sure"]], values.preferred_approach, "", config.require_final_preference)}${textArea("comparison", "Why? What worked differently across the two approaches?", values.comparison)}${textArea("improvement", "What one change would most improve either learning approach?", values.improvement)}${errorSlot()}${button("Finish study")}</form>`;
}

function doneMarkup() {
  const stopped = state.stage === "stopped";
  return `<div class="completion-icon" aria-hidden="true">${stopped ? "–" : "✓"}</div><p class="eyebrow">${escapeHtml(state.participant_id)} · ${stopped ? "Study stopped" : "Study complete"}</p><h1 tabindex="-1">${stopped ? "Your study has stopped." : "Thank you for your time."}</h1><p class="intro">${stopped ? "The answers you already submitted are saved. You do not need to finish the remaining steps." : "Your answers and feedback have been saved. They will help us understand what works and what needs improvement."}</p><div class="notice"><strong>One last step: send your results.</strong><p>Download your ${stopped ? "partial results" : "results"} below. Send this ZIP to the person who invited you. Your results stay on this computer until you send the file.</p><div class="actions"><button type="button" class="primary" id="download-results">Download results ZIP</button></div><p id="download-status" class="hint" role="status" aria-live="polite"></p></div><p class="small">You can download the file again from this page. If you would like your responses removed, tell the person who invited you your code: <strong>${escapeHtml(state.participant_id)}</strong>.</p>${config.demo ? '<p class="small">This was a practice run. Demo responses are kept separate from real study responses.</p>' : ""}<details><summary>Facilitator: prepare for the next participant</summary><p class="hint">This clears the resume link in this browser. It does not delete the saved study responses. Download the current participant’s results first.</p><div class="actions"><button type="button" class="secondary" id="new-participant">Start another participant</button></div></details>${errorSlot()}`;
}

function render() {
  clearInterval(timerInterval);
  clearTimeout(preparationTimer);
  preparationEpoch += 1;
  preparationReady = false;
  lastTimerExpired = false;
  if (state?.server_now) serverClockOffset = Date.parse(state.server_now) - Date.now();
  renderEnvironment();
  const values = draft();
  const contents = !state ? enrollMarkup(values)
    : state.stage === "paper_intro" ? introMarkup(values)
    : QUIZ_STAGES.includes(state.stage) ? quizMarkup(values)
    : state.stage === "ready" ? readyMarkup(values)
    : state.stage === "learning" ? learningMarkup(values)
    : state.stage === "learning_notes" ? learningNotesMarkup(values)
    : state.stage === "survey" ? surveyMarkup(values)
    : state.stage === "final" ? finalMarkup(values)
    : ["complete", "stopped"].includes(state.stage) ? doneMarkup()
    : '<h1 tabindex="-1">Please ask your facilitator for help.</h1><p>The study is on an unexpected step.</p>';
  app.innerHTML = `${progressMarkup()}<div class="card">${contents}</div>`;
  app.setAttribute("aria-busy", "false");
  document.title = `${state ? STAGE_NAMES[state.stage] || "Thank you" : "Welcome"} · Paper2Learn study`;
  saveStatus.textContent = state ? "Submitted steps saved on this computer" : "No name or email needed";
  bindEvents();
  if (config?.self_serve && state?.stage === "ready") prepareLearning();
  if (state?.stage === "learning") { tick(); timerInterval = setInterval(tick, 1000); }
  window.scrollTo({ top: 0, behavior: "auto" });
  document.querySelector("h1")?.focus({ preventScroll: true });
}

function responseFromForm() {
  const form = document.querySelector("#study-form");
  const fd = new FormData(form);
  const val = (name) => fd.get(name) || "";
  const num = (name) => numberOrNull(fd.get(name));
  if (!state) return { participant_id: val("participant_id"), consent: fd.has("consent"), quote_permission: fd.has("quote_permission"), background: { field: val("field"), cs_experience: num("cs_experience"), ai_frequency: num("ai_frequency") } };
  if (state.stage === "paper_intro") return { prior_familiarity: num("prior_familiarity"), read_before: val("read_before") || null, confidence: num("confidence") };
  if (QUIZ_STAGES.includes(state.stage)) return { answers: Object.fromEntries(state.paper.questions.map((q) => [q.id, val(`answer_${q.id}`) || null])) };
  if (state.stage === "ready") return { app_url: val("app_url").trim() };
  if (state.stage === "learning") return { early_reason: val("early_reason").trim() };
  if (state.stage === "learning_notes") return { interruptions: val("interruptions").trim() };
  if (state.stage === "survey") return { confidence: num("confidence"), clarity: num("clarity"), ease: num("ease"), enjoyment: num("enjoyment"), reuse: num("reuse"), background_fit: num("background_fit"), features: fd.getAll("features"), most_helpful: val("most_helpful") || null, confusing: val("confusing").trim(), adaptation: val("adaptation").trim() };
  if (state.stage === "final") return { preferred_approach: val("preferred_approach") || null, comparison: val("comparison").trim(), improvement: val("improvement").trim() };
  return {};
}

function saveDraft() {
  if (!document.querySelector("#study-form")) return;
  const response = responseFromForm();
  if (state?.stage === "ready" && document.querySelector("#page-ready")) response.page_ready = document.querySelector("#page-ready").checked;
  writeLocal(draftKey(), response);
  saveStatus.textContent = localStorageAvailable ? "Draft saved in this browser" : "Draft is in this tab; please keep it open";
}

function safeLocalUrl(raw) {
  try {
    const url = new URL(raw);
    if (!["http:", "https:"].includes(url.protocol) || !["localhost", "127.0.0.1", "[::1]"].includes(url.hostname) || url.username || url.password || !url.searchParams.get("session")) return null;
    return url.href;
  } catch { return null; }
}

async function prepareLearning(retry = false) {
  clearTimeout(preparationTimer);
  const epoch = ++preparationEpoch;
  const token = state.token;
  const revision = state.revision;
  const active = () => epoch === preparationEpoch && state?.token === token && state.stage === "ready";
  preparationReady = false;
  document.querySelector("#prepared-controls").hidden = true;
  document.querySelector("#preparation-retry").hidden = true;
  document.querySelector("h1").textContent = "We’re preparing your learning page.";
  document.querySelector("#preparation-status").textContent = "Preparing your paper and learning page. Your learning timer has not started.";
  setBusy(busy);
  const update = (result) => {
    if (!active()) return;
    const status = document.querySelector("#preparation-status");
    if (result.status === "ready") {
      const url = safeLocalUrl(result.app_url);
      if (!url) throw new Error("The learning page returned an invalid link. Please try again or contact the person who invited you.");
      preparationReady = true;
      document.querySelector("#app_url").value = url;
      document.querySelector("#prepared-controls").hidden = false;
      document.querySelector("h1").textContent = "Your learning page is ready.";
      status.textContent = "Ready! Start learning opens your page and begins your ten minutes.";
      setBusy(busy);
    } else if (result.status === "error") {
      status.textContent = result.message || "We couldn’t prepare the learning page.";
      const retryButton = document.querySelector("#retry-preparation");
      retryButton.dataset.retry = String(Boolean(result.can_retry));
      retryButton.textContent = result.can_retry ? "Try preparation again" : "Check again";
      document.querySelector("#preparation-retry").hidden = false;
    } else {
      status.textContent = result.message || "Preparing your paper and learning page. Your learning timer has not started.";
      preparationTimer = setTimeout(poll, 1000);
    }
  };
  const failed = (error) => {
    if (!active()) return;
    document.querySelector("#preparation-status").textContent = error.message;
    const retryButton = document.querySelector("#retry-preparation");
    retryButton.dataset.retry = "false";
    retryButton.textContent = "Reconnect";
    document.querySelector("#preparation-retry").hidden = false;
  };
  const poll = async () => {
    if (!active()) return;
    try { update(await request(`/api/preparation?token=${encodeURIComponent(token)}`)); }
    catch (error) { failed(error); }
  };
  try {
    // Recheck the live learning app on reload/reconnect before trusting a saved ready state.
    let result = retry ? await request("/api/prepare", { token, revision, retry: true })
      : await request(`/api/preparation?token=${encodeURIComponent(token)}`);
    if (result.status === "idle" && active()) result = await request("/api/prepare", { token, revision });
    update(result);
  }
  catch (error) { failed(error); }
}

async function downloadResults() {
  if (downloading || !state || !["complete", "stopped"].includes(state.stage)) return;
  downloading = true;
  const downloadButton = document.querySelector("#download-results");
  const status = document.querySelector("#download-status");
  const error = document.querySelector("#form-error");
  downloadButton.disabled = true;
  error.hidden = true;
  status.textContent = "Preparing your results ZIP…";
  try {
    const response = await fetch("/api/results", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ token: state.token }), cache: "no-store",
    });
    if (!response.ok) {
      const result = await response.json().catch(() => ({}));
      throw new Error(result.error || "Your results could not be downloaded. Please try again.");
    }
    const blob = await response.blob();
    const suppliedName = /filename="([^"]+)"/.exec(response.headers.get("Content-Disposition") || "")?.[1];
    const filename = suppliedName?.match(/^[a-zA-Z0-9_.-]+\.zip$/) ? suppliedName : `paper2learn-${state.participant_id}-results.zip`;
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
    status.textContent = `Download started: ${filename}. Send this ZIP to the person who invited you. You can download it again if needed.`;
  } catch (error) {
    status.textContent = "Your saved responses are still here.";
    showError(error instanceof TypeError ? "The study server could not be reached. Reconnect it, then try downloading again." : error.message);
  } finally {
    downloading = false;
    downloadButton.disabled = false;
  }
}

function elapsedSeconds() {
  if (!state?.learning_started_at) return 0;
  return Math.max(0, (Date.now() + serverClockOffset - Date.parse(state.learning_started_at)) / 1000);
}

function tick() {
  if (state?.stage !== "learning") return;
  const remaining = Math.max(0, Math.ceil(state.learning_seconds - elapsedSeconds()));
  const timer = document.querySelector("#timer");
  if (!timer) return;
  timer.textContent = `${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, "0")}`;
  const expired = remaining <= 0;
  document.querySelector("#timer-wrap").classList.toggle("expired", expired);
  document.querySelector("#time-finished").hidden = !expired;
  document.querySelector("#timer-subtitle").textContent = expired ? "Time to close the learning page and continue" : `${Math.round(state.learning_seconds / 60)} minutes with ${conditionName()}`;
  const reason = document.querySelector("#early_reason").value.trim();
  document.querySelector("button[type=submit]").disabled = busy || (!expired && !reason);
  if (expired && config.enforce_learning_deadline && !deadlineRefresh) refreshDeadline();
  if (expired && !lastTimerExpired) {
    document.title = "Learning time is up · Paper2Learn study";
    lastTimerExpired = true;
  }
}

async function refreshDeadline() {
  deadlineRefresh = true;
  const token = state?.token;
  try {
    const latest = await request(`/api/session?token=${encodeURIComponent(token)}`);
    if (state?.token === token) { state = latest; render(); }
  } catch (error) { showError("Your learning time has ended. Reconnecting to save the next step…"); }
  finally { deadlineRefresh = false; }
}

function bindEvents() {
  const form = document.querySelector("#study-form");
  form?.addEventListener("input", () => {
    if (state?.stage === "survey") syncHelpfulOptions();
    saveDraft();
    if (state?.stage === "learning") tick();
  });
  form?.addEventListener("change", saveDraft);
  form?.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (busy) return;
    const error = document.querySelector("#form-error");
    error.hidden = true;
    saveDraft();
    const response = responseFromForm();
    if (state?.stage === "ready" && config.self_serve && !preparationReady) { showError("Please wait until your learning page is ready."); return; }
    if (state?.stage === "ready" && !safeLocalUrl(response.app_url)) { showError(`Use the local ${conditionName()} link from your facilitator, including its ?session= value.`); return; }
    const oldDraftKey = draftKey();
    const openingLearning = state?.stage === "ready" && config.self_serve;
    setBusy(true);
    try {
      const next = state ? await request("/api/advance", { token: state.token, revision: state.revision, response }) : await request("/api/start", response);
      state = next.state || next;
      writeLocal(TOKEN_KEY, state.token);
      writeLocal(oldDraftKey, null);
      render();
      if (openingLearning && state.stage === "learning") {
        const url = safeLocalUrl(state.app_url);
        if (url) window.location.assign(url);
      }
    } catch (error) { showError(error.message); }
    finally { setBusy(false); }
  });
  document.querySelectorAll("[data-clear]").forEach((button) => button.addEventListener("click", () => {
    document.querySelectorAll(`input[name="${button.dataset.clear}"]`).forEach((input) => { input.checked = false; });
    saveDraft();
  }));
  document.querySelector("#stop-study")?.addEventListener("click", () => {
    document.querySelector("#stop-error").hidden = true;
    document.querySelector("#stop-dialog").showModal();
  });
  document.querySelector("#open-app")?.addEventListener("click", () => {
    const url = safeLocalUrl(document.querySelector("#app_url").value.trim());
    if (!url) { showError(`Enter the local ${conditionName()} link from your facilitator, including its ?session= value.`); return; }
    document.querySelector("#form-error").hidden = true;
    window.open(url, "_blank", "noopener,noreferrer");
  });
  document.querySelector("#retry-preparation")?.addEventListener("click", (event) => prepareLearning(event.currentTarget.dataset.retry === "true"));
  document.querySelector("#download-results")?.addEventListener("click", downloadResults);
  document.querySelector("#new-participant")?.addEventListener("click", () => {
    writeLocal(TOKEN_KEY, null); writeLocal(ENROLL_KEY, null); state = null; render();
  });
}

function syncHelpfulOptions() {
  const used = [...document.querySelectorAll('input[name="features"]:checked')].map((input) => input.value);
  const select = document.querySelector("#most_helpful");
  for (const option of select.options) {
    if (!option.value || option.value === "none") continue;
    option.disabled = !used.includes(option.value);
  }
  if (select.value && select.value !== "none" && !used.includes(select.value)) select.value = "";
}

document.querySelector("#cancel-stop").addEventListener("click", () => document.querySelector("#stop-dialog").close());
document.querySelector("#confirm-stop").addEventListener("click", async () => {
  if (busy || !state) return;
  const oldDraftKey = draftKey();
  setBusy(true);
  try {
    const next = await request("/api/stop", { token: state.token, revision: state.revision });
    state = next.state || next;
    writeLocal(oldDraftKey, null);
    document.querySelector("#stop-dialog").close();
    render();
  } catch (error) {
    const area = document.querySelector("#stop-error");
    area.textContent = error.message; area.hidden = false;
  } finally { setBusy(false); }
});

function selectStorage() {
  // Old running servers can still serve this updated JS before their next
  // restart. Give them a version/mode scope, then migrate it by validation once
  // the server supplies its durable database identity.
  const compatibilityId = `compat:${encodeURIComponent(config.version)}:${config.demo ? "demo" : "real"}`;
  const id = /^[a-f0-9]{32}$/.test(config.storage_id || "") ? config.storage_id : compatibilityId;
  TOKEN_KEY = `paper2learn-human-study-token-v2:${id}`;
  ENROLL_KEY = `paper2learn-human-study-enrollment-v2:${id}`;
  compatibilityTokenKey = `paper2learn-human-study-token-v2:${compatibilityId}`;
  legacyCheckedKey = `${TOKEN_KEY}:legacy-checked`;
}

function clearResumeFragment() {
  history.replaceState(null, "", window.location.pathname + window.location.search);
}

function archiveMissingToken(token) {
  const archiveKey = `${TOKEN_KEY}:previous`;
  const previous = readLocal(archiveKey, []);
  const tokens = Array.isArray(previous) ? previous : [];
  if (!tokens.includes(token)) writeLocal(archiveKey, [...tokens, token]);
  writeLocal(TOKEN_KEY, null);
}

function resumeError(error, explicit) {
  const missingLink = explicit && error.status === 404;
  app.innerHTML = `<div class="card"><h1>${missingLink ? "This link belongs to a different or unavailable study." : "We couldn’t reconnect to your study."}</h1><p class="error" role="alert">${escapeHtml(error.message)}</p><p>${missingLink ? "Your saved session in this study has not been changed. You can return to it, or ask the person who invited you to check the link." : "Your saved session and drafts have been kept. Keep the launcher running, then try again."}</p><div class="actions"><button type="button" id="retry-load">Try again</button><button class="secondary" type="button" id="reset-resume">${explicit ? "Return to this study" : "Use a different participant code"}</button></div></div>`;
  app.setAttribute("aria-busy", "false");
  renderEnvironment();
  document.querySelector("#retry-load").addEventListener("click", initialize);
  document.querySelector("#reset-resume").addEventListener("click", () => {
    if (explicit) {
      clearResumeFragment();
      initialize();
    } else {
      const token = readLocal(TOKEN_KEY);
      if (token) archiveMissingToken(token);
      writeLocal(legacyCheckedKey, true);
      state = null;
      render();
    }
  });
}

async function initialize() {
  const epoch = ++initializationEpoch;
  const active = () => epoch === initializationEpoch;
  clearInterval(timerInterval);
  clearTimeout(preparationTimer);
  preparationEpoch += 1;
  state = null;
  startupNotice = "";
  try {
    const resume = new URLSearchParams(window.location.hash.slice(1)).get("resume");
    const nextConfig = await request("/api/config");
    if (!active()) return;
    config = nextConfig;
    selectStorage();
    const saved = readLocal(TOKEN_KEY);
    let candidates = resume ? [{token: resume, source: "explicit"}]
      : saved ? [{token: saved, source: "scoped"}] : [];
    if (!resume && !saved && !readLocal(legacyCheckedKey, false)) {
      const older = compatibilityTokenKey === TOKEN_KEY ? null : readLocal(compatibilityTokenKey);
      const legacy = readLocal(LEGACY_TOKEN_KEY);
      candidates = [...new Set([older, legacy].filter(token => typeof token === "string" && token))]
        .map(token => ({token, source: "legacy"}));
    }
    for (const candidate of candidates) {
      try {
        const result = await request(`/api/session?token=${encodeURIComponent(candidate.token)}`);
        if (!active()) return;
        state = result.state || result;
        // A recovery link never replaces a good saved session until validated.
        writeLocal(TOKEN_KEY, state.token);
        writeLocal(legacyCheckedKey, true);
        if (resume) clearResumeFragment();
        render();
        return;
      } catch (error) {
        if (!active()) return;
        if (error.status !== 404 || candidate.source === "explicit") {
          resumeError(error, candidate.source === "explicit");
          return;
        }
        if (candidate.source === "scoped") archiveMissingToken(candidate.token);
        startupNotice = candidate.source === "legacy"
          ? "This is a different study from your earlier saved run. Choose your assigned code below; the earlier run is kept separately."
          : "That saved session is no longer available in this study. Choose your assigned code below. Earlier saved links and drafts have been kept.";
      }
    }
    // Keep legacy credentials for their original database. Never import their
    // enrollment draft into a new run, and don't retry them on every reload.
    writeLocal(legacyCheckedKey, true);
    render();
  } catch (error) {
    if (!active()) return;
    app.innerHTML = `<div class="card"><h1>The study is not connected yet.</h1><p class="error" role="alert">${escapeHtml(error.message)}</p><div class="actions"><button type="button" id="retry-load">Try again</button></div></div>`;
    app.setAttribute("aria-busy", "false");
    document.querySelector("#retry-load").addEventListener("click", initialize);
  }
}

window.addEventListener("hashchange", () => {
  if (new URLSearchParams(window.location.hash.slice(1)).has("resume")) initialize();
});

initialize();
