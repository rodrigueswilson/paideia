const byId = (id) => document.getElementById(id);
const status = byId("status");
let current = null;
let hintUsed = false;
let pendingAttempt = null;
let sessionEnd = 0;
let timerHandle = null;
let feedFilter = "all";
let revealCurrentAnswer = null;
const dockGrip = byId("dock-grip");
const dockSettings = byId("dock-settings");
const controlSizeSelect = byId("control-size");
const dockSide = byId("dock-side");
const controlSizes = [44, 52, 60, 68];
let controlSize = 52;

function updateGripLabel() {
  const side = document.body.classList.contains("left-handed") ? "left" : "right";
  dockGrip.setAttribute("aria-label", `Floating controls on ${side}, ${controlSize} pixel buttons. Drag sideways to move, up or down to resize; tap for settings`);
  dockSide.textContent = side === "right" ? "Move left" : "Move right";
}

function setLeftHanded(enabled) {
  document.body.classList.toggle("left-handed", enabled);
  updateGripLabel();
  try { localStorage.setItem("paideia-hand-preference", enabled ? "left" : "right"); } catch (_) { /* Storage may be unavailable. */ }
}

function setControlSize(size) {
  if (!controlSizes.includes(size)) return;
  controlSize = size;
  document.documentElement.style.setProperty("--phone-control-size", `${size}px`);
  document.documentElement.style.setProperty("--phone-action-width", `${78 + (size - 44) / 2}%`);
  controlSizeSelect.value = String(size);
  updateGripLabel();
  try { localStorage.setItem("paideia-control-size", String(size)); } catch (_) { /* Storage may be unavailable. */ }
}

try { setLeftHanded(localStorage.getItem("paideia-hand-preference") === "left"); }
catch (_) { setLeftHanded(false); }
try { setControlSize(Number(localStorage.getItem("paideia-control-size")) || 52); }
catch (_) { setControlSize(52); }
let dockDragStart = null;
let suppressGripClickUntil = 0;
dockGrip.addEventListener("pointerdown", (event) => {
  if (!window.matchMedia("(max-width: 700px)").matches) return;
  dockDragStart = { id: event.pointerId, x: event.clientX, y: event.clientY };
  dockGrip.setPointerCapture(event.pointerId);
});
dockGrip.addEventListener("pointerup", (event) => {
  if (!dockDragStart || dockDragStart.id !== event.pointerId) return;
  const dx = event.clientX - dockDragStart.x;
  const dy = event.clientY - dockDragStart.y;
  dockDragStart = null;
  if (Math.abs(dx) >= 48 && Math.abs(dx) > Math.abs(dy)) {
    setLeftHanded(dx < 0);
  } else if (Math.abs(dy) >= 32 && Math.abs(dy) > Math.abs(dx)) {
    const steps = Math.max(1, Math.round(Math.abs(dy) / 55));
    const index = controlSizes.indexOf(controlSize);
    setControlSize(controlSizes[Math.max(0, Math.min(controlSizes.length - 1, index + (dy < 0 ? steps : -steps)))]);
  } else {
    return;
  }
  dockSettings.hidden = true;
  dockGrip.setAttribute("aria-expanded", "false");
  suppressGripClickUntil = Date.now() + 500;
});
dockGrip.addEventListener("pointercancel", () => { dockDragStart = null; });
dockGrip.addEventListener("click", () => {
  if (Date.now() < suppressGripClickUntil) return;
  dockSettings.hidden = !dockSettings.hidden;
  dockGrip.setAttribute("aria-expanded", String(!dockSettings.hidden));
});
dockGrip.addEventListener("keydown", (event) => {
  if (event.key === "Enter" || event.key === " ") {
    event.preventDefault();
    dockGrip.click();
  } else if (event.key === "ArrowUp" || event.key === "ArrowDown") {
    event.preventDefault();
    const next = controlSizes.indexOf(controlSize) + (event.key === "ArrowUp" ? 1 : -1);
    setControlSize(controlSizes[Math.max(0, Math.min(controlSizes.length - 1, next))]);
  } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    setLeftHanded(event.key === "ArrowLeft");
  } else if (event.key === "Escape") {
    dockSettings.hidden = true;
    dockGrip.setAttribute("aria-expanded", "false");
  }
});
controlSizeSelect.addEventListener("change", () => setControlSize(Number(controlSizeSelect.value)));
dockSide.addEventListener("click", () => setLeftHanded(!document.body.classList.contains("left-handed")));
document.addEventListener("pointerdown", (event) => {
  if (event.target.closest(".page-nav")) return;
  dockSettings.hidden = true;
  dockGrip.setAttribute("aria-expanded", "false");
});

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}

function post(path, body = {}) {
  return request(path, { method: "POST", body: JSON.stringify(body) });
}

function say(message) { status.textContent = message; }

async function refresh() {
  const data = await request("/api/state");
  byId("posts-link").hidden = !data.private_feed;
  byId("home-brand").href = data.private_feed ? "/frameworks" : "/";
  for (const link of document.querySelectorAll("[data-graph-link]")) link.hidden = !data.knowledge_graph;
  byId("counts").textContent = `${data.summary.documents} document · ${data.summary.approved}/${data.summary.objects} approved objects · ${data.summary.attempts} attempts`;
  const list = byId("objects");
  list.replaceChildren();
  for (const object of data.objects) {
    const item = el("article", undefined, "object");
    item.append(el("h3", `Passage ${object.position + 1}`));
    item.append(el("blockquote", object.quote));
    item.append(el("p", object.question));
    item.append(el("p", `Fixture answer: ${object.expected_answer}`, "meta"));
    item.append(el("p", `Origin: ${object.origin} · PDF hash: ${object.document_id.slice(0, 12)} · extraction: ${object.extractor}`, "meta"));
    if (object.status === "approved") {
      item.append(el("span", "Approved", "badge"));
    } else {
      const button = el("button", "Approve for study");
      button.addEventListener("click", async () => {
        try {
          await post(`/api/objects/${encodeURIComponent(object.id)}/approve`);
          say(`Passage ${object.position + 1} approved.`);
          await refresh();
        } catch (error) { say(error.message); }
      });
      item.append(button);
    }
    list.append(item);
  }
  renderFeed(data.objects);
}

function feedItems(objects) {
  const approved = new Map(objects.filter((item) => item.status === "approved").map((item) => [item.position, item]));
  const items = [];
  if (approved.has(0)) {
    const source = approved.get(0);
    items.push({ type: "Excerpt", group: "read", author: "Synthetic source", initial: "S", context: "A synthetic note on learning · fixture", title: "Begin with the source", body: source.quote, origin: "Verbatim quotation · synthetic PDF, page 1", source, quote: true });
    items.push({ type: "Study guidance", group: "understand", author: "Paideia pilot", initial: "P", context: "Study guidance · synthetic lesson", title: "Recall before you look", body: "Try answering the question from memory first. Then compare your answer with the source passage.", origin: "Prototype study guidance · linked to synthetic PDF; not a quotation", source });
  }
  if (approved.has(1)) {
    const source = approved.get(1);
    items.push({ type: "Claim", group: "understand", author: "Synthetic source", initial: "S", context: "A synthetic note on learning · fixture", title: "A claim in the note", body: source.quote, origin: "Verbatim claim from synthetic PDF · page 1; not independently verified", source, quote: true });
  }
  if (approved.has(2)) {
    const source = approved.get(2);
    items.push({ type: "Question", group: "practice", author: "Paideia pilot", initial: "P", context: "Practice · synthetic lesson", title: "Check what stays with you", body: source.question, origin: "Fixture-authored retrieval question · answer hidden until study", source });
  }
  return items;
}

function showSource(source) {
  const content = document.createDocumentFragment();
  content.append(el("p", "A synthetic note on learning · PDF, page 1", "meta"));
  content.append(el("blockquote", source.quote));
  content.append(el("p", `Fixture-authored · document hash ${source.document_id.slice(0, 12)} · ${source.extractor}`, "meta"));
  if (window.matchMedia("(max-width: 1050px)").matches) {
    byId("dialog-content").replaceChildren(content);
    byId("source-dialog").showModal();
  } else {
    byId("source-content").replaceChildren(content);
    byId("source-content").hidden = false;
    byId("source-placeholder").hidden = true;
  }
}

function renderFeed(objects) {
  const posts = byId("feed-posts");
  posts.replaceChildren();
  byId("feed-start").disabled = feedFilter === "anki" || !objects.some((item) => item.status === "approved");
  if (feedFilter === "anki") {
    const empty = el("div", undefined, "empty-feed");
    empty.append(el("h3", "No Anki cards connected"));
    empty.append(el("p", "Anki cards will appear here after an Anki connection is approved. This synthetic pilot does not access your Anki collection."));
    posts.append(empty);
    return;
  }
  const items = feedItems(objects).filter((item) => feedFilter === "all" || item.group === feedFilter);
  if (!items.length) {
    const empty = el("div", undefined, "empty-feed");
    empty.append(el("h3", objects.some((item) => item.status === "approved") ? "No posts in this category yet" : "Your feed starts with a source"));
    empty.append(el("p", objects.some((item) => item.status === "approved") ? "Choose another category or approve another passage below." : "Import the bundled synthetic PDF and approve a passage below to see its posts here."));
    const prepareButton = el("button", "Go to source preparation");
    prepareButton.type = "button";
    prepareButton.addEventListener("click", () => {
      byId("studio-title").scrollIntoView({ behavior: "smooth", block: "start" });
      byId("import-btn").focus({ preventScroll: true });
    });
    empty.append(prepareButton);
    posts.append(empty);
    return;
  }
  for (const item of items) {
    const article = el("article", undefined, "feed-post");
    const top = el("div", undefined, "post-top");
    const identity = el("div", undefined, "post-identity");
    const avatar = el("span", item.initial, "post-avatar");
    avatar.setAttribute("aria-hidden", "true");
    const byline = el("div", undefined, "post-byline");
    byline.append(el("strong", item.author), el("span", item.context));
    identity.append(avatar, byline);
    top.append(identity, el("span", item.type, "post-type"));
    article.append(top, el("h3", item.title));
    article.append(el(item.quote ? "blockquote" : "p", item.body));
    article.append(el("p", item.origin, "post-origin"));
    const actions = el("div", undefined, "post-actions");
    const sourceButton = el("button", "View excerpt");
    sourceButton.type = "button";
    sourceButton.addEventListener("click", () => showSource(item.source));
    const studyButton = el("button", "Start lesson");
    studyButton.type = "button";
    studyButton.addEventListener("click", startFromFeed);
    const why = el("details", undefined, "post-why");
    why.append(el("summary", "Why shown"));
    why.append(el("p", "This post is linked to an approved passage in the bundled synthetic lesson. The prototype uses a fixed order; it does not personalize or infer mastery."));
    actions.append(sourceButton, studyButton, why);
    article.append(actions);
    posts.append(article);
  }
}

function startFromFeed() {
  byId("study-title").scrollIntoView({ behavior: "smooth", block: "start" });
  byId("start-btn").click();
}

byId("feed-start").addEventListener("click", startFromFeed);
byId("close-source").addEventListener("click", () => byId("source-dialog").close());
document.querySelectorAll(".filter").forEach((button) => button.addEventListener("click", async () => {
  feedFilter = button.dataset.filter;
  document.querySelectorAll(".filter").forEach((candidate) => {
    const active = candidate === button;
    candidate.classList.toggle("active", active);
    candidate.setAttribute("aria-pressed", String(active));
  });
  try { renderFeed((await request("/api/state")).objects); } catch (error) { say(error.message); }
}));

byId("import-btn").addEventListener("click", async () => {
  try {
    const result = await post("/api/import-sample");
    say(`Synthetic PDF imported. ${result.objects.length} draft objects are ready for inspection.`);
    await refresh();
  } catch (error) { say(error.message); }
});

function tick() {
  const remaining = Math.max(0, Math.ceil((sessionEnd - Date.now()) / 1000));
  byId("timer").textContent = `${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, "0")}`;
  if (remaining === 0) {
    clearInterval(timerHandle);
    byId("timer").textContent = "Session time reached";
  }
}

async function showNext() {
  const data = await request("/api/next");
  const card = byId("study-card");
  card.replaceChildren();
  card.hidden = false;
  card.dataset.side = "front";
  revealCurrentAnswer = null;
  current = data.next;
  hintUsed = false;
  pendingAttempt = null;
  if (!current) {
    card.append(el("p", "No pending questions. Approve more passages or start another session later."));
    return;
  }
  const face = el("div", undefined, "card-face");
  face.append(el("p", "Question", "card-side-label"));
  face.append(el("p", current.question, "question"));
  face.append(el("p", current.rationale, "meta card-rationale"));
  const hint = el("button", "Show source passage as hint");
  let hintDisplay = hint;
  hint.addEventListener("click", () => {
    hintUsed = true;
    hintDisplay = el("blockquote", current.quote);
    hint.replaceWith(hintDisplay);
  });
  face.append(hint);
  card.append(face);
  const controls = el("div", undefined, "card-controls");
  const actions = el("div", undefined, "card-actions");
  const keyboardHint = el("p", "Press Space or Enter to reveal when this card is focused.", "meta keyboard-hint");
  const reveal = el("button", "Show answer", "primary reveal-button");
  reveal.type = "button";
  revealCurrentAnswer = () => {
    if (card.dataset.side === "back") return;
    card.dataset.side = "back";
    hintDisplay.remove();
    keyboardHint.remove();
    const answer = el("div", undefined, "answer");
    answer.tabIndex = -1;
    answer.append(el("p", "Answer", "card-side-label"));
    answer.append(el("p", current.expected_answer));
    face.append(answer);
    actions.replaceChildren();
    controls.prepend(el("p", "How did you do? Choose a Paideia self-rating.", "meta rating-prompt"));
    addRatings(actions);
    actions.append(skip);
    answer.focus();
  };
  reveal.addEventListener("click", revealCurrentAnswer);
  const skip = el("button", "Skip");
  skip.addEventListener("click", () => rate("skip"));
  actions.append(reveal, skip);
  controls.append(keyboardHint, actions);
  card.append(controls);
  card.focus();
}

document.addEventListener("keydown", (event) => {
  if ((event.key === " " || event.key === "Enter") && event.target === byId("study-card") && revealCurrentAnswer) {
    event.preventDefault();
    revealCurrentAnswer();
  }
});

function addRatings(card) {
  const row = el("div", undefined, "rating-row");
  for (const [value, label] of [
    ["matched", "My answer matched"], ["partial", "Partly matched"], ["not_yet", "Not yet"],
  ]) {
    const button = el("button", label);
    button.addEventListener("click", () => rate(value));
    row.append(button);
  }
  card.append(row);
}

async function rate(rating) {
  if (!current) return;
  if (!pendingAttempt) {
    pendingAttempt = {
      attempt_id: crypto.randomUUID(), event_id: crypto.randomUUID(),
      presentation_id: current.presentation_id, object_id: current.id,
      object_version: current.version, rating, used_hint: hintUsed,
    };
  }
  try {
    await post("/api/attempts", pendingAttempt);
    say("Attempt saved. Your typed answer was not collected.");
    await refresh();
    await showNext();
  } catch (error) {
    say(`${error.message}. Retry uses the same attempt ID.`);
    const retry = el("button", "Retry saving");
    retry.addEventListener("click", () => rate(rating));
    byId("study-card").append(retry);
  }
}

byId("start-btn").addEventListener("click", async () => {
  sessionEnd = Date.now() + Number(byId("minutes").value) * 60000;
  clearInterval(timerHandle);
  timerHandle = setInterval(tick, 1000);
  tick();
  try { await showNext(); } catch (error) { say(error.message); }
});

refresh().catch((error) => say(error.message));
