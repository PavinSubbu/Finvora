/* Cloud Expense Tracker - authentication form helpers */
document.addEventListener("DOMContentLoaded", function () {
  initPasswordToggles();
  initPasswordStrength();
  initConfirmPasswordValidation();
});

function initPasswordToggles() {
  document.querySelectorAll("[data-toggle-password]").forEach(function (button) {
    button.addEventListener("click", function () {
      const targetId = button.getAttribute("data-toggle-password");
      const input = document.getElementById(targetId);
      if (!input) {
        return;
      }
      const showing = input.type === "text";
      input.type = showing ? "password" : "text";
      button.setAttribute("aria-label", showing ? "Show password" : "Hide password");
      const icon = button.querySelector("i");
      if (icon) {
        icon.className = showing ? "bi bi-eye" : "bi bi-eye-slash";
      }
    });
  });
}

function scorePassword(password) {
  let score = 0;
  if (!password) {
    return 0;
  }
  if (password.length >= 8) score += 1;
  if (password.length >= 12) score += 1;
  if (/[a-z]/.test(password) && /[A-Z]/.test(password)) score += 1;
  if (/\d/.test(password) && /[^A-Za-z0-9]/.test(password)) score += 1;
  return Math.min(score, 4);
}

function initPasswordStrength() {
  document.querySelectorAll("[data-strength-source]").forEach(function (input) {
    const container = input.closest(".mb-3, .mb-4");
    const meter = container ? container.querySelector(".password-strength") : null;
    if (!meter) {
      return;
    }
    const label = meter.querySelector(".strength-label");
    const labels = [
      "Use letters, numbers, and symbols",
      "Weak password",
      "Fair password",
      "Good password",
      "Strong password"
    ];

    function update() {
      const score = scorePassword(input.value);
      meter.setAttribute("data-score", String(score));
      if (label) {
        label.textContent = labels[score] || labels[0];
        label.className = "strength-label " + (score >= 3 ? "text-success" : score === 2 ? "text-warning" : "text-muted");
      }
    }

    input.addEventListener("input", update);
    update();
  });
}

function initConfirmPasswordValidation() {
  document.querySelectorAll("[data-confirm-source]").forEach(function (confirmInput) {
    const source = document.getElementById(confirmInput.getAttribute("data-confirm-source"));
    const form = confirmInput.closest("form");
    const feedback = form ? form.querySelector("#confirmPasswordFeedback") : null;
    if (!source) {
      return;
    }

    function validate() {
      const mismatch = confirmInput.value.length > 0 && confirmInput.value !== source.value;
      confirmInput.setCustomValidity(mismatch ? "Passwords do not match." : "");
      if (feedback) {
        feedback.classList.toggle("d-none", !mismatch);
      }
    }

    source.addEventListener("input", validate);
    confirmInput.addEventListener("input", validate);

    if (form) {
      form.addEventListener("submit", function (event) {
        validate();
        if (confirmInput.value !== source.value) {
          event.preventDefault();
          confirmInput.focus();
        }
      });
    }
  });
}
