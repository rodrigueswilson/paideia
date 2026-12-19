
  // ---------- Paideia layout patch (owner request 2026-12-19) ----------
  // The problem card is pinned under the score bar (paideia_patch.css). Its offsets follow the real heights, and a new
  // step scrolls to the step card, just under the pinned problem, instead of to the top of the page.
  (function () {
    var root = document.documentElement, hud = $("hud"), prob = $("problem");
    function measure() {
      root.style.setProperty("--hud-h", (hud && !hud.hidden ? hud.offsetHeight : 0) + "px");
      root.style.setProperty("--problem-h", (prob ? prob.offsetHeight : 0) + "px");
    }
    measure();
    if (window.ResizeObserver) { var ro = new ResizeObserver(measure); if (hud) ro.observe(hud); if (prob) ro.observe(prob); }
    window.addEventListener("resize", measure);
    var toTop = window.scrollTo.bind(window);
    window.scrollTo = function (o) {
      var step = $("step");
      if (o && typeof o === "object" && o.top === 0 && hud && !hud.hidden && step && !step.hidden) {
        measure();
        step.scrollIntoView({ behavior: o.behavior || "auto", block: "start" });
        return;
      }
      return toTop.apply(window, arguments);
    };
  })();

