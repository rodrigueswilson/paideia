  // ---------- cmi5 runtime (Paideia; replaces LP2's SCORM 2004 runtime, see fraction_quest/PROVENANCE.md) ----------
  // The page is a cmi5 assignable unit. Paideia's launch page opens it with endpoint, fetch, actor, registration and
  // activityId in the query (cmi5 section 8.1). It gets a one-time auth token from the fetch URL, reads the launch data,
  // restores the student's place from an xAPI state document, and reports to Paideia's local LRS (decision D-058).
  // Assessment (D-059): each question sends one "answered" statement: right on the first try (success), the tries,
  // and the hints seen (a hint is shown only after a wrong try). Each stage sends a "scored" statement: questions right
  // on the first try out of the stage's questions. Game points travel as an extension and stay on screen; they are
  // not the assessment. "completed" is sent once, when the last stage is finished; there is no "passed" or "failed".
  var X = { CTX: "https://w3id.org/xapi/cmi5/context/extensions/sessionid",
            CAT: "https://w3id.org/xapi/cmi5/context/categories/cmi5",
            MOVEON: "https://w3id.org/xapi/cmi5/context/categories/moveon",
            EXT: "https://paideia.local/xapi/extensions/",
            STATE: "https://paideia.local/xapi/state/fraction-quest/progress" };
  var started = Date.now(), ended = false, api = null, launched = false;
  function iso(ms) {
    var s = Math.max(0, ms / 1000);
    return "PT" + Math.floor(s / 3600) + "H" + Math.floor((s % 3600) / 60) + "M" + (s % 60).toFixed(2) + "S";
  }
  function sync(method, url, body, auth) {
    // Start-up only: the engine below needs the saved place before it draws. The LRS is on loopback.
    var x = new XMLHttpRequest();
    x.open(method, url, false);
    x.setRequestHeader("X-Experience-API-Version", "1.0.3");
    if (auth) x.setRequestHeader("Authorization", auth);
    if (body !== undefined) x.setRequestHeader("Content-Type", "application/json");
    x.send(body === undefined ? null : JSON.stringify(body));
    return { status: x.status, json: function () { return x.responseText ? JSON.parse(x.responseText) : null; } };
  }
  function qs(p) { var o = []; for (var k in p) if (p[k] !== undefined) o.push(encodeURIComponent(k) + "=" + encodeURIComponent(p[k])); return o.join("&"); }
  (function connect() {
    var q = new URLSearchParams(location.search), endpoint = q.get("endpoint"), fetchUrl = q.get("fetch");
    if (!endpoint || !fetchUrl || !q.get("actor") || !q.get("registration") || !q.get("activityId")) return;
    launched = true;
    try {
      var tok = sync("POST", fetchUrl).json();
      if (!tok || !tok["auth-token"]) return;
      var c = { endpoint: endpoint.replace(/\/?$/, "/"), auth: "Basic " + tok["auth-token"], actor: JSON.parse(q.get("actor")),
                registration: q.get("registration"), activityId: q.get("activityId") };
      var base = { activityId: c.activityId, agent: JSON.stringify(c.actor), registration: c.registration };
      var ld = sync("GET", c.endpoint + "activities/state?" + qs(Object.assign({ stateId: "LMS.LaunchData" }, base)), undefined, c.auth);
      if (ld.status !== 200) return;
      c.launch = ld.json();
      c.stateUrl = c.endpoint + "activities/state?" + qs(Object.assign({ stateId: X.STATE }, base));
      // cmi5 asks the AU to read the learner preferences. The page's own language switch (kept on this device) wins,
      // so the answer is only read, not applied.
      sync("GET", c.endpoint + "agents/profile?" + qs({ agent: JSON.stringify(c.actor), profileId: "cmi5LearnerPreferences" }), undefined, c.auth);
      var st = sync("GET", c.stateUrl, undefined, c.auth);
      if (st.status === 200) {
        var saved = st.json();
        if (saved && saved.v === 2 && saved.id === P.id && saved.li < LESSONS.length) S = saved;
      }
      api = c;
    } catch (e) { api = null; }
  })();
  // Requests go out one at a time, in order. On page exit, `flush` sends what is still waiting at once, as keepalive
  // requests started during "pagehide" (a request started later would never leave an unloading page).
  var waiting = [], busy = false;
  function request(item, keepalive) {
    return fetch(item.url, { method: item.method, keepalive: !!keepalive, headers: { "Content-Type": "application/json",
      "X-Experience-API-Version": "1.0.3", "Authorization": api.auth }, body: JSON.stringify(item.body) });
  }
  function pump() {
    if (busy || !waiting.length || ended) return;
    busy = true;
    request(waiting[0]).then(function (r) { if (!r.ok && r.status !== 204) noteProblem(r.status); }, function () { noteProblem(0); })
      .then(function () { waiting.shift(); busy = false; pump(); });
  }
  function send(method, url, body) {
    if (!api) return;
    waiting.push({ method: method, url: url, body: body });
    pump();
  }
  function flush(finalStatement) {
    var rest = waiting.slice(busy ? 1 : 0), batch = [];
    waiting = [];
    rest.forEach(function (item) {
      if (item.url === api.endpoint + "statements") batch.push(item.body);
      else if (item.url !== api.stateUrl) request(item, true);
    });
    request({ method: "PUT", url: api.stateUrl, body: S }, true);
    request({ method: "POST", url: api.endpoint + "statements", body: batch.concat([finalStatement]) }, true);
  }
  function noteProblem(status) {
    $("report-note").textContent = "Paideia did not save the last step (" + (status || "no connection") + "). Reload the page to reconnect.";
  }
  function uuid() {
    if (window.crypto && crypto.randomUUID) return crypto.randomUUID();
    var b = crypto.getRandomValues(new Uint8Array(16)); b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
    var h = Array.prototype.map.call(b, function (x) { return (x + 256).toString(16).slice(1); }).join("");
    return h.slice(0, 8) + "-" + h.slice(8, 12) + "-" + h.slice(12, 16) + "-" + h.slice(16, 20) + "-" + h.slice(20);
  }
  function statement(verb, display, object, result, opts) {
    opts = opts || {};
    var tpl = api.launch.contextTemplate || {}, ctx = JSON.parse(JSON.stringify(tpl));
    ctx.registration = api.registration;
    ctx.contextActivities = ctx.contextActivities || {};
    if (opts.cmi5) {
      ctx.contextActivities.category = (ctx.contextActivities.category || []).concat([{ id: X.CAT }].concat(opts.moveon ? [{ id: X.MOVEON }] : []));
    } else {
      ctx.contextActivities.parent = [{ id: api.activityId }].concat(opts.parent || []);
    }
    var s = { id: uuid(), actor: api.actor, verb: { id: verb, display: { "en-US": display } },
              object: object || { objectType: "Activity", id: api.activityId }, context: ctx, timestamp: new Date().toISOString() };
    if (result) s.result = result;
    if (opts.build) return s;
    send("POST", api.endpoint + "statements", s);
  }
  var NORMAL = function () { return api && (api.launch.launchMode || "Normal") === "Normal"; };
  if (api) statement("http://adlnet.gov/expapi/verbs/initialized", "initialized", null, null, { cmi5: true });

  setLesson();
  if (!(S.si < STEPS.length) || S.qi > STEPS[S.si].questions.length) {
    S.si = 0; S.qi = 0; S.wait = false; S.stage = false; S.tape = blankTape();
  }
  function save() {
    if (!api || ended) return;
    send("PUT", api.stateUrl, S);
  }
  function part(s) { return String(s).replace(/[^A-Za-z0-9_-]+/g, "_") || "x"; }
  function act(kind, id, name, extra) {
    var o = { objectType: "Activity", id: api.activityId + "/" + kind + "/" + part(id), definition: { name: { "en-US": name } } };
    if (extra) Object.assign(o.definition, extra);
    return o;
  }
  function lessonAct() { return act("stage", L.id, "Problem " + L.problem + " · Way " + L.way + " (" + L.way_title.en + ")"); }
  function report(q) {
    if (!NORMAL() || ended) return;
    var tries = S.att[q.id] || 1, first = S.first[q.id], type = q.type === "choice" ? "choice" : (q.type === "cut" || q.type === "shade") ? "numeric" : "fill-in";
    var resp = q.type === "choice" ? (q.options[first] ? q.options[first].en : String(first)) : String(first);
    var ext = {}; ext[X.EXT + "tries"] = tries; ext[X.EXT + "hints-seen"] = tries - 1;
    ext[X.EXT + "points"] = tries === 1 ? 100 : tries === 2 ? 50 : 25;
    statement("http://adlnet.gov/expapi/verbs/answered", "answered",
      act("question", L.id + "-" + q.id, "Step " + (q.step + 1) + ". " + q.text.en,
          { type: "http://adlnet.gov/expapi/activities/cmi.interaction", interactionType: type }),
      { success: !!S.ok1[q.id], completion: true, response: resp.slice(0, 250), extensions: ext },
      { parent: [lessonAct()] });
  }
  function reportLesson(right, hard) {
    if (!NORMAL() || ended) return;
    var ext = {}; ext[X.EXT + "points"] = (S.pts || 0) - (S.pts0 || 0); ext[X.EXT + "three-or-more-tries"] = hard;
    statement("http://adlnet.gov/expapi/verbs/scored", "scored", lessonAct(),
      { score: { raw: right, min: 0, max: L.total, scaled: L.total ? +(right / L.total).toFixed(4) : 0 }, completion: true, extensions: ext });
  }
  function firstTryRight() {
    var n = Object.keys(S.ok1).filter(function (k) { return S.ok1[k]; }).length;
    Object.keys(S.done).forEach(function (k) { n += S.done[k][0]; });
    return n;
  }
  function reportScore(final) {
    if (!api || ended) return;
    if (final && NORMAL() && !S.cmi5Completed) {
      var right = firstTryRight(), ext = {}; ext[X.EXT + "points"] = S.pts || 0; ext[X.EXT + "points-max"] = ALLQ * 100;
      // A single stage (a feed post, D-060) already has its stage result; only the whole game adds a set result.
      if (!SINGLE) statement("http://adlnet.gov/expapi/verbs/scored", "scored", act("set", P.id, "All stages"),
        { score: { raw: right, min: 0, max: ALLQ, scaled: +(right / ALLQ).toFixed(4) }, extensions: ext });
      statement("http://adlnet.gov/expapi/verbs/completed", "completed", null,
        { completion: true, duration: iso(Date.now() - started) }, { cmi5: true, moveon: true });
      S.cmi5Completed = true;
    }
    // Inside a feed post (D-060), tell the feed that this stage is done, so it can offer the next post.
    if (final && window.parent !== window) {
      try { window.parent.postMessage({ paideia: "cmi5-completed" }, location.origin); } catch (e) {}
    }
    save();
  }
  function end() {
    if (!api || ended) return;
    var t = statement("http://adlnet.gov/expapi/verbs/terminated", "terminated", null,
      { duration: iso(Date.now() - started) }, { cmi5: true, build: true });
    flush(t);
    ended = true;
  }
  window.addEventListener("pagehide", end);
  window.addEventListener("pageshow", function (e) {
    if (e.persisted && ended) $("report-note").textContent = "Reload this page to keep saving your work.";
  });
  (function note() {
    var n = $("report-note");
    if (!api && launched) {
      // A launch link works once (cmi5's one-time token), so a reload lands here.
      n.textContent = "This launch has ended, so this page is not saving. ";
      var again = document.createElement("a"); again.href = "/cmi5"; again.target = "_top"; again.textContent = "Open the course again from Paideia";
      n.appendChild(again); n.appendChild(document.createTextNode(" to continue where you stopped."));
      return;
    }
    if (!api) { n.textContent = "Not connected to Paideia: this is a practice copy, and your work is not saved."; return; }
    n.textContent = "Your work is saved in Paideia as you go. ";
    var back = api.launch.returnURL;
    if (back && /^\//.test(back)) {
      var a = document.createElement("a"); a.href = back; a.target = "_top"; a.textContent = "Back to Paideia";
      n.appendChild(a);
    }
  })();

