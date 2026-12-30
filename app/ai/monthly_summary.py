"""Deterministic monthly financial summary with optional local-only rewrite."""

import calendar
import hashlib
import json
import re
from datetime import date
from decimal import Decimal

from app.ai.financial_context import format_inr
from app.ai.forecast_service import get_forecast_data
from app.ai.language_parser import today_ist
from app.ai.pattern_engine import DEFAULT_DISCRETIONARY_CATEGORIES, parse_discretionary_categories
from app.ai.prompts import detect_language, normalize_language
from app.ai.spending_analysis import analyze_spending
from app.utils.database import db
from app.models import (
    AIAlertPreference,
    Budget,
    Debt,
    DebtPayment,
    Expense,
    Income,
    MonthlyFinancialSummary,
    Reminder,
    SavingsGoal,
    SavingsTransaction,
    utcnow,
)
from app.services.planning import ZERO, add_months, q2
from app.services.reporting import build_report_csv, build_report_pdf

CALCULATION_VERSION = "10d.10-v1"
SUMMARY_FINGERPRINT_PREFIX = "monthly_summary"


def _money(value):
    return f"{q2(value):.2f}"


def _serialize_json(value):
    return json.dumps(value, default=str, sort_keys=True, ensure_ascii=False)


def _target_bounds(today, year=None, month=None):
    if year is None or month is None:
        prev = add_months(date(today.year, today.month, 1), -1)
        year, month = prev.year, prev.month
    if not (1 <= int(month) <= 12):
        raise ValueError("Month must be between 1 and 12.")
    year = int(year)
    month = int(month)
    start = date(year, month, 1)
    last = date(year, month, calendar.monthrange(year, month)[1])
    current = start.year == today.year and start.month == today.month
    end = min(last, today) if current else last
    return year, month, start, end, current


def _sum_expenses(user_id, start, end):
    rows = (
        Expense.query.filter(
            Expense.user_id == user_id,
            Expense.date >= start,
            Expense.date <= end,
        )
        .order_by(Expense.amount.desc(), Expense.id.asc())
        .all()
    )
    total = q2(sum((q2(row.amount) for row in rows), ZERO))
    return rows, total


def _comparison_bounds(start, end, today):
    prev_start = add_months(start, -1)
    last = calendar.monthrange(prev_start.year, prev_start.month)[1]
    if start.year == today.year and start.month == today.month:
        prev_end = date(prev_start.year, prev_start.month, min(today.day, last))
    else:
        prev_end = date(prev_start.year, prev_start.month, last)
    return prev_start, prev_end


def _received_income(user_id, start, end):
    total = (
        db.session.query(db.func.coalesce(db.func.sum(Income.amount), 0))
        .filter(
            Income.user_id == user_id,
            Income.income_date >= start,
            Income.income_date <= end,
            Income.income_status == "received",
        )
        .scalar()
    )
    return q2(total)


def _debt_paid(user_id, start, end):
    total = (
        db.session.query(db.func.coalesce(db.func.sum(DebtPayment.amount), 0))
        .filter(
            DebtPayment.user_id == user_id,
            DebtPayment.payment_date >= start,
            DebtPayment.payment_date <= end,
        )
        .scalar()
    )
    return q2(total)


def _savings_flows(user_id, start, end):
    rows = SavingsTransaction.query.filter(
        SavingsTransaction.user_id == user_id,
        SavingsTransaction.transaction_date >= start,
        SavingsTransaction.transaction_date <= end,
    ).all()
    contributions = q2(
        sum((q2(r.amount) for r in rows if r.transaction_type == "contribution"), ZERO)
    )
    withdrawals = q2(
        sum((q2(r.amount) for r in rows if r.transaction_type == "withdrawal"), ZERO)
    )
    return contributions, withdrawals


def _budget_summary(user_id, year, month):
    budgets = Budget.query.filter_by(user_id=user_id, year=year, month=month).all()
    if not budgets:
        return None
    overall = next((b for b in budgets if b.category == ""), None)
    category_count = sum(1 for b in budgets if b.category)
    if overall is not None:
        amount = q2(overall.amount)
    else:
        amount = q2(sum((q2(b.amount) for b in budgets if b.category), ZERO))
    if amount <= 0:
        return None
    return {"budget_amount": amount, "category_budget_count": category_count}


def _health_for_month(user_id, year, month, today, partial):
    from app.ai.financial_health import _compute_month, _discretionary_categories

    return _compute_month(
        user_id,
        year,
        month,
        today,
        limited=partial,
        discretionary_set=_discretionary_categories(user_id),
    )


def _verified_figures(payload):
    figures = []

    def walk(value):
        if isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)
        elif isinstance(value, str):
            for match in re.findall(r"₹[\d,]+\.\d{2}", value):
                if match not in figures:
                    figures.append(match)

    walk(payload)
    return figures


def _rewrite_with_local_ollama(deterministic_text, verified_figures, language="en"):
    """Optional local Ollama rewrite that must preserve every verified figure."""

    from app.ai.config import load_ai_config
    from app.ai.ollama_provider import OllamaProvider
    from app.ai.privacy import sanitize_model_output

    cfg = load_ai_config()
    if not cfg.enabled or cfg.provider != "ollama" or cfg.cloud_enabled:
        return None, "local_provider_unavailable"
    provider = OllamaProvider(
        base_url=cfg.ollama_base_url,
        model=cfg.model,
        timeout_seconds=min(cfg.timeout_seconds, 45),
        max_context=cfg.max_context,
        temperature=0.1,
        max_concurrency=cfg.max_concurrency,
        max_output_tokens=min(cfg.max_output_tokens, 512),
        think=False,
        keep_alive=cfg.keep_alive,
        num_threads=cfg.num_threads,
    )
    try:
        health = provider.check_health()
        if not health.get("ok"):
            return None, "local_provider_offline"
        language_instruction = {
            "ta": "Write in Tamil.",
            "tanglish": "Write in friendly Tanglish.",
            "en": "Write in clear English.",
        }.get(normalize_language(language, fallback="en"), "Write in clear English.")
        messages = [
            {
                "role": "system",
                "content": (
                    "You rewrite a verified monthly financial summary. "
                    + language_instruction
                    + " Preserve every currency figure exactly as given, do not add any new "
                    "numbers, do not guarantee returns, do not suggest borrowing or speculative "
                    "investments, and do not change any calculation. Keep it concise."
                ),
            },
            {
                "role": "user",
                "content": "Rewrite this summary without changing any number:\n\n"
                + deterministic_text,
            },
        ]
        rewritten = sanitize_model_output(
            provider.generate_response(messages), max_chars=4000
        )
        if not rewritten.strip():
            return None, "empty_rewrite"
        normalized = rewritten.replace("Rs.", "₹").replace("INR", "₹")
        missing = [figure for figure in verified_figures if figure not in normalized]
        if missing:
            return None, "rewrite_rejected_missing_or_changed_figures"
        return rewritten.strip(), None
    except Exception:
        return None, "local_provider_error"


def generate_monthly_summary(
    user_id,
    year=None,
    month=None,
    today=None,
    language="en",
    use_local_ai=False,
    persist=True,
    allow_rewrite=True,
    user_name="",
):
    today = today or today_ist()
    year, month, start, end, partial = _target_bounds(today, year, month)
    language = normalize_language(language, fallback="en")
    rows, expenses_total = _sum_expenses(user_id, start, end)
    income = _received_income(user_id, start, end)
    debt_paid = _debt_paid(user_id, start, end)
    contributions, withdrawals = _savings_flows(user_id, start, end)
    net_savings = q2(contributions - withdrawals)
    tracked_cash_flow = q2(income - expenses_total - debt_paid - net_savings)

    prev_start, prev_end = _comparison_bounds(start, end, today)
    prev_rows, prev_total = _sum_expenses(user_id, prev_start, prev_end)
    prev_income = _received_income(user_id, prev_start, prev_end)
    change = q2(expenses_total - prev_total)
    change_pct = (
        round(float(change / prev_total * 100), 2) if prev_total > 0 else None
    )

    spending = analyze_spending(
        user_id,
        preset="custom",
        start_date=start,
        end_date=end,
        today=today,
    )
    categories = spending.get("category_breakdown", [])
    top_category = categories[0] if categories else None
    budget = _budget_summary(user_id, year, month)
    if budget:
        budget["utilization_percent"] = (
            round(float(expenses_total / budget["budget_amount"] * 100), 2)
            if budget["budget_amount"] > 0
            else None
        )
        budget["remaining"] = _money(
            max(budget["budget_amount"] - expenses_total, ZERO)
        )
        budget["overspent"] = expenses_total > budget["budget_amount"]
    else:
        budget = {
            "budget_amount": None,
            "utilization_percent": None,
            "remaining": None,
            "overspent": False,
            "note": "No positive budget configured for this month.",
        }

    health = _health_for_month(user_id, year, month, today, partial)
    forecast = get_forecast_data(user_id, today=today)

    # Goals snapshot for goals active during the summary context.
    goals = SavingsGoal.query.filter(SavingsGoal.user_id == user_id).all()
    goal_items = []
    for goal in goals:
        tx_rows = SavingsTransaction.query.filter_by(user_id=user_id, goal_id=goal.id).all()
        saved_net = sum(
            (
                q2(tx.amount)
                if tx.transaction_type == "contribution"
                else -q2(tx.amount)
                for tx in tx_rows
            ),
            ZERO,
        )
        saved = q2(max(saved_net, ZERO))
        target = q2(goal.target_amount)
        goal_items.append(
            {
                "goal_id": goal.id,
                "goal_name": goal.goal_name,
                "saved": _money(saved),
                "target": _money(target),
                "completion_percent": round(
                    float(min(saved / target * Decimal("100"), Decimal("100"))), 2
                )
                if target > 0
                else 0.0,
                "status": goal.status,
            }
        )

    active_debts = Debt.query.filter_by(user_id=user_id, status="active").count()
    pending_reminders = Reminder.query.filter_by(
        user_id=user_id, status="pending"
    ).count()

    anomalies_for_period = []
    if partial:
        from app.ai.anomaly_engine import detect_anomalies

        anomalies_for_period = detect_anomalies(user_id, today=today)
        anomalies_for_period = [
            {
                "kind": item["kind"],
                "severity": item["severity"],
                "title": item["title"],
                "message": item["message"],
            }
            for item in anomalies_for_period[:5]
        ]

    period_label = start.strftime("%B %Y")
    deterministic_lines = [
        f"Monthly financial summary for {period_label}"
        + (" (month to date)." if partial else ".")
    ]
    deterministic_lines.append(
        f"- Expenses: {format_inr(expenses_total)} across {len(rows)} transaction(s)."
    )
    if prev_total > 0 or prev_rows:
        change_text = (
            f"up {format_inr(abs(change))} ({change_pct}%)"
            if change > 0 and change_pct is not None
            else f"down {format_inr(abs(change))} ({abs(change_pct) if change_pct is not None else 'n/a'}%)"
            if change < 0
            else "unchanged"
        )
        deterministic_lines.append(
            f"- Compared with {prev_start.strftime('%B %Y')} to {prev_end.isoformat()}: "
            f"{change_text}."
        )
    deterministic_lines.append(
        f"- Received income: {format_inr(income)}; debt payments: {format_inr(debt_paid)}."
    )
    deterministic_lines.append(
        f"- Savings contributions: {format_inr(contributions)}; withdrawals: "
        f"{format_inr(withdrawals)}; net savings contributions: {format_inr(net_savings)}."
    )
    deterministic_lines.append(
        f"- Tracked cash flow (income minus expenses, debt payments and net savings): "
        f"{format_inr(tracked_cash_flow)}."
    )
    if top_category:
        deterministic_lines.append(
            f"- Largest category: {top_category['category']} at "
            f"{format_inr(Decimal(top_category['amount']))} "
            f"({top_category['percent_of_total']:.1f}% of spending)."
        )
    if budget.get("budget_amount") is not None:
        deterministic_lines.append(
            f"- Budget: {format_inr(Decimal(str(budget['budget_amount'])))}; "
            f"utilization {budget['utilization_percent']:.1f}%"
            f"{'; over budget' if budget.get('overspent') else ''}."
        )
    else:
        deterministic_lines.append("- Budget: no positive budget configured for this month.")
    if health.get("score") is not None:
        deterministic_lines.append(
            f"- Internal financial health indicator: {health['score']} / 100 "
            f"({health['band']}), based on available components "
            f"({health['data_completeness_percent']:.0f}% data completeness)."
        )
    else:
        deterministic_lines.append(
            "- Internal financial health indicator: not enough essential data for a score."
        )
    deterministic_lines.append(
        f"- Forward outlook (as of {forecast['as_of_date']}): next month projected spending "
        f"{format_inr(Decimal(forecast['next_month']['predicted_total']))}; "
        f"reliability: {forecast['reliability']}."
    )
    if anomalies_for_period:
        deterministic_lines.append(
            f"- Anomalies detected this month: {len(anomalies_for_period)} "
            "(review on the insights page; not confirmed fraud)."
        )
    deterministic_lines.append(
        "- Estimates are based on recorded data and are not guarantees or official credit assessments."
    )
    deterministic_text = "\n".join(deterministic_lines)

    payload = {
        "user_id": user_id,
        "year": year,
        "month": month,
        "period": {
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "label": period_label,
            "partial": partial,
        },
        "expenses": {
            "total": _money(expenses_total),
            "transaction_count": len(rows),
            "largest_expenses": [
                {
                    "id": row.id,
                    "date": row.date.isoformat(),
                    "title": row.title,
                    "category": row.category,
                    "amount": _money(row.amount),
                }
                for row in rows[:5]
            ],
            "top_categories": categories[:5],
        },
        "comparison": {
            "previous_period_start": prev_start.isoformat(),
            "previous_period_end": prev_end.isoformat(),
            "previous_expenses": _money(prev_total),
            "change_amount": _money(change),
            "change_percent": change_pct,
            "previous_received_income": _money(prev_income),
        },
        "income": {"received": _money(income)},
        "debt": {
            "payments": _money(debt_paid),
            "active_debt_count": active_debts,
            "pending_reminder_count": pending_reminders,
        },
        "savings": {
            "contributions": _money(contributions),
            "withdrawals": _money(withdrawals),
            "net_contributions": _money(net_savings),
            "goals": goal_items,
        },
        "tracked_cash_flow": _money(tracked_cash_flow),
        "budget": {
            "budget_amount": _money(budget["budget_amount"])
            if budget.get("budget_amount") is not None
            else None,
            "utilization_percent": budget.get("utilization_percent"),
            "remaining": budget.get("remaining"),
            "overspent": bool(budget.get("overspent")),
            "note": budget.get("note", ""),
        },
        "financial_health": {
            "score": health.get("score"),
            "band": health.get("band"),
            "data_completeness_percent": health.get("data_completeness_percent"),
        },
        "forward_outlook": {
            "as_of_date": forecast["as_of_date"],
            "next_month": forecast["next_month"]["predicted_total"],
            "reliability": forecast["reliability"],
            "method_label": forecast["selected_method_label"],
        },
        "recurring_payments": spending.get("recurring_payments", [])[:5],
        "anomalies": anomalies_for_period,
        "explanation": (
            "All figures are computed deterministically from this user's recorded "
            "transactions, budgets, goals and debts for the selected calendar month."
        ),
        "language": language,
    }
    verified_figures = _verified_figures(
        {"narrative": deterministic_text, "payload": payload}
    )
    source = "deterministic"
    rewrite_error = None
    narrative = deterministic_text
    if use_local_ai and allow_rewrite:
        rewritten, rewrite_error = _rewrite_with_local_ollama(
            deterministic_text, verified_figures, language
        )
        if rewritten:
            narrative = rewritten
            source = "local_ollama"
        else:
            source = "deterministic_fallback"

    now = utcnow()
    row = MonthlyFinancialSummary.query.filter_by(
        user_id=user_id,
        year=year,
        month=month,
        calculation_version=CALCULATION_VERSION,
    ).first()
    if row is None:
        row = MonthlyFinancialSummary(
            user_id=user_id,
            year=year,
            month=month,
            calculation_version=CALCULATION_VERSION,
            generated_at=now,
        )
        db.session.add(row)
    row.summary_json = _serialize_json(payload)
    row.narrative_text = narrative
    row.source = source
    row.updated_at = now
    if persist:
        db.session.commit()
    result = {
        "year": year,
        "month": month,
        "label": period_label,
        "calculation_version": CALCULATION_VERSION,
        "generated_at": now.isoformat(),
        "narrative": narrative,
        "deterministic_narrative": deterministic_text,
        "source": source,
        "rewrite_error": rewrite_error,
        "verified_figures": verified_figures,
        "data": payload,
    }
    return result


def build_monthly_summary_report_data(summary, user_name=""):
    data = summary["data"]
    generated_at = date.today()
    sections = [
        {
            "title": "Summary",
            "headers": ["Item", "Value"],
            "rows": [
                ["Period", data["period"]["label"]],
                ["Expenses", Decimal(data["expenses"]["total"])],
                ["Received income", Decimal(data["income"]["received"])],
                ["Debt payments", Decimal(data["debt"]["payments"])],
                ["Savings contributions", Decimal(data["savings"]["contributions"])],
                ["Savings withdrawals", Decimal(data["savings"]["withdrawals"])],
                ["Net savings contributions", Decimal(data["savings"]["net_contributions"])],
                ["Tracked cash flow", Decimal(data["tracked_cash_flow"])],
                [
                    "Financial health score",
                    data["financial_health"]["score"]
                    if data["financial_health"]["score"] is not None
                    else "Insufficient data",
                ],
                ["Financial health band", data["financial_health"]["band"]],
                ["Next month projected spending", Decimal(data["forward_outlook"]["next_month"])],
                ["Forecast reliability", data["forward_outlook"]["reliability"]],
            ],
            "numeric_columns": [1],
        },
        {
            "title": "Top spending categories",
            "headers": ["Category", "Amount", "Share %"],
            "rows": [
                [
                    item["category"],
                    Decimal(item["amount"]),
                    item["percent_of_total"],
                ]
                for item in data["expenses"]["top_categories"]
            ],
            "numeric_columns": [1],
        },
        {
            "title": "Largest expenses",
            "headers": ["Date", "Title", "Category", "Amount"],
            "rows": [
                [item["date"], item["title"], item["category"], Decimal(item["amount"])]
                for item in data["expenses"]["largest_expenses"]
            ],
            "numeric_columns": [3],
        },
        {
            "title": "Savings goals",
            "headers": ["Goal", "Saved", "Target", "Completion %", "Status"],
            "rows": [
                [
                    item["goal_name"],
                    Decimal(item["saved"]),
                    Decimal(item["target"]),
                    item["completion_percent"],
                    item["status"],
                ]
                for item in data["savings"]["goals"]
            ],
            "numeric_columns": [1, 2],
        },
    ]
    return {
        "report_type": "monthly_summary",
        "title": f"Monthly Financial Summary - {summary['label']}",
        "user_name": user_name or "User",
        "period_label": data["period"]["label"],
        "start_date": date.fromisoformat(data["period"]["start_date"]),
        "end_date": date.fromisoformat(data["period"]["end_date"]),
        "category": None,
        "generated_at": summary.get("generated_at"),
        "generated_display": (
            summary.get("generated_at", "")[:16].replace("T", " ")
            if summary.get("generated_at")
            else generated_at.isoformat()
        ),
        "sections": sections,
        "summary": [
            ["Narrative source", summary.get("source", "deterministic")],
            ["Expenses", Decimal(data["expenses"]["total"])],
            ["Next month projection", Decimal(data["forward_outlook"]["next_month"])],
        ],
    }


def monthly_summary_csv(summary, user_name=""):
    return build_report_csv(build_monthly_summary_report_data(summary, user_name))


def monthly_summary_pdf(summary, user_name=""):
    return build_report_pdf(build_monthly_summary_report_data(summary, user_name))
