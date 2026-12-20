const byId = (id) => document.getElementById(id);
const authors = new Intl.ListFormat("en", { type: "conjunction" });
let feed = [];
let sourcePort = 8767;
let ankiState = "not_configured";
let ankiCursor = null;
let loadingAnki = false;
let ankiResults = [];
let ankiSearchCursor = null;
let ankiSearchLoading = false;
let ankiSearchEpoch = 0;
let ankiSearchTimer = null;
let undoToken = null;
let undoTimer = null;
const reviewedCards = new Map();
let filter = "all";
let feedQuery = "";
let ankiQuery = "";
let shown = 0;
let focusReview = false;
let focusIndex = 0;
let studyNow = false;
let studyCard = null;
let studyCounts = null;
const PAGE_SIZE = 24;
const dockGrip = byId("dock-grip");
const dockSettings = byId("dock-settings");
const dockSide = byId("dock-side");
const controlSizeSelect = byId("control-size");
const controlSizes = [44, 52, 60, 68];
let controlSize = 52;

function updateGripLabel() {
  const side = document.body.classList.contains("left-handed") ? "left" : "right";
  dockGrip.setAttribute("aria-label", `Anki controls on ${side}, ${controlSize} pixel buttons. Drag sideways to move, up or down to resize; tap for settings`);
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
  if (!window.matchMedia("(max-width: 760px)").matches) return;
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
  if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
    event.preventDefault();
    setLeftHanded(event.key === "ArrowLeft");
  } else if (event.key === "ArrowUp" || event.key === "ArrowDown") {
    event.preventDefault();
    const next = controlSizes.indexOf(controlSize) + (event.key === "ArrowUp" ? 1 : -1);
    setControlSize(controlSizes[Math.max(0, Math.min(controlSizes.length - 1, next))]);
  } else if (event.key === "Escape") {
    dockSettings.hidden = true;
    dockGrip.setAttribute("aria-expanded", "false");
  }
});
controlSizeSelect.addEventListener("change", () => setControlSize(Number(controlSizeSelect.value)));
dockSide.addEventListener("click", () => setLeftHanded(!document.body.classList.contains("left-handed")));
document.addEventListener("pointerdown", (event) => {
  if (event.target.closest(".handed-dock")) return;
  dockSettings.hidden = true;
  dockGrip.setAttribute("aria-expanded", "false");
});

function el(tag, value, className) {
  const node = document.createElement(tag);
  if (value !== undefined) node.textContent = value;
  if (className) node.className = className;
  return node;
}

function link(label, href) {
  const node = el("a", label);
  node.href = href;
  node.target = "_blank";
  node.rel = "noopener noreferrer";
  return node;
}

function sourceLink(source) {
  const row = el("li", undefined, "source");
  const names = Array.isArray(source.authors) && source.authors.length ? authors.format(source.authors) : "Source";
  const year = source.year ? ` (${source.year})` : "";
  const page = source.book_pdf_page
    ? `chapter PDF p. ${source.page}, book PDF p. ${source.book_pdf_page}`
    : `PDF p. ${source.page}`;
  const label = `${names}${year}. ${source.label}. ${page}`;
  if (typeof source.pdf_id === "string" && source.pdf_id.startsWith("pdf:")) {
    row.append(link(label, `http://127.0.0.1:${sourcePort}/api/frameworks/graph/pdf/${encodeURIComponent(source.pdf_id.slice(4))}#page=${source.page}`));
  } else row.append(el("span", label));
  return row;
}

function postCitation(citation) {
  const names = Array.isArray(citation.authors) && citation.authors.length ? authors.format(citation.authors) : "Source";
  const year = citation.year ? ` (${citation.year})` : "";
  const pages = Array.isArray(citation.pages) ? citation.pages.join(", ") : "";
  const pageLabel = citation.pages?.length === 1 ? "p." : "pp.";
  return `${names}${year}. ${citation.title || "Untitled source"}${pages ? ` · original PDF ${pageLabel} ${pages}` : ""}`;
}

function tags(values) {
  const wrapper = el("div", undefined, "tags");
  for (const value of values.slice(0, 8)) wrapper.append(el("span", value, "tag"));
  return wrapper;
}

function details(label, build) {
  const node = el("details");
  node.append(el("summary", label));
  build(node);
  return node;
}

function setUndoToken(token) {
  clearTimeout(undoTimer);
  undoToken = token || null;
  byId("anki-undo").hidden = !undoToken;
  byId("anki-undo-hint").hidden = !undoToken;
  const feedback = byId("review-feedback");
  if (!feedback.hidden && feedback.dataset.undoToken && feedback.dataset.undoToken !== undoToken) feedback.hidden = true;
  const localUndo = !feedback.hidden && !!undoToken && feedback.dataset.undoToken === undoToken;
  byId("review-feedback-undo").hidden = !localUndo;
  byId("review-feedback-hint").hidden = !localUndo;
  if (undoToken) undoTimer = setTimeout(() => setUndoToken(null), 60000);
}

function showReviewFeedback(message, token) {
  const feedback = byId("review-feedback");
  feedback.dataset.undoToken = token || "";
  byId("review-feedback-message").textContent = message;
  feedback.hidden = false;
  setUndoToken(token);
}

async function focusNextAnkiCard(card) {
  if (studyNow && filter === "anki_card") {
    await loadStudyQueue();
    return;
  }
  if (focusReview && filter === "anki_card") {
    if (!await moveFocusedCard(1)) card.focus();
    return;
  }
  const findNext = () => {
    let next = card.nextElementSibling;
    while (next && (!next.classList.contains("anki-card") || next.classList.contains("anki-reviewed"))) next = next.nextElementSibling;
    return next;
  };
  let next = findNext();
  if (!next && shown < visibleItems().length) { render(); next = findNext(); }
  if (!next && activeCursor()) { await loadAnkiPage(); next = findNext(); }
  (next || card).focus();
}

async function postAnkiAction(path, body) {
  const response = await fetch(path, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
  });
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Anki did not complete the action");
  return result;
}

function correctionDetails(correction) {
  return details("About this wording correction", (panel) => {
    panel.append(el("p", correction.note, "summary"));
    panel.append(el("p", `Original reviewed wording: ${correction.original}`));
  });
}

function postCard(item, card) {
  card.append(el("h3", item.title || "Untitled approved post"));
  if (item.objective) card.append(el("p", item.objective));
  if (item.prompt) card.append(el("p", `Recall prompt: ${item.prompt}`, "summary"));
  const concepts = (item.concepts || []).map((value) => value.title).filter(Boolean);
  if (concepts.length) card.append(tags(concepts));
  if (item.claims?.length) {
    card.append(details(`${item.claims.length} reviewed claims and citations`, (panel) => {
      const list = el("ul");
      for (const claim of item.claims) {
        const row = el("li");
        row.append(el("p", claim.text));
        if (claim.editorial_correction) row.append(correctionDetails(claim.editorial_correction));
        for (const citation of claim.citations || []) row.append(el("p", postCitation(citation), "source"));
        list.append(row);
      }
      panel.append(list);
    }));
  }
  card.append(el("p", "Approved study post · current source checks", "summary"));
  card.append(link("Open the full post and practice recall", `http://127.0.0.1:${sourcePort}/frameworks?post=${encodeURIComponent(item.id)}`));
}

function claimCard(item, card) {
  card.append(el("h3", item.text));
  card.append(el("p", item.status === "qualified" ? "Qualified reviewed claim — read the evidence before using it." : "Supported reviewed claim", item.status === "qualified" ? "qualified" : "summary"));
  if (item.editorial_correction) card.append(correctionDetails(item.editorial_correction));
  const concepts = (item.concepts || []).map((value) => value.label).filter(Boolean);
  if (concepts.length) card.append(tags(concepts));
  card.append(details(`${item.sources.length} reviewed source ${item.sources.length === 1 ? "page" : "pages"}`, (panel) => {
    const list = el("ul");
    for (const source of item.sources) list.append(sourceLink(source));
    if (!item.sources.length) list.append(el("li", "Open the reviewed graph for the current evidence context."));
    panel.append(list);
  }));
}

function conceptCard(item, card) {
  card.append(el("h3", item.title));
  card.append(el("p", `${item.claim_count} related reviewed ${item.claim_count === 1 ? "claim" : "claims"}`, "summary"));
  if (item.profile) {
    card.append(el("p", item.profile.definition));
    if (item.profile.editorial_correction) card.append(correctionDetails(item.profile.editorial_correction));
    if (item.profile.sources?.length) {
      card.append(details("Definition source pages", (panel) => {
        const list = el("ul");
        for (const source of item.profile.sources) list.append(sourceLink(source));
        panel.append(list);
      }));
    }
    if (item.profile.example) {
      const label = item.profile.example.kind === "source" ? "Example from the sources" : "Illustrative example";
      card.append(details(label, (panel) => {
        panel.append(el("p", item.profile.example.text));
        if (item.profile.example.interpretation) panel.append(el("p", `Interpretation: ${item.profile.example.interpretation}`, "summary"));
        if (item.profile.example.sources?.length) {
          const list = el("ul");
          for (const source of item.profile.example.sources) list.append(sourceLink(source));
          panel.append(list);
        }
      }));
    }
    if (item.profile.practice) card.append(details("Suggested application", (panel) => panel.append(el("p", item.profile.practice))));
  } else {
    card.append(el("p", "Concept label is available; a source-backed definition is awaiting review.", "summary"));
  }
}

function ankiCard(item, card) {
  card.tabIndex = 0;
  card.classList.add("anki-card");
  card.dataset.ankiId = String(item.id);
  card.setAttribute("aria-label", `Anki card: ${item.front}`);
  const recentRating = reviewedCards.get(item.id);
  const front = el("div", undefined, "anki-front");
  front.innerHTML = item.front_html || "";
  if (!front.textContent.trim() && !front.querySelector("img, audio")) front.textContent = item.front;
  card.append(front);
  const stateLabels = { reviewing: "Current review card", new: "New card", learning: "Learning card",
                        review: "Review card", suspended: "Suspended card", buried: "Buried card" };
  const stateLine = el("p", `${stateLabels[item.state] || "Card"} in Anki · ${item.deck}`, "summary");
  card.append(stateLine);
  const review = el("div", undefined, "anki-review");
  const controls = el("div", undefined, "anki-controls");
  const reveal = el("button", "Show answer", "anki-action");
  reveal.type = "button";
  reveal.setAttribute("aria-keyshortcuts", "Space Enter");
  controls.append(reveal);
  review.append(controls);
  const cardNotice = el("p", undefined, "anki-card-notice");
  cardNotice.setAttribute("role", "alert");
  cardNotice.hidden = true;
  review.append(cardNotice);
  const refreshAfterError = el("button", "Refresh cards", "anki-action anki-secondary");
  refreshAfterError.type = "button";
  refreshAfterError.hidden = true;
  refreshAfterError.addEventListener("click", async () => {
    await load();
    const updated = [...byId("items").querySelectorAll(".anki-card")]
      .find((candidate) => candidate.dataset.ankiId === String(item.id));
    (updated || byId("search")).focus({ preventScroll: true });
  });
  review.append(refreshAfterError);
  const showCardNotice = (message) => {
    cardNotice.textContent = message;
    cardNotice.hidden = false;
  };
  let ratingButtons = [];
  let reviewSubmitted = !!recentRating;
  card.addEventListener("keydown", (event) => {
    if (event.target !== card || reviewSubmitted || event.altKey || event.ctrlKey || event.metaKey || event.repeat) return;
    if (!ratingButtons.length && (event.key === " " || event.key === "Enter")) {
      event.preventDefault();
      if (!reveal.disabled) reveal.click();
    } else if (ratingButtons.length && (/^[1-4]$/.test(event.key) || event.key === " " || event.key === "Enter")) {
      const choice = event.key === " " || event.key === "Enter"
        ? ratingButtons.find((button) => button.dataset.rating === "good")
        : ratingButtons[Number(event.key) - 1];
      if (choice && !choice.disabled) {
        event.preventDefault();
        choice.click();
      }
    }
  });
  reveal.addEventListener("click", async () => {
    reveal.disabled = true;
    cardNotice.hidden = true;
    byId("review-feedback").hidden = true;
    const started = performance.now();
    try {
      const response = await fetch("/api/anki/reveal", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ card_id: item.id }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not reveal Anki card");
      const answer = el("div", undefined, "anki-answer");
      const answerBody = el("div", undefined, "anki-face");
      answerBody.innerHTML = result.answer_html || "";
      if (!answerBody.textContent.trim() && !answerBody.querySelector("img, audio")) {
        answerBody.textContent = result.answer || "This card has no text answer. Open it in Anki.";
      }
      answer.append(el("h4", "Answer"), answerBody);
      const ratings = el("div", undefined, "anki-ratings");
      for (const option of result.answers) {
        const rating = el("button", undefined, "anki-action");
        rating.type = "button";
        rating.dataset.rating = option.rating;
        const shortcut = ratings.childElementCount + 1;
        rating.setAttribute("aria-keyshortcuts", String(shortcut));
        rating.append(el("strong", `${shortcut} · ${option.rating[0].toUpperCase() + option.rating.slice(1)}`));
        rating.append(el("span", option.label, "summary"));
        rating.addEventListener("click", async () => {
          for (const control of ratings.querySelectorAll("button")) control.disabled = true;
          let graded;
          try {
            const response = await fetch("/api/anki/grade", {
              method: "POST", headers: { "Content-Type": "application/json" },
              body: JSON.stringify({permit: result.permit, rating: option.rating,
                                    elapsed_ms: Math.min(3600000, Math.round(performance.now() - started))}),
            });
            graded = await response.json();
            if (!response.ok) throw new Error(graded.error || "Anki did not record the review");
          } catch (error) {
            showCardNotice(`${error.message} Refresh cards to confirm this card's state before another rating.`);
            refreshAfterError.hidden = false;
            refreshAfterError.focus({ preventScroll: true });
            return;
          }
          const ratingName = option.rating[0].toUpperCase() + option.rating.slice(1);
          reviewSubmitted = true;
          ratingButtons = [];
          reviewedCards.set(item.id, ratingName);
          card.classList.add("anki-reviewed");
          stateLine.textContent = `Rated ${ratingName} in Anki · ${item.deck}`;
          ratings.replaceWith(el("p", `Anki recorded ${ratingName}. Refresh to see its updated schedule.`, "anki-reviewed-note"));
          showReviewFeedback(`Anki recorded ${ratingName}.`, graded.undo);
          try { await focusNextAnkiCard(card); }
          catch (_) { card.focus(); }
        });
        ratings.append(rating);
      }
      ratingButtons = Array.from(ratings.querySelectorAll("button"));
      controls.replaceChildren(ratingButtons.length ? ratings : el("p", "Anki does not offer a review rating for this card now.", "summary"));
      review.prepend(answer);
      card.focus({ preventScroll: true });
    } catch (error) {
      showCardNotice(`${error.message} You can try Show answer again.`);
      reveal.disabled = false;
    }
  });
  card.append(review);
  if (recentRating) {
    card.classList.add("anki-reviewed");
    stateLine.textContent = `Rated ${recentRating} in Anki · ${item.deck}`;
    reveal.disabled = true;
    controls.replaceChildren(el("p", `Anki recorded ${recentRating}. Refresh to see its updated schedule.`, "anki-reviewed-note"));
  }
  const button = el("button", "Find card in Anki", "anki-action anki-secondary");
  button.type = "button";
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      const response = await fetch("/api/anki/open", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ card_id: item.id }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error || "Could not open Anki");
      byId("status").textContent = "Card selected in Anki. Grade it in Anki, then reload this feed.";
    } catch (error) {
      byId("status").textContent = error.message;
    } finally { button.disabled = false; }
  });
  card.append(button);
  card.append(details("More Anki actions", (panel) => {
    panel.classList.add("anki-card-actions");
    const suspend = el("button", item.state === "suspended" ? "Resume card in Anki" : "Suspend card in Anki",
                       "anki-action anki-secondary");
    suspend.type = "button";
    suspend.addEventListener("click", async () => {
      suspend.disabled = true;
      try {
        const result = await postAnkiAction("/api/anki/card-action", {
          card_id: item.id, action: "set_suspended", suspended: item.state !== "suspended",
        });
        setUndoToken(result.undo);
        byId("status").textContent = result.changed ? "Anki updated the card. Refreshing…" : "Anki already had that card state.";
        await load();
      } catch (error) {
        byId("status").textContent = error.message;
        suspend.disabled = false;
      }
    });
    panel.append(suspend);
    const label = el("label", "Card flag in Anki");
    const flags = el("select");
    flags.className = "anki-secondary";
    flags.setAttribute("aria-label", "Card flag in Anki");
    ["No flag", "Red", "Orange", "Green", "Blue", "Pink", "Turquoise", "Purple"]
      .forEach((name, value) => flags.add(new Option(name, String(value))));
    flags.value = String(item.flag || 0);
    flags.addEventListener("change", async () => {
      flags.disabled = true;
      try {
        const result = await postAnkiAction("/api/anki/card-action", {
          card_id: item.id, action: "set_flag", flag: Number(flags.value),
        });
        setUndoToken(result.undo);
        byId("status").textContent = result.changed ? "Anki updated the flag. Refreshing…" : "Anki already had that flag.";
        await load();
      } catch (error) {
        byId("status").textContent = error.message;
        flags.disabled = false;
        flags.value = String(item.flag || 0);
      }
    });
    panel.append(label, flags, el("p", "To bury this card, use Find card in Anki and bury it there.", "summary"));
  }));
}

function cardFor(item) {
  const card = el("article", undefined, "card");
  const head = el("div", undefined, "card-head");
  head.append(el("span", item.type === "anki_card" ? "Anki card" : item.type, `kind ${item.type}`));
  head.append(el("span", item.type === "anki_card" ? "From your current Anki collection" : "From your current Frameworks collection", "summary"));
  card.append(head);
  if (item.type === "post") postCard(item, card);
  else if (item.type === "claim") claimCard(item, card);
  else if (item.type === "concept") conceptCard(item, card);
  else ankiCard(item, card);
  return card;
}

function matches(item, query) {
  if (!query) return true;
  const values = item.type === "post"
    ? [item.title, item.objective, item.prompt, ...(item.claims || []).map((value) => value.text), ...(item.concepts || []).map((value) => value.title)]
    : item.type === "claim" ? [item.text, ...(item.concepts || []).map((value) => value.label)]
      : item.type === "concept" ? [item.title, item.profile?.definition]
        : [item.front, item.deck];
  return values.some((value) => String(value || "").toLocaleLowerCase().includes(query));
}

function visibleItems() {
  if (filter === "anki_card") return studyNow ? (studyCard ? [studyCard] : []) : ankiResults;
  const query = byId("search").value.trim().toLocaleLowerCase();
  return feed.filter((item) => (filter === "all" || item.type === filter) && matches(item, query));
}

function activeCursor() { return filter === "anki_card" ? ankiSearchCursor : ankiCursor; }

function updateClearButton() {
  byId("clear-search").hidden = !byId("search").value &&
    !(filter === "anki_card" && (byId("anki-deck").value || byId("anki-state").value));
}

function setSearchMode() {
  const anki = filter === "anki_card";
  if (!anki) { focusReview = false; studyNow = false; }
  const views = {
    all: ["Existing content", "Everything", "Posts, reviewed claims, concepts and live Anki cards."],
    post: ["Frameworks", "Posts", "Approved study posts from the current Frameworks collection."],
    claim: ["Frameworks", "Claims", "Reviewed claims with their source evidence."],
    concept: ["Frameworks", "Concepts", "Current concepts and reviewed definitions."],
    anki_card: ["Anki collection", "Anki cards", "Live cards from every deck in the active Anki profile. Anki records ratings."],
  };
  const [eyebrow, title, description] = views[filter];
  byId("view-eyebrow").textContent = eyebrow;
  byId("feed-title").textContent = title;
  byId("view-description").textContent = description;
  byId("anki-shortcuts").hidden = !anki;
  byId("feed-search-scope").hidden = anki;
  byId("anki-search-controls").hidden = !anki;
  byId("search-label").textContent = anki ? "Search all Anki cards" : "Find in this feed";
  byId("search").placeholder = anki ? "Search card text or use Anki search syntax" : "Search titles, claims, concepts";
  byId("search").value = anki ? ankiQuery : feedQuery;
  updateFocusChrome();
  document.body.classList.toggle("no-anki-controls", !anki && filter !== "all");
  if (!anki && filter !== "all") {
    dockSettings.hidden = true;
    dockGrip.setAttribute("aria-expanded", "false");
  }
  updateClearButton();
}

function updateFocusChrome() {
  const active = focusReview && filter === "anki_card";
  document.body.classList.toggle("focus-review", active);
  byId("start-study").hidden = filter !== "anki_card" || active;
  byId("start-focus").hidden = filter !== "anki_card" || active;
  byId("focus-toolbar").hidden = !active;
  byId("focus-navigation").hidden = studyNow;
  const hideSearch = active && studyNow;
  byId("search-label").hidden = hideSearch;
  document.querySelector(".search-row").hidden = hideSearch;
  byId("anki-search-controls").hidden = filter !== "anki_card" || hideSearch;
  if (filter === "anki_card") {
    byId("feed-title").textContent = studyNow ? "Study now" : active ? "Focused Anki review" : "Anki cards";
    byId("view-description").textContent = active
      ? studyNow ? "Anki chooses the next card from its current study queue and records each rating."
        : "One card at a time from your current Anki results. Anki records ratings."
      : "Browse every deck and card, or study Anki's current queue.";
  }
}

async function moveFocusedCard(direction) {
  if (!focusReview || studyNow || filter !== "anki_card") return false;
  if (direction > 0 && focusIndex + 1 >= ankiResults.length && ankiSearchCursor) {
    if (ankiSearchLoading) return false;
    byId("focus-next").disabled = true;
    byId("status").textContent = "Loading next Anki cards…";
    if (!await queryAnki(ankiSearchCursor)) return false;
  }
  const nextIndex = focusIndex + direction;
  if (nextIndex < 0 || nextIndex >= ankiResults.length) {
    byId("status").textContent = direction > 0 ? "You reached the end of these Anki results." : "This is the first Anki card.";
    return false;
  }
  focusIndex = nextIndex;
  render(true);
  byId("items").querySelector(".anki-card")?.focus();
  return true;
}

function render(reset = false) {
  const matches = visibleItems();
  if (ankiState === "connected") {
    byId("anki-count").textContent = filter === "anki_card"
      ? `${ankiResults.length}${ankiSearchCursor ? "+" : ""}`
      : `${feed.filter((item) => item.type === "anki_card").length}${ankiCursor ? "+" : ""}`;
  }
  if (reset) shown = 0;
  if (focusReview && filter === "anki_card") {
    focusIndex = Math.min(focusIndex, Math.max(0, matches.length - 1));
    byId("items").replaceChildren();
    if (matches[focusIndex]) byId("items").append(cardFor(matches[focusIndex]));
    byId("focus-progress").textContent = studyNow
      ? (studyCounts ? `Anki queue: ${studyCounts.learningCount} learning, ${studyCounts.reviewCount} review, ${studyCounts.newCount} new remaining.` : "Checking Anki's queue…")
      : matches.length ? `Card ${focusIndex + 1} of ${matches.length} loaded${ankiSearchCursor ? "; more available" : ""}`
        : "No cards loaded";
    byId("focus-previous").disabled = focusIndex === 0;
    byId("focus-next").disabled = !matches.length || (focusIndex >= matches.length - 1 && !ankiSearchCursor);
    byId("load-sentinel").hidden = true;
    byId("status").textContent = studyNow
      ? matches.length ? "Studying Anki's current queue. Anki records each rating."
        : studyCounts ? "Anki's current queue has no cards to study now." : "Checking Anki's queue…"
      : matches.length ? "Reviewing one Anki card at a time. Anki records each rating."
        : ankiSearchLoading ? "Searching all Anki cards…" : "No Anki cards match this view.";
    return;
  }
  const limit = Math.min(matches.length, shown + PAGE_SIZE);
  const list = byId("items");
  if (reset) list.replaceChildren();
  for (let index = shown; index < limit; index++) list.append(cardFor(matches[index]));
  shown = limit;
  byId("load-sentinel").hidden = shown >= matches.length && !activeCursor();
  const disconnected = ankiState === "unavailable"
    ? "AnkiConnect is unavailable. Start it in Anki, then reload."
    : "Anki cards are not connected to this feed. Start Anki and AnkiConnect, then reload.";
  if (filter === "anki_card" && ankiState !== "connected") {
    byId("status").textContent = disconnected;
  } else if (filter === "anki_card" && ankiSearchLoading && !matches.length) {
    byId("status").textContent = "Searching all Anki cards…";
  } else if (filter === "anki_card" && !matches.length && ankiState === "connected" && !activeCursor()) {
    byId("status").textContent = "No Anki cards match this view.";
  } else {
    byId("status").textContent = matches.length
      ? `Showing ${shown} of ${matches.length} loaded items.${activeCursor() ? " More Anki cards load as you scroll." : ""}`
      : activeCursor() ? "Searching remaining Anki cards…" : "No current items match this view.";
    if (ankiState !== "connected") byId("status").textContent += ` ${disconnected}`;
  }
}

async function load() {
  ankiSearchEpoch++;
  ankiSearchLoading = false;
  byId("reload").disabled = true;
  byId("status").textContent = "Checking current approvals and source links…";
  try {
    const response = await fetch("/api/feed", { cache: "no-store" });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.error || "Could not load current content");
    reviewedCards.clear();
    feed = payload.items;
    sourcePort = payload.source_port;
    ankiState = payload.anki.state;
    ankiCursor = payload.anki.next_cursor || null;
    const deckSelect = byId("anki-deck");
    const previousDeck = deckSelect.value;
    deckSelect.replaceChildren(new Option("All decks", ""));
    for (const deck of payload.anki.decks || []) deckSelect.add(new Option(deck, deck));
    if ([...deckSelect.options].some((option) => option.value === previousDeck)) deckSelect.value = previousDeck;
    const { post, claim, concept, anki_card } = payload.counts;
    byId("all-count").textContent = `${post + claim + concept + anki_card}${ankiCursor ? "+" : ""}`;
    byId("post-count").textContent = post;
    byId("claim-count").textContent = claim;
    byId("concept-count").textContent = concept;
    byId("anki-count").textContent = ankiState === "connected" ? `${anki_card}${ankiCursor ? "+" : ""}` : "Not connected";
    if (filter === "anki_card" && ankiState === "connected") {
      if (studyNow) await loadStudyQueue();
      else await runAnkiSearch();
    }
    else render(true);
  } catch (error) {
    feed = [];
    ankiCursor = null;
    byId("items").replaceChildren(el("p", error.message, "empty"));
    byId("status").textContent = "The local source service is unavailable.";
    byId("load-sentinel").hidden = true;
  } finally { byId("reload").disabled = false; }
}

function ankiSearchUrl(cursor = null) {
  const params = new URLSearchParams();
  params.set("q", byId("search").value.trim());
  params.set("deck", byId("anki-deck").value);
  params.set("state", byId("anki-state").value);
  if (cursor) params.set("cursor", cursor);
  return `/api/anki/search?${params}`;
}

async function loadStudyQueue() {
  const epoch = ++ankiSearchEpoch;
  studyCard = null;
  studyCounts = null;
  byId("retry-study").hidden = true;
  render(true);
  try {
    const response = await fetch("/api/anki/study", { cache: "no-store" });
    const queue = await response.json();
    if (!response.ok) throw new Error(queue.error || "Could not read Anki's queue");
    if (!studyNow || filter !== "anki_card" || epoch !== ankiSearchEpoch) return false;
    studyCard = queue.card;
    studyCounts = queue.counts;
    if (studyCard) reviewedCards.delete(studyCard.id);
    render(true);
    byId("items").querySelector(".anki-card")?.focus({ preventScroll: true });
    return true;
  } catch (error) {
    if (!studyNow || filter !== "anki_card" || epoch !== ankiSearchEpoch) return false;
    render(true);
    byId("status").textContent = error.message;
    byId("retry-study").hidden = false;
    byId("retry-study").focus({ preventScroll: true });
    return false;
  }
}

async function queryAnki(cursor = null) {
  if (ankiSearchLoading || ankiState !== "connected") return false;
  ankiSearchLoading = true;
  const epoch = ankiSearchEpoch;
  try {
    const response = await fetch(ankiSearchUrl(cursor), { cache: "no-store" });
    const page = await response.json();
    if (epoch !== ankiSearchEpoch) return false;
    if (!response.ok) throw new Error(page.error || "Could not search Anki cards");
    if (!cursor) ankiResults = [];
    const seen = new Set(ankiResults.map((item) => item.id));
    for (const card of page.cards) if (!seen.has(card.id)) { ankiResults.push(card); seen.add(card.id); }
    ankiSearchCursor = page.next_cursor || null;
    ankiSearchLoading = false;
    byId("retry-anki-search").hidden = true;
    render(!cursor);
    return true;
  } catch (error) {
    if (epoch !== ankiSearchEpoch) return false;
    ankiSearchCursor = null;
    byId("status").textContent = error.message;
    byId("retry-anki-search").hidden = false;
    byId("load-sentinel").hidden = true;
    return false;
  } finally {
    if (epoch === ankiSearchEpoch) {
      ankiSearchLoading = false;
      const sentinel = byId("load-sentinel");
      if (ankiSearchCursor && filter === "anki_card" && !sentinel.hidden &&
          sentinel.getBoundingClientRect().top < innerHeight + 600) setTimeout(() => queryAnki(ankiSearchCursor), 0);
    }
  }
}

function runAnkiSearch() {
  clearTimeout(ankiSearchTimer);
  ankiSearchEpoch++;
  ankiSearchLoading = false;
  ankiSearchCursor = null;
  ankiResults = [];
  focusIndex = 0;
  byId("retry-anki-search").hidden = true;
  if (ankiState === "connected") {
    shown = 0;
    byId("items").replaceChildren();
    byId("load-sentinel").hidden = true;
    byId("status").textContent = "Searching all Anki cards…";
    return queryAnki();
  } else render(true);
}

async function loadAnkiPage() {
  if (filter === "anki_card") return queryAnki(ankiSearchCursor);
  if (!ankiCursor || loadingAnki) return;
  loadingAnki = true;
  try {
    const response = await fetch(`/api/anki/cards?cursor=${encodeURIComponent(ankiCursor)}`, { cache: "no-store" });
    const page = await response.json();
    if (!response.ok) throw new Error(page.error || "Could not load more Anki cards");
    const seen = new Set(feed.filter((item) => item.type === "anki_card").map((item) => item.id));
    for (const card of page.cards) if (!seen.has(card.id)) { feed.push(card); seen.add(card.id); }
    ankiCursor = page.next_cursor || null;
    const count = seen.size;
    const other = feed.length - count;
    byId("anki-count").textContent = `${count}${ankiCursor ? "+" : ""}`;
    byId("all-count").textContent = `${other + count}${ankiCursor ? "+" : ""}`;
    render();
  } catch (error) {
    ankiCursor = null;
    byId("status").textContent = `${error.message} Reload to refresh Anki's card list.`;
    byId("load-sentinel").hidden = true;
  } finally {
    loadingAnki = false;
    const sentinel = byId("load-sentinel");
    if (ankiCursor && !sentinel.hidden && sentinel.getBoundingClientRect().top < innerHeight + 600) {
      setTimeout(loadAnkiPage, 0);
    }
  }
}

document.querySelectorAll(".filter").forEach((button) => button.addEventListener("click", () => {
  if (filter === "anki_card") ankiQuery = byId("search").value;
  else feedQuery = byId("search").value;
  if (filter === "anki_card" && button.dataset.type !== "anki_card") {
    ankiSearchEpoch++;
    ankiSearchLoading = false;
  }
  filter = button.dataset.type;
  document.querySelectorAll(".filter").forEach((candidate) => {
    const active = candidate === button;
    candidate.classList.toggle("active", active);
    candidate.setAttribute("aria-pressed", String(active));
  });
  setSearchMode();
  if (filter === "anki_card") runAnkiSearch();
  else render(true);
}));
byId("start-focus").addEventListener("click", () => {
  focusReview = true;
  studyNow = false;
  focusIndex = 0;
  updateFocusChrome();
  render(true);
  byId("items").querySelector(".anki-card")?.focus();
});
byId("start-study").addEventListener("click", () => {
  ankiSearchEpoch++;
  focusReview = true;
  studyNow = true;
  focusIndex = 0;
  updateFocusChrome();
  loadStudyQueue();
});
byId("retry-study").addEventListener("click", loadStudyQueue);
byId("focus-previous").addEventListener("click", () => moveFocusedCard(-1));
byId("focus-next").addEventListener("click", () => moveFocusedCard(1));
byId("focus-all-cards").addEventListener("click", () => {
  ankiSearchEpoch++;
  studyNow = false;
  focusReview = false;
  updateFocusChrome();
  runAnkiSearch();
  byId("start-study").focus();
});
byId("focus-everything").addEventListener("click", () => {
  ankiSearchEpoch++;
  studyNow = false;
  const all = document.querySelector('.filter[data-type="all"]');
  all.click();
  all.focus();
});
byId("search").addEventListener("input", () => {
  if (filter === "anki_card") ankiQuery = byId("search").value;
  else feedQuery = byId("search").value;
  updateClearButton();
  if (filter === "anki_card") {
    clearTimeout(ankiSearchTimer);
    ankiSearchTimer = setTimeout(runAnkiSearch, 250);
  } else render(true);
});
byId("anki-deck").addEventListener("change", () => { updateClearButton(); runAnkiSearch(); });
byId("anki-state").addEventListener("change", () => { updateClearButton(); runAnkiSearch(); });
byId("retry-anki-search").addEventListener("click", runAnkiSearch);
byId("clear-search").addEventListener("click", () => {
  byId("search").value = "";
  if (filter === "anki_card") {
    ankiQuery = "";
    byId("anki-deck").value = "";
    byId("anki-state").value = "";
    runAnkiSearch();
  } else {
    feedQuery = "";
    render(true);
  }
  updateClearButton();
  byId("search").focus();
});
async function undoLastAnkiAction() {
  if (!undoToken) return;
  const token = undoToken;
  setUndoToken(null);
  try {
    const result = await postAnkiAction("/api/anki/undo", { token });
    await load();
    showReviewFeedback(`Anki undid its last action: ${result.label}.`, null);
  } catch (error) {
    byId("status").textContent = error.message;
  }
}
byId("anki-undo").addEventListener("click", undoLastAnkiAction);
byId("review-feedback-undo").addEventListener("click", undoLastAnkiAction);
byId("review-feedback-close").addEventListener("click", () => { byId("review-feedback").hidden = true; });
function updateBackToFilters() { byId("back-to-filters").hidden = window.scrollY < 500; }
window.addEventListener("scroll", updateBackToFilters, { passive: true });
byId("back-to-filters").addEventListener("click", () => document.querySelector(".filter.active").focus());
updateBackToFilters();
const nextPageObserver = new IntersectionObserver((entries) => {
  if (!entries.some((entry) => entry.isIntersecting) || byId("load-sentinel").hidden) return;
  if (shown < visibleItems().length) render();
  else if (activeCursor()) loadAnkiPage();
}, { rootMargin: "600px 0px" });
nextPageObserver.observe(byId("load-sentinel"));
byId("reload").addEventListener("click", () => { setUndoToken(null); load(); });
load();
