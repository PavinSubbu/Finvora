"""User-scoped financial context and deterministic answers for ASTRA.

Every number is computed from the authenticated user's own database rows with
Decimal arithmetic. Nothing here fabricates data, calls a language model, or
presents tracked cash flow as a bank balance.
"""

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import func

from app.ai.language_parser import date_range_for_preset, today_ist
from app.ai.prompts import normalize_language
from app.utils.database import db
from app.services.finance import budget_status as calc_budget_status
from app.models import (
    CATEGORIES,
    Budget,
    Debt,
    DebtPayment,
    Expense,
    Income,
    SavingsGoal,
    SavingsTransaction,
)
from app.services.planning import ZERO, debt_metrics, q2, savings_goal_metrics

TWO_PLACES = Decimal("0.01")


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def dec(value):
    if value is None:
        return ZERO
    if isinstance(value, Decimal):
        return q2(value)
    try:
        return q2(Decimal(str(value)))
    except Exception:
        return ZERO


def format_inr(value):
    """Format a Decimal/Number using Indian digit grouping and the ₹ symbol."""

    amount = dec(value)
    negative = amount < 0
    amount = abs(amount)
    whole, _, frac = f"{amount:.2f}".partition(".")
    if len(whole) > 3:
        last3 = whole[-3:]
        rest = whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        whole = ",".join(groups + [last3])
    sign = "-" if negative else ""
    return f"{sign}₹{whole}.{frac}"


def _money_str(value):
    return f"{dec(value):.2f}"


def _period_iso(period):
    return {
        **period,
        "start_date": period["start_date"].isoformat(),
        "end_date": period["end_date"].isoformat(),
    }


def _period_label(preset, start, end):
    if preset == "previous_month":
        return "last month"
    if preset == "current_month":
        return "this month"
    if preset == "last_week":
        return "last week"
    if preset == "previous_year":
        return "last year"
    if preset == "current_year":
        return "this year"
    if preset == "last_3_months":
        return "the last 3 months"
    if preset == "last_6_months":
        return "the last 6 months"
    return f"{start.isoformat()} to {end.isoformat()}"


def resolve_period(preset=None, today=None):
    today = today or today_ist()
    preset = preset or "current_month"
    if preset in {"current_month", "previous_month", "last_week", "previous_year", "current_year", "last_3_months", "last_6_months"}:
        start, end = date_range_for_preset(preset, today=today)
    else:
        preset = "current_month"
        start, end = date_range_for_preset(preset, today=today)
    days_considered = max(1, min(end, today).toordinal() - start.toordinal() + 1)
    return {
        "preset": preset,
        "start_date": start,
        "end_date": end,
        "days_considered": days_considered,
    }


# ---------------------------------------------------------------------------
# Individual metrics (all user-scoped)
# ---------------------------------------------------------------------------


def expense_summary(user_id, preset="current_month", category=None, today=None):
    period = resolve_period(preset, today=today)
    query = Expense.query.filter(
        Expense.user_id == user_id,
        Expense.date >= period["start_date"],
        Expense.date <= period["end_date"],
    )
    if category and category in CATEGORIES:
        query = query.filter(Expense.category == category)
    rows = query.all()
    total = q2(sum((dec(row.amount) for row in rows), ZERO))
    breakdown_map = defaultdict(lambda: {"amount": ZERO, "count": 0})
    for row in rows:
        key = row.category if row.category in CATEGORIES else "Others"
        breakdown_map[key]["amount"] += dec(row.amount)
        breakdown_map[key]["count"] += 1
    breakdown = []
    for cat in CATEGORIES:
        if cat not in breakdown_map:
            continue
        entry = breakdown_map[cat]
        pct = (
            (entry["amount"] / total * Decimal("100")).quantize(
                Decimal("0.1"), rounding=ROUND_HALF_UP
            )
            if total > 0
            else Decimal("0.0")
        )
        breakdown.append(
            {
                "category": cat,
                "amount": _money_str(entry["amount"]),
                "count": entry["count"],
                "percent": str(pct),
            }
        )
    breakdown.sort(key=lambda item: Decimal(item["amount"]), reverse=True)
    daily_average = (
        (total / Decimal(period["days_considered"])).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        if period["days_considered"] > 0
        else ZERO
    )
    return {
        **_period_iso(period),
        "category": category if category in CATEGORIES else None,
        "total": _money_str(total),
        "count": len(rows),
        "average": _money_str(
            (total / Decimal(len(rows))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            if rows
            else ZERO
        ),
        "daily_average": _money_str(daily_average),
        "breakdown": breakdown,
        "highest_category": breakdown[0]["category"] if breakdown else None,
    }


def income_summary(user_id, preset="current_month", today=None):
    period = resolve_period(preset, today=today)
    rows = (
        Income.query.filter(
            Income.user_id == user_id,
            Income.income_date >= period["start_date"],
            Income.income_date <= period["end_date"],
        )
        .all()
    )
    received = ZERO
    expected = ZERO
    received_count = 0
    expected_count = 0
    breakdown_map = defaultdict(lambda: ZERO)
    for row in rows:
        amount = dec(row.amount)
        if row.income_status == "expected":
            expected += amount
            expected_count += 1
        else:
            received += amount
            received_count += 1
            breakdown_map[row.category or "Other"] += amount
    breakdown = [
        {"category": category, "amount": _money_str(amount)}
        for category, amount in sorted(
            breakdown_map.items(), key=lambda item: item[1], reverse=True
        )
    ]
    return {
        **_period_iso(period),
        "received": _money_str(received),
        "expected": _money_str(expected),
        "received_count": received_count,
        "expected_count": expected_count,
        "count": len(rows),
        "breakdown": breakdown,
    }


def budget_status_data(user_id, today=None):
    today = today or today_ist()
    period = resolve_period("current_month", today=today)
    budgets = {
        row.category: row
        for row in Budget.query.filter_by(
            user_id=user_id, year=today.year, month=today.month
        ).all()
    }
    rows = (
        Expense.query.filter(
            Expense.user_id == user_id,
            Expense.date >= period["start_date"],
            Expense.date <= period["end_date"],
        ).all()
    )
    spending = {category: ZERO for category in CATEGORIES}
    for row in rows:
        cat = row.category if row.category in CATEGORIES else "Others"
        spending[cat] += dec(row.amount)
    total_spent = q2(sum(spending.values(), ZERO))
    overall_row = budgets.get("")
    overall = calc_budget_status(overall_row.amount if overall_row else None, total_spent)
    category_rows = []
    for category in CATEGORIES:
        row = budgets.get(category)
        if row is None:
            continue
        status = calc_budget_status(row.amount, spending[category])
        category_rows.append(
            {
                "category": category,
                "budget": _money_str(status["budget"]),
                "spent": _money_str(status["spent"]),
                "remaining": _money_str(status["remaining"] or ZERO),
                "utilization": str(status["utilization"]),
                "label": status["label"],
                "overspent": bool(status["overspent"]),
            }
        )
    overall_payload = {
        "has_budget": bool(overall["has_budget"]),
        "budget": _money_str(overall["budget"]),
        "spent": _money_str(overall["spent"]),
        "remaining": _money_str(overall["remaining"] or ZERO),
        "utilization": str(overall["utilization"]) if overall["utilization"] is not None else None,
        "label": overall["label"],
        "band": overall["band"],
        "overspent": bool(overall["overspent"]),
    }
    return {
        **_period_iso(period),
        "year": today.year,
        "month": today.month,
        "overall": overall_payload,
        "categories": category_rows,
        "category_spending": {
            category: _money_str(amount) for category, amount in spending.items()
        },
    }


def savings_status_data(user_id, today=None):
    today = today or today_ist()
    goals = (
        SavingsGoal.query.filter(SavingsGoal.user_id == user_id)
        .filter(SavingsGoal.status != "archived")
        .order_by(SavingsGoal.id.asc())
        .all()
    )
    transactions = SavingsTransaction.query.filter_by(user_id=user_id).all()
    by_goal = defaultdict(list)
    for tx in transactions:
        by_goal[tx.goal_id].append(tx)
    items = []
    total_saved = ZERO
    total_target = ZERO
    for goal in goals:
        metrics = savings_goal_metrics(goal, by_goal.get(goal.id, []), today=today)
        total_saved += metrics["saved"]
        total_target += metrics["target"]
        items.append(
            {
                "id": goal.id,
                "goal_name": goal.goal_name,
                "target": _money_str(metrics["target"]),
                "saved": _money_str(metrics["saved"]),
                "remaining": _money_str(metrics["remaining"]),
                "completion_pct": str(metrics["completion_pct"]),
                "status": metrics["status_label"],
                "target_date": goal.target_date.isoformat() if goal.target_date else None,
            }
        )
    return {
        "today": today.isoformat(),
        "goal_count": len(items),
        "total_saved": _money_str(total_saved),
        "total_target": _money_str(total_target),
        "goals": items,
    }


def debt_status_data(user_id, today=None):
    today = today or today_ist()
    debts = (
        Debt.query.filter_by(user_id=user_id, status="active")
        .order_by(Debt.due_date.asc(), Debt.id.asc())
        .all()
    )
    payments = DebtPayment.query.filter_by(user_id=user_id).all()
    by_debt = defaultdict(list)
    for payment in payments:
        by_debt[payment.debt_id].append(payment)
    items = []
    total_outstanding = ZERO
    total_emi = ZERO
    total_minimum = ZERO
    next_due = None
    for debt in debts:
        metrics = debt_metrics(debt, by_debt.get(debt.id, []), today=today)
        outstanding = metrics["outstanding"]
        if outstanding <= 0:
            continue
        is_revolving = debt.interest_method == "revolving" or debt.loan_type == "Credit Card"
        emi = ZERO if is_revolving else dec(debt.emi_amount)
        minimum = dec(debt.minimum_payment) if is_revolving else ZERO
        total_outstanding += outstanding
        total_emi += emi
        total_minimum += minimum
        payload = {
            "id": debt.id,
            "lender_name": debt.lender_name,
            "loan_type": debt.loan_type,
            "outstanding": _money_str(outstanding),
            "emi_amount": _money_str(emi),
            "minimum_payment": _money_str(minimum),
            "due_date": debt.due_date.isoformat() if debt.due_date else None,
            "interest_method": debt.interest_method,
            "overdue": bool(metrics["overdue"]),
            "remaining_installments": metrics["remaining_installments"],
            "principal_paid": _money_str(metrics["principal_paid"]),
            "interest_paid": _money_str(metrics["interest_paid"]),
        }
        items.append(payload)
        if next_due is None and debt.due_date is not None:
            next_due = payload
    return {
        "today": today.isoformat(),
        "active_count": len(items),
        "total_outstanding": _money_str(q2(total_outstanding)),
        "monthly_emi_total": _money_str(q2(total_emi)),
        "monthly_minimum_total": _money_str(q2(total_minimum)),
        "monthly_obligation_total": _money_str(q2(total_emi + total_minimum)),
        "next_due": next_due,
        "debts": items,
    }


def emi_details_data(user_id, today=None):
    debt_data = debt_status_data(user_id, today=today)
    rows = [
        row
        for row in debt_data["debts"]
        if Decimal(row["emi_amount"]) > 0 or Decimal(row["minimum_payment"]) > 0
    ]
    next_row = next(
        (row for row in rows if row["due_date"]),
        None,
    )
    return {
        "today": debt_data["today"],
        "count": len(rows),
        "total_emi": debt_data["monthly_emi_total"],
        "total_obligation": debt_data["monthly_obligation_total"],
        "next_due": next_row,
        "items": rows,
    }


def cash_flow_data(user_id, today=None, preset="current_month"):
    """Tracked cash flow for a period; a record-based figure, not a bank balance."""

    today = today or today_ist()
    period = resolve_period(preset or "current_month", today=today)
    start, end = period["start_date"], period["end_date"]
    income = income_summary(user_id, period["preset"], today=today)
    expenses = expense_summary(user_id, period["preset"], today=today)
    received = Decimal(income["received"])
    spent = Decimal(expenses["total"])
    interest_paid = q2(
        db.session.query(func.coalesce(func.sum(DebtPayment.interest_component), 0))
        .filter(
            DebtPayment.user_id == user_id,
            DebtPayment.payment_date >= start,
            DebtPayment.payment_date <= end,
        )
        .scalar()
        or 0
    )
    principal_paid = q2(
        db.session.query(func.coalesce(func.sum(DebtPayment.principal_component), 0))
        .filter(
            DebtPayment.user_id == user_id,
            DebtPayment.payment_date >= start,
            DebtPayment.payment_date <= end,
        )
        .scalar()
        or 0
    )
    savings_rows = SavingsTransaction.query.filter(
        SavingsTransaction.user_id == user_id,
        SavingsTransaction.transaction_date >= start,
        SavingsTransaction.transaction_date <= end,
    ).all()
    contributions = q2(
        sum(
            (dec(tx.amount) for tx in savings_rows if tx.transaction_type == "contribution"),
            ZERO,
        )
    )
    withdrawals = q2(
        sum(
            (dec(tx.amount) for tx in savings_rows if tx.transaction_type == "withdrawal"),
            ZERO,
        )
    )
    net_savings = q2(contributions - withdrawals)
    tracked = q2(received - spent - interest_paid - principal_paid - net_savings)
    return {
        **_period_iso(period),
        "received_income": _money_str(received),
        "expenses": _money_str(spent),
        "debt_principal_paid": _money_str(principal_paid),
        "debt_interest_paid": _money_str(interest_paid),
        "savings_contributions": _money_str(contributions),
        "savings_withdrawals": _money_str(withdrawals),
        "net_savings": _money_str(net_savings),
        "tracked_cash_flow": _money_str(tracked),
    }


def compare_months_data(user_id, today=None):
    today = today or today_ist()
    current = expense_summary(user_id, "current_month", today=today)
    previous = expense_summary(user_id, "previous_month", today=today)
    cur_total = Decimal(current["total"])
    prev_total = Decimal(previous["total"])
    change = q2(cur_total - prev_total)
    pct = None
    if prev_total > 0:
        pct = str(
            ((cur_total - prev_total) / prev_total * Decimal("100")).quantize(
                Decimal("0.1"), rounding=ROUND_HALF_UP
            )
        )
    cur_map = {row["category"]: Decimal(row["amount"]) for row in current["breakdown"]}
    prev_map = {row["category"]: Decimal(row["amount"]) for row in previous["breakdown"]}
    category_changes = []
    for category in CATEGORIES:
        cur_value = cur_map.get(category, ZERO)
        prev_value = prev_map.get(category, ZERO)
        if cur_value == ZERO and prev_value == ZERO:
            continue
        category_changes.append(
            {
                "category": category,
                "current": _money_str(cur_value),
                "previous": _money_str(prev_value),
                "change": _money_str(q2(cur_value - prev_value)),
            }
        )
    return {
        "today": today.isoformat(),
        "current": current,
        "previous": previous,
        "current_total": current["total"],
        "previous_total": previous["total"],
        "change": _money_str(change),
        "change_percent": pct,
        "direction": "up" if change > 0 else "down" if change < 0 else "flat",
        "category_changes": category_changes,
    }


def category_analysis_data(user_id, preset="current_month", category=None, today=None):
    preset = preset or "current_month"
    if category and category in CATEGORIES:
        summary = expense_summary(user_id, preset, category=category, today=today)
        return {
            **summary,
            "filtered_category": category,
            "breakdown": [
                {
                    "category": category,
                    "amount": summary["total"],
                    "count": summary["count"],
                    "percent": "100.0" if Decimal(summary["total"]) > 0 else "0.0",
                }
            ] if summary["count"] else [],
        }
    summary = expense_summary(user_id, preset, today=today)
    return {**summary, "filtered_category": None}


def list_transactions_data(user_id, limit=10):
    rows = []
    expenses = (
        Expense.query.filter_by(user_id=user_id)
        .order_by(Expense.date.desc(), Expense.id.desc())
        .limit(limit)
        .all()
    )
    incomes = (
        Income.query.filter_by(user_id=user_id)
        .order_by(Income.income_date.desc(), Income.id.desc())
        .limit(limit)
        .all()
    )
    for row in expenses:
        rows.append(
            {
                "type": "expense",
                "id": row.id,
                "title": row.title,
                "amount": _money_str(row.amount),
                "category": row.category,
                "date": row.date.isoformat(),
                "payment_method": row.payment_method or "",
            }
        )
    for row in incomes:
        rows.append(
            {
                "type": "income",
                "id": row.id,
                "title": row.title,
                "amount": _money_str(row.amount),
                "category": row.category,
                "date": row.income_date.isoformat(),
                "payment_method": row.payment_method or "",
                "status": row.income_status,
            }
        )
    rows.sort(key=lambda item: (item["date"], item["type"], item["id"]), reverse=True)
    return {"items": rows[:limit], "count": min(len(rows), limit), "limit": limit}


# ---------------------------------------------------------------------------
# Deterministic answer formatting per language
# ---------------------------------------------------------------------------


def _label_line(language, en, ta, tanglish):
    if language == "ta":
        return ta
    if language == "tanglish":
        return tanglish
    return en


def format_expense_answer(data, language="en"):
    period_word = _period_label(data["preset"], date.fromisoformat(data["start_date"]), date.fromisoformat(data["end_date"]))
    if language == "ta":
        head = f"{period_word} செலவு: {format_inr(data['total'])} ({data['count']} பரிவர்த்தனைகள்)."
        lines = [head, f"தினசரி சராசரி: {format_inr(data['daily_average'])}."]
        if data.get("category") and data["category"] not in CATEGORIES:
            pass
    elif language == "tanglish":
        head = f"{period_word} selavu: {format_inr(data['total'])} ({data['count']} transactions)."
        lines = [head, f"Daily average: {format_inr(data['daily_average'])}."]
    else:
        head = f"Your spending for {period_word}: {format_inr(data['total'])} across {data['count']} transaction(s)."
        lines = [head, f"Daily average: {format_inr(data['daily_average'])}."]
    if data["breakdown"]:
        if language == "ta":
            lines.append("வகை வாரியாக: " + ", ".join(f"{row['category']} {format_inr(row['amount'])}" for row in data["breakdown"]) + ".")
        elif language == "tanglish":
            lines.append("Category wise: " + ", ".join(f"{row['category']} {format_inr(row['amount'])}" for row in data["breakdown"]) + ".")
        else:
            lines.append("By category: " + ", ".join(f"{row['category']} {format_inr(row['amount'])}" for row in data["breakdown"]) + ".")
    if data.get("highest_category"):
        if language == "ta":
            lines.append(f"அதிக செலவு: {data['highest_category']}.")
        elif language == "tanglish":
            lines.append(f"Highest category: {data['highest_category']}.")
        else:
            lines.append(f"Highest category: {data['highest_category']}.")
    return "\n".join(lines)


def answer_for_intent(intent, details, user_id, language="en", today=None):
    """Build a deterministic answer and card for a financial read intent."""

    language = normalize_language(language, fallback="en")
    today = today or today_ist()
    if intent in {
        "GET_EXPENSE_FORECAST",
        "GET_SPENDING_PATTERNS",
        "GET_SPENDING_ANOMALIES",
        "GET_FINANCIAL_HEALTH",
        "GET_SAVINGS_INTELLIGENCE",
        "GET_DEBT_REPAYMENT_INTELLIGENCE",
        "GET_ALERTS",
        "GET_MONTHLY_SUMMARY",
    }:
        from app.ai.intelligence_answers import answer_for_intelligence_intent

        return answer_for_intelligence_intent(
            intent, details or {}, user_id, language=language, today=today
        )
    preset = (details or {}).get("date_preset") or "current_month"
    category = (details or {}).get("category")

    if intent == "GET_EXPENSE_SUMMARY":
        data = expense_summary(user_id, preset, category=category, today=today)
        answer = format_expense_answer(data, language)
        card_type = "summary"
    elif intent == "GET_INCOME_SUMMARY":
        data = income_summary(user_id, preset, today=today)
        if language == "ta":
            answer = (
                f"{_period_label(preset, date.fromisoformat(data['start_date']), date.fromisoformat(data['end_date']))} "
                f"வருமானம்: பெறப்பட்டது {format_inr(data['received'])} ({data['received_count']}), "
                f"எதிர்பார்க்கப்படுவது {format_inr(data['expected'])} ({data['expected_count']})."
            )
        elif language == "tanglish":
            answer = (
                f"{_period_label(preset, date.fromisoformat(data['start_date']), date.fromisoformat(data['end_date']))} "
                f"income: received {format_inr(data['received'])} ({data['received_count']}), "
                f"expected {format_inr(data['expected'])} ({data['expected_count']})."
            )
        else:
            answer = (
                f"Income for {_period_label(preset, date.fromisoformat(data['start_date']), date.fromisoformat(data['end_date']))}: "
                f"received {format_inr(data['received'])} ({data['received_count']} entries), "
                f"expected {format_inr(data['expected'])} ({data['expected_count']} entries)."
            )
        if data["breakdown"]:
            answer += "\n" + ("Sources: " if language == "en" else "மூலங்கள்: " if language == "ta" else "Sources: ") + ", ".join(
                f"{row['category']} {format_inr(row['amount'])}" for row in data["breakdown"]
            ) + "."
        card_type = "summary"
    elif intent == "GET_BUDGET_STATUS":
        data = budget_status_data(user_id, today=today)
        overall = data["overall"]
        if not overall["has_budget"]:
            answer = _label_line(
                language,
                "No monthly budget is configured yet. Set one on the Budget page to track your limit.",
                "இந்த மாதத்திற்கு பட்ஜெட் அமைக்கப்படவில்லை. பட்ஜெட் பக்கத்தில் அமைக்கவும்.",
                "Indha month ku budget set pannala. Budget page la set pannunga.",
            )
        else:
            if language == "ta":
                answer = (
                    f"பட்ஜெட்: {format_inr(overall['budget'])}, செலவு {format_inr(overall['spent'])}, "
                    f"மீதம் {format_inr(overall['remaining'])} ({overall['utilization']}% பயன்படுத்தப்பட்டது — {overall['label']})."
                )
            elif language == "tanglish":
                answer = (
                    f"Budget: {format_inr(overall['budget'])}, spent {format_inr(overall['spent'])}, "
                    f"remaining {format_inr(overall['remaining'])} ({overall['utilization']}% used — {overall['label']})."
                )
            else:
                answer = (
                    f"Monthly budget: {format_inr(overall['budget'])}. Spent: {format_inr(overall['spent'])}. "
                    f"Remaining: {format_inr(overall['remaining'])} ({overall['utilization']}% used — {overall['label']})."
                )
            if data["categories"]:
                rows = [row for row in data["categories"] if row["overspent"] or Decimal(row["utilization"] or "0") >= 70]
                if rows:
                    answer += "\n" + "; ".join(
                        f"{row['category']}: {format_inr(row['spent'])}/{format_inr(row['budget'])} ({row['utilization']}%)"
                        for row in rows
                    )
        card_type = "budget"
    elif intent == "GET_SAVINGS_STATUS":
        data = savings_status_data(user_id, today=today)
        if not data["goals"]:
            answer = _label_line(
                language,
                "You have no active savings goals yet.",
                "இப்போது சேமிப்பு இலக்குகள் எதுவும் இல்லை.",
                "Ippo active savings goals onnum illa.",
            )
        else:
            header = _label_line(
                language,
                f"Savings: {format_inr(data['total_saved'])} saved across {data['goal_count']} goal(s).",
                f"சேமிப்பு: {data['goal_count']} இலக்குகளில் {format_inr(data['total_saved'])} சேமிக்கப்பட்டுள்ளது.",
                f"Savings: {data['goal_count']} goal(s) la {format_inr(data['total_saved'])} save pannirukkeenga.",
            )
            lines = [header]
            for goal in data["goals"]:
                lines.append(
                    f"- {goal['goal_name']}: {format_inr(goal['saved'])} / {format_inr(goal['target'])} ({goal['completion_pct']}%)"
                )
            answer = "\n".join(lines)
        card_type = "savings"
    elif intent == "GET_DEBT_STATUS":
        data = debt_status_data(user_id, today=today)
        if not data["debts"]:
            answer = _label_line(
                language,
                "You have no active outstanding debts.",
                "தற்போது செயலில் உள்ள கடன்கள் எதுவும் இல்லை.",
                "Ippo active outstanding debt onnum illa.",
            )
        else:
            head = _label_line(
                language,
                f"Outstanding debt: {format_inr(data['total_outstanding'])} across {data['active_count']} active debts.",
                f"நிலுவை கடன்: {data['active_count']} கடன்களில் {format_inr(data['total_outstanding'])}.",
                f"Outstanding debt: {data['active_count']} active debt(s) la {format_inr(data['total_outstanding'])}.",
            )
            lines = [head]
            for row in data["debts"]:
                if Decimal(row["emi_amount"]) > 0:
                    pay = _label_line(language, f"EMI {format_inr(row['emi_amount'])}", f"EMI {format_inr(row['emi_amount'])}", f"EMI {format_inr(row['emi_amount'])}")
                else:
                    pay = _label_line(language, f"min {format_inr(row['minimum_payment'])}", f"குறைந்தபட்சம் {format_inr(row['minimum_payment'])}", f"min {format_inr(row['minimum_payment'])}")
                due = f", due {row['due_date']}" if row["due_date"] else ""
                lines.append(f"- {row['lender_name']} ({row['loan_type']}): {format_inr(row['outstanding'])}, {pay}{due}")
            answer = "\n".join(lines)
        card_type = "debt"
    elif intent == "GET_EMI_DETAILS":
        data = emi_details_data(user_id, today=today)
        next_only = bool((details or {}).get("next_only"))
        if not data["items"]:
            answer = _label_line(
                language,
                "There are no upcoming EMI obligations.",
                "வரவிருக்கும் EMI விவரங்கள் எதுவும் இல்லை.",
                "Upcoming EMI onnum illa.",
            )
        elif next_only and data["next_due"]:
            row = data["next_due"]
            amount = Decimal(row["emi_amount"]) if Decimal(row["emi_amount"]) > 0 else Decimal(row["minimum_payment"])
            answer = _label_line(
                language,
                f"Next payment: {row['lender_name']} — {format_inr(amount)} due on {row['due_date']}.",
                f"அடுத்த கட்டணம்: {row['lender_name']} — {format_inr(amount)}, தேதி {row['due_date']}.",
                f"Next payment: {row['lender_name']} — {format_inr(amount)}, due {row['due_date']}.",
            )
        else:
            head = _label_line(
                language,
                f"Monthly EMI total: {format_inr(data['total_emi'])}; total obligation {format_inr(data['total_obligation'])}.",
                f"மாத EMI மொத்தம்: {format_inr(data['total_emi'])}; மொத்த கட்டணம் {format_inr(data['total_obligation'])}.",
                f"Monthly EMI total: {format_inr(data['total_emi'])}; total obligation {format_inr(data['total_obligation'])}.",
            )
            lines = [head]
            for row in data["items"]:
                amount = Decimal(row["emi_amount"]) if Decimal(row["emi_amount"]) > 0 else Decimal(row["minimum_payment"])
                lines.append(f"- {row['lender_name']}: {format_inr(amount)} due {row['due_date']}")
            answer = "\n".join(lines)
        card_type = "emi"
    elif intent == "GET_CASH_FLOW":
        period_preset = (details or {}).get("date_preset") or "current_month"
        data = cash_flow_data(user_id, today=today, preset=period_preset)
        period_word_en = _period_label(
            period_preset,
            date.fromisoformat(data["start_date"]),
            date.fromisoformat(data["end_date"]),
        )
        if language == "ta":
            answer = (
                f"{period_word_en} கண்காணிக்கப்பட்ட பணப்புழக்கம்: {format_inr(data['tracked_cash_flow'])}. "
                f"வருமானம் {format_inr(data['received_income'])}, செலவு {format_inr(data['expenses'])}, "
                f"கடன் அசல் {format_inr(data['debt_principal_paid'])}, நிகர சேமிப்பு {format_inr(data['net_savings'])}. "
                "இது உங்கள் பதிவுகளின் அடிப்படையிலானது; வங்கி இருப்பு அல்ல."
            )
        elif language == "tanglish":
            answer = (
                f"{period_word_en} tracked cash flow: {format_inr(data['tracked_cash_flow'])}. "
                f"Income {format_inr(data['received_income'])}, expenses {format_inr(data['expenses'])}, "
                f"debt principal {format_inr(data['debt_principal_paid'])}, net savings {format_inr(data['net_savings'])}. "
                "Idhu unga records base pannina figure; bank balance illa."
            )
        else:
            answer = (
                f"Tracked cash flow {period_word_en}: {format_inr(data['tracked_cash_flow'])}. "
                f"Received income {format_inr(data['received_income'])}, expenses {format_inr(data['expenses'])}, "
                f"debt principal {format_inr(data['debt_principal_paid'])}, net savings {format_inr(data['net_savings'])}. "
                "This is based on your tracked records and is not a bank balance."
            )
        card_type = "cashflow"
    elif intent == "COMPARE_MONTHS":
        data = compare_months_data(user_id, today=today)
        pct = f"{data['change_percent']}%" if data["change_percent"] is not None else "n/a"
        if data["direction"] == "up":
            diff_word = _label_line(language, "higher", "அதிகம்", "adigam")
        elif data["direction"] == "down":
            diff_word = _label_line(language, "lower", "குறைவு", "kuraivu")
        else:
            diff_word = _label_line(language, "unchanged", "மாற்றமில்லை", "same")
        if language == "ta":
            answer = (
                f"இந்த மாத செலவு {format_inr(data['current_total'])}, கடந்த மாதம் {format_inr(data['previous_total'])}. "
                f"வித்தியாசம் {format_inr(data['change'])} ({pct}) — {diff_word}."
            )
        elif language == "tanglish":
            answer = (
                f"Indha month selavu {format_inr(data['current_total'])}, last month {format_inr(data['previous_total'])}. "
                f"Difference {format_inr(data['change'])} ({pct}) — {diff_word}."
            )
        else:
            answer = (
                f"This month you spent {format_inr(data['current_total'])} vs {format_inr(data['previous_total'])} last month. "
                f"Difference: {format_inr(data['change'])} ({pct}) — {diff_word}."
            )
        if data["category_changes"]:
            answer += "\n" + "; ".join(
                f"{row['category']}: {format_inr(row['current'])} vs {format_inr(row['previous'])}"
                for row in data["category_changes"]
            )
        card_type = "comparison"
    elif intent == "CATEGORY_ANALYSIS":
        data = category_analysis_data(user_id, preset, category=category, today=today)
        if data["count"] == 0:
            answer = _label_line(
                language,
                "No expenses found for that period/category.",
                "அந்த காலத்தில்/வகையில் செலவுகள் இல்லை.",
                "Andha period/category la expenses onnum illa.",
            )
        elif data.get("filtered_category"):
            answer = _label_line(
                language,
                f"{data['filtered_category']} spending: {format_inr(data['total'])} across {data['count']} transaction(s).",
                f"{data['filtered_category']} செலவு: {data['count']} பரிவர்த்தனைகளில் {format_inr(data['total'])}.",
                f"{data['filtered_category']} selavu: {data['count']} transaction(s) la {format_inr(data['total'])}.",
            )
        else:
            top = data["breakdown"][0]
            head = _label_line(
                language,
                f"Highest spending category is {top['category']} at {format_inr(top['amount'])} ({top['percent']}%).",
                f"அதிக செலவு வகை {top['category']}: {format_inr(top['amount'])} ({top['percent']}%).",
                f"Highest spending category {top['category']}: {format_inr(top['amount'])} ({top['percent']}%).",
            )
            lines = [head]
            for row in data["breakdown"]:
                lines.append(f"- {row['category']}: {format_inr(row['amount'])} ({row['percent']}%, {row['count']})")
            answer = "\n".join(lines)
        card_type = "category"
    elif intent == "LIST_TRANSACTIONS":
        limit = int((details or {}).get("limit") or 10)
        data = list_transactions_data(user_id, limit=limit)
        if not data["items"]:
            answer = _label_line(
                language,
                "No transactions found yet.",
                "இன்னும் பரிவர்த்தனைகள் இல்லை.",
                "Innum transactions onnum illa.",
            )
        else:
            head = _label_line(
                language,
                f"Your last {data['count']} transaction(s):",
                f"உங்கள் கடைசி {data['count']} பரிவர்த்தனைகள்:",
                f"Unga last {data['count']} transaction(s):",
            )
            lines = [head]
            for row in data["items"]:
                sign = "-" if row["type"] == "expense" else "+"
                lines.append(
                    f"- {row['date']} · {row['title']} · {sign}{format_inr(row['amount'])} · {row['category']}"
                )
            answer = "\n".join(lines)
        card_type = "transactions"
    else:
        data = {}
        answer = _label_line(
            language,
            "I could not prepare that financial summary.",
            "அந்த நிதிச் சுருக்கத்தை தயார் செய்ய முடியவில்லை.",
            "Andha financial summary prepare panna mudiyala.",
        )
        card_type = "summary"

    card = {
        "type": card_type,
        "intent": intent,
        "language": language,
        "data": data,
        "title": _card_title(card_type, language),
    }
    return {"answer": answer, "card": card, "data": data, "intent": intent}


def _card_title(card_type, language):
    titles = {
        "summary": ("Financial summary", "நிதிச் சுருக்கம்", "Financial summary"),
        "budget": ("Budget status", "பட்ஜெட் நிலை", "Budget status"),
        "savings": ("Savings goals", "சேமிப்பு இலக்குகள்", "Savings goals"),
        "debt": ("Outstanding debts", "நிலுவை கடன்கள்", "Outstanding debts"),
        "emi": ("EMI details", "EMI விவரங்கள்", "EMI details"),
        "cashflow": ("Tracked cash flow", "கண்காணிக்கப்பட்ட பணப்புழக்கம்", "Tracked cash flow"),
        "comparison": ("Monthly comparison", "மாத ஒப்பீடு", "Monthly comparison"),
        "category": ("Category analysis", "வகை பகுப்பாய்வு", "Category analysis"),
        "transactions": ("Recent transactions", "சமீபத்திய பரிவர்த்தனைகள்", "Recent transactions"),
    }
    en, ta, tanglish = titles.get(card_type, titles["summary"])
    if language == "ta":
        return ta
    if language == "tanglish":
        return tanglish
    return en
