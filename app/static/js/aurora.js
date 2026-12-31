/* Finvora 2.0 — Aurora Personalization (6 Themes, Privacy Mode, Compact Orb, Onboarding) */
(function () {
  "use strict";

  var THEME_KEY = "finvora_palette_v2";
  var PRIVACY_KEY = "finvora_privacy_mode_v2";
  var ORB_COMPACT_KEY = "finvora_orb_compact_v2";
  var VALID_THEMES = ["aurora", "ocean", "forest", "sunset", "midnight", "minimal"];

  function readStorage(key, fallback) {
    try {
      var val = window.localStorage.getItem(key);
      return val !== null ? val : fallback;
    } catch (_e) {
      return fallback;
    }
  }

  function writeStorage(key, value) {
    try {
      window.localStorage.setItem(key, value);
    } catch (_e) {
      /* ignore private mode errors */
    }
  }

  function applyPalette(themeName) {
    var safe = VALID_THEMES.indexOf(themeName) >= 0 ? themeName : "aurora";
    document.documentElement.setAttribute("data-finvora-theme", safe);
    writeStorage(THEME_KEY, safe);
    document.querySelectorAll("[data-set-fv-theme]").forEach(function (btn) {
      var active = btn.getAttribute("data-set-fv-theme") === safe;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-pressed", active ? "true" : "false");
    });
    window.dispatchEvent(new CustomEvent("finvora:themechange", { detail: { theme: safe } }));
  }

  function applyPrivacy(enabled) {
    var flag = Boolean(enabled);
    document.documentElement.setAttribute("data-privacy-mode", flag ? "true" : "false");
    writeStorage(PRIVACY_KEY, flag ? "1" : "0");
    document.querySelectorAll("[data-privacy-toggle]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", flag ? "true" : "false");
      btn.setAttribute("aria-label", flag ? "Show amounts" : "Hide amounts");
      var icon = btn.querySelector("i");
      if (icon) icon.className = flag ? "bi bi-eye-slash" : "bi bi-eye";
      var label = btn.querySelector("[data-privacy-label]");
      if (label) label.textContent = flag ? "Show" : "Hide";
    });
    document.querySelectorAll("[data-privacy-switch]").forEach(function (input) {
      input.checked = flag;
    });
  }

  function applyCompactOrb(enabled) {
    var flag = Boolean(enabled);
    document.documentElement.setAttribute("data-orb-compact", flag ? "true" : "false");
    writeStorage(ORB_COMPACT_KEY, flag ? "1" : "0");
    document.querySelectorAll("[data-orb-compact-switch]").forEach(function (input) {
      input.checked = flag;
    });
    window.dispatchEvent(new CustomEvent("finvora:themechange"));
  }

  // Expose API globally for Settings, Profile & Onboarding controls
  window.finvoraSetPalette = applyPalette;
  window.finvoraSetPrivacy = applyPrivacy;
  window.finvoraSetCompactOrb = applyCompactOrb;

  document.addEventListener("DOMContentLoaded", function () {
    applyPalette(readStorage(THEME_KEY, "aurora"));
    applyPrivacy(readStorage(PRIVACY_KEY, "0") === "1");
    applyCompactOrb(readStorage(ORB_COMPACT_KEY, "0") === "1");

    document.addEventListener("click", function (ev) {
      var swatch = ev.target.closest("[data-set-fv-theme]");
      if (swatch) {
        applyPalette(swatch.getAttribute("data-set-fv-theme"));
        return;
      }
      var privBtn = ev.target.closest("[data-privacy-toggle]");
      if (privBtn) {
        var isOn = document.documentElement.getAttribute("data-privacy-mode") === "true";
        applyPrivacy(!isOn);
        return;
      }
      var replayBtn = ev.target.closest("[data-replay-intro]");
      if (replayBtn && typeof window.finvoraReplayIntro === "function") {
        window.finvoraReplayIntro();
        return;
      }
    });

    document.addEventListener("change", function (ev) {
      if (ev.target.matches("[data-privacy-switch]")) {
        applyPrivacy(ev.target.checked);
      } else if (ev.target.matches("[data-orb-compact-switch]")) {
        applyCompactOrb(ev.target.checked);
      }
    });

    // 3-screen onboarding step navigation
    var modal = document.getElementById("finvoraOnboardingModal");
    if (modal) {
      var slides = modal.querySelectorAll("[data-onboard-slide]");
      var dots = modal.querySelectorAll("[data-onboard-dot]");
      var prevBtn = modal.querySelector("[data-onboard-prev]");
      var nextBtn = modal.querySelector("[data-onboard-next]");
      var doneBtn = modal.querySelector("[data-onboard-done]");
      var idx = 0;

      function renderSlide() {
        slides.forEach(function (s, i) { s.classList.toggle("d-none", i !== idx); });
        dots.forEach(function (d, i) {
          d.classList.toggle("bg-primary", i === idx);
          d.classList.toggle("bg-secondary-subtle", i !== idx);
        });
        if (prevBtn) prevBtn.disabled = idx === 0;
        if (nextBtn) nextBtn.classList.toggle("d-none", idx === slides.length - 1);
        if (doneBtn) doneBtn.classList.toggle("d-none", idx !== slides.length - 1);
      }

      if (prevBtn) prevBtn.addEventListener("click", function () { if (idx > 0) { idx -= 1; renderSlide(); } });
      if (nextBtn) nextBtn.addEventListener("click", function () { if (idx < slides.length - 1) { idx += 1; renderSlide(); } });
      modal.addEventListener("show.bs.modal", function () { idx = 0; renderSlide(); });
      renderSlide();
    }
  });
})();
