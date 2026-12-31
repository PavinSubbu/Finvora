/* Finvora 2.0 — Interactive Liquid Glass Living Orb & Event Controller (Phase 16.2) */
(function () {
  "use strict";

  var REACTION_DURATION = {
    "finvora:income-added": 950,
    "finvora:expense-added": 850,
    "finvora:savings-contributed": 1150,
    "finvora:goal-completed": 2300,
    "finvora:budget-warning": 1250,
    "finvora:financial-data-updated": 650,
  };

  function readJsonScript(id) {
    var el = document.getElementById(id);
    if (!el) return null;
    try {
      return JSON.parse(el.textContent || "null");
    } catch (_e) {
      return null;
    }
  }

  function cssVar(name, fallback) {
    var val = getComputedStyle(document.documentElement).getPropertyValue(name);
    return (val && val.trim()) || fallback;
  }

  function prefersReducedMotion() {
    return Boolean(
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
  }

  function isLowPerfDevice() {
    var mem = navigator.deviceMemory || 8;
    var cores = navigator.hardwareConcurrency || 4;
    return mem <= 2 || cores <= 2;
  }

  function parseRgb(hex, fallback) {
    if (!hex || typeof hex !== "string") return fallback || [86, 69, 218];
    var clean = hex.replace("#", "").trim();
    if (clean.length === 3) {
      clean = clean[0] + clean[0] + clean[1] + clean[1] + clean[2] + clean[2];
    }
    var n = parseInt(clean, 16);
    if (Number.isNaN(n)) return fallback || [86, 69, 218];
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }

  function lerp(a, b, t) {
    return a + (b - a) * t;
  }

  function lerpRgb(cur, target, t) {
    cur[0] = lerp(cur[0], target[0], t);
    cur[1] = lerp(cur[1], target[1], t);
    cur[2] = lerp(cur[2], target[2], t);
  }

  function rgba(rgb, alpha) {
    return (
      "rgba(" +
      Math.round(rgb[0]) + "," +
      Math.round(rgb[1]) + "," +
      Math.round(rgb[2]) + "," +
      Math.max(0, Math.min(1, alpha)).toFixed(3) + ")"
    );
  }

  function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
  }

  function normalizeState(raw) {
    var map = {
      warning: "budget_warning",
      expense: "high_outflow",
      income: "positive_flow",
      complete: "goal_completed_calm",
      empty: "no_goal",
    };
    return map[raw] || raw || "idle";
  }

  function targetPaletteFor(stateName) {
    var c1 = parseRgb(cssVar("--fv-orb-1", "#5645DA"), [86, 69, 218]);
    var c2 = parseRgb(cssVar("--fv-orb-2", "#52E5C2"), [82, 229, 194]);
    var c3 = parseRgb(cssVar("--fv-orb-3", "#75CFFF"), [117, 207, 255]);
    var c4 = parseRgb(cssVar("--fv-orb-4", "#B7AEFF"), [183, 174, 255]);

    switch (normalizeState(stateName)) {
      case "budget_exceeded":
        return { c1: [185, 28, 28], c2: [245, 158, 11], c3: [252, 165, 165], c4: [251, 146, 60] };
      case "budget_warning":
        return { c1: [180, 83, 9], c2: [245, 158, 11], c3: [253, 211, 77], c4: [251, 191, 36] };
      case "react_income":
      case "positive_flow":
        return { c1: c1, c2: [16, 185, 129], c3: [82, 229, 194], c4: [110, 231, 183] };
      case "react_expense":
      case "high_outflow":
        return { c1: [159, 18, 57], c2: [255, 170, 137], c3: [253, 164, 175], c4: [254, 205, 211] };
      case "react_savings":
      case "active_goal":
        return { c1: c1, c2: [82, 229, 194], c3: [167, 139, 250], c4: [196, 181, 253] };
      case "react_complete":
      case "goal_completed_calm":
      case "savings_thriving":
        return { c1: [79, 70, 229], c2: [52, 211, 153], c3: [117, 207, 255], c4: [192, 132, 252] };
      case "budget_active":
        return { c1: c1, c2: c2, c3: c3, c4: c4 };
      case "no_goal":
        return { c1: [99, 102, 241], c2: [125, 211, 252], c3: [186, 230, 253], c4: [196, 181, 253] };
      case "idle":
      default:
        return { c1: c1, c2: c2, c3: c3, c4: c4 };
    }
  }

  function createSphere(canvas, initialData, opts) {
    if (!canvas || !canvas.getContext) return null;
    var ctx = canvas.getContext("2d");
    var options = opts || {};
    var data = initialData || {};
    var reduced = prefersReducedMotion() || Boolean(options.staticMode);
    var lowPerf = isLowPerfDevice();
    var persistentState = normalizeState(data.mood || "idle");
    var persistentFill = clamp(Number(data.fillRatio != null ? data.fillRatio : 0.36), 0.10, 0.94);
    var currentFill = persistentFill;
    var targetFill = persistentFill;
    var activeState = persistentState;
    var reactionTimer = null;
    var reactionType = null;
    var reactionStart = 0;
    var reactionDur = 0;
    var burstRing = null;
    var time = 0;
    var ripples = [];
    var particles = [];
    var sparkBurst = [];
    var pCount = lowPerf ? 10 : 18;
    var rafId = null;
    var lastFrame = 0;
    var frameInterval = lowPerf ? 42 : 16;
    var isVisible = true;
    var destroyed = false;

    var initPal = targetPaletteFor(activeState);
    var curPal = {
      c1: initPal.c1.slice(),
      c2: initPal.c2.slice(),
      c3: initPal.c3.slice(),
      c4: initPal.c4.slice(),
    };

    for (var i = 0; i < pCount; i++) {
      particles.push({
        angle: Math.random() * Math.PI * 2,
        radius: 0.22 + Math.random() * 0.56,
        speed: (0.004 + Math.random() * 0.009) * (i % 2 === 0 ? 1 : -1),
        size: 1.4 + Math.random() * 2.2,
        phase: Math.random() * Math.PI * 2,
      });
    }

    function measure() {
      var rect = canvas.getBoundingClientRect();
      var fallback = Number(options.size) || 210;
      var size = Math.max(48, Math.round(rect.width || fallback));
      var dpr = Math.min(window.devicePixelRatio || 1, lowPerf ? 1.5 : 2);
      if (canvas.width !== Math.round(size * dpr) || canvas.height !== Math.round(size * dpr)) {
        canvas.width = Math.round(size * dpr);
        canvas.height = Math.round(size * dpr);
      }
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      return size;
    }

    function drawWaveLayer(cx, cy, r, fillLevel, amp, freq, phase, colorTop, colorBot) {
      var yBase = cy + r - fillLevel * (2 * r);
      var surgeLift = 0;
      if (reactionType === "finvora:income-added") {
        var ip = clamp((performance.now() - reactionStart) / reactionDur, 0, 1);
        surgeLift = Math.sin(ip * Math.PI) * r * 0.14;
      }
      ctx.beginPath();
      ctx.moveTo(cx - r - 8, cy + r + 10);
      var step = lowPerf ? 6 : 3;
      for (var x = -r - 4; x <= r + 4; x += step) {
        var rippleOffset = 0;
        for (var j = 0; j < ripples.length; j++) {
          var rp = ripples[j];
          var dist = Math.abs(cx + x - rp.x);
          rippleOffset +=
            Math.sin(dist * 0.14 - rp.age * 9) *
            Math.exp(-dist * 0.025) *
            rp.amp;
        }
        var wy =
          yBase -
          surgeLift +
          Math.sin(x * freq + phase) * amp +
          Math.cos(x * freq * 0.62 - phase * 0.72) * (amp * 0.48) +
          rippleOffset;
        ctx.lineTo(cx + x, wy);
      }
      ctx.lineTo(cx + r + 8, cy + r + 10);
      ctx.closePath();

      var grad = ctx.createLinearGradient(cx, yBase - amp * 2 - surgeLift, cx, cy + r);
      grad.addColorStop(0, colorTop);
      grad.addColorStop(1, colorBot);
      ctx.fillStyle = grad;
      ctx.fill();
    }

    function renderFrame(now) {
      if (destroyed) return;
      var size = measure();
      var cx = size / 2;
      var cy = size / 2;
      var dark = document.documentElement.getAttribute("data-bs-theme") === "dark";
      var breathe = reduced ? 0 : Math.sin(time * 1.45) * (size * 0.011);
      var r = size * 0.41 + breathe;
      var palTarget = targetPaletteFor(activeState);
      var blend = reduced ? 1 : 0.085;
      lerpRgb(curPal.c1, palTarget.c1, blend);
      lerpRgb(curPal.c2, palTarget.c2, blend);
      lerpRgb(curPal.c3, palTarget.c3, blend);
      lerpRgb(curPal.c4, palTarget.c4, blend);

      currentFill = reduced ? targetFill : lerp(currentFill, targetFill, 0.065);
      ctx.clearRect(0, 0, size, size);

      // Soft outer ambient aura
      var glowBoost = reactionType ? 0.16 : 0;
      var glow = ctx.createRadialGradient(cx, cy + size * 0.02, r * 0.35, cx, cy, size * 0.5);
      glow.addColorStop(0, rgba(curPal.c1, (dark ? 0.36 : 0.24) + glowBoost));
      glow.addColorStop(0.58, rgba(curPal.c2, (dark ? 0.22 : 0.18) + glowBoost));
      glow.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(cx, cy, size * 0.5, 0, Math.PI * 2);
      ctx.fill();

      // Expanding reaction halo ring (income/expense/warning/goal burst)
      if (burstRing) {
        var bp = clamp((now - burstRing.start) / burstRing.dur, 0, 1);
        var br = r + bp * (size * 0.12);
        var ringColor =
          burstRing.kind === "complete"
            ? ctx.createLinearGradient(cx - br, cy - br, cx + br, cy + br)
            : rgba(burstRing.rgb, (1 - bp) * 0.72);
        if (burstRing.kind === "complete") {
          ringColor.addColorStop(0, rgba([82, 229, 194], (1 - bp) * 0.9));
          ringColor.addColorStop(0.5, rgba([117, 207, 255], (1 - bp) * 0.85));
          ringColor.addColorStop(1, rgba([192, 132, 252], (1 - bp) * 0.9));
        }
        ctx.save();
        ctx.beginPath();
        ctx.arc(cx, cy, br, 0, Math.PI * 2);
        ctx.strokeStyle = ringColor;
        ctx.lineWidth = Math.max(2, (1 - bp) * (burstRing.kind === "complete" ? 7 : 4));
        ctx.stroke();
        ctx.restore();
        if (bp >= 1) burstRing = null;
      }

      // Clip interior of glass sphere
      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.clip();

      // Deep glass cavity base
      var cavity = ctx.createRadialGradient(
        cx - r * 0.3,
        cy - r * 0.32,
        r * 0.08,
        cx,
        cy,
        r * 1.15
      );
      if (dark) {
        cavity.addColorStop(0, "#24325D");
        cavity.addColorStop(0.62, "#11172E");
        cavity.addColorStop(1, "#070B1A");
      } else {
        cavity.addColorStop(0, "#FFFFFF");
        cavity.addColorStop(0.52, "#EEF2FF");
        cavity.addColorStop(1, "#D8E4FA");
      }
      ctx.fillStyle = cavity;
      ctx.fillRect(cx - r - 2, cy - r - 2, 2 * r + 4, 2 * r + 4);

      // Wave Layer 1: deep lavender/indigo back swell
      drawWaveLayer(
        cx, cy, r, currentFill + 0.07,
        size * 0.030, 0.038, time * 1.1 + 2.4,
        rgba(curPal.c4, dark ? 0.50 : 0.52),
        rgba(curPal.c1, dark ? 0.68 : 0.58)
      );
      // Wave Layer 2: mid sky/aurora current
      drawWaveLayer(
        cx, cy, r, currentFill + 0.025,
        size * 0.036, 0.048, -time * 1.45 + 0.5,
        rgba(curPal.c3, dark ? 0.64 : 0.66),
        rgba(curPal.c1, dark ? 0.80 : 0.72)
      );
      // Wave Layer 3: vibrant front crest
      drawWaveLayer(
        cx, cy, r, currentFill - 0.02,
        size * 0.030, 0.052, time * 1.85 + 1.1,
        rgba(curPal.c2, dark ? 0.82 : 0.80),
        rgba(curPal.c1, dark ? 0.90 : 0.82)
      );
      // Wave Layer 4: subtle translucent meniscus sheen
      drawWaveLayer(
        cx, cy, r, currentFill - 0.055,
        size * 0.018, 0.068, -time * 2.15,
        "rgba(255,255,255,0.28)",
        rgba(curPal.c2, 0.08)
      );

      // Suspended bokeh particles
      for (var i = 0; i < particles.length; i++) {
        var pt = particles[i];
        var a = pt.angle + (reduced ? 0 : time * pt.speed * 58);
        var px = cx + Math.cos(a) * r * pt.radius;
        var py = cy + Math.sin(a * 0.85 + pt.phase) * r * pt.radius * 0.68;
        ctx.beginPath();
        ctx.arc(px, py, pt.size * (size / 210), 0, Math.PI * 2);
        ctx.fillStyle = "rgba(255,255,255," + (activeState === "goal_completed_calm" || activeState === "react_complete" ? "0.68" : "0.38") + ")";
        ctx.fill();
      }

      // Reaction spark burst particles (income / goal completion)
      for (var k = sparkBurst.length - 1; k >= 0; k--) {
        var sp = sparkBurst[k];
        sp.x += sp.vx;
        sp.y += sp.vy;
        sp.life -= 0.022;
        if (sp.life <= 0) {
          sparkBurst.splice(k, 1);
          continue;
        }
        ctx.beginPath();
        ctx.arc(cx + sp.x * r, cy + sp.y * r, sp.size * (size / 210), 0, Math.PI * 2);
        ctx.fillStyle = rgba(sp.rgb, sp.life * 0.9);
        ctx.fill();
      }

      // Bottom inner caustic bounce light
      var caustic = ctx.createRadialGradient(cx, cy + r * 0.80, 2, cx, cy + r * 0.72, r * 0.68);
      caustic.addColorStop(0, rgba(curPal.c2, 0.48));
      caustic.addColorStop(1, "rgba(255,255,255,0)");
      ctx.fillStyle = caustic;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.fill();

      // Subtle curved Fresnel refraction crescent along bottom-right edge
      ctx.strokeStyle = rgba(curPal.c3, dark ? 0.34 : 0.56);
      ctx.lineWidth = Math.max(2, size * 0.022);
      ctx.beginPath();
      ctx.arc(cx, cy, r * 0.94, 0.35, 2.05);
      ctx.stroke();

      // Top-left realistic curved softbox specular reflection
      ctx.save();
      ctx.translate(cx - r * 0.33, cy - r * 0.39);
      ctx.rotate(-0.62);
      var spec = ctx.createLinearGradient(0, -r * 0.24, 0, r * 0.24);
      spec.addColorStop(0, "rgba(255,255,255,0.78)");
      spec.addColorStop(1, "rgba(255,255,255,0.02)");
      ctx.fillStyle = spec;
      ctx.beginPath();
      ctx.ellipse(0, 0, r * 0.33, r * 0.13, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      // Crisp pinpoint highlight
      ctx.beginPath();
      ctx.arc(cx - r * 0.10, cy - r * 0.57, r * 0.048, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(255,255,255,0.88)";
      ctx.fill();

      // Inner glass edge rim
      ctx.strokeStyle = dark ? "rgba(255,255,255,0.28)" : "rgba(255,255,255,0.78)";
      ctx.lineWidth = Math.max(1.4, size * 0.012);
      ctx.beginPath();
      ctx.arc(cx, cy, r - 1, 0, Math.PI * 2);
      ctx.stroke();

      ctx.restore();

      // Outer specular rim
      ctx.strokeStyle = rgba(curPal.c3, dark ? 0.36 : 0.44);
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(cx, cy, r + 0.5, 0, Math.PI * 2);
      ctx.stroke();
    }

    function spawnSparks(count, rgbList, upward) {
      if (reduced) return;
      var maxCount = lowPerf ? Math.min(count, 10) : count;
      for (var i = 0; i < maxCount; i++) {
        var ang = upward ? -Math.PI / 2 + (Math.random() - 0.5) * 1.4 : Math.random() * Math.PI * 2;
        var spd = 0.012 + Math.random() * 0.022;
        sparkBurst.push({
          x: upward ? (Math.random() - 0.5) * 0.9 : 0,
          y: upward ? 0.35 : 0,
          vx: Math.cos(ang) * spd,
          vy: Math.sin(ang) * spd,
          size: 2.2 + Math.random() * 3.0,
          life: 0.9 + Math.random() * 0.3,
          rgb: rgbList[i % rgbList.length],
        });
      }
    }

    function tick(now) {
      if (destroyed) return;
      if (isVisible && !document.hidden && now - lastFrame >= frameInterval) {
        time += 0.022;
        for (var i = ripples.length - 1; i >= 0; i--) {
          ripples[i].age += 0.045;
          ripples[i].amp *= 0.935;
          if (ripples[i].amp < 0.25) ripples.splice(i, 1);
        }
        renderFrame(now);
        lastFrame = now;
      }
      if (!reduced) {
        rafId = window.requestAnimationFrame(tick);
      }
    }

    function addRipple(clientX, clientY, strength) {
      var rect = canvas.getBoundingClientRect();
      var x = clientX != null ? clientX - rect.left : rect.width / 2;
      var y = clientY != null ? clientY - rect.top : rect.height / 2;
      ripples.push({ x: x, y: y, age: 0, amp: strength || 13 });
      if (reduced) renderFrame(performance.now());
    }

    function triggerReaction(eventType, detail) {
      var d = detail || {};
      var dur = REACTION_DURATION[eventType] || 900;
      if (reactionTimer) window.clearTimeout(reactionTimer);
      reactionType = eventType;
      reactionStart = performance.now();
      reactionDur = dur;

      if (eventType === "finvora:income-added") {
        activeState = "react_income";
        burstRing = { start: reactionStart, dur: dur, rgb: [82, 229, 194], kind: "income" };
        addRipple(null, null, 11);
        spawnSparks(14, [[82, 229, 194], [110, 231, 183], [255, 255, 255]], true);
      } else if (eventType === "finvora:expense-added") {
        activeState = "react_expense";
        burstRing = { start: reactionStart, dur: dur, rgb: [255, 170, 137], kind: "expense" };
        addRipple(null, null, 16);
      } else if (eventType === "finvora:savings-contributed") {
        activeState = "react_savings";
        if (typeof d.prevPct === "number") currentFill = clamp(0.18 + (d.prevPct / 100) * 0.72, 0.14, 0.92);
        if (typeof d.nextPct === "number") targetFill = clamp(0.18 + (d.nextPct / 100) * 0.72, 0.14, 0.94);
        burstRing = { start: reactionStart, dur: dur, rgb: [167, 139, 250], kind: "savings" };
        spawnSparks(12, [[167, 139, 250], [82, 229, 194]], true);
      } else if (eventType === "finvora:goal-completed") {
        activeState = "react_complete";
        targetFill = 0.92;
        persistentState = "goal_completed_calm";
        persistentFill = 0.86;
        burstRing = { start: reactionStart, dur: 1650, rgb: [82, 229, 194], kind: "complete" };
        spawnSparks(30, [[82, 229, 194], [117, 207, 255], [192, 132, 252], [255, 170, 137], [255, 255, 255]], false);
      } else if (eventType === "finvora:budget-warning") {
        activeState = d.level === "exceeded" ? "budget_exceeded" : "budget_warning";
        persistentState = activeState;
        burstRing = { start: reactionStart, dur: dur, rgb: [245, 158, 11], kind: "warning" };
        addRipple(null, null, 10);
      } else if (eventType === "finvora:financial-data-updated") {
        burstRing = { start: reactionStart, dur: dur, rgb: [117, 207, 255], kind: "update" };
        if (typeof d.nextPct === "number") {
          targetFill = clamp(0.18 + (d.nextPct / 100) * 0.72, 0.14, 0.92);
          persistentFill = targetFill;
        }
      }

      if (reduced) {
        renderFrame(performance.now());
      }

      reactionTimer = window.setTimeout(function () {
        reactionType = null;
        activeState = persistentState;
        targetFill = persistentFill;
        if (reduced) renderFrame(performance.now());
      }, dur);
    }

    // Pause rendering automatically when scrolled off-screen
    var io = null;
    if ("IntersectionObserver" in window && !options.alwaysVisible) {
      io = new IntersectionObserver(
        function (entries) {
          if (entries[0]) isVisible = entries[0].isIntersecting;
        },
        { threshold: 0.02 }
      );
      io.observe(canvas);
    }

    renderFrame(performance.now());
    if (!reduced) {
      rafId = window.requestAnimationFrame(tick);
    }

    return {
      pulse: addRipple,
      triggerReaction: triggerReaction,
      redraw: function () { renderFrame(performance.now()); },
      setState: function (nextState, nextFill) {
        persistentState = normalizeState(nextState);
        activeState = persistentState;
        if (typeof nextFill === "number") {
          persistentFill = clamp(nextFill, 0.10, 0.94);
          targetFill = persistentFill;
        }
        renderFrame(performance.now());
      },
      getState: function () {
        return {
          persistentState: persistentState,
          activeState: activeState,
          reactionType: reactionType,
          currentFill: Number(currentFill.toFixed(3)),
          targetFill: Number(targetFill.toFixed(3)),
        };
      },
      destroy: function () {
        destroyed = true;
        if (rafId) window.cancelAnimationFrame(rafId);
        if (reactionTimer) window.clearTimeout(reactionTimer);
        if (io) io.disconnect();
      },
    };
  }

  // Subtle non-blocking reaction toast (also hosts live mini-Orb on sub-pages)
  var toastEl = null;
  var toastOrb = null;
  var toastTimer = null;

  function showReactionToast(ev) {
    if (!ev || !ev.type) return;
    var isHeroPresent = Boolean(document.querySelector(".fv-hero-card [data-living-orb]"));
    var isGoalComplete = ev.type === "finvora:goal-completed";
    if (isHeroPresent && !isGoalComplete && ev.type !== "finvora:budget-warning") {
      return;
    }

    if (toastTimer) window.clearTimeout(toastTimer);
    if (toastOrb) { toastOrb.destroy(); toastOrb = null; }
    if (toastEl) { toastEl.remove(); toastEl = null; }

    var wrap = document.createElement("div");
    wrap.className = "fv-orb-reaction-toast";
    if (isGoalComplete) wrap.classList.add("is-celebration");
    wrap.setAttribute("role", "status");
    wrap.setAttribute("aria-live", "polite");
    wrap.setAttribute("data-reaction-type", ev.type);

    var mini = document.createElement("canvas");
    mini.width = 52;
    mini.height = 52;
    mini.className = "fv-orb-toast-canvas";
    mini.setAttribute("aria-hidden", "true");
    wrap.appendChild(mini);

    var copy = document.createElement("div");
    copy.className = "fv-orb-toast-copy";
    var title = document.createElement("strong");
    if (isGoalComplete) {
      title.textContent = ev.goalName ? "Goal Achieved: " + ev.goalName : "Savings Goal Achieved!";
    } else {
      title.textContent = ev.label || "Financial activity recorded";
    }
    var sub = document.createElement("small");
    if (isGoalComplete) {
      sub.textContent = "100% funded — aurora celebration complete.";
    } else if (ev.type === "finvora:savings-contributed" && typeof ev.nextPct === "number") {
      sub.textContent = "Progress moved to " + Math.round(ev.nextPct) + "%";
    } else if (ev.type === "finvora:income-added") {
      sub.textContent = "Positive flow reflected in your Living Orb.";
    } else if (ev.type === "finvora:expense-added") {
      sub.textContent = "Recorded and balanced against your plan.";
    } else if (ev.type === "finvora:budget-warning") {
      sub.textContent = ev.level === "exceeded" ? "Your configured monthly budget was exceeded." : "You are approaching your configured budget limit.";
    } else {
      sub.textContent = "Your Finvora workspace is up to date.";
    }
    copy.appendChild(title);
    copy.appendChild(sub);
    wrap.appendChild(copy);

    var closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "btn-close btn-close-sm ms-2";
    closeBtn.setAttribute("aria-label", "Dismiss reaction notification");
    closeBtn.addEventListener("click", function () {
      if (toastOrb) { toastOrb.destroy(); toastOrb = null; }
      wrap.remove();
      toastEl = null;
    });
    wrap.appendChild(closeBtn);

    document.body.appendChild(wrap);
    toastEl = wrap;

    toastOrb = createSphere(
      mini,
      {
        mood: isGoalComplete ? "goal_completed_calm" : "idle",
        fillRatio: typeof ev.prevPct === "number" ? 0.18 + (ev.prevPct / 100) * 0.72 : 0.45,
      },
      { size: 52, alwaysVisible: true }
    );
    if (toastOrb) toastOrb.triggerReaction(ev.type, ev);

    var hideMs = isGoalComplete ? 4800 : 2800;
    toastTimer = window.setTimeout(function () {
      wrap.classList.add("is-leaving");
      window.setTimeout(function () {
        if (toastOrb) { toastOrb.destroy(); toastOrb = null; }
        wrap.remove();
        if (toastEl === wrap) toastEl = null;
      }, 360);
    }, hideMs);
  }

  var heroInstances = [];
  var seenEventIds = {};

  function updateMoodPill(ev) {
    var pill = document.querySelector(".fv-orb-caption .fv-orb-mood-pill span:last-child");
    var dot = document.querySelector(".fv-orb-caption .fv-orb-dot");
    if (!pill || !dot) return;
    if (!pill.getAttribute("data-persistent-label")) {
      pill.setAttribute("data-persistent-label", pill.textContent);
    }
    var persistentLabel = pill.getAttribute("data-persistent-label");
    if (ev.type === "finvora:income-added") {
      pill.textContent = "Income Added";
      dot.className = "fv-orb-dot is-positive_flow";
    } else if (ev.type === "finvora:expense-added") {
      pill.textContent = "Expense Recorded";
      dot.className = "fv-orb-dot is-high_outflow";
    } else if (ev.type === "finvora:savings-contributed") {
      pill.textContent = "Savings Growing";
      dot.className = "fv-orb-dot is-active_goal";
    } else if (ev.type === "finvora:goal-completed") {
      pill.textContent = "Goal Achieved!";
      dot.className = "fv-orb-dot is-goal_completed_calm";
      persistentLabel = "Goal Achieved";
      pill.setAttribute("data-persistent-label", persistentLabel);
    } else if (ev.type === "finvora:budget-warning") {
      pill.textContent = ev.level === "exceeded" ? "Budget Exceeded" : "Approaching Limit";
      dot.className = "fv-orb-dot is-budget_warning";
      return;
    }
    var dur = REACTION_DURATION[ev.type] || 950;
    window.setTimeout(function () {
      pill.textContent = persistentLabel;
    }, dur);
  }

  function dispatchEvent(eventType, detail) {
    var d = detail || {};
    var id = d.id || "";
    if (id && seenEventIds[id]) return false;
    if (id) seenEventIds[id] = true;

    heroInstances.forEach(function (inst) {
      inst.triggerReaction(eventType, d);
    });
    updateMoodPill({ type: eventType, ...d });
    showReactionToast({ type: eventType, ...d });
    document.body.setAttribute("data-last-orb-event", eventType);
    return true;
  }

  var EVENT_NAMES = Object.keys(REACTION_DURATION);
  EVENT_NAMES.forEach(function (name) {
    window.addEventListener(name, function (ev) {
      dispatchEvent(name, ev.detail || {});
    });
  });

  window.FinvoraOrb = {
    createSphere: createSphere,
    dispatch: dispatchEvent,
    getState: function () {
      return heroInstances[0] ? heroInstances[0].getState() : null;
    },
    getCanvasRect: function () {
      var canvas = document.querySelector(".fv-hero-card [data-living-orb]");
      if (!canvas) return null;
      var r = canvas.getBoundingClientRect();
      if (!r || r.width < 10 || r.height < 10) return null;
      return r;
    },
    setHeroHidden: function (hidden) {
      var canvas = document.querySelector(".fv-hero-card [data-living-orb]");
      if (canvas) canvas.style.visibility = hidden ? "hidden" : "";
    },
    pulse: function (x, y) {
      heroInstances.forEach(function (inst) { inst.pulse(x, y); });
    },
    replayPending: function () {
      var events = readJsonScript("fv-orb-pending-events");
      if (!Array.isArray(events) || !events.length) return;
      events.forEach(function (ev, idx) {
        if (!ev || !ev.type) return;
        window.setTimeout(function () {
          dispatchEvent(ev.type, ev);
        }, idx * 700 + 250);
      });
    },
  };

  document.addEventListener("DOMContentLoaded", function () {
    var data = readJsonScript("living-orb-data") || { fillRatio: 0.34, mood: "no_goal" };

    document.querySelectorAll("[data-living-orb]").forEach(function (canvas) {
      var inst = createSphere(canvas, data, {
        staticMode: canvas.getAttribute("data-orb-static") === "true",
      });
      if (!inst) return;
      if (canvas.closest(".fv-hero-card")) {
        heroInstances.push(inst);
      }
      var btn = canvas.closest("button");
      if (btn) {
        btn.addEventListener("pointerdown", function (ev) {
          inst.pulse(ev.clientX, ev.clientY);
        });
        btn.addEventListener("click", function () {
          var rect = canvas.getBoundingClientRect();
          inst.pulse(rect.left + rect.width / 2, rect.top + rect.height / 2);
        });
      }
    });

    window.addEventListener("finvora:themechange", function () {
      heroInstances.forEach(function (inst) { inst.redraw(); });
    });
    window.addEventListener("resize", function () {
      heroInstances.forEach(function (inst) { inst.redraw(); });
    });

    // Consume and trigger any confirmed server-session one-time Orb events
    window.FinvoraOrb.replayPending();
  });
})();
