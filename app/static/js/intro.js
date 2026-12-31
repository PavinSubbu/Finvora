/* Finvora 2.0 — Cinematic 5-Second Opening Experience */
(function () {
  "use strict";

  var SEEN_KEY = "finvora_intro_seen_v2";

  function prefersReducedMotion() {
    return (
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
  }

  function buildOverlay() {
    var overlay = document.createElement("div");
    overlay.className = "fv-intro-overlay";
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-label", "Finvora opening animation");
    overlay.setAttribute("data-stage", "particles");

    var canvas = document.createElement("canvas");
    canvas.className = "fv-intro-canvas";
    canvas.setAttribute("aria-hidden", "true");
    overlay.appendChild(canvas);

    var skipBtn = document.createElement("button");
    skipBtn.type = "button";
    skipBtn.className = "fv-intro-skip";
    skipBtn.textContent = "Skip intro";
    overlay.appendChild(skipBtn);

    var center = document.createElement("div");
    center.className = "fv-intro-center";

    var logoImg = document.createElement("img");
    logoImg.src = "/static/icons/icon.svg";
    logoImg.alt = "Finvora logo";
    logoImg.className = "fv-intro-logo";
    center.appendChild(logoImg);

    var wordmark = document.createElement("div");
    wordmark.className = "fv-intro-wordmark";
    var h1 = document.createElement("h1");
    h1.textContent = "Finvora";
    var p = document.createElement("p");
    p.textContent = "Money in Motion";
    wordmark.appendChild(h1);
    wordmark.appendChild(p);
    center.appendChild(wordmark);

    overlay.appendChild(center);
    return { overlay: overlay, canvas: canvas, skipBtn: skipBtn };
  }

  function playParticles(canvas, durationMs) {
    var ctx = canvas.getContext ? canvas.getContext("2d") : null;
    if (!ctx) return function () {};
    var active = true;
    var start = performance.now();
    var count = 42;
    var dots = [];
    for (var i = 0; i < count; i++) {
      dots.push({
        x: Math.random(),
        y: Math.random(),
        r: 1.5 + Math.random() * 3.5,
        c: ["#52E5C2", "#75CFFF", "#B7AEFF", "#FFAA89"][i % 4],
        spd: 0.25 + Math.random() * 0.65,
      });
    }

    function step(now) {
      if (!active) return;
      var elapsed = now - start;
      var t = Math.min(1, elapsed / durationMs);
      var w = (canvas.width = window.innerWidth);
      var h = (canvas.height = window.innerHeight);
      ctx.clearRect(0, 0, w, h);

      var cx = w / 2;
      var cy = h / 2;

      // Ambient particles converge toward the glass orb core during 1.8s–3.2s
      var pull = t > 0.36 ? Math.min(1, (t - 0.36) / 0.36) : 0;
      for (var i = 0; i < dots.length; i++) {
        var d = dots[i];
        var px = (d.x * w) * (1 - pull * 0.72) + cx * (pull * 0.72);
        var py = (d.y * h) * (1 - pull * 0.72) + cy * (pull * 0.72);
        ctx.beginPath();
        ctx.arc(px, py, d.r * (1 + Math.sin(elapsed * 0.004 + i) * 0.25), 0, Math.PI * 2);
        ctx.fillStyle = d.c;
        ctx.globalAlpha = 0.25 + Math.min(0.6, t);
        ctx.fill();
      }
      ctx.globalAlpha = 1;

      // Flowing liquid ring forms tightly around the logo (above the wordmark) between 1.8s and 4.2s
      if (t >= 0.36) {
        var rt = Math.min(1, (t - 0.36) / 0.28);
        var eased = 1 - Math.pow(1 - rt, 3);
        var maxR = Math.min(w, h) * 0.20;
        var targetR = 66;
        var radius = maxR - (maxR - targetR) * eased;
        var logoEl = canvas.parentNode ? canvas.parentNode.querySelector(".fv-intro-logo") : null;
        var ringCy = cy - 58;
        if (logoEl && logoEl.getBoundingClientRect) {
          var rect = logoEl.getBoundingClientRect();
          if (rect.height > 0) ringCy = rect.top + rect.height / 2;
        }
        ctx.beginPath();
        ctx.arc(cx, ringCy, Math.max(58, radius), 0, Math.PI * 2);
        ctx.strokeStyle = "rgba(82,229,194," + (0.6 * rt) + ")";
        ctx.lineWidth = 2.5;
        ctx.stroke();
      }

      if (elapsed < durationMs) {
        window.requestAnimationFrame(step);
      }
    }
    window.requestAnimationFrame(step);
    return function stop() { active = false; };
  }

  function runIntro(options) {
    var force = Boolean(options && options.force);
    var existing = document.querySelector(".fv-intro-overlay");
    if (existing) existing.remove();

    var ui = buildOverlay();
    document.body.appendChild(ui.overlay);

    var timers = [];
    var stopCanvas = playParticles(ui.canvas, force ? 5000 : 1200);
    var closed = false;

    function finish() {
      if (closed) return;
      closed = true;
      timers.forEach(function (id) { window.clearTimeout(id); });
      stopCanvas();
      document.removeEventListener("keydown", onKey);
      ui.overlay.classList.add("is-leaving");
      try { window.localStorage.setItem(SEEN_KEY, "1"); } catch (_e) {}
      window.setTimeout(function () { ui.overlay.remove(); }, 680);
    }

    function onKey(ev) {
      if (ev.key === "Escape") finish();
    }

    ui.skipBtn.addEventListener("click", finish);
    document.addEventListener("keydown", onKey);

    if (force) {
      // Full 5-second cinematic sequence
      timers.push(window.setTimeout(function () { ui.overlay.setAttribute("data-stage", "logo"); }, 800));
      timers.push(window.setTimeout(function () { ui.overlay.setAttribute("data-stage", "morph"); }, 1800));
      timers.push(window.setTimeout(function () { ui.overlay.setAttribute("data-stage", "reveal"); }, 3200));
      timers.push(window.setTimeout(finish, 4800));
    } else {
      // Returning user fast reveal
      ui.overlay.setAttribute("data-stage", "reveal");
      timers.push(window.setTimeout(finish, 550));
    }
  }

  window.finvoraReplayIntro = function () {
    runIntro({ force: true });
  };

  document.addEventListener("DOMContentLoaded", function () {
    var params = new URLSearchParams(window.location.search);
    var explicitReplay = params.get("replay_intro") === "1";

    if (explicitReplay) {
      runIntro({ force: true });
      return;
    }

    // Never block automated verification or reduced-motion users on page load
    if (prefersReducedMotion() || navigator.webdriver) {
      return;
    }

    // Only auto-play on dashboard/home
    var isHome = window.location.pathname === "/" || window.location.pathname === "/dashboard";
    if (!isHome) return;

    var seen = false;
    try { seen = window.localStorage.getItem(SEEN_KEY) === "1"; } catch (_e) { seen = true; }
    if (!seen) {
      runIntro({ force: true });
    }
  });
})();
