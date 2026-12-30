/* Cloud Expense Tracker - Dashboard Charts & UI Interactions */

document.addEventListener("DOMContentLoaded", function () {
  initMonthlyExpenseChart();
  initDashboardCharts();
  initSearchFilter();
  initDeleteConfirmationModal();
});

function currencySymbol() {
  const meta = document.querySelector('meta[name="currency-symbol"]');
  return (meta && meta.getAttribute("content")) || "₹";
}

function formatMoney(value) {
  return currencySymbol() + Number(value || 0).toFixed(2);
}

function setChartLoadingMessage(canvas, message) {
  const overlay = canvas && canvas.parentElement.querySelector(".chart-loading");
  if (!overlay) {
    return;
  }
  overlay.textContent = message;
  overlay.classList.add("chart-loading-error");
}

function clearChartLoading(canvas) {
  const overlay = canvas && canvas.parentElement.querySelector(".chart-loading");
  if (overlay) {
    overlay.remove();
  }
}

function readJsonElement(id) {
  const element = document.getElementById(id);
  if (!element) {
    return null;
  }
  try {
    return JSON.parse(element.textContent);
  } catch (error) {
    console.error("Failed to parse chart data:", error);
    return null;
  }
}

function chartTextColor() {
  return document.documentElement.getAttribute("data-bs-theme") === "dark" ? "#cbd5e1" : "#64748b";
}

function chartGridColor() {
  return document.documentElement.getAttribute("data-bs-theme") === "dark" ? "#253046" : "#f1f5f9";
}

function initMonthlyExpenseChart() {
  const canvas = document.getElementById("monthlyExpenseChart");
  const monthlyTrend = readJsonElement("monthly-chart-data");
  if (!canvas || !monthlyTrend) {
    return;
  }
  if (typeof Chart === "undefined") {
    setChartLoadingMessage(canvas, "Chart library could not load. Please refresh.");
    return;
  }

  const ctx = canvas.getContext("2d");
  const gradient = ctx.createLinearGradient(0, 0, 0, 300);
  gradient.addColorStop(0, "rgba(79, 70, 229, 0.24)");
  gradient.addColorStop(1, "rgba(79, 70, 229, 0.01)");

  new Chart(ctx, {
    type: "line",
    data: {
      labels: monthlyTrend.labels || [],
      datasets: [{
        label: "Monthly Spending",
        data: monthlyTrend.totals || [],
        borderColor: "#4f46e5",
        backgroundColor: gradient,
        borderWidth: 2.5,
        fill: true,
        tension: 0.35,
        pointBackgroundColor: "#ffffff",
        pointBorderColor: "#4f46e5",
        pointBorderWidth: 2,
        pointRadius: 4,
        pointHoverRadius: 6
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: "#0f172a",
          padding: 10,
          cornerRadius: 8,
          callbacks: { label: function (context) { return " " + formatMoney(context.parsed.y); } }
        }
      },
      scales: {
        x: { grid: { display: false }, ticks: { color: chartTextColor(), font: { size: 12 } } },
        y: {
          beginAtZero: true,
          grid: { color: chartGridColor() },
          border: { display: false },
          ticks: { color: chartTextColor(), font: { size: 12 }, callback: function (value) { return currencySymbol() + value; } }
        }
      }
    }
  });
  clearChartLoading(canvas);
}

function initDashboardCharts() {
  const payload = readJsonElement("dashboard-chart-data");
  if (!payload) {
    return;
  }
  if (typeof Chart === "undefined") {
    document.querySelectorAll(".chart-loading").forEach(function (overlay) {
      overlay.textContent = "Chart library could not load. Please refresh.";
      overlay.classList.add("chart-loading-error");
    });
    return;
  }

  // Category doughnut chart
  const categoryCanvas = document.getElementById("categorySpendingChart");
  if (categoryCanvas && payload.category && payload.category.labels && payload.category.labels.length) {
    new Chart(categoryCanvas, {
      type: "doughnut",
      data: {
        labels: payload.category.labels,
        datasets: [{
          data: payload.category.totals,
          backgroundColor: ["#f59e0b", "#0ea5e9", "#ec4899", "#8b5cf6", "#64748b"],
          borderWidth: 0,
          hoverOffset: 6
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: "62%",
        plugins: {
          legend: { position: "bottom", labels: { color: chartTextColor(), boxWidth: 10, font: { size: 11 } } },
          tooltip: { callbacks: { label: function (context) { return " " + context.label + ": " + formatMoney(context.parsed); } } }
        }
      }
    });
    clearChartLoading(categoryCanvas);
  }

  // Daily spending line chart
  const dailyCanvas = document.getElementById("dailySpendingChart");
  if (dailyCanvas && payload.daily && payload.daily.labels && payload.daily.labels.length) {
    new Chart(dailyCanvas, {
      type: "line",
      data: {
        labels: payload.daily.labels,
        datasets: [{
          label: "Daily Spending",
          data: payload.daily.totals,
          borderColor: "#0ea5e9",
          backgroundColor: "rgba(14, 165, 233, 0.14)",
          borderWidth: 2,
          fill: true,
          tension: 0.3,
          pointRadius: 2
        }]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: { callbacks: { label: function (context) { return " " + formatMoney(context.parsed.y); } } }
        },
        scales: {
          x: { grid: { display: false }, ticks: { color: chartTextColor(), maxTicksLimit: 8, font: { size: 10 } } },
          y: { beginAtZero: true, grid: { color: chartGridColor() }, ticks: { color: chartTextColor(), font: { size: 11 } } }
        }
      }
    });
    clearChartLoading(dailyCanvas);
  }

  // Budget vs actual bar chart
  const budgetCanvas = document.getElementById("budgetVsActualChart");
  if (budgetCanvas && payload.budget_vs_actual) {
    new Chart(budgetCanvas, {
      type: "bar",
      data: {
        labels: payload.budget_vs_actual.labels || [],
        datasets: [
          { label: "Budget", data: payload.budget_vs_actual.budget || [], backgroundColor: "rgba(79, 70, 229, 0.65)", borderRadius: 6 },
          { label: "Actual", data: payload.budget_vs_actual.actual || [], backgroundColor: "rgba(14, 165, 233, 0.75)", borderRadius: 6 }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { labels: { color: chartTextColor(), boxWidth: 12, font: { size: 11 } } },
          tooltip: { callbacks: { label: function (context) { return " " + context.dataset.label + ": " + formatMoney(context.parsed.y); } } }
        },
        scales: {
          x: { grid: { display: false }, ticks: { color: chartTextColor(), font: { size: 11 } } },
          y: { beginAtZero: true, grid: { color: chartGridColor() }, ticks: { color: chartTextColor(), font: { size: 11 }, callback: function (value) { return currencySymbol() + value; } } }
        }
      }
    });
    clearChartLoading(budgetCanvas);
  }
}

function initSearchFilter() {
  const searchInput = document.getElementById("globalSearchInput");
  const tableRows = document.querySelectorAll("#recentTransactionsTable tbody tr.transaction-row");
  const emptyNotice = document.getElementById("emptySearchNotice");
  if (!searchInput || tableRows.length === 0) {
    return;
  }
  searchInput.addEventListener("input", function () {
    const query = searchInput.value.trim().toLowerCase();
    let visibleCount = 0;
    tableRows.forEach(function (row) {
      const matches = row.textContent.toLowerCase().includes(query);
      row.style.display = matches ? "" : "none";
      if (matches) visibleCount += 1;
    });
    if (emptyNotice) {
      emptyNotice.classList.toggle("d-none", visibleCount > 0);
    }
  });
}

function initDeleteConfirmationModal() {
  const modalEl = document.getElementById("deleteExpenseModal");
  const titleEl = document.getElementById("deleteExpenseTitle");
  const formEl = document.getElementById("deleteExpenseForm");
  if (!modalEl || !titleEl || !formEl) {
    return;
  }
  modalEl.addEventListener("show.bs.modal", function (event) {
    const triggerButton = event.relatedTarget;
    if (!triggerButton) return;
    const expenseTitle = triggerButton.getAttribute("data-expense-title") || "this expense";
    const deleteUrl = triggerButton.getAttribute("data-delete-url") || "";
    titleEl.textContent = '"' + expenseTitle + '"';
    formEl.setAttribute("action", deleteUrl);
  });
}
