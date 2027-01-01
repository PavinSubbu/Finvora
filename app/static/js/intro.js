/* Finvora 2.0 — True Cinematic 5-Second Opening Experience (Phase 16.2)
 *
 * Timeline (full first-launch / replay):
 *   0.0–0.8s  Ambient aurora light + flowing indigo/mint/lavender particles converge
 *   0.8–1.8s  Inline SVG Finvora "F" strokes draw progressively (stroke-dashoffset)
 *   1.8–3.2s  F geometry dissolves into liquid light particles morphing into real Living Orb
 *   3.2–4.2s  "Finvora" / "Money in Motion" reveals beneath the breathing glass sphere
 *   4.2–5.0s  FLIP shared-element glide moves the live intro Orb into dashboard slot
 *
 * Returning users (once per new session): ~550ms lightweight glass reveal.
 */
(function () {
  "use strict";

  var SEEN_KEY = "finvora_intro_seen_v2";
  var SESSION_KEY = "finvora_intro_session_v2";
  var SVG_NS = "http://www.w3.org/2000/svg";

  function prefersReducedMotion() {
    return Boolean(
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
  }

  function isLowPerf() {
    return (navigator.deviceMemory || 8) <= 2 || (navigator.hardwareConcurrency || 4) <= 2;
  }

  function easeOutCubic(t) {
    return 1 - Math.pow(1 - t, 3);
  }

  function easeInOutCubic(t) {
    return t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
  }

  function readOrbData() {
    var el = document.getElementById("living-orb-data");
    if (!el) return { mood: "no_goal", fillRatio: 0.42 };
    try {
      return JSON.parse(el.textContent || "{}") || { mood: "no_goal", fillRatio: 0.42 };
    } catch (_e) {
      return { mood: "no_goal", fillRatio: 0.42 };
    }
  }

  function buildInlineLogoSvg() {
    var svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", "0 0 128 128");
    svg.setAttribute("class", "fv-intro-svg-logo");
    svg.setAttribute("aria-hidden", "true");

    var defs = document.createElementNS(SVG_NS, "defs");
    defs.innerHTML =
      '<linearGradient id="fvIntroGradTop" x1="0" y1="0" x2="1" y2="0.6">' +
      '<stop offset="0%" stop-color="#FFFFFF"/>' +
      '<stop offset="50%" stop-color="#75CFFF"/>' +
      '<stop offset="100%" stop-color="#52E5C2"/>' +
      '</linearGradient>' +
      '<linearGradient id="fvIntroGradWave" x1="0" y1="0" x2="1" y2="0">' +
      '<stop offset="0%" stop-color="#B7AEFF"/>' +
      '<stop offset="100%" stop-color="#FFAA89"/>' +
      '</linearGradient>';
    svg.appendChild(defs);

    // Stroke path 1: F spine + top arm
    var spine = document.createElementNS(SVG_NS, "path");
    spine.setAttribute("d", "M44 98 V40 C44 33 49 28 56 28 H94");
    spine.setAttribute("class", "fv-intro-stroke fv-intro-stroke-spine");
    spine.setAttribute("stroke", "url(#fvIntroGradTop)");
    svg.appendChild(spine);

    // Stroke path 2: Flowing motion crossbar wave
    var wave = document.createElementNS(SVG_NS, "path");
    wave.setAttribute("d", "M44 64 C58 55 72 72 88 61");
    wave.setAttribute("class", "fv-intro-stroke fv-intro-stroke-wave");
    wave.setAttribute("stroke", "url(#fvIntroGradWave)");
    svg.appendChild(wave);

    // Accent orb dot inside F negative space
    var dot = document.createElementNS(SVG_NS, "circle");
    dot.setAttribute("cx", "90");
    dot.setAttribute("cy", "88");
    dot.setAttribute("r", "8.5");
    dot.setAttribute("class", "fv-intro-dot");
    dot.setAttribute("fill", "#52E5C2");
    svg.appendChild(dot);

    return { svg: svg, spine: spine, wave: wave, dot: dot };
  }

  // Sample 2D points from SVG paths to interpolate genuinely from "F" -> spherical Orb shell
  function sampleLogoPoints(parts, count) {
    var pts = [];
    try {
      var sLen = parts.spine.getTotalLength();
      var wLen = parts.wave.getTotalLength();
      var sCount = Math.round(count * 0.62);
      var wCount = count - sCount;
      for (var i = 0; i < sCount; i++) {
        var sp = parts.spine.getPointAtLength((i / Math.max(1, sCount - 1)) * sLen);
        pts.push({ x: sp.x - 64, y: sp.y - 64 });
      }
      for (var j = 0; j < wCount; j++) {
        var wp = parts.wave.getPointAtLength((j / Math.max(1, wCount - 1)) * wLen);
        pts.push({ x: wp.x - 64, y: wp.y - 64 });
      }
    } catch (_e) {
      for (var k = 0; k < count; k++) {
        var a = (k / count) * Math.PI * 2;
        pts.push({ x: Math.cos(a) * 32, y: Math.sin(a) * 32 });
      }
    }
    return pts;
  }

  function buildOverlay(shortMode) {
    var overlay = document.createElement("div");
    overlay.className = "fv-intro-overlay" + (shortMode ? " is-returning" : "");
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-modal", "true");
    overlay.setAttribute("aria-label", "Finvora opening animation");
    overlay.setAttribute("data-stage", shortMode ? "reveal" : "particles");

    var backdrop = document.createElement("div");
    backdrop.className = "fv-intro-backdrop";
    overlay.appendChild(backdrop);

    var canvas = document.createElement("canvas");
    canvas.className = "fv-intro-canvas";
    canvas.setAttribute("aria-hidden", "true");
    overlay.appendChild(canvas);

    var skipBtn = document.createElement("button");
    skipBtn.type = "button";
    skipBtn.className = "fv-intro-skip";
    skipBtn.textContent = "Skip intro";
    overlay.appendChild(skipBtn);

    // Center shared stage holds inline SVG logo morphing into the real Living Orb Canvas
    var center = document.createElement("div");
    center.className = "fv-intro-center";

    var orbHost = document.createElement("div");
    orbHost.className = "fv-intro-orb-host";
    var orbCanvas = document.createElement("canvas");
    orbCanvas.className = "fv-intro-orb-canvas";
    orbCanvas.width = 210;
    orbCanvas.height = 210;
    orbCanvas.setAttribute("aria-hidden", "true");
    orbHost.appendChild(orbCanvas);

    var logoParts = buildInlineLogoSvg();
    orbHost.appendChild(logoParts.svg);
    center.appendChild(orbHost);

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
    return {
      overlay: overlay,
      backdrop: backdrop,
      canvas: canvas,
      skipBtn: skipBtn,
      orbHost: orbHost,
      orbCanvas: orbCanvas,
      logoParts: logoParts,
      wordmark: wordmark,
    };
  }

  function runIntro(options) {
    var mode = (options && options.mode) || "full";
    var existing = document.querySelector(".fv-intro-overlay");
    if (existing) existing.remove();

    var shortMode = mode === "returning";
    var ui = buildOverlay(shortMode);
    document.body.appendChild(ui.overlay);

    // Prepare real SVG stroke-dasharray lengths for progressive draw
    var spineLen = 175;
    var waveLen = 70;
    try {
      spineLen = Math.ceil(ui.logoParts.spine.getTotalLength());
      waveLen = Math.ceil(ui.logoParts.wave.getTotalLength());
    } catch (_e) {}
    ui.logoParts.spine.style.strokeDasharray = String(spineLen);
    ui.logoParts.spine.style.strokeDashoffset = String(spineLen);
    ui.logoParts.wave.style.strokeDasharray = String(waveLen);
    ui.logoParts.wave.style.strokeDashoffset = String(waveLen);

    // Mount the REAL Living Orb renderer inside the intro stage
    var orbData = readOrbData();
    var introOrb = null;
    if (window.FinvoraOrb && typeof window.FinvoraOrb.createSphere === "function") {
      introOrb = window.FinvoraOrb.createSphere(ui.orbCanvas, orbData, {
        size: 210,
        alwaysVisible: true,
      });
    }

    var closed = false;
    var rafId = null;
    var timers = [];
    var heroHidden = false;

    function restoreHero() {
      if (heroHidden && window.FinvoraOrb) {
        window.FinvoraOrb.setHeroHidden(false);
        heroHidden = false;
      }
      document.body.classList.remove("fv-intro-active", "fv-intro-stagger");
    }

    function finish(immediate) {
      if (closed) return;
      closed = true;
      timers.forEach(function (id) { window.clearTimeout(id); });
      if (rafId) window.cancelAnimationFrame(rafId);
      document.removeEventListener("keydown", onKey);
      try {
        window.localStorage.setItem(SEEN_KEY, "1");
        window.sessionStorage.setItem(SESSION_KEY, "1");
      } catch (_e) {}
      if (immediate) {
        restoreHero();
        if (introOrb) introOrb.destroy();
        ui.overlay.remove();
        return;
      }
      ui.overlay.classList.add("is-leaving");
      window.setTimeout(function () {
        restoreHero();
        if (introOrb) introOrb.destroy();
        ui.overlay.remove();
      }, 280);
    }

    function onKey(ev) {
      if (ev.key === "Escape") finish(true);
    }

    ui.skipBtn.addEventListener("click", function () { finish(true); });
    document.addEventListener("keydown", onKey);
    document.body.classList.add("fv-intro-active");

    // Fast returning-user transition (~550ms)
    if (shortMode) {
      ui.logoParts.svg.style.opacity = "0";
      ui.orbCanvas.style.opacity = "1";
      ui.orbCanvas.style.transform = "scale(1)";
      timers.push(window.setTimeout(function () {
        performGlide(ui, function () { heroHidden = true; });
      }, 120));
      timers.push(window.setTimeout(function () { finish(false); }, 560));
      return;
    }

    // Full 5.0-second cinematic Canvas + SVG + FLIP choreography
    var ctx = ui.canvas.getContext ? ui.canvas.getContext("2d") : null;
    var low = isLowPerf();
    var ambientCount = low ? 26 : 48;
    var morphCount = low ? 34 : 64;
    var ambient = [];
    for (var i = 0; i < ambientCount; i++) {
      ambient.push({
        ax: Math.random(),
        ay: Math.random(),
        r: 1.4 + Math.random() * 3.4,
        c: ["#635BFF", "#52E5C2", "#B7AEFF", "#75CFFF"][i % 4],
        drift: Math.random() * Math.PI * 2,
      });
    }
    var fPoints = sampleLogoPoints(ui.logoParts, morphCount);
    var morphSeeds = fPoints.map(function (pt, idx) {
      var ang = (idx / morphCount) * Math.PI * 2;
      return {
        sx: pt.x * 1.45,
        sy: pt.y * 1.45,
        tx: Math.cos(ang) * 84,
        ty: Math.sin(ang) * 84,
        c: ["#75CFFF", "#52E5C2", "#B7AEFF", "#FFAA89"][idx % 4],
        r: 1.8 + (idx % 3) * 1.1,
      };
    });

    var startTime = performance.now();
    var glideStarted = false;
    var stageSet = { particles: true };

    function setStage(name) {
      if (stageSet[name]) return;
      stageSet[name] = true;
      ui.overlay.setAttribute("data-stage", name);
    }

    function performGlide(elements, onHideHero) {
      var destRect = window.FinvoraOrb && window.FinvoraOrb.getCanvasRect
        ? window.FinvoraOrb.getCanvasRect()
        : null;
      elements.wordmark.classList.add("is-fading-out");
      elements.backdrop.classList.add("is-fading-out");
      elements.skipBtn.classList.add("is-fading-out");
      document.body.classList.add("fv-intro-stagger");

      if (!destRect) {
        // Graceful fallback when dashboard Orb is absent/hidden/off-screen
        elements.orbHost.style.transition = "transform 680ms cubic-bezier(0.22,1,0.36,1), opacity 680ms ease";
        elements.orbHost.style.transform = "scale(0.88)";
        elements.orbHost.style.opacity = "0";
        return;
      }

      // Check if destination rect is on-screen; if off-screen fade gracefully
      if (destRect.bottom < 0 || destRect.top > window.innerHeight) {
        elements.orbHost.style.transition = "opacity 560ms ease, transform 560ms ease";
        elements.orbHost.style.opacity = "0";
        return;
      }

      var hostRect = elements.orbHost.getBoundingClientRect();
      var srcCx = hostRect.left + hostRect.width / 2;
      var srcCy = hostRect.top + hostRect.height / 2;
      var dstCx = destRect.left + destRect.width / 2;
      var dstCy = destRect.top + destRect.height / 2;
      var dx = dstCx - srcCx;
      var dy = dstCy - srcCy;
      var scale = destRect.width / Math.max(1, hostRect.width);

      // Hide destination canvas during glide so zero duplicate Orbs appear
      if (window.FinvoraOrb) {
        window.FinvoraOrb.setHeroHidden(true);
        if (typeof onHideHero === "function") onHideHero();
      }

      elements.orbHost.style.transition = "transform 720ms cubic-bezier(0.22, 1, 0.36, 1)";
      elements.orbHost.style.transformOrigin = "center center";
      elements.orbHost.style.transform =
        "translate3d(" + dx.toFixed(1) + "px, " + dy.toFixed(1) + "px, 0) scale(" + scale.toFixed(4) + ")";
    }

    function frame(now) {
      if (closed) return;
      var elapsed = now - startTime;
      var sec = elapsed / 1000;

      // Update stage markers cleanly
      if (sec >= 0.8 && sec < 1.8) setStage("logo");
      else if (sec >= 1.8 && sec < 3.2) setStage("morph");
      else if (sec >= 3.2 && sec < 4.2) setStage("reveal");
      else if (sec >= 4.2) setStage("glide");

      // Phase 2 (0.8–1.8s): Progressive SVG stroke-dashoffset draw
      if (sec >= 0.8 && sec <= 2.2) {
        var lp = Math.min(1, Math.max(0, (sec - 0.8) / 0.85));
        var ep = easeOutCubic(lp);
        ui.logoParts.spine.style.strokeDashoffset = String((1 - ep) * spineLen);
        var wp = Math.min(1, Math.max(0, (sec - 1.05) / 0.65));
        ui.logoParts.wave.style.strokeDashoffset = String((1 - easeOutCubic(wp)) * waveLen);
        ui.logoParts.dot.style.opacity = String(Math.min(1, Math.max(0, (sec - 1.25) / 0.4)));
      }

      // Phase 3 (1.8–3.2s): Logo dissolves as real Living Orb emerges smoothly
      if (sec >= 1.8) {
        var mp = Math.min(1, (sec - 1.8) / 1.1);
        var em = easeInOutCubic(mp);
        ui.logoParts.svg.style.opacity = String(Math.max(0, 1 - em * 1.25));
        ui.logoParts.svg.style.transform = "scale(" + (1 - em * 0.28).toFixed(3) + ") rotate(" + (em * 18).toFixed(1) + "deg)";
        ui.orbCanvas.style.opacity = String(Math.min(1, em * 1.18));
        ui.orbCanvas.style.transform = "scale(" + (0.35 + em * 0.65).toFixed(3) + ")";
      }

      // Phase 5 (4.2–5.0s): Shared-element FLIP glide into dashboard hero slot
      if (sec >= 4.2 && !glideStarted) {
        glideStarted = true;
        performGlide(ui, function () { heroHidden = true; });
      }

      // Ambient & Morph Particle Canvas
      if (ctx) {
        var w = window.innerWidth;
        var h = window.innerHeight;
        if (ui.canvas.width !== w || ui.canvas.height !== h) {
          ui.canvas.width = w;
          ui.canvas.height = h;
        }
        ctx.clearRect(0, 0, w, h);

        var hostRect = ui.orbHost.getBoundingClientRect();
        var cx = hostRect.left + hostRect.width / 2;
        var cy = hostRect.top + hostRect.height / 2;

        // Ambient particles (0–4.2s)
        var ambientFade = sec >= 4.0 ? Math.max(0, 1 - (sec - 4.0) / 0.55) : 1;
        if (ambientFade > 0.01) {
          var pull = sec < 0.8 ? easeOutCubic(sec / 0.8) * 0.35 : 0.35 + Math.min(1, (sec - 0.8) / 1.8) * 0.48;
          for (var a = 0; a < ambient.length; a++) {
            var p = ambient[a];
            var px = (p.ax * w) * (1 - pull) + cx * pull + Math.sin(sec * 1.4 + p.drift) * 14 * (1 - pull * 0.6);
            var py = (p.ay * h) * (1 - pull) + cy * pull + Math.cos(sec * 1.2 + p.drift) * 14 * (1 - pull * 0.6);
            ctx.beginPath();
            ctx.arc(px, py, p.r, 0, Math.PI * 2);
            ctx.fillStyle = p.c;
            ctx.globalAlpha = ambientFade * (0.28 + Math.min(0.5, sec * 0.35));
            ctx.fill();
          }
          ctx.globalAlpha = 1;
        }

        // Morph stream particles interpolating from sampled "F" paths -> glass sphere shell (1.8–3.2s)
        if (sec >= 1.75 && sec <= 3.35) {
          var t = Math.min(1, Math.max(0, (sec - 1.75) / 1.35));
          var et = easeInOutCubic(t);
          var mAlpha = t < 0.2 ? t / 0.2 : Math.max(0, 1 - (t - 0.55) / 0.45);
          for (var m = 0; m < morphSeeds.length; m++) {
            var ms = morphSeeds[m];
            var swirl = Math.sin(et * Math.PI) * 26 * (m % 2 === 0 ? 1 : -1);
            var mx = cx + ms.sx + (ms.tx - ms.sx) * et + swirl * 0.6;
            var my = cy + ms.sy + (ms.ty - ms.sy) * et - Math.abs(swirl) * 0.2;
            ctx.beginPath();
            ctx.arc(mx, my, ms.r * (1.2 - et * 0.35), 0, Math.PI * 2);
            ctx.fillStyle = ms.c;
            ctx.globalAlpha = mAlpha * 0.92;
            ctx.fill();
          }
          ctx.globalAlpha = 1;
        }
      }

      if (sec < 5.05) {
        rafId = window.requestAnimationFrame(frame);
      } else {
        finish(true);
      }
    }

    rafId = window.requestAnimationFrame(frame);
    // Hard safety cap so intro never lingers under throttled tabs
    timers.push(window.setTimeout(function () { finish(true); }, 5600));
  }

  window.finvoraReplayIntro = function (mode) {
    if (prefersReducedMotion()) return;
    runIntro({ mode: mode || "full" });
  };

  document.addEventListener("DOMContentLoaded", function () {
    var params = new URLSearchParams(window.location.search);
    var explicitReplay = params.get("replay_intro") === "1";
    var testReturning = params.get("test_returning_intro") === "1";

    if (explicitReplay) {
      if (!prefersReducedMotion()) runIntro({ mode: "full" });
      return;
    }
    if (testReturning) {
      if (!prefersReducedMotion()) runIntro({ mode: "returning" });
      return;
    }

    if (prefersReducedMotion() || navigator.webdriver) return;

    var isHome = window.location.pathname === "/" || window.location.pathname === "/dashboard";
    if (!isHome) return;

    var seenBefore = false;
    var seenThisSession = false;
    try {
      seenBefore = window.localStorage.getItem(SEEN_KEY) === "1";
      seenThisSession = window.sessionStorage.getItem(SESSION_KEY) === "1";
    } catch (_e) {
      seenBefore = true;
      seenThisSession = true;
    }

    if (!seenBefore) {
      runIntro({ mode: "full" });
    } else if (!seenThisSession) {
      runIntro({ mode: "returning" });
    }
  });
})();
