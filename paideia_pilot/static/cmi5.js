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
  function num(n) { return n === null || n === undefined ? "–" : Number(n).toLocaleString("en-US"); }
  function day(t) { return new Date(t).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }); }
  // The learner's results (D-059): the latest result of each part, in the order first played. A replayed part shows
  // its latest result and how many times it was played. Points are shown beside the result, not as the result.
  function results(rs) {
    var order = [], latest = {}, count = {};
    rs.forEach(function (r) {
      if (!(r.id in latest)) order.push(r.id);
      latest[r.id] = r; count[r.id] = (count[r.id] || 0) + 1;
    });
    var stages = order.filter(function (id) { return latest[id].part !== "set"; }).map(function (id) { return latest[id]; });
    var sets = order.filter(function (id) { return latest[id].part === "set"; }).map(function (id) { return latest[id]; });
    var wrap = el("div", "results");
    wrap.appendChild(el("h4", "", "Your results"));
    var right = 0, total = 0, pts = 0;
    stages.forEach(function (r) { right += r.raw || 0; total += r.max || 0; pts += r.points || 0; });
    var line = stages.length + (stages.length === 1 ? " stage" : " stages") + " finished · " + right + " of " + total +
      " questions right on the first try" + (total ? " (" + Math.round(100 * right / total) + "%)" : "") + " · " + num(pts) + " points";
    wrap.appendChild(el("p", "results-summary", line));
    sets.forEach(function (r) {
      wrap.appendChild(el("p", "results-summary", "Whole game: " + r.raw + " of " + r.max + " right on the first try · " +
        num(r.points) + " of " + num(r.points_max) + " points · " + day(r.timestamp)));
    });
    var table = el("table", "results-table"), head = el("tr");
    ["Stage", "Right on the first try", "Points", "Finished"].forEach(function (h) { var th = el("th", "", h); th.scope = "col"; head.appendChild(th); });
    var thead = el("thead"); thead.appendChild(head); table.appendChild(thead);
    var body = el("tbody");
    stages.forEach(function (r) {
      var tr = el("tr");
      var name = el("td", "", r.activity);
      if (count[r.id] > 1) name.appendChild(el("span", "meta", " (played " + count[r.id] + " times; latest shown)"));
      tr.appendChild(name);
      tr.appendChild(el("td", "num", r.raw + " of " + r.max));
      tr.appendChild(el("td", "num", num(r.points)));
      tr.appendChild(el("td", "", day(r.timestamp)));
      body.appendChild(tr);
    });
    table.appendChild(body);
    wrap.appendChild(table);
    return wrap;
  }
  function show(courses) {
    list.innerHTML = "";
    if (!courses.length) { status.textContent = kind === "game" ? "No game is installed yet." : "No course is imported yet."; return; }
    status.textContent = "";
    courses.forEach(function (c) {
      var box = el("article", "object");
      box.appendChild(el("h3", "", c.title));
      var meta = el("p", "meta", c.registration ?
        (c.satisfied ? "Finished. " : "In progress. ") + c.statements + " learning records." : "Not started.");
      box.appendChild(meta);
      c.aus.forEach(function (a) {
        var b = el("button", "primary", c.registration ? "Continue: " + a.title : "Start: " + a.title);
        b.addEventListener("click", function () { launch(c.key, a.index, false); });
        box.appendChild(b);
      });
      if (c.registration) {
        var again = el("button", "", "Start over (keeps the old records)");
        again.addEventListener("click", function () {
          if (confirm("Start this course again from the beginning? Your earlier records stay in Paideia.")) launch(c.key, 0, true);
        });
        box.appendChild(again);
        if ((c.results || []).length) box.appendChild(results(c.results));
      }
      list.appendChild(box);
    });
  }
  fetch("/api/cmi5/courses" + (kind ? "?kind=" + encodeURIComponent(kind) : "")).then(function (r) { return r.json(); }).then(function (j) { show(j.courses); })
    .catch(function () { status.textContent = "The course list is unavailable."; });
})();
