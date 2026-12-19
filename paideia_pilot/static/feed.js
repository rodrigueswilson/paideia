"use strict";
// Paideia's feed (D-060). Game posts come from cmi5 feed courses: one assignable unit, one problem solved one way.
// Reading posts are the approved Frameworks posts, when this app is configured with the private feed (D-025).
(function () {
  var status = document.getElementById("status");
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function pick(map, lang) {
    map = map || {};
    var keys = Object.keys(map), hit = keys.filter(function (k) { return k.toLowerCase().indexOf(lang) === 0; })[0];
    return hit ? map[hit] : (lang === "en" && keys.length ? map[keys[0]] : "");
  }
  function getJSON(url) { return fetch(url).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }); }

  function play(post, box, button) {
    button.disabled = true;
    status.textContent = "Opening the problem…";
    fetch("/api/cmi5/launch", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ course: post.course, au: post.au, "return": "/feed" }) })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j.error || r.status); return j; }); })
      .then(function (j) {
        status.textContent = "";
        var frame = el("iframe", "stage");
        frame.title = pick(post.title, "en");
        frame.src = j.url;
        box.appendChild(frame);
        button.hidden = true;
        frame.scrollIntoView({ behavior: "smooth", block: "start" });
      })
      .catch(function (e) { button.disabled = false; status.textContent = "Could not open the problem: " + e.message; });
  }
  // The stage tells the feed when it is completed (fraction_quest/cmi5_runtime.js), so the next post can come up.
  window.addEventListener("message", function (e) {
    if (e.origin !== location.origin || !e.data || e.data.paideia !== "cmi5-completed") return;
    var box = document.getElementById("next-post");
    if (box.querySelector(".next-btn")) return;
    var b = el("button", "primary next-btn", "Next post →");
    b.addEventListener("click", load);
    var row = el("div", "post-actions"); row.appendChild(b);
    box.insertBefore(row, box.querySelector("iframe"));
  });

  function nextPost(feed) {
    var sec = document.getElementById("next-section"), box = document.getElementById("next-post");
    box.innerHTML = "";
    sec.hidden = false;
    var p = feed.next;
    if (!p) { box.appendChild(el("p", "", "You have played every game post. Well done.")); return; }
    box.appendChild(el("div", "eyebrow", p.course_title.split(":")[0] + " · post " + (feed.total - feed.remaining + 1) + " of " + feed.total));
    box.appendChild(el("h3", "", pick(p.title, "en")));
    var tpt = pick(p.title, "pt"); if (tpt) { var h = el("p", "meta", tpt); h.lang = "pt-BR"; box.appendChild(h); }
    box.appendChild(el("p", "problem-text", pick(p.text, "en")));
    var pt = pick(p.text, "pt"); if (pt) { var q = el("p", "problem-text pt", pt); q.lang = "pt-BR"; box.appendChild(q); }
    var row = el("div", "post-actions"), b = el("button", "primary", "Play this problem");
    b.addEventListener("click", function () { play(p, box, b); });
    row.appendChild(b); box.appendChild(row);
  }
  // The learner's results, as on the Games page (results.js): the posts played here, then each whole game, which
  // keeps its own progress (D-060).
  function donePosts(feed) {
    var sec = document.getElementById("done-section"), box = document.getElementById("done");
    getJSON("/api/cmi5/courses").then(function (j) {
      box.innerHTML = "";
      var any = false;
      var feeds = j.courses.filter(function (c) { return c.kind === "feed"; }),
          games = j.courses.filter(function (c) { return c.kind === "game"; });
      feeds.concat(games).forEach(function (c) {
        if (!(c.results || []).length) return;
        any = true;
        var isFeed = c.kind === "feed";
        var t = window.PaideiaResults(c.results, isFeed ? { one: " post", many: " posts", header: "Post" } : {});
        var h = t.querySelector("h4");
        h.textContent = isFeed ? "Posts played in the feed" : c.title + " (whole game, in Games)";
        if (isFeed) t.insertBefore(el("p", "meta", feed.remaining + " of " + feed.total + " posts still to play."), h.nextSibling);
        box.appendChild(t);
      });
      sec.hidden = !any;
    }).catch(function () { sec.hidden = true; });
  }
  function readingPosts(state) {
    var sec = document.getElementById("reading-section"), list = document.getElementById("reading");
    if (!state.private_feed) { sec.hidden = true; return; }
    getJSON("/api/frameworks").then(function (j) {
      list.innerHTML = "";
      j.posts.forEach(function (p) {
        var a = el("article", "object post");
        a.appendChild(el("h3", "", p.title));
        if (p.objective) a.appendChild(el("p", "", p.objective));
        var link = el("a", "", "Read this post"); link.href = "/frameworks";
        a.appendChild(link);
        list.appendChild(a);
      });
      sec.hidden = !j.posts.length;
    }).catch(function () { sec.hidden = true; });
  }
  function load() {
    status.textContent = "";
    getJSON("/api/feed").then(function (feed) { nextPost(feed); donePosts(feed); window.scrollTo(0, 0); })
      .catch(function () { status.textContent = "The feed is unavailable."; });
  }
  getJSON("/api/state").then(readingPosts).catch(function () {});
  load();
})();
