const byId = (id) => document.getElementById(id);
const authors = new Intl.ListFormat("en", { type: "conjunction" });
let nodes = new Map();
let targets = new Map();
let concepts = new Map();
let selected;
let overviewFilter = "";
let detailOpen = false;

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
  const values = targets.get(selected)?.get(relation) ?? [];
  const list = byId(listId);
  list.replaceChildren();
  for (const node of values) list.append(render(node));
  if (!values.length) list.append(el("li", empty));
}

function pdfItem(node) {
  const row = el("li");
  if (node.authors) row.append(el("small", `${authors.format(node.authors)} (${node.year})`));
  const anchor = link(`${node.label} · PDF p. ${node.page}`,
    `/api/frameworks/graph/pdf/${node.id.slice(4)}#page=${node.page}`);
  anchor.target = "_blank";
  anchor.rel = "noopener";
  anchor.setAttribute("aria-label", `Open ${node.label}, original PDF page ${node.page} (opens in a new tab)`);
  row.append(anchor);
  return row;
}

function cardItem(node) {
  const row = el("li");
  row.append(el("p", node.label));
  const details = el("details");
  details.append(el("summary", "Show card answer and ID"), el("p", node.answer),
    el("small", `Card ${node.card_id} · Note ${node.note_id}`));
  row.append(details);
  return row;
}

function showClaim(id, focus = false) {
  selected = id;
  const claim = nodes.get(id);
  byId("selected-claim").textContent = claim.label;
  byId("claim-id").textContent = claim.id.slice(6);
  byId("reasoning").textContent = claim.reasoning || "Reasoning has not been recorded for this claim.";
  byId("reasoning-origin").hidden = !claim.reasoning;
  const related = targets.get(id)?.get("ABOUT") ?? [];
  byId("concept-label").textContent = related.length === 1 ? "Concept" : "Concepts";
  byId("about").hidden = !related.length;
  byId("related-concepts").replaceChildren();
  for (const concept of related) {
    const button = el("button", concept.label);
    button.type = "button";
    button.className = "quiet";
    button.addEventListener("click", () => pickConcept(concept.id, false, id));
    byId("related-concepts").append(button);
  }
  if (!related.length) byId("related-concepts").append(el("p", "Concept assignment pending"));
  for (const button of byId("claim-list").querySelectorAll("button")) {
    if (button.dataset.claim === id) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
  branch("evidence-list", "SUPPORTED_BY", "No current source pages.", pdfItem);
  branch("study-post-list", "TAUGHT_IN", "No approved post for this claim yet.", (post) => {
    const row = el("li");
    row.append(link(post.label, `/frameworks?post=${encodeURIComponent(post.revision)}`));
    return row;
  });
  branch("anki-list", "PRACTICED_BY", "No current card.", cardItem);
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

function renderOverview() {
  const grid = byId("overview-claims");
  const visible = overviewFilter
    ? concepts.get(overviewFilter) ?? []
    : [...nodes.values()].filter((node) => node.kind === "claim").map((node) => node.id);
  grid.replaceChildren();
  for (const id of visible) {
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
    const button = [...byId("overview-claims").querySelectorAll("button")].find((node) => node.dataset.claim === selected);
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
  for (const [id, label] of [["", "All concepts"], ...entries.map(([key, claims]) => [
    key, `${conceptLabel(key)} (${claims.length})`,
  ])]) {
    const button = el("button", label);
    button.type = "button";
    button.dataset.concept = id;
    button.addEventListener("click", () => {
      overviewFilter = id;
      renderOverview();
    });
    filters.append(button);
  }
  if (!concepts.has(overviewFilter)) overviewFilter = "";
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
loadGraph();
