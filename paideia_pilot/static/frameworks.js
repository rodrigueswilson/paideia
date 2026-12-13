const byId = (id) => document.getElementById(id);
const authorList = new Intl.ListFormat("en", { type: "conjunction" });
const notes = new Map();
let posts = [];
let index = 0;
let practice = false;

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function citationItem(cite) {
  const item = element("li");
  const details = element("dl", undefined, "citation-details");
  const multiplePages = cite.pages.length > 1;
  const fields = [
    [cite.authors.length === 1 ? "Author" : "Authors", authorList.format(cite.authors), "citation-authors"],
    ["Publication year", String(cite.year)],
    ["Title", cite.title],
    [multiplePages ? "Pages" : "Page", cite.book_pages
      ? `chapter PDF ${multiplePages ? "pp." : "p."} ${cite.chapter_pages.join(", ")}; book PDF ${multiplePages ? "pp." : "p."} ${cite.book_pages.join(", ")} (printed ${multiplePages ? "pp." : "p."} ${cite.printed_pages.join(", ")})`
      : `original PDF ${multiplePages ? "pp." : "p."} ${cite.pages.join(", ")}`],
  ];
  for (const [label, value, className] of fields) {
    details.append(element("dt", label, "citation-label"), element("dd", value, className));
  }
  item.append(details);
  return item;
}

function citationList(cites) {
  const list = element("ul", undefined, "citations");
  for (const cite of cites) list.append(citationItem(cite));
  return list;
}

function writeConcepts(target, concepts) {
  target.replaceChildren();
  if (!concepts.length) return;
  const group = element("div", undefined, "post-concepts");
  group.append(element("h3", "Concepts in practice"));
  for (const profile of concepts) {
    const block = element("div", undefined, "post-concept");
    block.append(element("h4", profile.title));
    block.append(element("h5", "Definition"), element("p", profile.definition));
    block.append(citationList(profile.citations));
    const sourced = profile.example.kind === "source";
    block.append(element("h5", sourced ? "Example from the sources" : "Illustrative example"),
      element("p", profile.example.text));
    if (sourced) block.append(citationList(profile.example.citations));
    if (profile.example.interpretation) {
      block.append(element("h5", "Interpretation"), element("p", profile.example.interpretation));
    }
    block.append(element("h5", "Bilingual classroom suggestion"), element("p", profile.practice));
    group.append(block);
  }
  target.append(group, element("h3", "Reviewed claims", "reviewed-claims-title"));
}

function writeClaims(target, claims) {
  target.replaceChildren();
  for (const claim of claims) {
    const item = element("li");
    item.append(element("p", claim.text, "claim"));
    item.append(citationList(claim.citations));
    target.append(item);
  }
}

function setRevealed(revealed) {
  byId("key-points").hidden = !revealed;
  byId("reveal").setAttribute("aria-expanded", String(revealed));
  byId("reveal").textContent = revealed ? "Hide key points" : "Show key points";
}

function setMode(on) {
  practice = on;
  byId("read-mode").setAttribute("aria-pressed", String(!on));
  byId("practice-mode").setAttribute("aria-pressed", String(on));
  byId("read-panel").hidden = on;
  byId("practice-panel").hidden = !on;
  setRevealed(false);
}

function selectPost(position, focus = false) {
  const post = posts[position];
  if (!post) return;
  index = position;
  byId("position").textContent = `Post ${index + 1} of ${posts.length}`;
  byId("post-title").textContent = post.title;
  byId("objective").textContent = post.objective;
  byId("prompt").textContent = post.prompt;
  byId("answer").value = notes.get(post.id) ?? "";
  writeClaims(byId("read-claims"), post.claims);
  writeClaims(byId("recall-claims"), post.claims);
  writeConcepts(byId("read-concepts"), post.concepts ?? []);
  writeConcepts(byId("recall-concepts"), post.concepts ?? []);
  byId("post-select").value = String(index);
  for (const [i, button] of [...byId("post-list").querySelectorAll("button")].entries()) {
    if (i === index) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
  byId("previous").disabled = index === 0;
  byId("next").disabled = index === posts.length - 1;
  setMode(practice);
  if (focus) byId("post-title").focus();
}

function buildNavigation() {
  byId("post-list").replaceChildren();
  byId("post-select").replaceChildren();
  for (const [i, post] of posts.entries()) {
    const item = element("li");
    const button = element("button", post.title);
    button.type = "button";
    button.addEventListener("click", () => selectPost(i, true));
    item.append(button);
    byId("post-list").append(item);
    const option = element("option", post.title);
    option.value = String(i);
    byId("post-select").append(option);
  }
}

async function loadPosts() {
  const previousId = posts[index]?.id ?? new URLSearchParams(location.search).get("post");
  byId("reload").disabled = true;
  byId("workspace").hidden = true;
  byId("feed-status").textContent = "Loading approved posts…";
  try {
    const response = await fetch("/api/frameworks", { cache: "no-store" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    for (const link of document.querySelectorAll("[data-graph-link]")) link.hidden = !data.knowledge_graph;
    posts = data.posts;
    const availableIds = new Set(posts.map((post) => post.id));
    for (const id of notes.keys()) if (!availableIds.has(id)) notes.delete(id);
    buildNavigation();
    if (!posts.length) {
      byId("feed-status").textContent = "No approved posts with current source evidence are available.";
      return;
    }
    selectPost(Math.max(0, posts.findIndex((post) => post.id === previousId || post.previous_revisions.includes(previousId))));
    byId("workspace").hidden = false;
    byId("feed-status").textContent = `${posts.length} approved ${posts.length === 1 ? "post" : "posts"}`;
  } catch {
    posts = [];
    byId("feed-status").textContent = "Could not load the private feed. Select Reload posts to try again.";
  } finally {
    byId("reload").disabled = false;
  }
}

byId("post-select").addEventListener("change", (event) => selectPost(Number(event.target.value), true));
byId("read-mode").addEventListener("click", () => setMode(false));
byId("practice-mode").addEventListener("click", () => setMode(true));
byId("reveal").addEventListener("click", () => setRevealed(byId("key-points").hidden));
byId("answer").addEventListener("input", (event) => {
  if (posts[index]) notes.set(posts[index].id, event.target.value);
});
byId("previous").addEventListener("click", () => selectPost(index - 1, true));
byId("next").addEventListener("click", () => selectPost(index + 1, true));
byId("reload").addEventListener("click", loadPosts);
loadPosts();
