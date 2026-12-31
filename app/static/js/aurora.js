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

  var THEME_META_COLORS = {
    aurora: "#5645DA",
    ocean: "#0B5FB8",
    forest: "#0F6E56",
    sunset: "#B83A14",
    midnight: "#4338CA",
    minimal: "#1E293B"
  };

  function applyPalette(themeName) {
    var safe = VALID_THEMES.indexOf(themeName) >= 0 ? themeName : "aurora";
    document.documentElement.setAttribute("data-finvora-theme", safe);
    var themeMeta = document.querySelector('meta[name="theme-color"]');
    if (themeMeta && THEME_META_COLORS[safe]) {
      themeMeta.setAttribute("content", THEME_META_COLORS[safe]);
    }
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

    // Phase 16.3: Mobile Transaction Detail Bottom Sheet (Expenses & Income)
    var txDetailModal = document.getElementById("fvTxDetailModal");
    if (txDetailModal) {
      if (txDetailModal.parentElement !== document.body) {
        document.body.appendChild(txDetailModal);
      }
      txDetailModal.addEventListener("show.bs.modal", function (event) {
        var trigger = event.relatedTarget;
        if (!trigger) return;
        var title = trigger.getAttribute("data-tx-title") || "";
        var amount = trigger.getAttribute("data-tx-amount") || "";
        var kind = trigger.getAttribute("data-tx-kind") || "expense";
        var category = trigger.getAttribute("data-tx-category") || "";
        var date = trigger.getAttribute("data-tx-date") || "";
        var desc = trigger.getAttribute("data-tx-desc") || "—";
        var extraLabel = trigger.getAttribute("data-tx-extra-label") || "";
        var extraValue = trigger.getAttribute("data-tx-extra-value") || "";
        var status = trigger.getAttribute("data-tx-status") || "";
        var editUrl = trigger.getAttribute("data-tx-edit-url") || "#";
        var deleteUrl = trigger.getAttribute("data-tx-delete-url") || "";
        var deleteTitle = trigger.getAttribute("data-tx-delete-title") || title;
        var iconClass = trigger.getAttribute("data-tx-icon") || "bi-receipt";
        var catClass = trigger.getAttribute("data-tx-cat-class") || "cat-others";

        var setText = function (id, val) {
          var el = txDetailModal.querySelector("#" + id);
          if (el) el.textContent = val;
        };
        setText("fvTxDetailTitle", title);
        setText("fvTxDetailCategory", category);
        setText("fvTxDetailDate", date);
        setText("fvTxDetailDesc", desc || "—");

        var amountEl = txDetailModal.querySelector("#fvTxDetailAmount");
        if (amountEl) {
          amountEl.textContent = amount;
          amountEl.className = "fv-tx-detail-amount money-value " + (kind === "income" ? "is-income" : "is-expense");
        }
        var avatarEl = txDetailModal.querySelector("#fvTxDetailAvatar");
        if (avatarEl) {
          avatarEl.className = "fv-tx-avatar " + catClass;
          while (avatarEl.firstChild) avatarEl.removeChild(avatarEl.firstChild);
          var iconNode = document.createElement("i");
          iconNode.className = "bi " + iconClass.replace(/[^a-z0-9-]/gi, "");
          iconNode.setAttribute("aria-hidden", "true");
          avatarEl.appendChild(iconNode);
        }
        var statusRow = txDetailModal.querySelector("#fvTxDetailStatusRow");
        if (statusRow) {
          statusRow.classList.toggle("d-none", !status);
          setText("fvTxDetailStatus", status);
        }
        var extraRow = txDetailModal.querySelector("#fvTxDetailExtraRow");
        if (extraRow) {
          extraRow.classList.toggle("d-none", !extraValue);
          setText("fvTxDetailExtraLabel", extraLabel || "Details");
          setText("fvTxDetailExtraValue", extraValue);
        }
        var editLink = txDetailModal.querySelector("#fvTxDetailEdit");
        if (editLink) editLink.setAttribute("href", editUrl);
        var delBtn = txDetailModal.querySelector("#fvTxDetailDelete");
        if (delBtn) {
          delBtn.setAttribute("data-expense-title", deleteTitle);
          delBtn.setAttribute("data-delete-url", deleteUrl);
          delBtn.setAttribute("data-confirm-action", deleteUrl);
          delBtn.setAttribute("data-confirm-title", kind === "income" ? "Delete Income" : "Delete Expense");
          delBtn.setAttribute("data-confirm-message", 'Delete "' + deleteTitle + '"? This action cannot be undone.');
          delBtn.setAttribute("data-confirm-button", kind === "income" ? "Delete Income" : "Delete Expense");
        }
      });
    }

    // Phase 16.3: Client-side quick sort for transaction history views
    document.addEventListener("click", function (ev) {
      var sortBtn = ev.target.closest("[data-tx-sort]");
      if (!sortBtn) return;
      var mode = sortBtn.getAttribute("data-tx-sort");
      var scope = sortBtn.closest("[data-tx-sort-scope]") || document;
      scope.querySelectorAll("[data-tx-sort]").forEach(function (b) {
        var active = b === sortBtn;
        b.classList.toggle("is-active", active);
        b.setAttribute("aria-pressed", active ? "true" : "false");
      });
      var tbody = scope.querySelector("tbody[data-tx-sortable]");
      if (tbody) {
        var rows = Array.prototype.slice.call(tbody.querySelectorAll("tr[data-tx-amount-num]"));
        rows.sort(function (a, b) {
          var amtA = parseFloat(a.getAttribute("data-tx-amount-num") || "0");
          var amtB = parseFloat(b.getAttribute("data-tx-amount-num") || "0");
          var dateA = a.getAttribute("data-tx-date") || "";
          var dateB = b.getAttribute("data-tx-date") || "";
          if (mode === "amount-desc") return amtB - amtA;
          if (mode === "amount-asc") return amtA - amtB;
          if (dateB !== dateA) return dateB.localeCompare(dateA);
          return amtB - amtA;
        });
        rows.forEach(function (r) { tbody.appendChild(r); });
      }
      var mobileContainer = scope.querySelector("[data-tx-mobile-list]");
      if (mobileContainer) {
        var cards = Array.prototype.slice.call(mobileContainer.querySelectorAll("button.fv-tx-card[data-tx-amount-num]"));
        if (mode === "date-desc") {
          mobileContainer.querySelectorAll("[data-tx-group]").forEach(function (g) { g.classList.remove("d-none"); });
          // Restore grouped order
          cards.sort(function (a, b) {
            var dA = a.getAttribute("data-tx-date") || "";
            var dB = b.getAttribute("data-tx-date") || "";
            return dB.localeCompare(dA);
          });
          cards.forEach(function (c) {
            var targetGroup = mobileContainer.querySelector('[data-tx-group="' + c.getAttribute("data-tx-date") + '"] .fv-timeline-list');
            if (targetGroup) targetGroup.appendChild(c);
          });
          var flatWrap = mobileContainer.querySelector("[data-tx-flat-list]");
          if (flatWrap) flatWrap.classList.add("d-none");
        } else {
          var flatList = mobileContainer.querySelector("[data-tx-flat-list]");
          if (flatList) {
            flatList.classList.remove("d-none");
            mobileContainer.querySelectorAll("[data-tx-group]").forEach(function (g) { g.classList.add("d-none"); });
            cards.sort(function (a, b) {
              var amtA = parseFloat(a.getAttribute("data-tx-amount-num") || "0");
              var amtB = parseFloat(b.getAttribute("data-tx-amount-num") || "0");
              return mode === "amount-desc" ? amtB - amtA : amtA - amtB;
            });
            cards.forEach(function (c) { flatList.appendChild(c); });
          }
        }
      }
    });

    // Phase 16.3: EMI quick loan preset chips
    document.addEventListener("click", function (ev) {
      var preset = ev.target.closest("[data-emi-preset]");
      if (!preset) return;
      var principal = document.getElementById("principal");
      var rate = document.getElementById("annual_rate");
      var tenure = document.getElementById("tenure_months");
      if (principal) principal.value = preset.getAttribute("data-principal") || "";
      if (rate) rate.value = preset.getAttribute("data-rate") || "";
      if (tenure) tenure.value = preset.getAttribute("data-tenure") || "";
      var form = preset.closest("section") && preset.closest("section").querySelector("form");
      if (form) {
        if (typeof form.requestSubmit === "function") form.requestSubmit();
        else form.submit();
      }
    });
  });
})();
