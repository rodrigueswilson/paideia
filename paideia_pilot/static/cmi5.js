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
        var last = (c.results || []).slice(-1)[0];
        if (last) box.appendChild(el("p", "meta", "Latest result: " + last.activity + ", " + last.raw + " of " + last.max +
          " questions right on the first try."));
      }
      list.appendChild(box);
    });
  }
  fetch("/api/cmi5/courses" + (kind ? "?kind=" + encodeURIComponent(kind) : "")).then(function (r) { return r.json(); }).then(function (j) { show(j.courses); })
    .catch(function () { status.textContent = "The course list is unavailable."; });
})();
