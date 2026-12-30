/* Cloud Expense Tracker - shared loading indicators and UI helpers */

document.addEventListener("DOMContentLoaded", function () {
  initPageLoadingIndicator();
  initFormSubmitSpinners();
  initDownloadFeedback();
  initFlashAutoDismiss();
});

/**
 * Show a thin progress bar while a normal page navigation/form submission runs.
 * This app uses server-rendered pages, so the browser replaces the page when the
 * response arrives; the bar is hidden again on pageshow.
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

  function hideLoading() {
    document.body.classList.remove("is-navigating");
    loadingBar.classList.remove("is-active");
    loadingBar.setAttribute("aria-hidden", "true");
  }

  window.addEventListener("pageshow", hideLoading);

  document.addEventListener("click", function (event) {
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
    if (event.target && event.target.matches("form")) {
      showLoading();
    }
  });
}

/**
 * Add a spinner to the clicked submit button so the user knows the request is
 * being saved. The label is restored automatically if the browser cancels the
 * submission (for example, when a required field is invalid).
 */
function initFormSubmitSpinners() {
  document.addEventListener("submit", function (event) {
    const form = event.target;
    if (!form || !form.matches("form")) {
      return;
    }

    const submitButton =
      event.submitter || form.querySelector('button[type="submit"], input[type="submit"]');
    if (!submitButton || submitButton.disabled) {
      return;
    }

    // Do not disable inputs: the browser still needs to serialize the form.
    submitButton.dataset.originalHtml = submitButton.innerHTML;
    submitButton.disabled = true;
    submitButton.setAttribute("aria-busy", "true");

    if (submitButton.tagName === "INPUT") {
      submitButton.value = submitButton.dataset.loadingText || "Please wait...";
      return;
    }

    const loadingText = submitButton.dataset.loadingText || "Please wait...";
    submitButton.innerHTML =
      '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>' +
      loadingText;
  });

  // If the user navigates back to this page, re-enable buttons restored from cache.
  window.addEventListener("pageshow", function () {
    document.querySelectorAll("button[data-original-html]").forEach(function (button) {
      button.disabled = false;
      button.removeAttribute("aria-busy");
      button.innerHTML = button.dataset.originalHtml;
      delete button.dataset.originalHtml;
    });
  });
}

/**
 * Give CSV download links a short "Exporting..." state. Downloads do not
 * navigate away from the page, so the state is restored on a timer.
 */
function initDownloadFeedback() {
  document.querySelectorAll("a[download]").forEach(function (link) {
    link.addEventListener("click", function () {
      if (link.dataset.loading === "true") {
        return;
      }

      const originalHtml = link.innerHTML;
      link.dataset.loading = "true";
      link.classList.add("disabled");
      link.setAttribute("aria-busy", "true");
      link.setAttribute("aria-disabled", "true");
      link.innerHTML =
        '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>' +
        "Exporting...";

      window.setTimeout(function () {
        link.classList.remove("disabled");
        link.removeAttribute("aria-busy");
        link.removeAttribute("aria-disabled");
        link.innerHTML = originalHtml;
        delete link.dataset.loading;
      }, 2500);
    });
  });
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
