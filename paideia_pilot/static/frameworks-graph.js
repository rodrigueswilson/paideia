const byId = (id) => document.getElementById(id);
const authors = new Intl.ListFormat("en", { type: "conjunction" });
let nodes = new Map();
let targets = new Map();
let concepts = new Map();
let selected;
const query = new URLSearchParams(location.search);
const requestedView = query.get("view");
const overviewMode = ["concepts", "claims"].includes(requestedView) ? requestedView : "map";
let overviewFilter = query.has("concept") ? `concept:${query.get("concept")}` : "";
let detailOpen = false;
let mapLinks = [];

function el(tag, text) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  return node;
}

function link(text, href) {
  const anchor = el("a", text);
  anchor.href = href;
  return anchor;
}

function branch(listId, relation, empty, render) {
  const related = targets.get(selected);
  const values = [].concat(relation).flatMap((name) => related?.get(name) ?? []);
  const list = byId(listId);
  list.replaceChildren();
  for (const node of values) list.append(render(node));
  if (!values.length) list.append(el("li", empty));
}

function pdfItem(node) {
  const row = el("li");
  if (node.authors) row.append(el("small", `${authors.format(node.authors)} (${node.year})`));
  const pageLabel = node.book_pdf_page
    ? `chapter PDF p. ${node.page} · book PDF p. ${node.book_pdf_page} (printed p. ${node.printed_page})`
    : `PDF p. ${node.page}`;
  const anchor = link(`${node.label} · ${pageLabel}`,
    `/api/frameworks/graph/pdf/${node.id.slice(4)}#page=${node.page}`);
  anchor.target = "_blank";
  anchor.rel = "noopener";
  anchor.setAttribute("aria-label", `Open ${node.label}, ${pageLabel} (opens in a new tab)`);
  row.append(anchor);
  return row;
}

function evidenceItem(node, evidence) {
  const row = pdfItem(node);
  if (!evidence) return row;
  const {passages, page_notes: notes} = evidence;
  if (notes.length) {
    const summary = el("div");
    summary.className = "source-evidence";
    summary.append(el("small", "Source review note"));
    for (const note of notes) summary.append(el("p", note));
    row.append(summary);
  }
  if (passages.length) {
    const details = el("details");
    details.className = "source-passage";
    details.open = true;
    details.append(el("summary", passages.length === 1 ? "Extracted source passage" : "Extracted source passages"));
    for (const passage of passages) details.append(el("blockquote", passage));
    row.append(details);
  }
  return row;
}

function cardItem(node) {
  const row = el("li");
  row.append(el("p", node.label));
  for (const reason of node.qualifications ?? []) {
    const note = el("details");
    note.className = "card-qualification";
    note.open = true;
    note.append(el("summary", "Evidence qualification"), el("p", reason));
    row.append(note);
  }
  const details = el("details");
  const proposed = node.kind === "anki_proposal";
  if (proposed) row.append(el("small", "Anki proposal · rehearsed on a copy"));
  details.append(el("summary", proposed ? "Show proposed answer" : "Show card answer and ID"), el("p", node.answer));
  if (!proposed) details.append(el("small", `Card ${node.card_id} · Note ${node.note_id}`));
  row.append(details);
  return row;
}

function showClaim(id, focus = false) {
  selected = id;
  const claim = nodes.get(id);
  byId("selected-claim").textContent = claim.label;
  byId("claim-id").textContent = claim.id.slice(6);
  const references = [...new Set((claim.source_claims ?? []).flatMap(row => row.reported_references))];
  const review = claim.reasoning || "Reasoning has not been recorded for this claim.";
  byId("reasoning").textContent = [
    claim.status === "supported" ? "" : `Review status: ${claim.status}.`,
    review,
    references.length ? `References reported by the chapter: ${references.join("; ")}.` : "",
  ].filter(Boolean).join(" ");
  byId("reasoning-origin").hidden = !claim.reasoning;
  const related = targets.get(id)?.get("ABOUT") ?? [];
  byId("concept-label").textContent = related.length === 1 ? "Concept" : "Concepts";
  byId("about").hidden = !related.length;
  byId("related-concepts").replaceChildren();
  for (const concept of related) {
    const button = el("button", concept.label);
    button.type = "button";
    button.className = "quiet";
    button.addEventListener("click", () => {
      overviewFilter = concept.id;
      showOverview();
      byId("profile-title").focus();
    });
    byId("related-concepts").append(button);
  }
  if (!related.length) byId("related-concepts").append(el("p", "Concept assignment pending"));
  for (const button of byId("claim-list").querySelectorAll("button")) {
    if (button.dataset.claim === id) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
  branch("evidence-list", ["SUPPORTED_BY", "REVIEWED_AGAINST"], "No current source pages.",
    (source) => evidenceItem(source, claim.evidence?.[source.id]));
  branch("study-post-list", ["TAUGHT_IN", "RELATED_POST"], "No approved post for this claim yet.", (post) => {
    const row = el("li");
    row.append(link(post.label, `/frameworks?post=${encodeURIComponent(post.revision)}`));
    return row;
  });
  branch("anki-list", ["PRACTICED_BY", "PROPOSED_PRACTICE"], "No current card.", cardItem);
  if (focus) byId("selected-claim").focus();
}

function pickConcept(id, focus = false, preferred = selected) {
  byId("concept-select").value = id;
  const available = concepts.get(id) ?? [];
  const list = byId("claim-list");
  list.replaceChildren();
  for (const claim of available) {
    const item = el("li");
    const button = el("button", nodes.get(claim).label);
    button.type = "button";
    button.dataset.claim = claim;
    button.addEventListener("click", () => showClaim(claim, true));
    item.append(button);
    list.append(item);
  }
  if (available.length) showClaim(available.includes(preferred) ? preferred : available[0], focus);
}

function conceptLabel(id) {
  return nodes.get(id)?.label ?? "Awaiting concept assignment";
}

function renderProfile() {
  const panel = byId("concept-profile");
  panel.hidden = !overviewFilter || overviewFilter === "unassigned";
  if (panel.hidden) return;
  const concept = nodes.get(overviewFilter);
  byId("profile-title").textContent = concept.label;
  const body = byId("profile-body");
  body.replaceChildren();
  if (!concept.profile) {
    body.append(el("p", "A current definition and its source pages are awaiting review."));
    return;
  }
  function add(label, text, sources = []) {
    body.append(el("h4", label), el("p", text));
    if (sources.length) {
      const list = el("ul");
      list.className = "profile-sources";
      for (const id of sources) list.append(pdfItem(nodes.get(id)));
      body.append(list);
    }
  }
  const { definition, sources, example, practice } = concept.profile;
  add("Definition", definition, sources);
  if (example) {
    add(example.kind === "source" ? "Example from the sources" : "Illustrative example",
      example.text, example.sources);
    if (example.interpretation) add("Interpretation", example.interpretation);
  }
  add("Try it in a bilingual classroom", practice);
  if (overviewMode === "concepts") {
    body.append(link("View related claims", `/frameworks/graph?view=claims&concept=${encodeURIComponent(concept.id.slice(8))}`));
  }
}

function drawConnections() {
  const canvas = byId("map-canvas");
  const lines = byId("connection-lines");
  const rect = canvas.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  lines.setAttribute("viewBox", `0 0 ${rect.width} ${rect.height}`);
  lines.replaceChildren();
  for (const { concept, start, end } of mapLinks) {
    const a = start.getBoundingClientRect();
    const b = end.getBoundingClientRect();
    const x1 = a.right - rect.left;
    const x2 = b.left - rect.left;
    const y1 = (a.top + a.bottom) / 2 - rect.top;
    const y2 = (b.top + b.bottom) / 2 - rect.top;
    const mid = (x1 + x2) / 2;
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    path.setAttribute("d", `M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}`);
    if (concept === overviewFilter) path.classList.add("featured");
    lines.append(path);
  }
}

function renderMap(visible) {
  const left = byId("map-concepts");
  const right = byId("map-claims");
  left.replaceChildren();
  right.replaceChildren();
  mapLinks = [];
  const topicIds = new Set();
  const topicsOf = new Map(visible.map((id) => {
    const ids = (targets.get(id)?.get("ABOUT") ?? []).map((topic) => topic.id);
    for (const topic of ids) topicIds.add(topic);
    return [id, ids];
  }));
  const topicOrder = [...topicIds].sort((a, b) => conceptLabel(a).localeCompare(conceptLabel(b)));
  const positions = new Map(topicOrder.map((id, position) => [id, position]));
  const buttons = new Map();
  function node(list, label, action) {
    const item = el("li");
    const button = el("button", label);
    button.type = "button";
    button.addEventListener("click", action);
    item.append(button);
    list.append(item);
    return button;
  }
  for (const id of topicOrder) {
    const button = node(left, conceptLabel(id), () => {
      overviewFilter = id;
      renderOverview();
      byId("profile-title").focus();
    });
    button.dataset.concept = id;
    button.setAttribute("aria-pressed", String(id === overviewFilter));
    buttons.set(id, button);
  }
  if (!buttons.size) left.append(el("li", "Concept assignment pending"));
  const rank = new Map();
  for (const [id, tags] of topicsOf) {
    rank.set(id, tags.length ? tags.reduce((total, tag) => total + positions.get(tag), 0) / tags.length : Infinity);
  }
  for (const id of [...visible].sort((a, b) => rank.get(a) - rank.get(b))) {
    const button = node(right, nodes.get(id).label, () => openClaim(id));
    button.dataset.claim = id;
    for (const topic of topicsOf.get(id)) mapLinks.push({concept: topic, start: buttons.get(topic), end: button});
  }
  requestAnimationFrame(drawConnections);
}

function renderOverview() {
  const grid = byId("overview-claims");
  const visible = overviewFilter
    ? concepts.get(overviewFilter) ?? []
    : [...nodes.values()].filter((node) => node.kind === "claim").map((node) => node.id);
  grid.hidden = overviewMode !== "claims";
  byId("connections-view").hidden = overviewMode !== "map";
  byId("overview-count").hidden = overviewMode === "concepts";
  renderProfile();
  if (overviewMode === "map") renderMap(visible);
  grid.replaceChildren();
  for (const id of overviewMode === "claims" ? visible : []) {
    const row = el("li");
    const button = el("button");
    button.type = "button";
    button.dataset.claim = id;
    button.className = "overview-claim";
    const tags = el("span", (targets.get(id)?.get("ABOUT") ?? []).map((node) => node.label).join(" · ")
      || "Awaiting concept assignment");
    tags.className = "overview-tags";
    button.append(tags, el("span", nodes.get(id).label));
    button.addEventListener("click", () => openClaim(id));
    row.append(button);
    grid.append(row);
  }
  for (const button of byId("overview-concepts").querySelectorAll("button")) {
    button.setAttribute("aria-pressed", String(button.dataset.concept === overviewFilter));
  }
  const label = overviewFilter ? ` · ${conceptLabel(overviewFilter)}` : "";
  byId("overview-count").textContent = `${visible.length} reviewed ${visible.length === 1 ? "claim" : "claims"}${label}`;
}

function openClaim(id, focus = true) {
  const related = targets.get(id)?.get("ABOUT") ?? [];
  const concept = concepts.get(overviewFilter)?.includes(id)
    ? overviewFilter : related[0]?.id ?? "unassigned";
  detailOpen = true;
  byId("graph-overview").hidden = true;
  byId("graph-view").hidden = false;
  pickConcept(concept, focus, id);
}

function showOverview(focus = false) {
  detailOpen = false;
  byId("graph-view").hidden = true;
  byId("graph-overview").hidden = false;
  renderOverview();
  if (focus) {
    const list = byId(overviewMode === "map" ? "map-claims" : "overview-claims");
    const button = [...list.querySelectorAll("button")].find((node) => node.dataset.claim === selected);
    (button ?? byId("overview-title")).focus();
  }
}

function connect(graph) {
  nodes = new Map(graph.nodes.map((node) => [node.id, node]));
  targets = new Map();
  concepts = new Map();
  for (const edge of graph.edges) {
    if (!targets.has(edge.from)) targets.set(edge.from, new Map());
    const related = targets.get(edge.from);
    if (!related.has(edge.relation)) related.set(edge.relation, []);
    related.get(edge.relation).push(nodes.get(edge.to));
    if (edge.relation === "ABOUT") {
      if (!concepts.has(edge.to)) concepts.set(edge.to, []);
      concepts.get(edge.to).push(edge.from);
    }
  }
  for (const links of targets.values()) {
    links.get("SUPPORTED_BY")?.sort((a, b) => a.label.localeCompare(b.label) || a.page - b.page);
  }
  if (graph.unassigned) {
    concepts.set("unassigned", graph.nodes.filter((node) => node.kind === "claim"
      && !targets.get(node.id)?.has("ABOUT")).map((node) => node.id));
  }
  const entries = [...concepts].sort(([a], [b]) => conceptLabel(a).localeCompare(conceptLabel(b)));
  const picker = byId("concept-select");
  picker.replaceChildren();
  for (const [id, claims] of entries) {
    const option = el("option", `${conceptLabel(id)} (${claims.length})`);
    option.value = id;
    picker.append(option);
  }
  const filters = byId("overview-concepts");
  filters.replaceChildren();
  const choices = overviewMode === "concepts"
    ? entries.filter(([key]) => key !== "unassigned").map(([key]) => [key, conceptLabel(key)])
    : [["", "All concepts"], ...entries.map(([key, claims]) => [key, `${conceptLabel(key)} (${claims.length})`])];
  for (const [id, label] of choices) {
    const button = el("button", label);
    button.type = "button";
    button.dataset.concept = id;
    button.addEventListener("click", () => {
      overviewFilter = id;
      renderOverview();
      if (overviewMode === "concepts") byId("profile-title").focus();
    });
    filters.append(button);
  }
  if (!concepts.has(overviewFilter)) overviewFilter = overviewMode === "concepts" ? choices[0]?.[0] ?? "" : "";
  return entries.length > 0;
}

async function loadGraph() {
  byId("refresh-graph").disabled = true;
  byId("graph-view").hidden = true;
  byId("graph-overview").hidden = true;
  byId("graph-status").textContent = "Loading reviewed links…";
  try {
    const response = await fetch("/api/frameworks/graph", { cache: "no-store" });
    if (!response.ok) throw new Error();
    const graph = await response.json();
    const available = connect(graph);
    if (available) {
      if (detailOpen && nodes.has(selected)) openClaim(selected, false);
      else showOverview();
    }
    const { concept, claim, pdf, post, anki } = graph.counts;
    byId("graph-status").textContent = available
      ? `${concept} concepts · ${claim} reviewed claims · ${pdf} PDF pages · ${post} study posts · ${anki} Anki cards`
        + (graph.proposed_anki ? ` · ${graph.proposed_anki} Anki proposals` : "")
      : "No current supported claims are available.";
  } catch {
    byId("graph-status").textContent = "Could not load the Frameworks graph. Select Reload graph to try again.";
  } finally {
    byId("refresh-graph").disabled = false;
  }
}

byId("concept-select").addEventListener("change", (event) => pickConcept(event.target.value));
byId("refresh-graph").addEventListener("click", loadGraph);
byId("back-to-overview").addEventListener("click", () => showOverview(true));
for (const link of document.querySelectorAll("[data-view]")) {
  if (link.dataset.view === overviewMode) link.setAttribute("aria-current", "page");
  else link.removeAttribute("aria-current");
}
byId("overview-title").textContent = {concepts: "Concept profiles", claims: "Reviewed claims", map: "Concepts and claims"}[overviewMode];
new ResizeObserver(drawConnections).observe(byId("map-canvas"));
loadGraph();
