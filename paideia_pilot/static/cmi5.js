"use strict";
// Paideia's cmi5 course list and launcher (D-058). A launch asks the server for a session and opens the AU here.
(function () {
  var list = document.getElementById("courses"), status = document.getElementById("status");
  // The same list serves /cmi5 (every course) and /games (D-060: games only), set by the page's data attributes.
  var kind = document.body.getAttribute("data-kind") || "", back = document.body.getAttribute("data-return") || "/cmi5";
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function launch(course, au, fresh) {
    status.textContent = "Opening…";
    fetch("/api/cmi5/launch", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ course: course, au: au, new_registration: !!fresh, "return": back }) })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || r.status); return j; }); })
      .then(function (j) { location.assign(j.url); })
      .catch(function (e) { status.textContent = "Could not open the course: " + e.message; });
  }
  // Where a stage was solved (D-060 keeps the two courses' progress apart; the marks only show it):
  // "here" in this course, "there" only in its partner course (the whole game, or the stages one at a time).
  function where(c, a) {
    var here = (c.solved || []).indexOf(a.stage) >= 0 || (a.index !== undefined && (c.completed || []).indexOf(a.index) >= 0);
    var there = !!c.related && (c.related.solved || []).indexOf(a.stage) >= 0;
    return here ? "here" : there ? "there" : "";
  }
  function elsewhere(c) { return c.related && c.related.kind === "game" ? "in the whole game" : "one at a time, in the feed"; }
  function shortElsewhere(c) { return c.related && c.related.kind === "game" ? "In game" : "In feed"; }
  // Part titles such as "Problem 3 · Way 2: The reciprocal rule" become a grid: one row per problem, one column per way.
  var PART = /^(.+?) · (.+?): (.+)$/;
  function grid(items, cell) {
    var rows = [], cols = [], cells = {};
    var ok = items.length > 1 && items.every(function (a) {
      var m = PART.exec(a.title); if (!m) return false;
      if (rows.indexOf(m[1]) < 0) rows.push(m[1]);
      var col = m[2] + "\u0000" + m[3]; if (cols.indexOf(col) < 0) cols.push(col);
      cells[m[1] + "\u0001" + col] = a; return true;
    });
    if (!ok || cols.length > 6) return null;
    var table = el("table", "part-grid"), thead = el("thead"), hr = el("tr");
    var corner = el("th", "", ""); corner.scope = "col"; hr.appendChild(corner);
    cols.forEach(function (col) {
      var bits = col.split("\u0000"), th = el("th", "", bits[0]); th.scope = "col";
      th.appendChild(el("span", "part-label", bits[1])); hr.appendChild(th);
    });
    thead.appendChild(hr); table.appendChild(thead);
    var body = el("tbody");
    rows.forEach(function (row) {
      var tr = el("tr"), th = el("th", "", row); th.scope = "row"; tr.appendChild(th);
      cols.forEach(function (col) {
        var td = el("td"), a = cells[row + "\u0001" + col];
        if (a) td.appendChild(cell(a));
        tr.appendChild(td);
      });
      body.appendChild(tr);
    });
    table.appendChild(body);
    var wrap = el("div", "part-grid-wrap"); wrap.appendChild(table);
    return wrap;
  }
  function partList(items, cell) {
    var parts = el("div", "part-list");
    items.forEach(function (a) {
      var row = el("div", "part-row"); row.appendChild(el("span", "", a.title));
      row.appendChild(cell(a)); parts.appendChild(row);
    });
    return parts;
  }
  // A part of this course: a button that opens it.
  function partButton(c, a) {
    var w = where(c, a);
    var text = w === "here" ? "\u2713 Solved" : w === "there" ? "\u2713 " + shortElsewhere(c) : "Start";
    var b = el("button", "part" + (w ? " " + w : ""), text);
    b.setAttribute("aria-label", (w === "here" ? "Play again: " : "Start: ") + a.title +
      (w === "there" ? " (already solved " + elsewhere(c) + ")" : ""));
    b.title = a.title + (w === "here" ? ": solved here" : w === "there" ? ": solved " + elsewhere(c) + ", not yet here" : "");
    b.addEventListener("click", function () { launch(c.key, a.index, false); });
    return b;
  }
  // A stage inside a one-part game: a mark only, since the game opens as a whole.
  function stageMark(c, a) {
    var w = where(c, a);
    var m = el("span", "part-mark" + (w ? " " + w : ""), w === "here" ? "\u2713 Solved" : w === "there" ? "\u2713 " + shortElsewhere(c) : "\u2013");
    m.title = a.title + (w === "here" ? ": solved" : w === "there" ? ": solved " + elsewhere(c) + ", not yet in this game" : ": not solved yet");
    m.setAttribute("aria-label", m.title);
    return m;
  }
  function progress(c, items, label) {
    var here = items.filter(function (a) { return where(c, a) === "here"; }).length;
    var there = items.filter(function (a) { return where(c, a) === "there"; }).length;
    var prog = el("div", "course-progress");
    var bar = el("div", "progress-bar"); bar.setAttribute("role", "progressbar");
    bar.setAttribute("aria-valuemin", "0"); bar.setAttribute("aria-valuemax", String(items.length));
    bar.setAttribute("aria-valuenow", String(here)); bar.setAttribute("aria-label", label);
    var fill = el("span"); fill.style.width = Math.round(100 * here / items.length) + "%"; bar.appendChild(fill);
    var fill2 = el("span", "there"); fill2.style.width = Math.round(100 * there / items.length) + "%"; bar.appendChild(fill2);
    prog.appendChild(bar);
    var text = here + " of " + items.length + " " + label.toLowerCase();
    if (there) text += " · " + there + " more solved " + elsewhere(c);
    prog.appendChild(el("span", "meta", text));
    return prog;
  }
  function show(courses) {
    list.innerHTML = "";
    if (!courses.length) { status.textContent = kind === "game" ? "No game is installed yet." : "No course is imported yet."; return; }
    status.textContent = "";
    courses.forEach(function (c) {
      var many = c.aus.length > 1;
      var box = el("article", "object course");
      var head = el("div", "course-head"), titles = el("div");
      titles.appendChild(el("h3", "", c.title));
      var state = !c.registration ? ["Not started", "new"] : c.satisfied ? ["Finished", "finished"] : ["In progress", "active"];
      var tags = el("div", "course-tags");
      tags.appendChild(el("span", "badge state-" + state[1], state[0]));
      if (c.kind === "game") tags.appendChild(el("span", "badge", "Whole game"));
      else if (c.kind === "feed") tags.appendChild(el("span", "badge", "One problem at a time"));
      titles.appendChild(tags);
      head.appendChild(titles);
      if (!many) {
        var go = el("button", "primary", c.registration ? "Continue" : "Start");
        go.setAttribute("aria-label", (c.registration ? "Continue: " : "Start: ") + c.title);
        go.addEventListener("click", function () { launch(c.key, c.aus[0].index, false); });
        head.appendChild(go);
      }
      box.appendChild(head);
      // The parts to show: this course's own parts, or for a one-part game the stages inside it.
      var items = many ? c.aus : (c.related && c.related.stages.length > 1 ? c.related.stages : []);
      if (items.length) {
        var cell = many ? function (a) { return partButton(c, a); } : function (a) { return stageMark(c, a); };
        box.appendChild(progress(c, items, many ? "Parts solved" : "Stages solved"));
        box.appendChild(grid(items, cell) || partList(items, cell));
        if (items.some(function (a) { return where(c, a) === "there"; }))
          box.appendChild(el("p", "meta legend", "\u201c" + shortElsewhere(c) + "\u201d marks a stage solved " + elsewhere(c) +
            ". The two keep separate progress, so it still counts as new here."));
      }
      if (c.registration && (c.results || []).length) box.appendChild(window.PaideiaResults(c.results));
      var foot = el("div", "course-foot");
      foot.appendChild(el("span", "meta", c.registration ? c.statements + " learning records" : "No learning records yet"));
      if (c.registration) {
        var again = el("button", "quiet", "Start over");
        again.title = "Starts a new attempt. Your earlier records stay in Paideia.";
        again.addEventListener("click", function () {
          if (confirm("Start this course again from the beginning? Your earlier records stay in Paideia.")) launch(c.key, 0, true);
        });
        foot.appendChild(again);
      }
      box.appendChild(foot);
      list.appendChild(box);
    });
  }
  fetch("/api/cmi5/courses" + (kind ? "?kind=" + encodeURIComponent(kind) : "")).then(function (r) { return r.json(); }).then(function (j) { show(j.courses); })
    .catch(function () { status.textContent = "The course list is unavailable."; });
})();
