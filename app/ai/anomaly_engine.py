"""Lightweight statistical anomaly detection with persisted user decisions."""

import hashlib
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from statistics import median

from app.ai.financial_context import format_inr
from app.ai.language_parser import today_ist
from app.ai.pattern_engine import detect_recurring_patterns, normalize_title
from app.utils.database import db
from app.models import AIAnomalyDecision, Expense, utcnow
from app.services.planning import ZERO, q2

SEVERITIES = ("Information", "Low", "Medium", "High")
SEVERITY_RANK = {label: index for index, label in enumerate(SEVERITIES)}
MIN_CATEGORY_SAMPLE = 5
DUPLICATE_WINDOW_DAYS = 3


def _money(value):
    return f"{q2(value):.2f}"


def _fingerprint(user_id, kind, key):
    raw = f"10d3|{user_id}|{kind}|{key}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


def _severity_from_ratio(ratio):
    if ratio is None:
        return "Low"
    if ratio >= 2.5:
        return "High"
    if ratio >= 1.8:
        return "Medium"
    if ratio >= 1.25:
        return "Low"
    return "Information"


def _load_rows(user_id, end_date):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    if snap is not None:
        return [
            {
                "id": r["id"],
                "date": r["date"],
                "amount": r["amount"],
                "category": r["category"],
                "title": r["title"],
                "description": r["description"],
            }
            for r in snap.expenses
            if r["date"] <= end_date
        ]
    rows = (
        Expense.query.filter(
            Expense.user_id == user_id,
            Expense.date <= end_date,
        )
        .order_by(Expense.date.asc(), Expense.id.asc())
        .all()
    )
    return [
        {
            "id": row.id,
            "date": row.date,
            "amount": q2(row.amount),
            "category": row.category or "Others",
            "title": row.title or "",
            "description": row.description or "",
        }
        for row in rows
    ]


def _quartiles(values):
    """Compute (Q1, Q3) using exact Decimal arithmetic without float drift."""
    ordered = sorted(q2(v) for v in values)
    if not ordered:
        return None, None
    n = len(ordered)
    if n == 1:
        return ordered[0], ordered[0]
    mid = n // 2
    if n % 2 == 0:
        lower = ordered[:mid]
        upper = ordered[mid:]
    else:
        lower = ordered[: mid + 1]
        upper = ordered[mid:]
    return q2(median(lower)), q2(median(upper))


def _large_expense_candidate(row, prior_rows):
    prior_same_category = [
        item for item in prior_rows if item["category"] == row["category"]
    ]
    if len(prior_same_category) < MIN_CATEGORY_SAMPLE:
        return None
    amounts = [q2(item["amount"]) for item in prior_same_category]
    med = q2(median(amounts))
    if med <= 0:
        return None
    mad = q2(median([abs(amount - med) for amount in amounts]))
    method = "median_mad"
    threshold = ZERO
    if mad > 0:
        robust_sigma = mad * Decimal("1.4826")
        threshold = q2(med + Decimal("3.5") * robust_sigma)
    else:
        q1, q3 = _quartiles(amounts)
        iqr = q2(q3 - q1) if q1 is not None and q3 is not None else ZERO
        if q3 is not None and iqr > 0:
            method = "median_iqr"
            threshold = q2(q3 + Decimal("1.5") * iqr)
        else:
            method = "median_zero_variance_fallback"
            threshold = q2(med * Decimal("1.75"))
    if row["amount"] <= threshold:
        return None
    ratio = float(row["amount"] / med)
    severity = _severity_from_ratio(ratio)
    return {
        "fingerprint": _fingerprint(
            row["user_id"], "large_expense", f"{row['id']}"
        ),
        "kind": "large_expense",
        "title": f"Unusually large {row['category'].lower()} expense",
        "message": (
            f"{format_inr(row['amount'])} for '{row['title']}' on "
            f"{row['date'].isoformat()} is above the prior {row['category']} "
            f"median of {format_inr(med)} (sample {len(prior_same_category)})."
        ),
        "expense_id": row["id"],
        "severity": severity,
        "explanation": (
            f"Compared only with earlier transactions in category {row['category']}. "
            f"Method: {method}; median={_money(med)}; MAD={_money(mad)}; "
            f"threshold={_money(threshold)}; amount/median={ratio:.2f}."
        ),
        "evidence": {
            "method": method,
            "median": _money(med),
            "mad": _money(mad),
            "threshold": _money(threshold),
            "sample_size": len(prior_same_category),
            "amount": _money(row["amount"]),
            "ratio_to_median": round(ratio, 2),
        },
        "transaction": {
            "id": row["id"],
            "date": row["date"].isoformat(),
            "title": row["title"],
            "amount": _money(row["amount"]),
            "category": row["category"],
        },
    }


def _duplicate_candidate(row, prior_rows):
    row_key = normalize_title(row["title"])
    if not row_key:
        return None
    for prior in reversed(prior_rows):
        if prior["date"] > row["date"]:
            continue
        if (row["date"] - prior["date"]).days > DUPLICATE_WINDOW_DAYS:
            break
        if normalize_title(prior["title"]) != row_key:
            continue
        if prior["category"] != row["category"]:
            continue
        diff = abs(prior["amount"] - row["amount"])
        tolerance = max(Decimal("1.00"), prior["amount"] * Decimal("0.01"))
        if diff <= tolerance:
            return {
                "fingerprint": _fingerprint(
                    row["user_id"], "possible_duplicate", f"{prior['id']}-{row['id']}"
                ),
                "kind": "possible_duplicate",
                "title": "Possible duplicate expense",
                "message": (
                    f"'{row['title']}' of {format_inr(row['amount'])} on "
                    f"{row['date'].isoformat()} matches an earlier transaction from "
                    f"{prior['date'].isoformat()}."
                ),
                "expense_id": row["id"],
                "severity": "Medium",
                "explanation": (
                    f"Same normalized description, category {row['category']}, and "
                    f"amount difference within {format_inr(tolerance)} within "
                    f"{DUPLICATE_WINDOW_DAYS} days of an earlier transaction. "
                    "This is a possible duplicate, not confirmed fraud."
                ),
                "evidence": {
                    "earlier_expense_id": prior["id"],
                    "earlier_date": prior["date"].isoformat(),
                    "earlier_amount": _money(prior["amount"]),
                    "current_amount": _money(row["amount"]),
                    "amount_difference": _money(diff),
                    "days_apart": (row["date"] - prior["date"]).days,
                },
                "transaction": {
                    "id": row["id"],
                    "date": row["date"].isoformat(),
                    "title": row["title"],
                    "amount": _money(row["amount"]),
                    "category": row["category"],
                },
            }
    return None


def _category_increase_candidates(user_id, rows, month_start, today, prev_start, prev_end):
    current = defaultdict(lambda: ZERO)
    previous = defaultdict(lambda: ZERO)
    latest_by_category = {}
    for row in rows:
        if month_start <= row["date"] <= today:
            current[row["category"]] += row["amount"]
            latest_by_category[row["category"]] = row
        elif prev_start <= row["date"] <= prev_end:
            previous[row["category"]] += row["amount"]
    candidates = []
    for category, curr_total in current.items():
        prev_total = previous.get(category, ZERO)
        if prev_total <= 0:
            continue
        delta = q2(curr_total - prev_total)
        pct = float(delta / prev_total * 100)
        if delta <= Decimal("500.00") or pct < 50.0:
            continue
        ratio = float(curr_total / prev_total)
        severity = "High" if pct >= 150 else "Medium" if pct >= 100 else "Low"
        row = latest_by_category.get(category)
        candidates.append(
            {
                "fingerprint": _fingerprint(
                    user_id,
                    "category_increase",
                    f"{month_start.isoformat()}-{category}",
                ),
                "kind": "category_increase",
                "title": f"{category} spending increased unusually",
                "message": (
                    f"{category} spending is {format_inr(curr_total)} this month up to "
                    f"{today.isoformat()}, up {format_inr(delta)} ({pct:.1f}%) from "
                    f"{format_inr(prev_total)} in the equivalent prior period."
                ),
                "expense_id": row["id"] if row else None,
                "severity": severity,
                "explanation": (
                    f"Current window {month_start.isoformat()} to {today.isoformat()} vs "
                    f"prior equivalent {prev_start.isoformat()} to {prev_end.isoformat()}; "
                    f"increase threshold: > ₹500 and > 50%; ratio={ratio:.2f}."
                ),
                "evidence": {
                    "category": category,
                    "current_total": _money(curr_total),
                    "previous_total": _money(prev_total),
                    "change_amount": _money(delta),
                    "change_percent": round(pct, 2),
                    "current_window": [month_start.isoformat(), today.isoformat()],
                    "previous_window": [prev_start.isoformat(), prev_end.isoformat()],
                },
                "transaction": None,
            }
        )
    return candidates


def _frequency_candidate(user_id, rows, month_start, today, prev_start, prev_end):
    current_count = sum(1 for row in rows if month_start <= row["date"] <= today)
    previous_count = sum(1 for row in rows if prev_start <= row["date"] <= prev_end)
    if previous_count < 3:
        return None
    if current_count < max(3, int(previous_count * 1.75)):
        return None
    ratio = current_count / previous_count
    return {
        "fingerprint": _fingerprint(
            user_id, "spending_frequency", month_start.isoformat()
        ),
        "kind": "spending_frequency_increase",
        "title": "Spending frequency increased",
        "message": (
            f"You recorded {current_count} expenses this month to date versus "
            f"{previous_count} in the equivalent prior period."
        ),
        "expense_id": None,
        "severity": "Low" if ratio < 2.2 else "Medium",
        "explanation": (
            f"Minimum prior sample (3) met; current count is {ratio:.2f}x prior count; "
            f"current window {month_start.isoformat()} to {today.isoformat()}, "
            f"prior {prev_start.isoformat()} to {prev_end.isoformat()}."
        ),
        "evidence": {
            "current_count": current_count,
            "previous_count": previous_count,
            "ratio": round(ratio, 2),
            "current_window": [month_start.isoformat(), today.isoformat()],
            "previous_window": [prev_start.isoformat(), prev_end.isoformat()],
        },
        "transaction": None,
    }


def _recurring_price_candidates(user_id, rows, month_start, today):
    import calendar

    history = [row for row in rows if row["date"] <= today]
    patterns = detect_recurring_patterns(history)
    candidates = []
    by_key_latest = {}
    for row in history:
        if row["date"] >= month_start:
            by_key_latest[normalize_title(row["title"])] = row
    for pattern in patterns:
        if not pattern["price_increase"]:
            continue
        latest_row = by_key_latest.get(pattern["key"])
        if latest_row is None:
            continue
        pct = float(pattern["price_change"] / pattern["median_amount"] * 100)
        severity = "Medium" if pct >= 25 else "Low"
        candidates.append(
            {
                "fingerprint": _fingerprint(
                    user_id,
                    "subscription_price_increase",
                    f"{pattern['key']}-{latest_row['date'].isoformat()}",
                ),
                "kind": "subscription_price_increase",
                "title": "Recurring payment amount increased",
                "message": (
                    f"'{pattern['title']}' latest charge {format_inr(pattern['latest_amount'])} "
                    f"is {format_inr(pattern['price_change'])} above its median of "
                    f"{format_inr(pattern['median_amount'])}."
                ),
                "expense_id": latest_row["id"],
                "severity": severity,
                "explanation": (
                    f"Recurring pattern detected across {pattern['occurrences']} occurrences; "
                    f"latest vs median change {pct:.1f}% (threshold >10%)."
                ),
                "evidence": {
                    "median_amount": _money(pattern["median_amount"]),
                    "latest_amount": _money(pattern["latest_amount"]),
                    "price_change": _money(pattern["price_change"]),
                    "change_percent": round(pct, 2),
                    "occurrences": pattern["occurrences"],
                },
                "transaction": {
                    "id": latest_row["id"],
                    "date": latest_row["date"].isoformat(),
                    "title": latest_row["title"],
                    "amount": _money(latest_row["amount"]),
                    "category": latest_row["category"],
                },
            }
        )
    return candidates


def _decision_map(user_id):
    from app.ai.request_snapshot import get_request_snapshot

    snap = get_request_snapshot(user_id)
    if snap is not None:
        return snap.anomaly_decisions
    rows = AIAnomalyDecision.query.filter_by(user_id=user_id).all()
    return {row.alert_fingerprint: row for row in rows}


def detect_anomalies(user_id, today=None, include_decided=False):
    """Detect anomalies using only prior data for each transaction."""

    import calendar

    today = today or today_ist()
    month_start = date(today.year, today.month, 1)
    prev_start = date(
        (month_start - timedelta(days=1)).year,
        (month_start - timedelta(days=1)).month,
        1,
    )
    prev_last_day = calendar.monthrange(prev_start.year, prev_start.month)[1]
    prev_end = date(
        prev_start.year,
        prev_start.month,
        min(today.day, prev_last_day),
    )

    rows = _load_rows(user_id, today)
    decisions = _decision_map(user_id)
    candidates = []
    seen_fingerprints = set()
    for index, row in enumerate(rows):
        if not (month_start <= row["date"] <= today):
            continue
        prior_rows = [item for item in rows[:index] if item["date"] < row["date"] or (
            item["date"] == row["date"] and item["id"] < row["id"]
        )]
        row_with_user = dict(row)
        row_with_user["user_id"] = user_id
        for builder in (_large_expense_candidate, _duplicate_candidate):
            candidate = builder(row_with_user, prior_rows)
            if candidate and candidate["fingerprint"] not in seen_fingerprints:
                seen_fingerprints.add(candidate["fingerprint"])
                candidates.append(candidate)
    for candidate in _category_increase_candidates(
        user_id, rows, month_start, today, prev_start, prev_end
    ):
        if candidate["fingerprint"] not in seen_fingerprints:
            seen_fingerprints.add(candidate["fingerprint"])
            candidates.append(candidate)
    freq = _frequency_candidate(
        user_id, rows, month_start, today, prev_start, prev_end
    )
    if freq and freq["fingerprint"] not in seen_fingerprints:
        seen_fingerprints.add(freq["fingerprint"])
        candidates.append(freq)
    for candidate in _recurring_price_candidates(
        user_id, rows, month_start, today
    ):
        if candidate["fingerprint"] not in seen_fingerprints:
            seen_fingerprints.add(candidate["fingerprint"])
            candidates.append(candidate)

    output = []
    for candidate in candidates:
        decision = decisions.get(candidate["fingerprint"])
        status = decision.decision if decision else "open"
        candidate["decision"] = status
        candidate["decision_note"] = decision.note if decision else ""
        candidate["decided_at"] = (
            decision.updated_at.isoformat() if decision and decision.updated_at else None
        )
        if not include_decided and status in {"expected", "dismissed"}:
            continue
        output.append(candidate)
    output.sort(
        key=lambda item: (
            -SEVERITY_RANK.get(item["severity"], 0),
            item.get("transaction", {}).get("date", "") if item.get("transaction") else "",
        )
    )
    return output


def set_anomaly_decision(user_id, fingerprint, decision, note=""):
    if decision not in {"expected", "dismissed"}:
        raise ValueError("Decision must be 'expected' or 'dismissed'.")
    row = AIAnomalyDecision.query.filter_by(
        user_id=user_id, alert_fingerprint=fingerprint
    ).first()
    if row is None:
        row = AIAnomalyDecision(
            user_id=user_id,
            alert_fingerprint=fingerprint,
            decision=decision,
            note=(note or "")[:500],
        )
        db.session.add(row)
    else:
        row.decision = decision
        row.note = (note or "")[:500]
        row.updated_at = utcnow()
    from app.models import AIAlert

    alert = AIAlert.query.filter_by(user_id=user_id, fingerprint=fingerprint).first()
    if alert is not None:
        alert.status = "dismissed" if decision == "dismissed" else "read"
        alert.updated_at = utcnow()
    db.session.commit()
    return row


def mark_anomaly_expected(user_id, fingerprint, note=""):
    return set_anomaly_decision(user_id, fingerprint, "expected", note)


def dismiss_anomaly(user_id, fingerprint, note=""):
    return set_anomaly_decision(user_id, fingerprint, "dismissed", note)


def restore_anomaly_decision(user_id, fingerprint):
    row = AIAnomalyDecision.query.filter_by(
        user_id=user_id, alert_fingerprint=fingerprint
    ).first()
    if row is not None:
        db.session.delete(row)
    from app.models import AIAlert

    alert = AIAlert.query.filter_by(user_id=user_id, fingerprint=fingerprint).first()
    if alert is not None:
        alert.status = "unread"
        alert.updated_at = utcnow()
    db.session.commit()
    return True
