/* Cloud Expense Tracker - Phase 9 Analytics & EMI Charts (Chart.js) */

(function () {
  "use strict";

  var PALETTE = [
    "#4f46e5", "#0ea5e9", "#10b981", "#f59e0b", "#ec4899",
    "#8b5cf6", "#14b8a6", "#ef4444", "#64748b", "#84cc16"
  ];

  function currencySymbol() {
    var meta = document.querySelector('meta[name="currency-symbol"]');
    return meta ? meta.getAttribute("content") : "₹";
  }

  function formatAmount(value) {
    var number = Number(value || 0);
    return currencySymbol() + number.toLocaleString("en-IN", {
      minimumFractionDigits: 2,
      maximumFractionDigits: 2
    });
  }

  function themeColors() {
    var dark = document.documentElement.getAttribute("data-bs-theme") === "dark";
    return {
      text: dark ? "#cbd5e1" : "#334155",
      muted: dark ? "#94a3b8" : "#64748b",
      grid: dark ? "rgba(148, 163, 184, 0.16)" : "#f1f5f9",
      tooltipBg: dark ? "#020617" : "#0f172a"
    };
  }

  function baseOptions(extra) {
    var colors = themeColors();
    var options = {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: {
          labels: { color: colors.text, usePointStyle: true, padding: 14 }
        },
        tooltip: {
          backgroundColor: colors.tooltipBg,
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: function (context) {
              var label = context.dataset && context.dataset.label ? context.dataset.label + ": " : "";
              return " " + label + formatAmount(context.parsed.y != null ? context.parsed.y : context.parsed);
            }
          }
        }
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { color: colors.muted }
        },
        y: {
          beginAtZero: true,
          grid: { color: colors.grid },
          border: { display: false },
          ticks: {
            color: colors.muted,
            callback: function (value) {
              return currencySymbol() + Number(value).toLocaleString("en-IN");
            }
          }
        }
      }
    };
    if (extra) {
      Object.keys(extra).forEach(function (key) {
        options[key] = extra[key];
      });
    }
    return options;
  }

  function pieOptions(isPercent) {
    var colors = themeColors();
    return {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "bottom",
          labels: { usePointStyle: true, padding: 12, color: colors.text }
        },
        tooltip: {
          backgroundColor: colors.tooltipBg,
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: function (context) {
              var value = context.parsed;
              if (isPercent) {
                return " " + context.label + ": " + Number(value || 0).toFixed(1) + "%";
              }
              return " " + context.label + ": " + formatAmount(value);
            }
          }
        }
      }
    };
  }

  function renderEmpty(canvas, message) {
    if (!canvas) {
      return;
    }
    var parent = canvas.parentElement;
    if (!parent) {
      return;
    }
    canvas.style.display = "none";
    var empty = document.createElement("div");
    empty.className = "empty-chart-state analytics-empty";
    empty.innerHTML = '<i class="bi bi-bar-chart fs-2 mb-2"></i><p class="mb-0">' +
      (message || "No data available for the selected period.") + "</p>";
    parent.appendChild(empty);
  }

  function hasData(labels) {
    return Array.isArray(labels) && labels.length > 0;
  }

  function makeChart(canvasId, config, emptyMessage) {
    var canvas = document.getElementById(canvasId);
    if (!canvas || typeof Chart === "undefined") {
      return null;
    }
    if (!config.data || !config.data.labels || config.data.labels.length === 0) {
      renderEmpty(canvas, emptyMessage);
      return null;
    }
    return new Chart(canvas.getContext("2d"), config);
  }

  function createBarLineChart(canvasId, labels, datasets, emptyMessage, stacked) {
    var options = baseOptions();
    if (stacked) {
      options.scales.x.stacked = true;
      options.scales.y.stacked = true;
    }
    return makeChart(canvasId, {
      type: "bar",
      data: { labels: labels, datasets: datasets },
      options: options
    }, emptyMessage);
  }

  function createPieChart(canvasId, labels, totals, emptyMessage, isPercent) {
    return makeChart(canvasId, {
      type: "doughnut",
      data: {
        labels: labels,
        datasets: [{
          data: totals,
          backgroundColor: labels.map(function (_, index) { return PALETTE[index % PALETTE.length]; }),
          borderColor: document.documentElement.getAttribute("data-bs-theme") === "dark" ? "#1e293b" : "#ffffff",
          borderWidth: 2
        }]
      },
      options: pieOptions(isPercent)
    }, emptyMessage);
  }

  function initAnalyticsCharts() {
    var dataEl = document.getElementById("analytics-chart-data");
    if (!dataEl) {
      return;
    }
    if (typeof Chart === "undefined") {
      document.querySelectorAll(".analytics-empty").forEach(function () {});
      return;
    }
    var payload = {};
    try {
      payload = JSON.parse(dataEl.textContent);
    } catch (error) {
      return;
    }

    var ive = payload.income_vs_expenses || {};
    createBarLineChart(
      "incomeVsExpensesChart",
      ive.labels,
      [
        {
          type: "line",
          label: "Income",
          data: ive.income || [],
          borderColor: "#10b981",
          backgroundColor: "rgba(16, 185, 129, 0.12)",
          borderWidth: 2.5,
          tension: 0.3,
          pointRadius: 3,
          fill: true
        },
        {
          type: "bar",
          label: "Expenses",
          data: ive.expenses || [],
          backgroundColor: "rgba(79, 70, 229, 0.78)",
          borderRadius: 6,
          maxBarThickness: 36
        }
      ],
      "No income or expense data for this period."
    );

    var cash = payload.monthly_cash_flow || {};
    createBarLineChart(
      "monthlyCashFlowChart",
      cash.labels,
      [
        { type: "bar", label: "Income", data: cash.income || [], backgroundColor: "rgba(16, 185, 129, 0.75)", borderRadius: 6, maxBarThickness: 28 },
        { type: "bar", label: "Expenses", data: cash.expenses || [], backgroundColor: "rgba(239, 68, 68, 0.72)", borderRadius: 6, maxBarThickness: 28 },
        { type: "line", label: "Net Cash Flow", data: cash.net || [], borderColor: "#4f46e5", backgroundColor: "rgba(79, 70, 229, 0.08)", borderWidth: 2.5, tension: 0.3, pointRadius: 3, fill: false }
      ],
      "No cash flow data for this period."
    );

    var savings = payload.monthly_savings || {};
    createBarLineChart(
      "monthlySavingsChart",
      savings.labels,
      [
        { type: "bar", label: "Contributions", data: savings.contributions || [], backgroundColor: "rgba(16, 185, 129, 0.78)", borderRadius: 6, maxBarThickness: 28 },
        { type: "bar", label: "Withdrawals", data: savings.withdrawals || [], backgroundColor: "rgba(245, 158, 11, 0.75)", borderRadius: 6, maxBarThickness: 28 },
        { type: "line", label: "Net Savings", data: savings.net || [], borderColor: "#0ea5e9", borderWidth: 2.5, tension: 0.3, pointRadius: 3, fill: false }
      ],
      "No savings transactions for this period."
    );

    var debtTrend = payload.debt_reduction || {};
    makeChart("debtReductionChart", {
      type: "line",
      data: {
        labels: debtTrend.labels,
        datasets: [{
          label: "Outstanding Debt",
          data: debtTrend.balances || [],
          borderColor: "#4f46e5",
          backgroundColor: "rgba(79, 70, 229, 0.12)",
          borderWidth: 2.5,
          fill: true,
          tension: 0.3,
          pointRadius: 3
        }]
      },
      options: baseOptions()
    }, "No debt data for this period.");

    var incomeCat = payload.income_category || {};
    createPieChart("incomeCategoryChart", incomeCat.labels, incomeCat.totals || [], "No received income for this period.");

    var expenseCat = payload.expense_category || {};
    createPieChart("expenseCategoryChart", expenseCat.labels, expenseCat.totals || [], "No expenses for this period.");

    var emi = payload.emi_split || {};
    createPieChart("emiSplitChart", emi.labels, emi.totals || [], "No debt repayments recorded in this period.");

    var goals = payload.goal_progress || {};
    makeChart("goalProgressChart", {
      type: "bar",
      data: {
        labels: goals.labels,
        datasets: [
          { label: "Saved", data: goals.saved || [], backgroundColor: "rgba(16, 185, 129, 0.82)", borderRadius: 6, maxBarThickness: 32 },
          { label: "Target", data: goals.target || [], backgroundColor: "rgba(148, 163, 184, 0.45)", borderRadius: 6, maxBarThickness: 32 }
        ]
      },
      options: baseOptions()
    }, "No savings goals to show yet.");

    var debtDist = payload.debt_distribution || {};
    createPieChart("debtDistributionChart", debtDist.labels, debtDist.totals || [], "No outstanding debt to show.");

    var yearly = payload.yearly_summary || {};
    createBarLineChart(
      "yearlySummaryChart",
      yearly.labels,
      [
        { type: "bar", label: "Income", data: yearly.income || [], backgroundColor: "rgba(16, 185, 129, 0.75)", borderRadius: 6, maxBarThickness: 32 },
        { type: "bar", label: "Expenses", data: yearly.expenses || [], backgroundColor: "rgba(239, 68, 68, 0.72)", borderRadius: 6, maxBarThickness: 32 },
        { type: "bar", label: "Net Savings", data: yearly.savings || [], backgroundColor: "rgba(245, 158, 11, 0.75)", borderRadius: 6, maxBarThickness: 32 },
        { type: "line", label: "Net Cash Flow", data: yearly.net || [], borderColor: "#4f46e5", borderWidth: 2.5, tension: 0.3, pointRadius: 3, fill: false }
      ],
      "No yearly summary data available."
    );
  }

  function initEmiChart() {
    var dataEl = document.getElementById("emi-chart-data");
    if (!dataEl) {
      return;
    }
    if (typeof Chart === "undefined") {
      return;
    }
    var payload = {};
    try {
      payload = JSON.parse(dataEl.textContent);
    } catch (error) {
      return;
    }
    if (!hasData(payload.labels)) {
      return;
    }
    createPieChart("emiSplitChart", payload.labels, payload.totals || [], "Enter loan details to see the split.");
  }

  document.addEventListener("DOMContentLoaded", function () {
    if (typeof Chart !== "undefined") {
      Chart.defaults.font.family = "Inter, system-ui, sans-serif";
    }
    initAnalyticsCharts();
    initEmiChart();
  });

  var themeButton = document.getElementById("themeToggleBtn");
  if (themeButton) {
    themeButton.addEventListener("click", function () {
      window.setTimeout(function () {
        var canvasIds = [
          "incomeVsExpensesChart", "monthlyCashFlowChart", "monthlySavingsChart",
          "debtReductionChart", "incomeCategoryChart", "expenseCategoryChart",
          "emiSplitChart", "goalProgressChart", "debtDistributionChart", "yearlySummaryChart"
        ];
        canvasIds.forEach(function (id) {
          var chart = typeof Chart !== "undefined" ? Chart.getChart(id) : null;
          if (chart) {
            chart.destroy();
          }
        });
        document.querySelectorAll(".analytics-empty").forEach(function (node) { node.remove(); });
        document.querySelectorAll("#analytics-chart-data ~ * canvas").forEach(function (canvas) { canvas.style.display = ""; });
        initAnalyticsCharts();
        initEmiChart();
      }, 60);
    });
  }
})();
