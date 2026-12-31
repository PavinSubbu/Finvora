/* Finvora - Analytics & Reporting Charts (Chart.js) */

document.addEventListener("DOMContentLoaded", function () {
  const dataEl = document.getElementById("reports-chart-data");
  if (!dataEl) {
    return;
  }

  if (typeof Chart === "undefined") {
    document.querySelectorAll(".chart-loading").forEach(function (overlay) {
      overlay.textContent = "Chart library could not load. Please refresh.";
      overlay.classList.add("chart-loading-error");
    });
    return;
  }

  let payload = {};
  try {
    payload = JSON.parse(dataEl.textContent);
  } catch (error) {
    console.error("Failed to parse reports chart data:", error);
    document.querySelectorAll(".chart-loading").forEach(function (overlay) {
      overlay.textContent = "Chart data could not be read.";
      overlay.classList.add("chart-loading-error");
    });
    return;
  }

  initMonthlyBarChart(payload.monthly);
  initCategoryPieChart(payload.category);
  initDailyLineChart(payload.daily);
});

function clearChartLoading(canvas) {
  const overlay = canvas && canvas.parentElement.querySelector(".chart-loading");
  if (overlay) {
    overlay.remove();
  }
}

function setChartEmpty(canvas, message) {
  const overlay = canvas && canvas.parentElement.querySelector(".chart-loading");
  if (!overlay) {
    return;
  }
  overlay.textContent = message || "No data for the selected filters.";
  overlay.classList.add("chart-loading-empty");
}

function reportCurrencySymbol() {
  const meta = document.querySelector('meta[name="currency-symbol"]');
  return (meta && meta.getAttribute("content")) || "₹";
}

function reportFormatMoney(value) {
  const num = Number(value || 0);
  const negative = num < 0;
  const formatted = Math.abs(num).toLocaleString("en-IN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2
  });
  return (negative ? "-" : "") + reportCurrencySymbol() + formatted;
}

function reportThemeColors() {
  const dark = document.documentElement.getAttribute("data-bs-theme") === "dark";
  return {
    ticks: dark ? "#cbd5e1" : "#475569",
    legend: dark ? "#e2e8f0" : "#334155",
    grid: dark ? "rgba(148, 163, 184, 0.16)" : "#f1f5f9",
    border: dark ? "#1e293b" : "#ffffff",
    tooltipBg: dark ? "#020617" : "#0f172a"
  };
}

/**
 * Render the Monthly Expenses Bar Chart.
 */
function initMonthlyBarChart(monthlyData) {
  const canvas = document.getElementById("monthlyBarChart");
  if (!canvas) {
    return;
  }
  if (!monthlyData || !monthlyData.labels || monthlyData.labels.length === 0) {
    setChartEmpty(canvas);
    return;
  }

  const colors = reportThemeColors();
  const sym = reportCurrencySymbol();

  new Chart(canvas.getContext("2d"), {
    type: "bar",
    data: {
      labels: monthlyData.labels,
      datasets: [
        {
          label: "Monthly Expenses (" + sym + ")",
          data: monthlyData.totals,
          backgroundColor: "rgba(79, 70, 229, 0.85)",
          hoverBackgroundColor: "#4338ca",
          borderRadius: 8,
          maxBarThickness: 48
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: colors.tooltipBg,
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: function (context) {
              return " " + reportFormatMoney(context.parsed.y);
            }
          }
        }
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { color: colors.ticks }
        },
        y: {
          beginAtZero: true,
          grid: { color: colors.grid },
          border: { display: false },
          ticks: {
            color: colors.ticks,
            callback: function (value) {
              return sym + Number(value).toLocaleString("en-IN");
            }
          }
        }
      }
    }
  });

  clearChartLoading(canvas);
}

/**
 * Render the Category Breakdown Pie Chart with percentages in tooltips.
 */
function initCategoryPieChart(categoryData) {
  const canvas = document.getElementById("categoryPieChart");
  if (!canvas) {
    return;
  }
  if (!categoryData || !categoryData.labels || categoryData.labels.length === 0) {
    setChartEmpty(canvas);
    return;
  }

  const theme = reportThemeColors();
  const categoryColorMap = {
    Food: "#f59e0b",
    Travel: "#0284c7",
    Shopping: "#ec4899",
    Bills: "#7c3aed",
    Others: "#64748b"
  };

  const colors = categoryData.labels.map(function (label) {
    return categoryColorMap[label] || "#4f46e5";
  });

  new Chart(canvas.getContext("2d"), {
    type: "pie",
    data: {
      labels: categoryData.labels,
      datasets: [
        {
          data: categoryData.totals,
          backgroundColor: colors,
          borderColor: theme.border,
          borderWidth: 2
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: {
          position: "bottom",
          labels: {
            usePointStyle: true,
            padding: 14,
            color: theme.legend
          }
        },
        tooltip: {
          backgroundColor: theme.tooltipBg,
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: function (context) {
              const pct = categoryData.percentages[context.dataIndex] ?? 0;
              return " " + context.label + ": " + reportFormatMoney(context.parsed) + " (" + pct + "%)";
            }
          }
        }
      }
    }
  });

  clearChartLoading(canvas);
}

/**
 * Render the Daily Spending Trends Line Chart.
 */
function initDailyLineChart(dailyData) {
  const canvas = document.getElementById("dailyLineChart");
  if (!canvas) {
    return;
  }
  if (!dailyData || !dailyData.labels || dailyData.labels.length === 0) {
    setChartEmpty(canvas);
    return;
  }

  const theme = reportThemeColors();
  const sym = reportCurrencySymbol();
  const ctx = canvas.getContext("2d");
  const gradient = ctx.createLinearGradient(0, 0, 0, 300);
  gradient.addColorStop(0, "rgba(14, 165, 233, 0.25)");
  gradient.addColorStop(1, "rgba(14, 165, 233, 0.01)");

  new Chart(ctx, {
    type: "line",
    data: {
      labels: dailyData.labels,
      datasets: [
        {
          label: "Daily Spending (" + sym + ")",
          data: dailyData.totals,
          borderColor: "#0284c7",
          backgroundColor: gradient,
          borderWidth: 2.5,
          fill: true,
          tension: 0.3,
          pointBackgroundColor: theme.border,
          pointBorderColor: "#0284c7",
          pointBorderWidth: 2,
          pointRadius: 4,
          pointHoverRadius: 6
        }
      ]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: theme.tooltipBg,
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: function (context) {
              return " " + reportFormatMoney(context.parsed.y);
            }
          }
        }
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { color: theme.ticks }
        },
        y: {
          beginAtZero: true,
          grid: { color: theme.grid },
          border: { display: false },
          ticks: {
            color: theme.ticks,
            callback: function (value) {
              return sym + Number(value).toLocaleString("en-IN");
            }
          }
        }
      }
    }
  });

  clearChartLoading(canvas);
}
