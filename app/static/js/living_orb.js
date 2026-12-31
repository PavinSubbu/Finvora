/* Finvora 2.0 — Interactive Liquid Glass Living Orb (HTML5 Canvas) */
(function () {
  "use strict";

  function readOrbData() {
    var el = document.getElementById("living-orb-data");
    if (!el) return null;
    try {
      return JSON.parse(el.textContent || "{}");
    } catch (_e) {
      return null;
    }
  }

  function cssVar(name, fallback) {
    var val = getComputedStyle(document.documentElement).getPropertyValue(name);
    return (val && val.trim()) || fallback;
  }

  function prefersReducedMotion() {
    return (
      window.matchMedia &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
  }

  function isLowPerfDevice() {
    var mem = navigator.deviceMemory || 8;
    var cores = navigator.hardwareConcurrency || 4;
    return mem <= 2 || cores <= 2;
  }

  function hexToRgba(hex, alpha) {
    if (!hex) return "rgba(86,69,218," + alpha + ")";
    var clean = hex.replace("#", "").trim();
    if (clean.length === 3) {
      clean = clean[0] + clean[0] + clean[1] + clean[1] + clean[2] + clean[2];
    }
    var n = parseInt(clean, 16);
    if (Number.isNaN(n)) return "rgba(86,69,218," + alpha + ")";
    var r = (n >> 16) & 255;
    var g = (n >> 8) & 255;
    var b = n & 255;
    return "rgba(" + r + "," + g + "," + b + "," + alpha + ")";
  }

  function createOrb(canvas, data, opts) {
    if (!canvas || !canvas.getContext) return null;
    var ctx = canvas.getContext("2d");
    var options = opts || {};
    var reduced = prefersReducedMotion() || Boolean(options.staticMode);
    var lowPerf = isLowPerfDevice();
    var targetFill = Math.max(0.08, Math.min(0.92, Number(data.fillRatio || 0.28)));
    var currentFill = targetFill;
    var mood = data.mood || "empty";
    var time = 0;
    var ripples = [];
    var particles = [];
    var pCount = lowPerf ? 10 : mood === "complete" ? 28 : 16;
    var rafId = null;
    var lastFrame = 0;
    var frameInterval = lowPerf ? 50 : 16; // ~20fps on low-end, ~60fps standard

    for (var i = 0; i < pCount; i++) {
      particles.push({
        angle: Math.random() * Math.PI * 2,
        radius: 0.22 + Math.random() * 0.56,
        speed: (0.004 + Math.random() * 0.01) * (i % 2 === 0 ? 1 : -1),
        size: 1.5 + Math.random() * (mood === "complete" ? 3.2 : 2.2),
        phase: Math.random() * Math.PI * 2,
      });
    }

    function paletteForMood() {
      var dark = document.documentElement.getAttribute("data-bs-theme") === "dark";
      var c1 = cssVar("--fv-orb-1", "#5645DA");
      var c2 = cssVar("--fv-orb-2", "#52E5C2");
      var c3 = cssVar("--fv-orb-3", "#75CFFF");
      var c4 = cssVar("--fv-orb-4", "#B7AEFF");
      if (mood === "warning") {
        c2 = "#F59E0B";
        c3 = "#FCD34D";
      } else if (mood === "expense") {
        c2 = "#FFAA89";
        c3 = "#FDA4AF";
      } else if (mood === "complete") {
        c2 = "#34D399";
        c3 = "#75CFFF";
      } else if (mood === "empty") {
        c2 = cssVar("--fv-sky", "#75CFFF");
      }
      return {
        dark: dark,
        c1: c1,
        c2: c2,
        c3: c3,
        c4: c4,
      };
    }

    function resize() {
      var rect = canvas.getBoundingClientRect();
      var size = Math.max(80, Math.round(rect.width || 210));
      var dpr = Math.min(window.devicePixelRatio || 1, lowPerf ? 1.5 : 2);
      canvas.width = size * dpr;
      canvas.height = size * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      return size;
    }

    function drawWaveLayer(cx, cy, r, fillLevel, amp, freq, phase, colorTop, colorBot) {
      var yBase = cy + r - fillLevel * (2 * r);
      ctx.beginPath();
      ctx.moveTo(cx - r - 6, cy + r + 8);
      for (var x = -r - 4; x <= r + 4; x += 4) {
        var rippleOffset = 0;
        for (var j = 0; j < ripples.length; j++) {
          var rp = ripples[j];
          var dist = Math.abs((cx + x) - rp.x);
          rippleOffset += Math.sin(dist * 0.14 - rp.age * 8) * Math.exp(-dist * 0.03) * rp.amp;
        }
        var wy =
          yBase +
          Math.sin(x * freq + phase) * amp +
          Math.cos(x * freq * 0.65 - phase * 0.7) * (amp * 0.5) +
          rippleOffset;
        ctx.lineTo(cx + x, wy);
      }
      ctx.lineTo(cx + r + 6, cy + r + 8);
      ctx.closePath();

      var grad = ctx.createLinearGradient(cx, yBase - amp, cx, cy + r);
      grad.addColorStop(0, colorTop);
      grad.addColorStop(1, colorBot);
      ctx.fillStyle = grad;
      ctx.fill();
    }

    function renderFrame() {
      var size = resize();
      var cx = size / 2;
      var cy = size / 2;
      var breathe = reduced ? 0 : Math.sin(time * 1.4) * 2.4;
      var r = size * 0.42 + breathe * 0.4;
      var pal = paletteForMood();

      ctx.clearRect(0, 0, size, size);

      // Soft outer ambient aurora glow
      var glow = ctx.createRadialGradient(cx, cy + 4, r * 0.4, cx, cy, size * 0.5);
      glow.addColorStop(0, hexToRgba(pal.c1, pal.dark ? 0.34 : 0.24));
      glow.addColorStop(0.55, hexToRgba(pal.c2, pal.dark ? 0.18 : 0.16));
      glow.addColorStop(1, "rgba(0,0,0,0)");
      ctx.fillStyle = glow;
      ctx.beginPath();
      ctx.arc(cx, cy, size * 0.5, 0, Math.PI * 2);
      ctx.fill();

      // Clip interior to glass sphere
      ctx.save();
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.clip();

      // Deep glass cavity base
      var cavity = ctx.createRadialGradient(cx - r * 0.28, cy - r * 0.3, r * 0.08, cx, cy, r * 1.15);
      if (pal.dark) {
        cavity.addColorStop(0, "#1E294D");
        cavity.addColorStop(0.65, "#11162B");
        cavity.addColorStop(1, "#090D1F");
      } else {
        cavity.addColorStop(0, "#FFFFFF");
        cavity.addColorStop(0.55, "#EEF2FF");
        cavity.addColorStop(1, "#DCE6F9");
      }
      ctx.fillStyle = cavity;
      ctx.fillRect(cx - r - 2, cy - r - 2, 2 * r + 4, 2 * r + 4);

      // Smoothly interpolate fill height
      currentFill += (targetFill - currentFill) * 0.06;

      // Flowing back wave (lavender / sky)
      drawWaveLayer(
        cx,
        cy,
        r,
        currentFill + 0.05,
        size * 0.032,
        0.042,
        time * 1.25 + 1.8,
        hexToRgba(pal.c4, pal.dark ? 0.58 : 0.62),
        hexToRgba(pal.c1, pal.dark ? 0.72 : 0.65)
      );

      // Flowing mid wave (indigo / mint)
      drawWaveLayer(
        cx,
        cy,
        r,
        currentFill + 0.01,
        size * 0.038,
        0.052,
        -time * 1.55,
        hexToRgba(pal.c3, pal.dark ? 0.70 : 0.74),
        hexToRgba(pal.c1, pal.dark ? 0.85 : 0.78)
      );

      // Flowing front wave (primary crest)
      drawWaveLayer(
        cx,
        cy,
        r,
        currentFill - 0.025,
        size * 0.028,
        0.046,
        time * 1.9 + 0.9,
        hexToRgba(pal.c2, pal.dark ? 0.86 : 0.82),
        hexToRgba(pal.c1, pal.dark ? 0.92 : 0.85)
      );

      // Suspended glowing bokeh / celebration particles
      for (var i = 0; i < particles.length; i++) {
        var pt = particles[i];
        var a = pt.angle + (reduced ? 0 : time * pt.speed * 60);
        var px = cx + Math.cos(a) * r * pt.radius;
        var py = cy + Math.sin(a * 0.9 + pt.phase) * r * pt.radius * 0.7;
        ctx.beginPath();
        ctx.arc(px, py, pt.size, 0, Math.PI * 2);
        ctx.fillStyle = hexToRgba("#FFFFFF", mood === "complete" ? 0.72 : 0.42);
        ctx.fill();
      }

      // Inner caustic bottom bounce
      var caustic = ctx.createRadialGradient(cx, cy + r * 0.78, 2, cx, cy + r * 0.72, r * 0.65);
      caustic.addColorStop(0, hexToRgba(pal.c2, 0.45));
      caustic.addColorStop(1, "rgba(255,255,255,0)");
      ctx.fillStyle = caustic;
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.fill();

      // Top-left realistic glass specular reflection
      ctx.save();
      ctx.translate(cx - r * 0.34, cy - r * 0.38);
      ctx.rotate(-0.62);
      var spec = ctx.createLinearGradient(0, -r * 0.25, 0, r * 0.25);
      spec.addColorStop(0, "rgba(255,255,255,0.72)");
      spec.addColorStop(1, "rgba(255,255,255,0.02)");
      ctx.fillStyle = spec;
      ctx.beginPath();
      ctx.ellipse(0, 0, r * 0.32, r * 0.14, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();

      // Sharp tiny pinpoint highlight
      ctx.beginPath();
      ctx.arc(cx - r * 0.12, cy - r * 0.56, r * 0.048, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(255,255,255,0.85)";
      ctx.fill();

      // Subtle inner Fresnel glass rim
      ctx.strokeStyle = hexToRgba("#FFFFFF", pal.dark ? 0.28 : 0.75);
      ctx.lineWidth = Math.max(1.5, size * 0.012);
      ctx.beginPath();
      ctx.arc(cx, cy, r - 1, 0, Math.PI * 2);
      ctx.stroke();

      ctx.restore();

      // Delicate outer specular border
      ctx.strokeStyle = hexToRgba(pal.c3, pal.dark ? 0.34 : 0.42);
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(cx, cy, r + 0.5, 0, Math.PI * 2);
      ctx.stroke();
    }

    function tick(now) {
      if (now - lastFrame >= frameInterval) {
        time += 0.022;
        for (var i = ripples.length - 1; i >= 0; i--) {
          ripples[i].age += 0.04;
          ripples[i].amp *= 0.94;
          if (ripples[i].amp < 0.3) ripples.splice(i, 1);
        }
        renderFrame();
        lastFrame = now;
      }
      if (!reduced) {
        rafId = window.requestAnimationFrame(tick);
      }
    }

    function addRipple(clientX, clientY) {
      var rect = canvas.getBoundingClientRect();
      var x = clientX - rect.left;
      var y = clientY - rect.top;
      ripples.push({ x: x, y: y, age: 0, amp: 12 });
      if (reduced) renderFrame();
    }

    renderFrame();
    if (!reduced) {
      rafId = window.requestAnimationFrame(tick);
    }

    return {
      pulse: addRipple,
      redraw: renderFrame,
      setMood: function (nextMood) {
        mood = nextMood;
        if (reduced) renderFrame();
      },
      destroy: function () {
        if (rafId) window.cancelAnimationFrame(rafId);
      },
    };
  }

  document.addEventListener("DOMContentLoaded", function () {
    var data = readOrbData() || { fillRatio: 0.35, mood: "empty" };
    var orbInstances = [];

    document.querySelectorAll("[data-living-orb]").forEach(function (canvas) {
      var inst = createOrb(canvas, data, {
        staticMode: canvas.getAttribute("data-orb-static") === "true",
      });
      if (!inst) return;
      orbInstances.push(inst);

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
      orbInstances.forEach(function (inst) { inst.redraw(); });
    });
    window.addEventListener("resize", function () {
      orbInstances.forEach(function (inst) { inst.redraw(); });
    });
  });
})();
