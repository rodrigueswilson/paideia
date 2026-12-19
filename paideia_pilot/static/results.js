"use strict";
// The learner's results table, shared by the Games, Courses and Feed pages (D-059, D-060).
(function () {
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function num(n) { return n === null || n === undefined ? "–" : Number(n).toLocaleString("en-US"); }
  function day(t) { return new Date(t).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }); }
  // The learner's results (D-059): the latest result of each part, in the order first played. A replayed part shows
  // its latest result and how many times it was played. Points are shown beside the result, not as the result.
  function results(rs, one, many, firstHeader) {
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
    var line = stages.length + (stages.length === 1 ? one : many) + " finished · " + right + " of " + total +
      " questions right on the first try" + (total ? " (" + Math.round(100 * right / total) + "%)" : "") + " · " + num(pts) + " points";
    wrap.appendChild(el("p", "results-summary", line));
    sets.forEach(function (r) {
      wrap.appendChild(el("p", "results-summary", "Whole game: " + r.raw + " of " + r.max + " right on the first try · " +
        num(r.points) + " of " + num(r.points_max) + " points · " + day(r.timestamp)));
    });
    var table = el("table", "results-table"), head = el("tr");
    [firstHeader, "Right on the first try", "Points", "Finished"].forEach(function (h) { var th = el("th", "", h); th.scope = "col"; head.appendChild(th); });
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
  window.PaideiaResults = function (rs, opts) {
    opts = opts || {};
    return results(rs, opts.one || " stage", opts.many || " stages", opts.header || "Stage");
  };
})();
