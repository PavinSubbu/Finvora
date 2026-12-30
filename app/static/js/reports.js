/* Cloud Expense Tracker - Analytics & Reporting Charts (Chart.js) */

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

  new Chart(canvas.getContext("2d"), {
    type: "bar",
    data: {
      labels: monthlyData.labels,
      datasets: [
        {
          label: "Monthly Expenses ($)",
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
          backgroundColor: "#0f172a",
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: function (context) {
              return ` $${Number(context.parsed.y || 0).toFixed(2)}`;
            }
          }
        }
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { color: "#64748b" }
        },
        y: {
          beginAtZero: true,
          grid: { color: "#f1f5f9" },
          border: { display: false },
          ticks: {
            color: "#64748b",
            callback: function (value) {
              return "$" + value;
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
          borderColor: "#ffffff",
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
            color: "#334155"
          }
        },
        tooltip: {
          backgroundColor: "#0f172a",
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: function (context) {
              const amount = Number(context.parsed || 0).toFixed(2);
              const pct = categoryData.percentages[context.dataIndex] ?? 0;
              return ` ${context.label}: $${amount} (${pct}%)`;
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
          label: "Daily Spending ($)",
          data: dailyData.totals,
          borderColor: "#0284c7",
          backgroundColor: gradient,
          borderWidth: 2.5,
          fill: true,
          tension: 0.3,
          pointBackgroundColor: "#ffffff",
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
          backgroundColor: "#0f172a",
          padding: 10,
          cornerRadius: 8,
          callbacks: {
            label: function (context) {
              return ` $${Number(context.parsed.y || 0).toFixed(2)}`;
            }
          }
        }
      },
      scales: {
        x: {
          grid: { display: false },
          ticks: { color: "#64748b" }
        },
        y: {
          beginAtZero: true,
          grid: { color: "#f1f5f9" },
          border: { display: false },
          ticks: {
            color: "#64748b",
            callback: function (value) {
              return "$" + value;
            }
          }
        }
      }
    }
  });

  clearChartLoading(canvas);
}
