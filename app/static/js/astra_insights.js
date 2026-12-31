/* Phase 10D Finvora Insights dashboard: charts, cards, alerts, summaries, exports. */
(function () {
  "use strict";

  function byId(id) {
    return document.getElementById(id);
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function clear(node) {
    if (!node) return;
    while (node.firstChild) node.removeChild(node.firstChild);
    return node;
  }

  function csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.getAttribute("content") || "" : "";
  }

  function currencySymbol() {
    const meta = document.querySelector('meta[name="currency-symbol"]');
    return meta ? meta.getAttribute("content") || "₹" : "₹";
  }

  function money(value, digits) {
    if (value === null || value === undefined || value === "") return "—";
    const number = Number(value);
    if (!Number.isFinite(number)) return "—";
    const places = digits === undefined ? 2 : digits;
    return currencySymbol() + number.toLocaleString("en-IN", {
      minimumFractionDigits: places,
      maximumFractionDigits: places
    });
  }

  function number(value, suffix) {
    if (value === null || value === undefined || value === "") return "—";
    const parsed = Number(value);
    if (!Number.isFinite(parsed)) return "—";
    return parsed.toLocaleString("en-IN", { maximumFractionDigits: 2 }) + (suffix || "");
  }

  function text(value, fallback) {
    if (value === null || value === undefined || value === "") return fallback || "—";
    return String(value);
  }

  function parseJsonScript(id) {
    const node = byId(id);
    if (!node) return {};
    try {
      return JSON.parse(node.textContent || "{}");
    } catch (_err) {
      return {};
    }
  }

  const bootstrap = parseJsonScript("insights-bootstrap");
  const state = {
    data: bootstrap.initial || null,
    preferences: bootstrap.preferences || null,
    categories: [],
    charts: {},
    summary: null,
    debt: null,
    loading: false
  };

  function showError(message) {
    const box = byId("insightsError");
    if (!box) return;
    if (!message) {
      box.classList.add("d-none");
      box.textContent = "";
      return;
    }
    box.textContent = message;
    box.classList.remove("d-none");
  }

  function setLoading(flag) {
    state.loading = flag;
    const loader = byId("insightsLoading");
    if (loader) loader.classList.toggle("d-none", !flag);
    const apply = byId("insightsApplyBtn");
    const refresh = byId("insightsRefreshBtn");
    if (apply) apply.disabled = flag;
    if (refresh) refresh.disabled = flag;
  }

  async function apiRequest(url, options) {
    const opts = Object.assign({ credentials: "same-origin" }, options || {});
    opts.headers = Object.assign({ Accept: "application/json" }, opts.headers || {});
    if (opts.body && !(opts.body instanceof FormData) && typeof opts.body !== "string") {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(opts.body);
    }
    if (opts.method && opts.method !== "GET") {
      opts.headers["X-CSRFToken"] = csrfToken();
    }
    const response = await fetch(url, opts);
    let payload = {};
    try {
      payload = await response.json();
    } catch (_err) {
      payload = {};
    }
    if (!response.ok || payload.ok === false) {
      const message =
        payload.error ||
        (payload.errors && Object.values(payload.errors).join(" ")) ||
        "Request failed (" + response.status + ").";
      throw new Error(message);
    }
    return payload;
  }

  function currentFilters() {
    const preset = (byId("insightsPreset") || {}).value || "current_month";
    const params = new URLSearchParams();
    params.set("preset", preset);
    if (preset === "custom") {
      const start = (byId("insightsStartDate") || {}).value;
      const end = (byId("insightsEndDate") || {}).value;
      if (start) params.set("start_date", start);
      if (end) params.set("end_date", end);
    }
    return params;
  }

  function apiUrl(path, extraParams) {
    const params = new URLSearchParams(path.indexOf("?") >= 0 ? path.split("?")[1] : "");
    const base = path.split("?")[0];
    if (extraParams) {
      extraParams.forEach(function (value, key) {
        params.set(key, value);
      });
    }
    const query = params.toString();
    return base + (query ? "?" + query : "");
  }

  function miniCard(label, value) {
    const card = el("div", "insights-mini-card");
    card.appendChild(el("span", "", label));
    card.appendChild(el("strong", "", value));
    return card;
  }

  function kv(label, value) {
    const box = el("div", "insights-kv");
    box.appendChild(el("span", "", label));
    box.appendChild(el("strong", "", value));
    return box;
  }

  function emptyBox(message) {
    return el("div", "insights-empty", message);
  }

  function chartColors() {
    const dark = (document.documentElement.getAttribute("data-bs-theme") || "") === "dark";
    return {
      grid: dark ? "rgba(148,163,184,0.18)" : "rgba(148,163,184,0.24)",
      ticks: dark ? "#cbd5e1" : "#475569",
      primary: dark ? "#818cf8" : "#4f46e5",
      secondary: dark ? "#22d3ee" : "#0ea5e9",
      amber: dark ? "#fbbf24" : "#f59e0b",
      emerald: dark ? "#34d399" : "#10b981",
      rose: dark ? "#fb7185" : "#e11d48",
      palette: [
        "#4f46e5", "#0ea5e9", "#10b981", "#f59e0b", "#ec4899",
        "#8b5cf6", "#14b8a6", "#f97316", "#64748b"
      ]
    };
  }

  function baseChartOptions(colors, extra) {
    return Object.assign(
      {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 250 },
        plugins: {
          legend: { labels: { color: colors.ticks, boxWidth: 12, usePointStyle: true } },
          tooltip: { mode: "index", intersect: false }
        },
        scales: {
          x: {
            ticks: { color: colors.ticks, maxRotation: 0, autoSkip: true, maxTicksLimit: 8 },
            grid: { color: colors.grid, drawBorder: false }
          },
          y: {
            beginAtZero: true,
            ticks: { color: colors.ticks },
            grid: { color: colors.grid, drawBorder: false }
          }
        }
      },
      extra || {}
    );
  }

  function renderChart(canvasId, config) {
    const canvas = byId(canvasId);
    if (!canvas || typeof window.Chart === "undefined") return;
    if (state.charts[canvasId]) {
      try {
        state.charts[canvasId].destroy();
      } catch (_err) {
        /* ignore */
      }
    }
    state.charts[canvasId] = new window.Chart(canvas, config);
  }

  function renderKpis(data) {
    const forecast = data.forecast || {};
    const next = forecast.next_month || {};
    const health = data.health || {};
    const savings = data.savings || {};
    const debt = data.debt || {};

    const nextEl = byId("kpiForecastNext");
    if (nextEl) nextEl.textContent = money(next.predicted_total);
    const nextMeta = byId("kpiForecastMeta");
    if (nextMeta) {
      nextMeta.textContent =
        text(forecast.selected_method_label, "Forecast") +
        " · " +
        text(forecast.reliability, "Limited history");
    }

    const healthEl = byId("kpiHealthScore");
    if (healthEl) healthEl.textContent = health.score !== null && health.score !== undefined ? number(health.score) + " / 100" : "Insufficient data";
    const healthMeta = byId("kpiHealthMeta");
    if (healthMeta) {
      healthMeta.textContent =
        text(health.band, "Internal indicator") +
        " · " +
        number(health.data_completeness_percent, "% complete");
    }

    const savingsEl = byId("kpiSavingsCapacity");
    if (savingsEl) savingsEl.textContent = money(savings.estimated_savings_capacity);
    const savingsMeta = byId("kpiSavingsMeta");
    if (savingsMeta) {
      savingsMeta.textContent = savings.data_complete
        ? "Savings rate " + number(savings.savings_rate_percent, "%")
        : "Limited income history";
    }

    const debtEl = byId("kpiDebtOutstanding");
    if (debtEl) debtEl.textContent = money(debt.total_outstanding_principal);
    const debtMeta = byId("kpiDebtMeta");
    if (debtMeta) {
      debtMeta.textContent =
        (debt.active_loan_count || 0) +
        " active · EMI " +
        money(debt.monthly_emi_obligations);
    }
  }

  function renderFilterSummary(data) {
    const holder = byId("insightsFilterSummary");
    if (!holder) return;
    clear(holder);
    const filters = data.filters || {};
    holder.appendChild(el("span", "badge text-bg-light", "Period: " + text(filters.preset, "current_month").replace(/_/g, " ")));
    holder.appendChild(el("span", "badge text-bg-light", text(filters.start_date) + " → " + text(filters.end_date)));
    holder.appendChild(el("span", "badge text-bg-light", "Generated " + text(data.generated_at)));
  }

  function renderForecast(data) {
    const forecast = data.forecast || {};
    const monthEnd = forecast.month_end || {};
    const next = forecast.next_month || {};
    const badges = clear(byId("forecastBadges"));
    if (badges) {
      [
        text(forecast.selected_method_label, "Method"),
        "Reliability: " + text(forecast.reliability, "—"),
        (forecast.observed_months || 0) + " complete month(s)"
      ].forEach(function (label, index) {
        badges.appendChild(el("span", "badge " + (index === 0 ? "text-bg-primary" : "text-bg-light"), label));
      });
    }

    const cards = clear(byId("forecastSummaryCards"));
    if (cards) {
      cards.appendChild(miniCard("Month-end estimate", money(monthEnd.expected_month_end_expenditure)));
      cards.appendChild(miniCard("Spent so far", money(monthEnd.current_month_expenditure)));
      cards.appendChild(miniCard("Remaining estimate", money(monthEnd.estimated_remaining_expenditure)));
      cards.appendChild(miniCard("Next month", money(next.predicted_total)));
      cards.appendChild(miniCard("Budget", monthEnd.budget_amount !== null && monthEnd.budget_amount !== undefined ? money(monthEnd.budget_amount) : "Not set"));
      cards.appendChild(
        miniCard(
          monthEnd.budget_overrun_risk ? "Overrun risk" : "Budget at month end",
          monthEnd.budget_overrun_risk
            ? money(monthEnd.potential_overspending)
            : money(monthEnd.estimated_budget_remaining)
        )
      );
      if (next.prediction_interval) {
        cards.appendChild(
          miniCard(
            "Backtest range",
            money(next.prediction_interval.low, 0) + " – " + money(next.prediction_interval.high, 0)
          )
        );
      }
    }

    const note = byId("forecastMethodNote");
    if (note) {
      note.textContent =
        text(forecast.method_selection_explanation, "") +
        (monthEnd.calculation_basis ? " " + monthEnd.calculation_basis : "") +
        " Estimates are based on recorded history and are not guarantees.";
    }

    const colors = chartColors();
    const charts = data.charts && data.charts.forecast ? data.charts.forecast : {};
    const historicalLabels = charts.historical_labels || [];
    const historicalValues = charts.historical_actual || [];
    const forecastLabels = charts.forecast_labels || [];
    const forecastValues = charts.forecast_values || [];
    const labels = historicalLabels.concat(forecastLabels);
    const actualData = historicalValues.concat(forecastLabels.map(function () { return null; }));
    const projectedData = historicalLabels.map(function () { return null; }).concat(forecastValues);
    if (historicalLabels.length && forecastValues.length) {
      // Connect last actual point to the first forecast point for readability.
      projectedData[historicalLabels.length - 1] = historicalValues[historicalValues.length - 1];
    }
    renderChart("insightsForecastChart", {
      type: "line",
      data: {
        labels: labels,
        datasets: [
          {
            label: "Actual spending",
            data: actualData,
            borderColor: colors.primary,
            backgroundColor: "rgba(79,70,229,0.12)",
            fill: true,
            tension: 0.3,
            pointRadius: 3,
            spanGaps: false
          },
          {
            label: "Forecast",
            data: projectedData,
            borderColor: colors.secondary,
            backgroundColor: "rgba(14,165,233,0.08)",
            borderDash: [6, 5],
            fill: false,
            tension: 0.3,
            pointRadius: 3,
            spanGaps: false
          }
        ]
      },
      options: baseChartOptions(colors)
    });
  }

  function renderSpending(data) {
    const spending = data.spending || {};
    const subtitle = byId("spendingPeriodSubtitle");
    if (subtitle) {
      subtitle.textContent =
        "Period " + text(spending.period && spending.period.start_date) + " to " +
        text(spending.period && spending.period.end_date) + " · " +
        money(spending.total_expense) + " across " + (spending.transaction_count || 0) + " transaction(s).";
    }

    const highlights = clear(byId("spendingHighlights"));
    if (highlights) {
      const items = spending.insights || [];
      if (!items.length) {
        highlights.appendChild(emptyBox("No additional spending patterns detected for this period."));
      } else {
        items.slice(0, 5).forEach(function (item) {
          const row = el("div", "insights-list-item");
          row.appendChild(el("strong", "", text(item.title, "Insight")));
          row.appendChild(el("span", "", " " + text(item.text, "")));
          if (item.date_range) {
            const dr = item.date_range;
            const drText = typeof dr === "object"
              ? [dr.start_date, dr.end_date].filter(Boolean).join(" to ")
              : text(dr, "");
            if (drText) row.appendChild(el("small", "", drText));
          }
          highlights.appendChild(row);
        });
      }
    }

    const weekday = clear(byId("weekdayWeekendGrid"));
    if (weekday) {
      const ww = spending.weekday_weekend || {};
      weekday.appendChild(kv("Weekday avg", money(ww.weekday_average)));
      weekday.appendChild(kv("Weekend avg", money(ww.weekend_average)));
      weekday.appendChild(kv("Weekend share", number(ww.weekend_share_percent, "%")));
      weekday.appendChild(kv("Active days", number(spending.active_days)));
    }

    const tbody = clear(byId("recurringTableBody"));
    if (tbody) {
      const rows = spending.recurring_payments || [];
      if (!rows.length) {
        const tr = el("tr");
        const td = el("td", "text-muted", "No recurring payments detected yet.");
        td.colSpan = 3;
        tr.appendChild(td);
        tbody.appendChild(tr);
      } else {
        rows.slice(0, 6).forEach(function (row) {
          const tr = el("tr");
          tr.appendChild(el("td", "", text(row.title)));
          tr.appendChild(el("td", "text-end", money(row.median_amount !== undefined ? row.median_amount : row.average_amount)));
          tr.appendChild(el("td", "text-end", number(row.occurrences)));
          tbody.appendChild(tr);
        });
      }
    }

    const disc = byId("discretionaryNote");
    if (disc) {
      const discretionary = spending.discretionary || {};
      const cats = (discretionary.categories || []).join(", ");
      disc.textContent =
        "Configured discretionary categories: " + (cats || "none") +
        ". Discretionary total " + money(discretionary.total) +
        " (" + number(discretionary.percent_of_total, "%") + " of period spending).";
    }

    const colors = chartColors();
    const charts = data.charts && data.charts.spending ? data.charts.spending : {};
    const categoryLabels = charts.category_labels || [];
    const categoryValues = charts.category_values || [];
    renderChart("insightsCategoryChart", {
      type: "doughnut",
      data: {
        labels: categoryLabels.length ? categoryLabels : ["No data"],
        datasets: [
          {
            data: categoryValues.length ? categoryValues : [0],
            backgroundColor: categoryLabels.length ? colors.palette : ["rgba(148,163,184,0.25)"],
            borderWidth: 0,
            hoverOffset: 4
          }
        ]
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        animation: { duration: 250 },
        cutout: "58%",
        plugins: {
          legend: { position: "bottom", labels: { color: colors.ticks, boxWidth: 12, usePointStyle: true } }
        }
      }
    });
    renderChart("insightsSpendingTrendChart", {
      type: "bar",
      data: {
        labels: charts.monthly_labels || [],
        datasets: [
          {
            label: "Monthly spending",
            data: charts.monthly_values || [],
            backgroundColor: "rgba(14,165,233,0.55)",
            borderRadius: 5
          }
        ]
      },
      options: baseChartOptions(colors)
    });
  }

  function renderAnomalies(data) {
    const holder = clear(byId("anomalyList"));
    if (!holder) return;
    const rows = data.anomalies || [];
    if (!rows.length) {
      holder.appendChild(emptyBox("No unusual transaction candidates detected from current data and sample sizes."));
      return;
    }
    rows.forEach(function (item) {
      const severity = String(item.severity || "Low").toLowerCase();
      const box = el("div", "insights-anomaly is-" + severity);
      const head = el("div", "insights-anomaly-head");
      const titleWrap = el("div");
      titleWrap.appendChild(el("div", "insights-anomaly-title", text(item.title, "Unusual transaction")));
      titleWrap.appendChild(el("small", "", " " + text(item.message, "")));
      head.appendChild(titleWrap);
      const pill = el("span", "insights-severity is-" + severity, text(item.severity, "Low"));
      head.appendChild(pill);
      box.appendChild(head);
      if (item.explanation) box.appendChild(el("p", "", item.explanation));
      if (item.decision) {
        box.appendChild(el("small", "text-muted", "Decision: " + item.decision + (item.decision_note ? " — " + item.decision_note : "")));
      }
      const actions = el("div", "d-flex flex-wrap gap-1 mt-2");
      if (item.decision === "expected" || item.decision === "dismissed") {
        const restore = el("button", "btn btn-outline-secondary btn-sm", "Restore");
        restore.type = "button";
        restore.addEventListener("click", function () {
          submitAnomalyDecision(item.fingerprint, "restore");
        });
        actions.appendChild(restore);
      } else {
        const expected = el("button", "btn btn-outline-secondary btn-sm", "Mark expected");
        expected.type = "button";
        expected.addEventListener("click", function () {
          submitAnomalyDecision(item.fingerprint, "expected");
        });
        const dismissed = el("button", "btn btn-outline-secondary btn-sm", "Dismiss");
        dismissed.type = "button";
        dismissed.addEventListener("click", function () {
          submitAnomalyDecision(item.fingerprint, "dismissed");
        });
        actions.appendChild(expected);
        actions.appendChild(dismissed);
      }
      box.appendChild(actions);
      holder.appendChild(box);
    });
  }

  async function submitAnomalyDecision(fingerprint, decision) {
    try {
      await apiRequest("/astra/insights/api/anomalies/" + encodeURIComponent(fingerprint) + "/decision", {
        method: "POST",
        body: { decision: decision, note: "" }
      });
      await loadInsights(false);
    } catch (err) {
      showError(err.message);
    }
  }

  function renderHealth(data) {
    const health = data.health || {};
    const scoreValue = byId("healthScoreValue");
    if (scoreValue) scoreValue.textContent = health.score !== null && health.score !== undefined ? number(health.score) : "—";
    const ring = byId("healthScoreRing");
    if (ring) {
      const score = Number(health.score);
      if (Number.isFinite(score)) {
        const hue = score >= 75 ? "#10b981" : score >= 60 ? "#0ea5e9" : score >= 40 ? "#f59e0b" : "#ef4444";
        ring.style.borderColor = hue;
      } else {
        ring.style.borderColor = "rgba(148,163,184,0.3)";
      }
    }
    const band = byId("healthBand");
    if (band) band.textContent = text(health.band, "Insufficient data");
    const completeness = byId("healthCompleteness");
    if (completeness) completeness.textContent = number(health.data_completeness_percent, "% data completeness");
    const trendNote = byId("healthTrendNote");
    if (trendNote) {
      trendNote.textContent =
        health.score_change !== null && health.score_change !== undefined
          ? "Change from previous month: " + (health.score_change > 0 ? "+" : "") + number(health.score_change) + " points"
          : "No previous-month comparison available.";
    }
    const disclaimer = byId("healthDisclaimer");
    if (disclaimer) disclaimer.textContent = text(health.disclaimer, "Internal indicator only — not an official credit score.");

    const components = clear(byId("healthComponents"));
    if (components) {
      (health.components || []).forEach(function (component) {
        const row = el("div");
        const head = el("div", "insights-component-head");
        head.appendChild(el("span", "", String(component.name || "").replace(/_/g, " ")));
        head.appendChild(
          el(
            "span",
            "",
            component.available
              ? number(component.points) + " / " + number(component.max_points) + " · " + text(component.status)
              : "Not enough data"
          )
        );
        row.appendChild(head);
        const bar = el("div", "insights-component-bar");
        const fill = el("span");
        const pct = component.available && component.max_points
          ? Math.max(0, Math.min(100, (Number(component.points) / Number(component.max_points)) * 100))
          : 0;
        fill.style.width = pct + "%";
        bar.appendChild(fill);
        row.appendChild(bar);
        components.appendChild(row);
      });
    }

    const colors = chartColors();
    const charts = data.charts && data.charts.health ? data.charts.health : {};
    renderChart("insightsHealthChart", {
      type: "line",
      data: {
        labels: charts.labels || [],
        datasets: [
          {
            label: "Internal health score",
            data: charts.values || [],
            borderColor: colors.emerald,
            backgroundColor: "rgba(16,185,129,0.12)",
            fill: true,
            tension: 0.3,
            pointRadius: 3,
            spanGaps: true
          }
        ]
      },
      options: baseChartOptions(colors, {
        scales: {
          x: { ticks: { color: colors.ticks }, grid: { color: colors.grid } },
          y: { min: 0, max: 100, ticks: { color: colors.ticks }, grid: { color: colors.grid } }
        }
      })
    });
  }

  function renderSavings(data) {
    const savings = data.savings || {};
    const summary = clear(byId("savingsSummaryGrid"));
    if (summary) {
      summary.appendChild(kv("Monthly capacity", money(savings.estimated_savings_capacity)));
      summary.appendChild(kv("Savings rate", number(savings.savings_rate_percent, "%")));
      summary.appendChild(kv("Recorded cash flow", money(savings.recorded_monthly_cash_flow)));
      summary.appendChild(kv("Total saved in goals", money(savings.total_saved_all_goals)));
      summary.appendChild(kv("Basis months", (savings.basis_months || []).join(", ") || "—"));
      summary.appendChild(kv("Data complete", savings.data_complete ? "Yes" : "Limited history"));
    }

    const emergency = clear(byId("emergencyFundGrid"));
    if (emergency) {
      const fund = savings.emergency_fund || {};
      const items = [
        [money(fund.emergency_saved), "Emergency savings"],
        [fund.months_covered !== null && fund.months_covered !== undefined ? number(fund.months_covered) : "—", "Months covered"],
        [money(fund.essential_monthly_expense), "Essential / month"],
        [(fund.targets || []).length ? number(fund.targets[0].months) + " mo" : "—", "First target"]
      ];
      items.forEach(function (pair) {
        const card = el("div", "insights-emergency-card");
        card.appendChild(el("strong", "", pair[0]));
        card.appendChild(el("span", "", pair[1]));
        emergency.appendChild(card);
      });
    }

    const scenarios = clear(byId("savingsScenariosBody"));
    if (scenarios) {
      const rows = savings.scenarios || [];
      if (!rows.length) {
        const tr = el("tr");
        const td = el("td", "text-muted", "No scenarios available.");
        td.colSpan = 3;
        tr.appendChild(td);
        scenarios.appendChild(tr);
      } else {
        rows.forEach(function (row) {
          const tr = el("tr");
          tr.appendChild(el("td", "", text(row.label)));
          tr.appendChild(el("td", "text-end", money(row.estimated_monthly_savings)));
          tr.appendChild(el("td", "text-end", money(row.estimated_annual_savings)));
          scenarios.appendChild(tr);
        });
      }
    }

    const goals = clear(byId("savingsGoalsList"));
    if (goals) {
      const rows = savings.goals || [];
      if (!rows.length) {
        goals.appendChild(emptyBox("No savings goals recorded yet."));
      } else {
        rows.forEach(function (goal) {
          const box = el("div", "insights-goal");
          const head = el("div", "insights-goal-head");
          head.appendChild(el("strong", "", text(goal.goal_name)));
          head.appendChild(el("span", "", number(goal.completion_percent, "%")));
          box.appendChild(head);
          const bar = el("div", "insights-component-bar");
          const fill = el("span");
          fill.style.width = Math.max(0, Math.min(100, Number(goal.completion_percent) || 0)) + "%";
          bar.appendChild(fill);
          box.appendChild(bar);
          box.appendChild(
            el(
              "small",
              "text-muted d-block mt-1",
              money(goal.saved) + " of " + money(goal.target_amount) +
                (goal.target_date ? " · target " + goal.target_date : "") +
                (goal.required_monthly_contribution ? " · needs " + money(goal.required_monthly_contribution) + "/mo" : "")
            )
          );
          goals.appendChild(box);
        });
      }
    }

    const note = byId("savingsNote");
    if (note) {
      note.textContent =
        text(savings.capacity_note, "") +
        " Savings capacity and scenarios are illustrative estimates from recorded data, not guaranteed outcomes.";
    }
  }

  function debtScenarioLabel(plan) {
    if (!plan) return "—";
    if (plan.insufficient) return "Insufficient payment capacity";
    const months = plan.months !== null && plan.months !== undefined ? plan.months + " mo" : "—";
    return months;
  }

  function renderDebt(data, debtOverride) {
    const debt = debtOverride || data.debt || {};
    if (debtOverride) state.debt = debtOverride;
    const summary = clear(byId("debtSummaryGrid"));
    if (summary) {
      summary.appendChild(kv("Outstanding principal", money(debt.total_outstanding_principal)));
      summary.appendChild(kv("Active debts", number(debt.active_loan_count)));
      summary.appendChild(kv("Monthly obligations", money(debt.monthly_emi_obligations)));
      summary.appendChild(kv("Debt-to-income", number(debt.debt_to_income_percent, "%") + (debt.debt_to_income_band ? " · " + debt.debt_to_income_band : "")));
      summary.appendChild(kv("Overdue installments", number(debt.overdue_count)));
      summary.appendChild(kv("Savings capacity", money(debt.savings_capacity)));
    }

    const comparison = debt.comparison || {};
    const plans = [comparison.existing, comparison.snowball, comparison.avalanche].filter(Boolean)
      .concat(comparison.additional_monthly_scenarios || []);
    const tbody = clear(byId("debtScenariosBody"));
    if (tbody) {
      if (!plans.length) {
        const tr = el("tr");
        const td = el("td", "text-muted", "No active debts to simulate.");
        td.colSpan = 4;
        tr.appendChild(td);
        tbody.appendChild(tr);
      } else {
        plans.forEach(function (plan) {
          const tr = el("tr");
          if (plan.insufficient) {
            tr.appendChild(el("td", "", text(plan.method_label, "Scenario")));
            const td = el("td", "text-muted", text(plan.error, "Insufficient payment capacity."));
            td.colSpan = 3;
            tr.appendChild(td);
          } else {
            tr.appendChild(el("td", "", text(plan.method_label, "Scenario")));
            tr.appendChild(el("td", "text-end", number(plan.months)));
            tr.appendChild(el("td", "text-end", money(plan.total_interest)));
            tr.appendChild(el("td", "", text(plan.debt_free_date)));
          }
          tbody.appendChild(tr);
        });
      }
    }

    const note = byId("debtNote");
    if (note) {
      note.textContent =
        (debt.priority_recommendation ? debt.priority_recommendation + " " : "") +
        "Illustrative simulations from recorded terms; no payment is initiated automatically.";
    }

    const colors = chartColors();
    const charts = data.charts && data.charts.debt ? data.charts.debt : {};
    const labels = charts.labels || [];
    const months = charts.months || [];
    const interest = charts.interest || [];
    renderChart("insightsDebtChart", {
      type: "bar",
      data: {
        labels: labels,
        datasets: [
          {
            label: "Months to debt-free",
            data: months,
            backgroundColor: "rgba(79,70,229,0.55)",
            borderRadius: 5,
            yAxisID: "y"
          },
          {
            label: "Total interest",
            data: interest,
            type: "line",
            borderColor: colors.amber,
            backgroundColor: "rgba(245,158,11,0.12)",
            tension: 0.3,
            pointRadius: 3,
            yAxisID: "y1"
          }
        ]
      },
      options: baseChartOptions(colors, {
        scales: {
          x: { ticks: { color: colors.ticks }, grid: { color: colors.grid } },
          y: {
            beginAtZero: true,
            position: "left",
            ticks: { color: colors.ticks },
            grid: { color: colors.grid }
          },
          y1: {
            beginAtZero: true,
            position: "right",
            ticks: { color: colors.ticks },
            grid: { drawOnChartArea: false }
          }
        }
      })
    });
  }

  function renderSummary(summary) {
    const empty = byId("summaryEmpty");
    const content = byId("summaryContent");
    if (!summary) {
      if (empty) empty.classList.remove("d-none");
      if (content) content.classList.add("d-none");
      return;
    }
    state.summary = summary;
    if (empty) empty.classList.add("d-none");
    if (content) content.classList.remove("d-none");

    const narrative = byId("summaryNarrative");
    if (narrative) narrative.textContent = text(summary.narrative, "");

    const meta = clear(byId("summaryMeta"));
    if (meta) {
      [
        text(summary.label),
        "Source: " + text(summary.source, "deterministic"),
        "Generated " + text(summary.generated_at)
      ].forEach(function (label, index) {
        meta.appendChild(el("span", "badge " + (index === 0 ? "text-bg-primary" : "text-bg-light"), label));
      });
      if (summary.rewrite_error) {
        meta.appendChild(el("span", "badge text-bg-warning", "Rewrite fallback: " + summary.rewrite_error));
      }
    }

    const tables = clear(byId("summaryTables"));
    if (tables) {
      const data = summary.data || {};
      const cards = [
        {
          title: "Income & cash flow",
          rows: [
            ["Received income", money(data.income && data.income.received)],
            ["Expenses", money(data.expenses && data.expenses.total)],
            ["Debt payments", money(data.debt && data.debt.payments)],
            ["Savings contributions", money(data.savings && data.savings.contributions)],
            ["Savings withdrawals", money(data.savings && data.savings.withdrawals)],
            ["Tracked cash flow", money(data.tracked_cash_flow)]
          ]
        },
        {
          title: "Budget & health",
          rows: [
            ["Budget", data.budget && data.budget.budget_amount ? money(data.budget.budget_amount) : "Not configured"],
            ["Utilization", data.budget && data.budget.utilization_percent !== null && data.budget.utilization_percent !== undefined ? number(data.budget.utilization_percent, "%") : "—"],
            ["Financial health", data.financial_health && data.financial_health.score !== null && data.financial_health.score !== undefined ? number(data.financial_health.score) + " / 100 (" + text(data.financial_health.band) + ")" : "Insufficient data"],
            ["Data completeness", data.financial_health ? number(data.financial_health.data_completeness_percent, "%") : "—"],
            ["Next month projection", money(data.forward_outlook && data.forward_outlook.next_month)],
            ["Forecast reliability", text(data.forward_outlook && data.forward_outlook.reliability)]
          ]
        },
        {
          title: "Top categories",
          rows: ((data.expenses && data.expenses.top_categories) || []).map(function (row) {
            return [text(row.category), money(row.amount) + " (" + number(row.percent_of_total, "%") + ")"];
          })
        }
      ];
      cards.forEach(function (card) {
        const wrap = el("div", "col-12 col-lg-4");
        const box = el("div", "insights-summary-table-wrap h-100");
        box.appendChild(el("h3", "", card.title));
        const table = el("table", "table table-sm saas-table mb-0");
        const tbody = el("tbody");
        (card.rows.length ? card.rows : [["No data", "—"]]).forEach(function (pair) {
          const tr = el("tr");
          tr.appendChild(el("td", "text-muted", pair[0]));
          tr.appendChild(el("td", "text-end fw-semibold", pair[1]));
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        box.appendChild(table);
        wrap.appendChild(box);
        tables.appendChild(wrap);
      });
    }

    const csvLink = byId("summaryCsvLink");
    const pdfLink = byId("summaryPdfLink");
    if (csvLink && summary.year && summary.month) {
      csvLink.href = "/astra/insights/api/monthly-summary/csv?year=" + summary.year + "&month=" + summary.month;
    }
    if (pdfLink && summary.year && summary.month) {
      pdfLink.href = "/astra/insights/api/monthly-summary/pdf?year=" + summary.year + "&month=" + summary.month;
    }
  }

  function renderAlerts(payload) {
    const rows = payload.alerts || [];
    const categories = payload.categories || [];
    state.categories = categories;

    const badge = byId("insightsAlertUnreadBadge");
    if (badge) {
      const unread = Number(payload.unread_count || 0);
      badge.textContent = String(unread);
      badge.classList.toggle("d-none", unread <= 0);
    }
    const drawerMeta = byId("alertsDrawerMeta");
    if (drawerMeta) drawerMeta.textContent = rows.length + " alert(s) · " + (payload.unread_count || 0) + " unread";

    const categorySelect = byId("alertsCategoryFilter");
    if (categorySelect) {
      const current = categorySelect.value;
      clear(categorySelect);
      const all = el("option", "", "All categories");
      all.value = "";
      categorySelect.appendChild(all);
      categories.forEach(function (category) {
        const option = el("option", "", String(category).replace(/_/g, " "));
        option.value = category;
        categorySelect.appendChild(option);
      });
      categorySelect.value = current;
    }

    const holder = clear(byId("alertsList"));
    if (!holder) return;
    if (!rows.length) {
      holder.appendChild(emptyBox("No alerts match the current filters."));
      return;
    }
    rows.forEach(function (item) {
      const severity = String(item.priority || "Information").toLowerCase();
      const box = el(
        "div",
        "insights-alert" +
          (item.status === "unread" && !item.is_snoozed ? " is-unread" : "") +
          (item.is_snoozed ? " is-snoozed" : "") +
          (item.status === "dismissed" ? " is-dismissed" : "")
      );
      const head = el("div", "insights-alert-head");
      head.appendChild(el("div", "insights-alert-title", text(item.title)));
      const close = el("button", "btn-close btn-close-sm");
      close.type = "button";
      close.setAttribute("aria-label", "Dismiss alert");
      close.addEventListener("click", function () {
        alertAction(item.id, "dismiss");
      });
      head.appendChild(close);
      box.appendChild(head);

      const meta = el("div", "insights-alert-meta");
      meta.appendChild(el("span", "insights-priority-pill is-" + severity, text(item.priority, "Information")));
      meta.appendChild(el("span", "badge text-bg-light", String(item.category || "").replace(/_/g, " ")));
      meta.appendChild(el("span", "badge text-bg-light", text(item.status)));
      if (item.is_snoozed) meta.appendChild(el("span", "badge text-bg-secondary", "Snoozed"));
      box.appendChild(meta);
      box.appendChild(el("p", "", text(item.message, "")));

      const actions = el("div", "insights-alert-actions");
      if (item.status === "unread") {
        const read = el("button", "btn btn-outline-secondary btn-sm", "Mark read");
        read.type = "button";
        read.addEventListener("click", function () {
          alertAction(item.id, "read");
        });
        actions.appendChild(read);
      }
      if (item.status !== "dismissed") {
        const snooze = el("button", "btn btn-outline-secondary btn-sm", "Snooze");
        snooze.type = "button";
        snooze.addEventListener("click", function () {
          alertAction(item.id, "snooze");
        });
        actions.appendChild(snooze);
      }
      box.appendChild(actions);
      holder.appendChild(box);
    });
  }

  async function loadAlerts(options) {
    const params = new URLSearchParams();
    const status = (byId("alertsStatusFilter") || {}).value || "";
    const category = (byId("alertsCategoryFilter") || {}).value || "";
    if (status) params.set("status", status);
    if (category) params.set("category", category);
    if (options && options.refresh) params.set("refresh", "1");
    const payload = await apiRequest(apiUrl("/astra/insights/api/alerts", params));
    renderAlerts(payload.data || {});
  }

  async function alertAction(alertId, action) {
    try {
      const body = action === "snooze" ? { hours: state.preferences ? state.preferences.snooze_hours : 24 } : {};
      await apiRequest("/astra/insights/api/alerts/" + alertId + "/" + action, {
        method: "POST",
        body: body
      });
      await loadAlerts();
    } catch (err) {
      showError(err.message);
    }
  }

  function renderPreferences() {
    const prefs = state.preferences || {};
    const setValue = function (id, value) {
      const input = byId(id);
      if (input && value !== null && value !== undefined) input.value = value;
    };
    setValue("prefBudgetThreshold", prefs.budget_alert_threshold);
    setValue("prefCooldown", prefs.cooldown_minutes);
    setValue("prefSnooze", prefs.snooze_hours);
    setValue("prefTimezone", prefs.timezone);
    setValue(
      "prefDiscretionary",
      (prefs.discretionary_categories || []).join(", ")
    );

    const holder = clear(byId("prefCategories"));
    if (!holder) return;
    const enabledMap = prefs.enabled || {};
    const categories = state.categories.length
      ? state.categories
      : Object.keys(enabledMap).length
        ? Object.keys(enabledMap)
        : [
            "budget", "budget_overrun", "emi", "overdue", "savings_goal",
            "unusual_transaction", "duplicate_transaction", "subscription_price",
            "cash_flow", "spending_increase", "emergency_fund", "funds_shortfall"
          ];
    categories.forEach(function (category) {
      const label = el("label", "form-check form-check-inline mb-0");
      const input = el("input", "form-check-input me-1");
      input.type = "checkbox";
      input.value = category;
      input.checked = enabledMap[category] !== false;
      label.appendChild(input);
      label.appendChild(document.createTextNode(String(category).replace(/_/g, " ")));
      holder.appendChild(label);
    });
  }

  async function savePreferences(event) {
    event.preventDefault();
    const status = byId("prefSaveStatus");
    const enabled = {};
    const checkboxes = document.querySelectorAll("#prefCategories input[type=checkbox]");
    checkboxes.forEach(function (input) {
      enabled[input.value] = input.checked;
    });
    const payload = {
      budget_alert_threshold: Number((byId("prefBudgetThreshold") || {}).value),
      cooldown_minutes: Number((byId("prefCooldown") || {}).value),
      snooze_hours: Number((byId("prefSnooze") || {}).value),
      timezone: ((byId("prefTimezone") || {}).value || "").trim(),
      enabled: enabled,
      discretionary_categories: ((byId("prefDiscretionary") || {}).value || "")
        .split(",")
        .map(function (item) { return item.trim(); })
        .filter(Boolean)
    };
    if (status) status.textContent = "Saving…";
    try {
      const response = await apiRequest("/astra/insights/api/alerts/preferences", {
        method: "PATCH",
        body: payload
      });
      state.preferences = response.preferences || state.preferences;
      renderPreferences();
      if (status) status.textContent = "Preferences saved.";
    } catch (err) {
      if (status) status.textContent = err.message;
      showError(err.message);
    }
  }

  async function generateSummary() {
    const btn = byId("summaryGenerateBtn");
    const useAi = !!((byId("summaryUseLocalAi") || {}).checked);
    if (btn) btn.disabled = true;
    showError("");
    try {
      const params = new URLSearchParams();
      if (useAi) params.set("use_local_ai", "1");
      const payload = await apiRequest(apiUrl("/astra/insights/api/monthly-summary", params));
      renderSummary(payload.summary);
    } catch (err) {
      showError(err.message);
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function syncCustomFields() {
    const preset = (byId("insightsPreset") || {}).value;
    const isCustom = preset === "custom";
    document.querySelectorAll(".insights-custom-date").forEach(function (node) {
      node.classList.toggle("d-none", !isCustom);
    });
  }

  function syncFilterFromData(data) {
    const filters = data.filters || {};
    const preset = byId("insightsPreset");
    if (preset && filters.preset) {
      const exists = Array.prototype.some.call(preset.options, function (opt) {
        return opt.value === filters.preset;
      });
      if (exists) preset.value = filters.preset;
    }
    const start = byId("insightsStartDate");
    const end = byId("insightsEndDate");
    if (start && filters.start_date) start.value = filters.start_date;
    if (end && filters.end_date) end.value = filters.end_date;
    syncCustomFields();
  }

  function updateExportLinks() {
    const params = currentFilters();
    const csv = byId("insightsExportCsv");
    const pdf = byId("insightsExportPdf");
    const query = params.toString();
    if (csv) csv.dataset.url = "/astra/insights/api/export/csv" + (query ? "?" + query : "");
    if (pdf) pdf.dataset.url = "/astra/insights/api/export/pdf" + (query ? "?" + query : "");
  }

  function renderAll(data) {
    state.data = data;
    syncFilterFromData(data);
    updateExportLinks();
    renderFilterSummary(data);
    renderKpis(data);
    renderForecast(data);
    renderSpending(data);
    renderAnomalies(data);
    renderHealth(data);
    renderSavings(data);
    renderDebt(data);
  }

  async function loadInsights(force) {
    if (state.loading) return;
    setLoading(true);
    showError("");
    try {
      const params = currentFilters();
      if (force) params.set("refresh", "1");
      const payload = await apiRequest(apiUrl("/astra/insights/api/overview", params));
      renderAll(payload.data || {});
    } catch (err) {
      showError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function loadDebtScenario(event) {
    event.preventDefault();
    showError("");
    const extraRaw = (byId("debtExtraInput") || {}).value;
    const penaltyRaw = (byId("debtPenaltyInput") || {}).value;
    const payload = {};
    if (extraRaw !== "" && extraRaw !== undefined) payload.extra_monthly = extraRaw;
    if (penaltyRaw !== "" && penaltyRaw !== undefined) payload.prepayment_penalty = penaltyRaw;
    try {
      const response = await apiRequest("/astra/insights/api/debt/scenario", {
        method: "POST",
        body: payload
      });
      if (state.data) {
        state.data.debt = response.data;
        renderKpis(state.data);
        renderDebt(state.data, response.data);
      }
    } catch (err) {
      showError(err.message);
    }
  }

  function wireEvents() {
    const form = byId("insightsFilterForm");
    if (form) {
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        loadInsights(false);
      });
    }
    const preset = byId("insightsPreset");
    if (preset) preset.addEventListener("change", syncCustomFields);
    const refresh = byId("insightsRefreshBtn");
    if (refresh) refresh.addEventListener("click", function () { loadInsights(true); });

    ["insightsExportCsv", "insightsExportPdf"].forEach(function (id) {
      const button = byId(id);
      if (!button) return;
      button.addEventListener("click", function () {
        updateExportLinks();
        const url = button.dataset.url;
        if (url) window.location.href = url;
      });
    });

    const debtForm = byId("debtScenarioForm");
    if (debtForm) debtForm.addEventListener("submit", loadDebtScenario);

    const summaryBtn = byId("summaryGenerateBtn");
    if (summaryBtn) summaryBtn.addEventListener("click", generateSummary);

    const prefForm = byId("alertPreferencesForm");
    if (prefForm) prefForm.addEventListener("submit", savePreferences);

    const alertRefresh = byId("alertsRefreshBtn");
    if (alertRefresh) {
      alertRefresh.addEventListener("click", function () {
        loadAlerts({ refresh: true }).catch(function (err) { showError(err.message); });
      });
    }
    const readAll = byId("alertsReadAllBtn");
    if (readAll) {
      readAll.addEventListener("click", async function () {
        try {
          await apiRequest("/astra/insights/api/alerts/read-all", { method: "POST", body: {} });
          await loadAlerts();
          await loadInsights(false);
        } catch (err) {
          showError(err.message);
        }
      });
    }
    ["alertsStatusFilter", "alertsCategoryFilter"].forEach(function (id) {
      const control = byId(id);
      if (control) {
        control.addEventListener("change", function () {
          loadAlerts().catch(function (err) { showError(err.message); });
        });
      }
    });

    const bell = byId("insightsAlertsBell");
    if (bell) {
      bell.addEventListener("click", function () {
        loadAlerts().catch(function (err) { showError(err.message); });
      });
    }
  }

  function init() {
    wireEvents();
    syncCustomFields();
    renderPreferences();
    if (state.data) {
      renderAll(state.data);
    } else {
      loadInsights(false);
    }
    loadAlerts().catch(function (err) {
      // Non-fatal: insights still render if alerts fail.
      showError(err.message);
    });
    if (state.preferences) renderPreferences();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
