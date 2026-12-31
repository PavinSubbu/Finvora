/* Finvora - shared loading indicators and UI helpers */

document.addEventListener("DOMContentLoaded", function () {
  initPageLoadingIndicator();
  initFormSubmitSpinners();
  initDownloadForms();
  initDownloadFeedback();
  initFlashAutoDismiss();
  initConfirmActionModal();
  initDemoResetConfirm();
  initDemoCountdown();
});

function restoreSubmitButton(button) {
  if (!button || !button.dataset.originalHtml) {
    return;
  }
  button.disabled = false;
  button.removeAttribute("aria-busy");
  if (button.tagName === "INPUT") {
    button.value = button.dataset.originalHtml;
  } else {
    button.innerHTML = button.dataset.originalHtml;
  }
  delete button.dataset.originalHtml;
}

function isDownloadForm(form) {
  return Boolean(form && form.hasAttribute("data-download-form"));
}

function hideGlobalLoadingBar() {
  const loadingBar = document.getElementById("pageLoadingBar");
  document.body.classList.remove("is-navigating");
  if (loadingBar) {
    loadingBar.classList.remove("is-active");
    loadingBar.setAttribute("aria-hidden", "true");
  }
}

/**
 * Show a thin progress bar while a normal page navigation/form submission runs.
 * Cancelled validation events and download forms never leave the bar stuck.
 */
function initPageLoadingIndicator() {
  const loadingBar = document.getElementById("pageLoadingBar");
  if (!loadingBar) {
    return;
  }

  function showLoading() {
    document.body.classList.add("is-navigating");
    loadingBar.classList.add("is-active");
    loadingBar.setAttribute("aria-hidden", "false");
  }

  window.addEventListener("pageshow", hideGlobalLoadingBar);

  document.addEventListener("click", function (event) {
    if (event.defaultPrevented || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    const link = event.target.closest("a[href]");
    if (!link) {
      return;
    }

    const href = link.getAttribute("href") || "";
    const isSamePageHash = href.startsWith("#");
    const opensNewContext =
      link.target === "_blank" ||
      link.hasAttribute("download") ||
      link.hasAttribute("data-bs-toggle") ||
      link.hasAttribute("data-bs-dismiss") ||
      href.startsWith("mailto:") ||
      href.startsWith("tel:") ||
      href.startsWith("javascript:");

    if (isSamePageHash || opensNewContext) {
      return;
    }

    showLoading();
  });

  document.addEventListener("submit", function (event) {
    const form = event.target;
    if (!form || !form.matches("form")) {
      return;
    }
    if (event.defaultPrevented || isDownloadForm(form) || form.hasAttribute("data-no-loading")) {
      return;
    }
    if (!form.noValidate && typeof form.checkValidity === "function" && !form.checkValidity()) {
      return;
    }
    showLoading();
  });
}

/**
 * Add a spinner to the clicked submit button so the user knows the request is
 * being saved. Cancelled validation events, invalid forms, and download forms
 * never leave buttons stuck in a disabled loading state.
 */
function initFormSubmitSpinners() {
  document.addEventListener("submit", function (event) {
    const form = event.target;
    if (!form || !form.matches("form")) {
      return;
    }
    if (event.defaultPrevented || isDownloadForm(form) || form.hasAttribute("data-no-spinner")) {
      return;
    }
    if (!form.noValidate && typeof form.checkValidity === "function" && !form.checkValidity()) {
      return;
    }

    const submitButton =
      event.submitter || form.querySelector('button[type="submit"], input[type="submit"]');
    if (!submitButton || submitButton.disabled) {
      return;
    }

    // Do not disable inputs: the browser still needs to serialize the form.
    if (submitButton.tagName === "INPUT") {
      submitButton.dataset.originalHtml = submitButton.value;
      submitButton.disabled = true;
      submitButton.setAttribute("aria-busy", "true");
      submitButton.value = submitButton.dataset.loadingText || "Please wait...";
      return;
    }

    submitButton.dataset.originalHtml = submitButton.innerHTML;
    submitButton.disabled = true;
    submitButton.setAttribute("aria-busy", "true");

    const loadingText = submitButton.dataset.loadingText || "Please wait...";
    submitButton.innerHTML =
      '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>' +
      loadingText;
  });

  // If the user navigates back to this page, re-enable buttons restored from cache.
  window.addEventListener("pageshow", function () {
    document
      .querySelectorAll("button[data-original-html], input[data-original-html]")
      .forEach(restoreSubmitButton);
  });
}

/**
 * Handle report download forms via fetch + Blob so the submit button always
 * recovers after success, validation errors, redirects, or network failures,
 * and supports consecutive downloads and WebKit CSV downloads reliably.
 */
function initDownloadForms() {
  function extractFilename(disposition, fallback) {
    if (!disposition) {
      return fallback;
    }
    const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
    if (utf8Match && utf8Match[1]) {
      try {
        return decodeURIComponent(utf8Match[1].trim());
      } catch (_err) {
        /* fall through */
      }
    }
    const match = disposition.match(/filename="?([^";]+)"?/i);
    return match && match[1] ? match[1].trim() : fallback;
  }

  function showFormFeedback(form, message, level) {
    let box = form.parentElement ? form.parentElement.querySelector(".download-form-feedback") : null;
    if (!box) {
      box = document.createElement("div");
      box.className = "download-form-feedback alert mt-3 mb-0 py-2 px-3 small";
      box.setAttribute("role", "alert");
      form.insertAdjacentElement("afterend", box);
    }
    box.className = "download-form-feedback alert alert-" + (level || "danger") + " mt-3 mb-0 py-2 px-3 small";
    box.textContent = message;
  }

  function clearFormFeedback(form) {
    const box = form.parentElement ? form.parentElement.querySelector(".download-form-feedback") : null;
    if (box) {
      box.remove();
    }
  }

  document.querySelectorAll("form[data-download-form]").forEach(function (form) {
    form.addEventListener("submit", async function (event) {
      event.preventDefault();
      clearFormFeedback(form);

      const submitButton =
        event.submitter || form.querySelector('button[type="submit"], input[type="submit"]');

      // Client-side date order check so invalid ranges don't trigger a request.
      const startInput = form.querySelector('input[name="start_date"]');
      const endInput = form.querySelector('input[name="end_date"]');
      if (startInput && endInput && startInput.value && endInput.value && startInput.value > endInput.value) {
        showFormFeedback(form, "Start date must be on or before end date.", "warning");
        startInput.focus();
        return;
      }

      if (typeof window.fetch !== "function" || typeof window.URL === "undefined" || !URL.createObjectURL) {
        form.submit();
        return;
      }

      if (submitButton && !submitButton.disabled) {
        submitButton.dataset.originalHtml = submitButton.tagName === "INPUT" ? submitButton.value : submitButton.innerHTML;
        submitButton.disabled = true;
        submitButton.setAttribute("aria-busy", "true");
        const loadingText = submitButton.dataset.loadingText || "Preparing...";
        if (submitButton.tagName === "INPUT") {
          submitButton.value = loadingText;
        } else {
          submitButton.innerHTML =
            '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>' +
            loadingText;
        }
      }

      try {
        const params = new URLSearchParams(new FormData(form));
        const action = form.getAttribute("action") || window.location.pathname;
        const url = action + (action.indexOf("?") >= 0 ? "&" : "?") + params.toString();
        const reportType = params.get("report_type") || "financial";
        const format = params.get("format") || "csv";
        const fallbackName = reportType + "_report." + format;

        const response = await fetch(url, {
          method: "GET",
          credentials: "same-origin",
          cache: "no-store",
        });

        const contentType = (response.headers.get("Content-Type") || "").toLowerCase();
        if (!response.ok) {
          throw new Error("Could not generate the report (HTTP " + response.status + "). Please try again.");
        }
        if (response.redirected || contentType.indexOf("text/html") !== -1) {
          showFormFeedback(
            form,
            "Report download could not be completed. Please review your filter settings and try again.",
            "warning"
          );
          return;
        }

        const rawBlob = await response.blob();
        const mimeType =
          format === "csv"
            ? "text/csv;charset=utf-8"
            : format === "pdf"
            ? "application/pdf"
            : "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
        const typedBlob = new Blob([rawBlob], { type: mimeType });
        const filename = extractFilename(response.headers.get("Content-Disposition"), fallbackName);

        const blobUrl = URL.createObjectURL(typedBlob);
        const anchor = document.createElement("a");
        anchor.href = blobUrl;
        anchor.download = filename;
        anchor.rel = "noopener";
        anchor.style.display = "none";
        document.body.appendChild(anchor);
        anchor.click();

        // Delay revocation for WebKit/Safari compatibility while streaming the download.
        window.setTimeout(function () {
          anchor.remove();
          URL.revokeObjectURL(blobUrl);
        }, 1500);

        showFormFeedback(form, "Downloaded " + filename + ".", "success");
        window.setTimeout(function () {
          const box = form.parentElement ? form.parentElement.querySelector(".download-form-feedback.alert-success") : null;
          if (box) {
            box.remove();
          }
        }, 4000);
      } catch (err) {
        const msg =
          err && err.message
            ? err.message
            : "Network error while preparing your report. Please try again.";
        showFormFeedback(form, msg, "danger");
      } finally {
        hideGlobalLoadingBar();
        restoreSubmitButton(submitButton);
      }
    });
  });
}

/**
 * Give CSV download links a short "Exporting..." state. Downloads do not
 * navigate away from the page, so the state is restored on a timer and on pageshow.
 */
function initDownloadFeedback() {
  function resetLink(link) {
    if (!link || !link.dataset.originalHtml) {
      return;
    }
    link.classList.remove("disabled");
    link.removeAttribute("aria-busy");
    link.removeAttribute("aria-disabled");
    link.innerHTML = link.dataset.originalHtml;
    delete link.dataset.originalHtml;
    delete link.dataset.loading;
  }

  document.querySelectorAll("a[download]").forEach(function (link) {
    link.addEventListener("click", function () {
      if (link.dataset.loading === "true") {
        return;
      }

      link.dataset.originalHtml = link.innerHTML;
      link.dataset.loading = "true";
      link.classList.add("disabled");
      link.setAttribute("aria-busy", "true");
      link.setAttribute("aria-disabled", "true");
      link.innerHTML =
        '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>' +
        "Exporting...";

      window.setTimeout(function () {
        resetLink(link);
      }, 2000);
    });
  });

  window.addEventListener("pageshow", function () {
    document.querySelectorAll("a[download][data-loading]").forEach(resetLink);
  });
}

function initConfirmActionModal() {
  const modal = document.getElementById("confirmActionModal");
  if (!modal) {
    return;
  }
  modal.addEventListener("show.bs.modal", function (event) {
    const trigger = event.relatedTarget;
    if (!trigger) {
      return;
    }
    const title = trigger.getAttribute("data-confirm-title") || "Confirm Action";
    const message = trigger.getAttribute("data-confirm-message") || "Are you sure you want to continue?";
    const action = trigger.getAttribute("data-confirm-action") || "";
    const buttonLabel = trigger.getAttribute("data-confirm-button") || "Confirm";
    const titleEl = document.getElementById("confirmActionModalLabel");
    const msgEl = document.getElementById("confirmActionMessage");
    const formEl = document.getElementById("confirmActionForm");
    const submitEl = document.getElementById("confirmActionSubmit");
    if (titleEl) titleEl.textContent = title;
    if (msgEl) msgEl.textContent = message;
    if (formEl && action) formEl.setAttribute("action", action);
    if (submitEl) submitEl.textContent = buttonLabel;
  });
}

function initDemoResetConfirm() {
  document.querySelectorAll("form[data-confirm-message]").forEach(function (form) {
    form.addEventListener("submit", function (event) {
      const msg = form.getAttribute("data-confirm-message");
      if (msg && !window.confirm(msg)) {
        event.preventDefault();
      }
    });
  });
}

function initDemoCountdown() {
  const banner = document.querySelector("[data-demo-remaining]");
  const label = document.getElementById("demoCountdown");
  if (!banner || !label) {
    return;
  }
  let secs = parseInt(banner.getAttribute("data-demo-remaining") || "0", 10);
  if (Number.isNaN(secs) || secs < 0) {
    secs = 0;
  }
  function render() {
    if (secs <= 0) {
      label.textContent = "00:00 (Expired)";
      return;
    }
    const m = Math.floor(secs / 60);
    const s = secs % 60;
    label.textContent = (m < 10 ? "0" : "") + m + ":" + (s < 10 ? "0" : "") + s;
  }
  render();
  const timer = window.setInterval(function () {
    if (secs > 0) {
      secs -= 1;
      render();
    } else {
      window.clearInterval(timer);
    }
  }, 1000);
}

/**
 * Success messages disappear after a few seconds; warnings and errors stay until
 * the user dismisses them.
 */
function initFlashAutoDismiss() {
  document.querySelectorAll(".saas-alert.alert-success").forEach(function (alert) {
    window.setTimeout(function () {
      if (typeof bootstrap !== "undefined" && bootstrap.Alert) {
        bootstrap.Alert.getOrCreateInstance(alert).close();
      } else {
        alert.remove();
      }
    }, 6000);
  });
}

/* Theme toggle (persists to the signed-in user's profile when available). */
document.addEventListener("DOMContentLoaded", function () {
  initThemeToggle();
});

function applyTheme(theme) {
  document.documentElement.setAttribute("data-bs-theme", theme);
  const icon = document.querySelector("#themeToggleBtn i");
  if (icon) {
    icon.className = theme === "dark" ? "bi bi-sun" : "bi bi-moon-stars";
  }
}

function initThemeToggle() {
  const button = document.getElementById("themeToggleBtn");
  if (!button) {
    return;
  }
  applyTheme(document.documentElement.getAttribute("data-bs-theme") || "light");

  button.addEventListener("click", function () {
    const current = document.documentElement.getAttribute("data-bs-theme") === "dark" ? "dark" : "light";
    const next = current === "dark" ? "light" : "dark";
    applyTheme(next);
    document.documentElement.setAttribute("data-theme-pref", next);

    const csrfMeta = document.querySelector('meta[name="csrf-token"]');
    const csrfToken = csrfMeta ? csrfMeta.getAttribute("content") : "";
    if (!document.body.classList.contains("app-authenticated") || !csrfToken) {
      return;
    }
    fetch("/profile/theme", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrfToken
      },
      body: JSON.stringify({ theme: next })
    }).catch(function () {
      /* Theme still applies for this page even if persistence fails. */
    });
  });
}

document.addEventListener("click", function (event) {
  const trigger = event.target.closest("[data-print-page]");
  if (trigger) {
    event.preventDefault();
    window.print();
  }
});
