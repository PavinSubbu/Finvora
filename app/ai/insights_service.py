"""Aggregated Phase 10D insights service with caching and snapshot persistence."""

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.ai.alerts_engine import user_now
from app.ai.anomaly_engine import detect_anomalies
from app.ai.debt_intelligence import debt_intelligence
from app.ai.financial_health import financial_health_score
from app.ai.forecast_service import get_forecast_data
from app.ai.insights_cache import get_or_compute
from app.ai.language_parser import today_ist
from app.ai.monthly_summary import generate_monthly_summary
from app.ai.savings_intelligence import savings_intelligence
from app.ai.spending_analysis import analyze_spending, resolve_analysis_period
from app.utils.database import db
from app.models import (
    AIAlert,
    AIAlertPreference,
    AIInsight,
    FinancialHealthSnapshot,
    ForecastSnapshot,
    utcnow,
)
from app.services.planning import ZERO, q2
from app.services.reporting import build_report_csv, build_report_pdf

INSIGHTS_VERSION = "10d.8-v1"
DEFAULT_PRESET_MAP = {"current_fy": "current_financial_year"}


def _money(value):
    return f"{q2(value):.2f}"


def _fingerprint(user_id, kind, key):
    raw = f"{INSIGHTS_VERSION}|{user_id}|{kind}|{key}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def _alert_overview(user_id):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    pref = (
        snap.alert_preference
        if snap is not None
        else AIAlertPreference.query.filter_by(user_id=user_id).first()
    )
    if pref is None:
        pref = AIAlertPreference(
            user_id=user_id,
            timezone="Asia/Kolkata",
            budget_alert_threshold=80,
            cooldown_minutes=360,
            snooze_hours=24,
            budget_overrun_buffer_days=3,
        )
    now = user_now(pref)
    rows = (
        AIAlert.query.filter_by(user_id=user_id)
        .order_by(AIAlert.last_triggered_at.desc(), AIAlert.id.desc())
        .all()
    )
    active = []
    unread = 0
    category_counts = {}
    priority_counts = {}
    for row in rows:
        snoozed = bool(row.snoozed_until and row.snoozed_until > now)
        if row.status == "dismissed":
            continue
        active.append(
            {
                "id": row.id,
                "category": row.category,
                "priority": row.priority,
                "title": row.title,
                "message": row.message,
                "status": row.status,
                "is_snoozed": snoozed,
                "snoozed_until": row.snoozed_until.isoformat()
                if row.snoozed_until
                else None,
                "first_triggered_at": row.first_triggered_at.isoformat()
                if row.first_triggered_at
                else None,
                "last_triggered_at": row.last_triggered_at.isoformat()
                if row.last_triggered_at
                else None,
            }
        )
        if row.status == "unread" and not snoozed:
            unread += 1
            category_counts[row.category] = category_counts.get(row.category, 0) + 1
            priority_counts[row.priority] = priority_counts.get(row.priority, 0) + 1
    return {
        "unread_count": unread,
        "active_count": len(active),
        "category_counts": category_counts,
        "priority_counts": priority_counts,
        "alerts": active[:25],
        "timezone": pref.timezone or "Asia/Kolkata",
        "generated_at": now.isoformat(),
    }


def _build_insights(user_id, preset, start_date, end_date, today):
    period = resolve_analysis_period(preset, start_date, end_date, today)
    frozen_preset = period["preset"]
    if frozen_preset == "custom":
        start_iso = period["start_date"].isoformat()
        end_iso = period["end_date"].isoformat()
    else:
        start_iso = period["start_date"].isoformat()
        end_iso = period["end_date"].isoformat()
    forecast = get_forecast_data(user_id, today=today)
    spending = analyze_spending(
        user_id,
        preset="custom",
        start_date=period["start_date"],
        end_date=period["end_date"],
        today=today,
    )
    spending["period"]["preset"] = frozen_preset
    spending["period"]["label"] = frozen_preset.replace("_", " ").title()
    anomalies = detect_anomalies(user_id, today=today)
    health = financial_health_score(user_id, today=today, include_trend=True)
    savings = savings_intelligence(user_id, today=today, include_trend=True)
    debt = debt_intelligence(
        user_id, today=today, include_savings=False, savings_payload=savings
    )
    alerts = _alert_overview(user_id)
    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "as_of_date": today.isoformat(),
        "calculation_version": INSIGHTS_VERSION,
        "filters": {
            "preset": frozen_preset,
            "start_date": start_iso,
            "end_date": end_iso,
            "supported_presets": [
                "current_month",
                "previous_month",
                "last_3_months",
                "last_6_months",
                "last_12_months",
                "current_financial_year",
                "custom",
            ],
        },
        "forecast": forecast,
        "spending": spending,
        "anomalies": anomalies,
        "health": health,
        "savings": savings,
        "debt": debt,
        "alerts": alerts,
        "charts": {
            "forecast": {
                "historical_labels": [
                    row["label"] for row in forecast["monthly_history"] if row["observed"]
                ],
                "historical_actual": [
                    float(row["total"])
                    for row in forecast["monthly_history"]
                    if row["observed"]
                ],
                "forecast_labels": [
                    row["label"] for row in forecast["horizon_series"]
                ],
                "forecast_values": [
                    float(row["predicted_total"]) for row in forecast["horizon_series"]
                ],
                "next_month_actual_anchor": float(
                    forecast["next_month"]["predicted_total"]
                ),
            },
            "spending": {
                "monthly_labels": [
                    row["label"] for row in spending["monthly_trend"]
                ],
                "monthly_values": [
                    float(row["amount"]) for row in spending["monthly_trend"]
                ],
                "category_labels": [
                    row["category"] for row in spending["category_breakdown"][:8]
                ],
                "category_values": [
                    float(row["amount"])
                    for row in spending["category_breakdown"][:8]
                ],
                "daily_labels": [
                    row["date"] for row in spending["daily_trend"]
                ],
                "daily_values": [
                    float(row["amount"]) for row in spending["daily_trend"]
                ],
            },
            "health": {
                "labels": [
                    item["label"] for item in health.get("trend", [])
                ],
                "values": [
                    item["score"] for item in health.get("trend", [])
                ],
            },
            "savings": {
                "labels": [
                    item["label"] for item in savings.get("savings_trend", [])
                ],
                "contributions": [
                    float(item["savings_contributions"])
                    for item in savings.get("savings_trend", [])
                ],
                "cash_flow": [
                    float(item["recorded_cash_flow"])
                    for item in savings.get("savings_trend", [])
                ],
            },
            "debt": {
                "labels": ["Existing", "Snowball", "Avalanche"]
                + [
                    f"+₹{item['extra_monthly']}"
                    for item in debt["comparison"]["additional_monthly_scenarios"]
                ],
                "months": [
                    debt["comparison"]["existing"].get("months"),
                    debt["comparison"]["snowball"].get("months"),
                    debt["comparison"]["avalanche"].get("months"),
                ]
                + [
                    item.get("months")
                    for item in debt["comparison"]["additional_monthly_scenarios"]
                ],
                "interest": [
                    float(debt["comparison"]["existing"].get("total_interest") or 0),
                    float(debt["comparison"]["snowball"].get("total_interest") or 0),
                    float(debt["comparison"]["avalanche"].get("total_interest") or 0),
                ]
                + [
                    float(item.get("total_interest") or 0)
                    for item in debt["comparison"]["additional_monthly_scenarios"]
                ],
            },
        },
    }


def get_insights_data(
    user_id,
    preset=None,
    start_date=None,
    end_date=None,
    today=None,
    force=False,
    ttl_seconds=45,
):
    today = today or today_ist()
    if not preset:
        preset = "current_month"
    preset = DEFAULT_PRESET_MAP.get(preset, preset)
    period = resolve_analysis_period(preset, start_date, end_date, today)
    key = (
        f"insights|{INSIGHTS_VERSION}|{today.isoformat()}|"
        f"{period['preset']}|{period['start_date'].isoformat()}|{period['end_date'].isoformat()}"
    )
    return get_or_compute(
        user_id,
        key,
        lambda: _build_insights(
            user_id,
            period["preset"],
            period["start_date"] if period["preset"] == "custom" else None,
            period["end_date"] if period["preset"] == "custom" else None,
            today,
        ),
        ttl_seconds=ttl_seconds,
        force=force,
    )


def persist_insights_snapshots(user_id, insights, today=None):
    """Persist deduplicated forecast/health snapshots and AIInsight summaries."""

    today = today or today_ist()
    now = utcnow()
    forecast = insights["forecast"]
    health = insights["health"]
    created = 0

    existing_forecasts = {
        (str(r.horizon), r.method, r.calculation_version): r
        for r in ForecastSnapshot.query.filter_by(
            user_id=user_id, as_of_date=today
        ).all()
    }
    dirty = False

    def upsert_forecast(horizon, predicted, interval, reliability, details):
        nonlocal created, dirty
        horizon = str(horizon)
        method = forecast["selected_method"]
        key = (horizon, method, forecast["calculation_version"])
        row = existing_forecasts.get(key)
        pred_dec = q2(Decimal(str(predicted)))
        low_dec = q2(Decimal(str(interval["low"]))) if interval else None
        high_dec = q2(Decimal(str(interval["high"]))) if interval else None
        details_json = json.dumps(details, default=str, sort_keys=True)
        if row is None:
            row = ForecastSnapshot(
                user_id=user_id,
                as_of_date=today,
                horizon=horizon,
                method=method,
                calculation_version=forecast["calculation_version"],
                created_at=now,
                predicted_total=pred_dec,
                interval_low=low_dec,
                interval_high=high_dec,
                reliability=reliability,
                details_json=details_json,
                updated_at=now,
            )
            db.session.add(row)
            existing_forecasts[key] = row
            dirty = True
            created += 1
            return
        if (
            q2(row.predicted_total) != pred_dec
            or (q2(row.interval_low) if row.interval_low is not None else None) != low_dec
            or (q2(row.interval_high) if row.interval_high is not None else None) != high_dec
            or row.reliability != reliability
            or row.details_json != details_json
        ):
            row.predicted_total = pred_dec
            row.interval_low = low_dec
            row.interval_high = high_dec
            row.reliability = reliability
            row.details_json = details_json
            row.updated_at = now
            dirty = True
        created += 1

    month_end = forecast["month_end"]
    upsert_forecast(
        "month_end",
        month_end["expected_month_end_expenditure"],
        None,
        forecast["reliability"],
        {
            "as_of_date": month_end["as_of_date"],
            "current_month_expenditure": month_end["current_month_expenditure"],
            "estimated_remaining": month_end["estimated_remaining_expenditure"],
        },
    )
    next_month = forecast["next_month"]
    upsert_forecast(
        "next_month",
        next_month["predicted_total"],
        next_month.get("prediction_interval"),
        next_month["reliability"],
        {
            "recurring_estimate": next_month["estimated_recurring_expenses"],
            "discretionary_estimate": next_month["estimated_discretionary_expenses"],
        },
    )
    for key in ("next_3_month", "next_6_month"):
        horizon = forecast["horizons"].get(key)
        if horizon:
            upsert_forecast(
                horizon["months"],
                horizon["predicted_total"],
                None,
                next_month["reliability"],
                {
                    "horizon_months": horizon["months"],
                    "sum_of_monthly_predictions": horizon["predicted_total"],
                },
            )

    health_score_dec = (
        Decimal(str(health["score"])) if health["score"] is not None else None
    )
    components_json = json.dumps(health["components"], default=str, sort_keys=True)
    factors_json = json.dumps(health.get("factors", []), default=str, sort_keys=True)
    health_row = FinancialHealthSnapshot.query.filter_by(
        user_id=user_id,
        year=today.year,
        month=today.month,
        calculation_version=health["calculation_version"],
    ).first()
    if health_row is None:
        health_row = FinancialHealthSnapshot(
            user_id=user_id,
            year=today.year,
            month=today.month,
            calculation_version=health["calculation_version"],
            created_at=now,
            as_of_date=today,
            score=health_score_dec,
            band=health["band"],
            components_json=components_json,
            factors_json=factors_json,
            updated_at=now,
        )
        db.session.add(health_row)
        dirty = True
    elif (
        health_row.as_of_date != today
        or health_row.score != health_score_dec
        or health_row.band != health["band"]
        or health_row.components_json != components_json
        or health_row.factors_json != factors_json
    ):
        health_row.as_of_date = today
        health_row.score = health_score_dec
        health_row.band = health["band"]
        health_row.components_json = components_json
        health_row.factors_json = factors_json
        health_row.updated_at = now
        dirty = True
    created += 1

    summaries = [
        (
            "forecast_summary",
            "Expense forecast",
            (
                f"Next month projected spending is "
                f"{forecast['next_month']['predicted_total']} "
                f"({forecast['reliability']})."
            ),
            {
                "method": forecast["selected_method"],
                "reliability": forecast["reliability"],
                "month_end": month_end["expected_month_end_expenditure"],
                "next_month": next_month["predicted_total"],
            },
            None,
            None,
        ),
        (
            "spending_summary",
            "Spending patterns",
            (
                f"Period spending is {insights['spending']['total_expense']} across "
                f"{insights['spending']['transaction_count']} transaction(s)."
            ),
            {
                "total_expense": insights["spending"]["total_expense"],
                "transaction_count": insights["spending"]["transaction_count"],
                "largest_category": (
                    insights["spending"]["largest_categories"][0]["category"]
                    if insights["spending"]["largest_categories"]
                    else None
                ),
            },
            date.fromisoformat(insights["spending"]["period"]["start_date"]),
            date.fromisoformat(insights["spending"]["period"]["end_date"]),
        ),
        (
            "health_summary",
            "Financial health indicator",
            (
                f"Internal score {health['score']} ({health['band']})."
                if health["score"] is not None
                else "Insufficient essential data for a score."
            ),
            {
                "score": health["score"],
                "band": health["band"],
                "data_completeness_percent": health["data_completeness_percent"],
            },
            date(today.year, today.month, 1),
            today,
        ),
        (
            "savings_summary",
            "Savings intelligence",
            (
                f"Estimated monthly savings capacity "
                f"{insights['savings']['estimated_savings_capacity']}."
            ),
            {
                "estimated_savings_capacity": insights["savings"][
                    "estimated_savings_capacity"
                ],
                "savings_rate_percent": insights["savings"]["savings_rate_percent"],
                "basis_months": insights["savings"]["basis_months"],
            },
            date(today.year, today.month, 1),
            today,
        ),
        (
            "debt_summary",
            "Debt repayment intelligence",
            (
                f"Outstanding principal {insights['debt']['total_outstanding_principal']} "
                f"across {insights['debt']['active_loan_count']} active debt(s)."
            ),
            {
                "total_outstanding_principal": insights["debt"][
                    "total_outstanding_principal"
                ],
                "monthly_emi_obligations": insights["debt"]["monthly_emi_obligations"],
                "debt_to_income_percent": insights["debt"]["debt_to_income_percent"],
            },
            date(today.year, today.month, 1),
            today,
        ),
        (
            "alerts_summary",
            "Smart alerts",
            (
                f"{insights['alerts']['unread_count']} unread alert(s) and "
                f"{insights['alerts']['active_count']} active alert(s)."
            ),
            {
                "unread_count": insights["alerts"]["unread_count"],
                "active_count": insights["alerts"]["active_count"],
                "category_counts": insights["alerts"]["category_counts"],
            },
            date(today.year, today.month, 1),
            today,
        ),
    ]
    summary_fps = [
        _fingerprint(user_id, kind, f"{kind}|{today.isoformat()}")
        for kind, _, _, _, _, _ in summaries
    ]
    existing_insights = {
        r.fingerprint: r
        for r in AIInsight.query.filter(
            AIInsight.user_id == user_id,
            AIInsight.fingerprint.in_(summary_fps),
        ).all()
    }
    for (kind, title, summary, payload, period_start, period_end), fingerprint in zip(
        summaries, summary_fps
    ):
        row = existing_insights.get(fingerprint)
        data_json = json.dumps(payload, default=str, sort_keys=True)
        if row is None:
            row = AIInsight(
                user_id=user_id,
                fingerprint=fingerprint,
                insight_type=kind,
                title=title,
                calculation_version=INSIGHTS_VERSION,
                created_at=now,
                summary=summary,
                data_json=data_json,
                period_start=period_start,
                period_end=period_end,
                updated_at=now,
            )
            db.session.add(row)
            existing_insights[fingerprint] = row
            dirty = True
            created += 1
            continue
        if (
            row.summary != summary
            or row.data_json != data_json
            or row.period_start != period_start
            or row.period_end != period_end
        ):
            row.summary = summary
            row.data_json = data_json
            row.period_start = period_start
            row.period_end = period_end
            row.updated_at = now
            dirty = True
        created += 1
    if dirty:
        db.session.commit()
    return {"snapshots": created, "committed": True, "updated": dirty}


def build_insights_report_data(insights, user_name=""):
    forecast = insights["forecast"]
    spending = insights["spending"]
    health = insights["health"]
    savings = insights["savings"]
    debt = insights["debt"]
    alerts = insights["alerts"]
    filters = insights["filters"]
    generated_at = datetime.now()

    forecast_rows = []
    for row in forecast["horizon_series"]:
        forecast_rows.append(
            [
                row["label"],
                Decimal(row["predicted_total"]),
                Decimal(row["recurring_estimate"]),
                Decimal(row["discretionary_estimate"]),
            ]
        )
    category_rows = [
        [
            item["category"],
            Decimal(item["amount"]),
            item["percent_of_total"],
            Decimal(item["change_amount"]),
        ]
        for item in spending["category_breakdown"]
    ]
    anomaly_rows = [
        [
            item["severity"],
            item["kind"].replace("_", " "),
            item["title"],
            item["message"],
        ]
        for item in insights["anomalies"]
    ]
    health_rows = [
        [
            component["name"].replace("_", " "),
            component["max_points"],
            component["points"] if component["points"] is not None else "n/a",
            component["status"],
        ]
        for component in health["components"]
    ]
    goal_rows = [
        [
            goal["goal_name"],
            Decimal(goal["saved"]),
            Decimal(goal["target_amount"]),
            goal["completion_percent"],
            goal["target_date"] or "-",
        ]
        for goal in savings["goals"]
    ]
    debt_rows = [
        [
            item["lender"],
            item["loan_type"],
            Decimal(item["outstanding"]),
            Decimal(item["monthly_obligation"]),
            item["annual_interest_rate"],
            item["due_date"],
        ]
        for item in debt["debts"]
    ]
    scenario_rows = [
        [
            item["method_label"],
            item["extra_monthly"],
            item["months"] if item["months"] is not None else "insufficient",
            item["debt_free_date"] or "-",
            Decimal(item["total_interest"]) if item["total_interest"] else Decimal("0.00"),
        ]
        for item in [
            debt["comparison"]["existing"],
            debt["comparison"]["snowball"],
            debt["comparison"]["avalanche"],
        ]
        + debt["comparison"]["additional_monthly_scenarios"]
    ]
    alert_rows = [
        [item["priority"], item["category"], item["title"], item["status"]]
        for item in alerts["alerts"][:25]
    ]
    sections = [
        {
            "title": "Period filters",
            "headers": ["Preset", "Start date", "End date", "As of date"],
            "rows": [
                [
                    filters["preset"],
                    filters["start_date"],
                    filters["end_date"],
                    insights["as_of_date"],
                ]
            ],
            "numeric_columns": [],
        },
        {
            "title": "Expense forecast",
            "headers": ["Method", "Reliability", "Month-end projection", "Next month projection"],
            "rows": [
                [
                    forecast["selected_method_label"],
                    forecast["reliability"],
                    Decimal(forecast["month_end"]["expected_month_end_expenditure"]),
                    Decimal(forecast["next_month"]["predicted_total"]),
                ]
            ],
            "numeric_columns": [2, 3],
        },
        {
            "title": "Forecast horizon",
            "headers": ["Month", "Predicted total", "Recurring estimate", "Discretionary estimate"],
            "rows": forecast_rows,
            "numeric_columns": [1, 2, 3],
        },
        {
            "title": "Spending pattern categories",
            "headers": ["Category", "Amount", "Share %", "Change vs comparison"],
            "rows": category_rows,
            "numeric_columns": [1, 3],
        },
        {
            "title": "Unusual transaction candidates",
            "headers": ["Severity", "Type", "Title", "Explanation"],
            "rows": anomaly_rows,
            "numeric_columns": [],
        },
        {
            "title": "Financial health indicator",
            "headers": ["Component", "Max points", "Points", "Status"],
            "rows": health_rows,
            "numeric_columns": [],
        },
        {
            "title": "Savings goals",
            "headers": ["Goal", "Saved", "Target", "Completion %", "Target date"],
            "rows": goal_rows,
            "numeric_columns": [1, 2],
        },
        {
            "title": "Outstanding debts",
            "headers": ["Lender", "Type", "Outstanding", "Monthly obligation", "Rate %", "Due date"],
            "rows": debt_rows,
            "numeric_columns": [2, 3],
        },
        {
            "title": "Debt repayment scenarios",
            "headers": ["Method", "Extra monthly", "Months", "Debt-free date", "Total interest"],
            "rows": scenario_rows,
            "numeric_columns": [4],
        },
        {
            "title": "Active alerts",
            "headers": ["Priority", "Category", "Title", "Status"],
            "rows": alert_rows,
            "numeric_columns": [],
        },
    ]
    return {
        "report_type": "astra_insights",
        "title": "Finvora AI Financial Intelligence Report",
        "user_name": user_name or "User",
        "period_label": f"{filters['start_date']} to {filters['end_date']}",
        "start_date": date.fromisoformat(filters["start_date"]),
        "end_date": date.fromisoformat(filters["end_date"]),
        "category": None,
        "generated_at": generated_at,
        "generated_display": generated_at.strftime("%d %b %Y, %I:%M %p"),
        "sections": sections,
        "summary": [
            ["Forecast method", forecast["selected_method_label"]],
            ["Forecast reliability", forecast["reliability"]],
            ["Expected month-end spending", Decimal(forecast["month_end"]["expected_month_end_expenditure"])],
            ["Next month projected spending", Decimal(forecast["next_month"]["predicted_total"])],
            ["Period spending", Decimal(spending["total_expense"])],
            ["Financial health score", health["score"] if health["score"] is not None else "Insufficient data"],
            ["Financial health band", health["band"]],
            ["Estimated savings capacity", Decimal(savings["estimated_savings_capacity"])],
            ["Total outstanding debt", Decimal(debt["total_outstanding_principal"])],
            ["Unread alerts", alerts["unread_count"]],
            ["Internal indicator note", health["disclaimer"]],
        ],
    }


def insights_csv(insights, user_name=""):
    return build_report_csv(build_insights_report_data(insights, user_name))


def insights_pdf(insights, user_name=""):
    return build_report_pdf(build_insights_report_data(insights, user_name))
