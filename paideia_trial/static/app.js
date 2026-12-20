const get = (id) => document.getElementById(id);
let pages = [];
let objects = [];
let current = null;
let hintUsed = false;
let pendingAttempt = null;
let sessionEnd = 0;
let timerHandle = null;

function el(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function say(value) { get("status").textContent = value; }

async function request(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status})`);
  return data;
}

function post(path, body = {}) { return request(path, { method: "POST", body: JSON.stringify(body) }); }

function showPage() {
  const page = pages.find((item) => item.page_number === Number(get("page").value));
  get("page-text").textContent = page ? page.text : "";
}

function renderDrafts() {
  const list = get("drafts");
  list.replaceChildren();
  for (const item of objects) {
    const article = el("article", undefined, "object");
    article.append(el("h3", `Question ${item.position + 1} · page ${item.page_number} · ${item.status}`));
    article.append(el("blockquote", item.quote));
    article.append(el("p", item.question));
    article.append(el("p", `Expected answer: ${item.expected_answer}`));
    article.append(el("p", `${item.origin} · document ${item.document_id.slice(0, 12)} · ${item.extractor}`, "meta"));
    if (item.status === "draft") {
      const button = el("button", "Approve for study");
      button.addEventListener("click", async () => {
        try {
          await post(`/api/objects/${encodeURIComponent(item.id)}/approve`);
          say("Question approved.");
          await refresh();
        } catch (error) { say(error.message); }
      });
      article.append(button);
    }
    list.append(article);
  }
}

function renderFeed() {
  const feed = get("posts");
  feed.replaceChildren();
  const approved = objects.filter((item) => item.status === "approved");
  if (!approved.length) { feed.append(el("p", "Approve a question to populate the feed.")); return; }
  for (const item of approved) {
    const article = el("article", undefined, "post");
    article.append(el("p", `Source excerpt · PDF page ${item.page_number}`, "meta"));
    article.append(el("blockquote", item.quote));
    article.append(el("p", `Practice question: ${item.question}`));
    article.append(el("p", "Shown because you approved this source-grounded question. Order is fixed; no mastery is inferred.", "meta"));
    const button = el("button", "Start lesson");
    button.addEventListener("click", () => { get("study").scrollIntoView(); get("start").click(); });
    article.append(button);
    feed.append(article);
  }
}

async function refresh() {
  const data = await request("/api/state");
  objects = data.objects;
  get("source-meta").textContent = `${data.meta.source_label} · ${data.summary.documents} document · deletion due ${new Date(data.meta.delete_after).toLocaleString()}`;
  get("counts").textContent = `${data.summary.approved}/${data.summary.objects} approved questions · ${data.summary.attempts} attempts`;
  if (data.expired) say("Retention date passed. Stop this server and run the delete command.");
  renderDrafts();
  renderFeed();
}

get("page").addEventListener("change", showPage);
get("question-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await post("/api/questions", {
      page_number: Number(get("page").value),
      quote: get("quote").value,
      question: get("question").value,
      expected_answer: get("answer").value,
    });
    get("question-form").reset();
    say("Draft saved. Review its passage and answer before approval.");
    await refresh();
  } catch (error) { say(error.message); }
});

function tick() {
  const remaining = Math.max(0, Math.ceil((sessionEnd - Date.now()) / 1000));
  get("timer").textContent = remaining ? `${Math.floor(remaining / 60)}:${String(remaining % 60).padStart(2, "0")}` : "Session time reached";
  if (!remaining) clearInterval(timerHandle);
}

async function showNext() {
  const data = await request("/api/next");
  current = data.next;
  hintUsed = false;
  pendingAttempt = null;
  const card = get("study-card");
  card.replaceChildren();
  card.hidden = false;
  if (!current) { card.append(el("p", "No pending questions. Approve another question or return later.")); return; }
  card.append(el("p", "Question", "meta"), el("h3", current.question), el("p", current.rationale, "meta"));
  const hint = el("button", "Show source passage as hint");
  hint.addEventListener("click", () => { hintUsed = true; hint.replaceWith(el("blockquote", current.quote)); });
  card.append(hint);
  const reveal = el("button", "Show answer");
  reveal.addEventListener("click", () => {
    reveal.remove();
    card.append(el("h3", "Expected answer"), el("p", current.expected_answer));
    for (const [rating, label] of [["matched", "My answer matched"], ["partial", "Partly matched"], ["not_yet", "Not yet"]]) {
      const button = el("button", label);
      button.addEventListener("click", () => rate(rating));
      card.append(button);
    }
  });
  const skip = el("button", "Skip");
  skip.addEventListener("click", () => rate("skip"));
  card.append(reveal, skip);
  card.focus();
}

async function rate(rating) {
  if (!current) return;
  if (!pendingAttempt) {
    pendingAttempt = { attempt_id: crypto.randomUUID(), event_id: crypto.randomUUID(),
      presentation_id: current.presentation_id, object_id: current.id,
      object_version: current.version, rating, used_hint: hintUsed };
  }
  try {
    await post("/api/attempts", pendingAttempt);
    say("Self-rating saved. No typed answer was collected.");
    await refresh();
    await showNext();
  } catch (error) { say(`${error.message}. Retry keeps the same attempt ID.`); }
}

get("start").addEventListener("click", async () => {
  sessionEnd = Date.now() + Number(get("minutes").value) * 60000;
  clearInterval(timerHandle);
  timerHandle = setInterval(tick, 1000);
  tick();
  try { await showNext(); } catch (error) { say(error.message); }
});

async function init() {
  const data = await request("/api/pages");
  pages = data.pages;
  const select = get("page");
  for (const page of pages) {
    const option = el("option", `Page ${page.page_number}`);
    option.value = String(page.page_number);
    select.append(option);
  }
  showPage();
  await refresh();
}
init().catch((error) => say(error.message));
