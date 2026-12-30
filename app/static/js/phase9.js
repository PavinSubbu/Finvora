/* Cloud Expense Tracker - Phase 9 shared UI helpers */

document.addEventListener("DOMContentLoaded", function () {
  initConfirmActionModal();
  initRecurringToggles();
});

/**
 * Generic confirmation modal for delete/archive/close actions.
 * Expects buttons with class js-confirm-action and data-confirm-* attributes.
 */
function initConfirmActionModal() {
  const modalEl = document.getElementById("confirmActionModal");
  if (!modalEl) {
    return;
  }
  const titleEl = document.getElementById("confirmActionModalLabel");
  const messageEl = document.getElementById("confirmActionMessage");
  const formEl = document.getElementById("confirmActionForm");
  const submitEl = document.getElementById("confirmActionSubmit");

  modalEl.addEventListener("show.bs.modal", function (event) {
    const trigger = event.relatedTarget;
    if (!trigger) {
      return;
    }
    const title = trigger.dataset.confirmTitle || "Confirm Action";
    const message = trigger.dataset.confirmMessage || "Are you sure you want to continue?";
    const action = trigger.dataset.confirmAction || "";
    const buttonLabel = trigger.dataset.confirmButton || "Confirm";
    const buttonClass = trigger.dataset.confirmClass || "btn-danger";

    if (titleEl) {
      titleEl.textContent = title;
    }
    if (messageEl) {
      messageEl.textContent = message;
    }
    if (formEl) {
      formEl.setAttribute("action", action);
    }
    if (submitEl) {
      submitEl.textContent = buttonLabel;
      submitEl.className = "btn " + buttonClass;
      submitEl.dataset.loadingText = "Working...";
    }
  });

  modalEl.addEventListener("hidden.bs.modal", function () {
    if (formEl) {
      formEl.setAttribute("action", "");
    }
  });
}

/**
 * Show or hide recurring frequency helper fields based on toggle switches.
 */
function initRecurringToggles() {
  const incomeToggle = document.getElementById("is_recurring");
  const incomeFields = document.getElementById("recurringFields");
  if (incomeToggle && incomeFields) {
    const sync = function () {
      incomeFields.style.display = incomeToggle.checked ? "" : "none";
    };
    incomeToggle.addEventListener("change", sync);
    sync();
  }

  const reminderToggle = document.getElementById("is_recurring");
  const reminderFields = document.getElementById("reminderRecurringFields");
  if (reminderToggle && reminderFields && reminderFields !== incomeFields) {
    const syncReminder = function () {
      reminderFields.style.display = reminderToggle.checked ? "" : "none";
    };
    reminderToggle.addEventListener("change", syncReminder);
    syncReminder();
  }
}
