"""Deterministic multilingual answers and cards for Phase 10D intents."""

from datetime import date
from decimal import Decimal

from app.ai.financial_context import format_inr
from app.ai.financial_health import financial_health_score
from app.ai.forecast_service import get_forecast_data
from app.ai.intent_router import (
    GET_ALERTS,
    GET_DEBT_REPAYMENT_INTELLIGENCE,
    GET_EXPENSE_FORECAST,
    GET_FINANCIAL_HEALTH,
    GET_MONTHLY_SUMMARY,
    GET_SAVINGS_INTELLIGENCE,
    GET_SPENDING_ANOMALIES,
    GET_SPENDING_PATTERNS,
)
from app.ai.language_parser import today_ist
from app.ai.monthly_summary import generate_monthly_summary
from app.ai.prompts import normalize_language
from app.ai.savings_intelligence import savings_intelligence
from app.ai.spending_analysis import analyze_spending
from app.ai.anomaly_engine import detect_anomalies
from app.ai.debt_intelligence import debt_intelligence
from app.utils.database import db
from app.models import AIAlert, AIAlertPreference
from app.ai.alerts_engine import user_now


def _pick(language, en, ta, tanglish):
    if language == "ta":
        return ta
    if language == "tanglish":
        return tanglish
    return en


def _card_title(card_type, language):
    titles = {
        "forecast": ("Expense forecast", "செலவு முன்னறிவிப்பு", "Expense forecast"),
        "spending_patterns": ("Spending patterns", "செலவு முறைகள்", "Spending patterns"),
        "anomalies": ("Unusual transactions", "அசாதாரண பரிவர்த்தனைகள்", "Unusual transactions"),
        "health": ("Financial health indicator", "நிதி ஆரோக்கியக் குறியீடு", "Financial health indicator"),
        "savings_intel": ("Savings intelligence", "சேமிப்பு நுண்ணறிவு", "Savings intelligence"),
        "debt_intel": ("Debt repayment intelligence", "கடன் திருப்பிச் செலுத்தும் நுண்ணறிவு", "Debt repayment intelligence"),
        "alerts": ("Smart financial alerts", "ஸ்மார்ட் நிதி எச்சரிக்கைகள்", "Smart financial alerts"),
        "monthly_summary": ("Monthly financial summary", "மாத நிதிச் சுருக்கம்", "Monthly financial summary"),
    }
    en_title, ta_title, tanglish_title = titles.get(card_type, titles["monthly_summary"])
    return _pick(language, en_title, ta_title, tanglish_title)


def _forecast_answer(details, user_id, language, today):
    data = get_forecast_data(user_id, today=today)
    month_end = data["month_end"]
    next_month = data["next_month"]
    assigned = details.get("assigned")
    if assigned == "next_3_month":
        horizon = data["horizons"].get("next_3_month")
        predicted = horizon["predicted_total"]
        label_en = "Next 3 months total projected spending"
        label_ta = "அடுத்த 3 மாதங்களின் மொத்த மதிப்பீடு"
        label_tg = "Next 3 months total estimate"
    elif assigned == "next_6_month":
        horizon = data["horizons"].get("next_6_month")
        predicted = horizon["predicted_total"]
        label_en = "Next 6 months total projected spending"
        label_ta = "அடுத்த 6 மாதங்களின் மொத்த மதிப்பீடு"
        label_tg = "Next 6 months total estimate"
    else:
        predicted = next_month["predicted_total"]
        label_en = "Next month projected spending"
        label_ta = "அடுத்த மாத மதிப்பிடப்பட்ட செலவு"
        label_tg = "Next month estimated spending"
    lines = []
    if not data.get("has_history") or data["reliability"] == "Insufficient Data":
        lines.append(
            _pick(
                language,
                "There is not enough complete monthly history to produce a reliable expense forecast yet.",
                "நம்பகமான செலவு முன்னறிவிப்புக்கு போதுமான முழு மாத வரலாறு இன்னும் இல்லை.",
                "Reliable forecast ku enough complete month history innum illa.",
            )
        )
    lines.append(
        _pick(
            language,
            f"{label_en}: {format_inr(predicted)} (method: {data['selected_method_label']}, reliability: {data['reliability']}).",
            f"{label_ta}: {format_inr(predicted)} (முறை: {data['selected_method_label']}, நம்பகத்தன்மை: {data['reliability']}).",
            f"{label_tg}: {format_inr(predicted)} (method: {data['selected_method_label']}, reliability: {data['reliability']}).",
        )
    )
    lines.append(
        _pick(
            language,
            f"Current month so far: {format_inr(month_end['current_month_expenditure'])}; "
            f"expected month-end spending: {format_inr(month_end['expected_month_end_expenditure'])} "
            f"({month_end['elapsed_days']} of {month_end['days_in_month']} days elapsed).",
            f"இந்த மாதம் இதுவரை: {format_inr(month_end['current_month_expenditure'])}; "
            f"எதிர்பார்க்கப்படும் மாத இறுதி செலவு: {format_inr(month_end['expected_month_end_expenditure'])}.",
            f"Indha month so far: {format_inr(month_end['current_month_expenditure'])}; "
            f"expected month-end: {format_inr(month_end['expected_month_end_expenditure'])}.",
        )
    )
    if month_end.get("budget_amount") is not None:
        if month_end.get("budget_overrun_risk"):
            lines.append(
                _pick(
                    language,
                    f"Budget overrun risk: projected spending may exceed the budget by {format_inr(month_end['potential_overspending'])}.",
                    f"பட்ஜெட் மீறல் ஆபத்து: மதிப்பீடு பட்ஜெட்டை {format_inr(month_end['potential_overspending'])} அதிகமாக இருக்கலாம்.",
                    f"Budget overrun risk: estimate budget-a {format_inr(month_end['potential_overspending'])} cross pannalam.",
                )
            )
        else:
            lines.append(
                _pick(
                    language,
                    f"Estimated budget remaining at month end: {format_inr(month_end['estimated_budget_remaining'])}.",
                    f"மாத இறுதியில் மதிப்பிடப்பட்ட பட்ஜெட் மீதம்: {format_inr(month_end['estimated_budget_remaining'])}.",
                    f"Month end la estimated budget remaining: {format_inr(month_end['estimated_budget_remaining'])}.",
                )
            )
    if next_month.get("prediction_interval"):
        interval = next_month["prediction_interval"]
        lines.append(
            _pick(
                language,
                f"Backtest-based range: {format_inr(interval['low'])} to {format_inr(interval['high'])}. "
                "Forecasts are estimates from recorded history, not guarantees.",
                f"பின்னோட்ட சோதனை வரம்பு: {format_inr(interval['low'])} முதல் {format_inr(interval['high'])} வரை. "
                "முன்னறிவிப்புகள் மதிப்பீடுகள் மட்டுமே; உத்தரவாதம் அல்ல.",
                f"Backtest range: {format_inr(interval['low'])} to {format_inr(interval['high'])}. "
                "Forecast estimates only; guarantee illa.",
            )
        )
    else:
        lines.append(
            _pick(
                language,
                "Forecast figures are estimates based on recorded data and are not guarantees.",
                "முன்னறிவிப்பு எண்கள் பதிவு செய்யப்பட்ட தரவின் அடிப்படையிலான மதிப்பீடுகள்; உத்தரவாதம் அல்ல.",
                "Forecast figures recorded data base pannina estimates; guarantee illa.",
            )
        )
    card = {
        "type": "forecast",
        "intent": GET_EXPENSE_FORECAST,
        "language": language,
        "title": _card_title("forecast", language),
        "data": {
            "as_of_date": data["as_of_date"],
            "selected_method_label": data["selected_method_label"],
            "reliability": data["reliability"],
            "month_end": month_end,
            "next_month": next_month,
            "horizons": data["horizons"],
            "horizon_series": data["horizon_series"],
            "reliability_summary": data["reliability_summary"],
        },
    }
    return "\n".join(lines), card, data


def _spending_patterns_answer(details, user_id, language, today):
    preset = details.get("date_preset") or "current_month"
    mapping = {
        "last_3_months": "last_3_months",
        "last_6_months": "last_6_months",
        "last_12_months": "last_12_months",
        "previous_month": "previous_month",
        "current_month": "current_month",
    }
    preset = mapping.get(preset, "current_month")
    data = analyze_spending(user_id, preset=preset, today=today)
    lines = []
    if not data["has_data"]:
        lines.append(
            _pick(
                language,
                "No expenses are recorded for this period yet.",
                "இந்த காலத்திற்கு இன்னும் செலவுகள் பதிவு செய்யப்படவில்லை.",
                "Indha period ku innum expenses record pannala.",
            )
        )
    else:
        lines.append(
            _pick(
                language,
                f"Spending from {data['period']['start_date']} to {data['period']['end_date']}: "
                f"{format_inr(data['total_expense'])} across {data['transaction_count']} transaction(s).",
                f"{data['period']['start_date']} முதல் {data['period']['end_date']} வரை செலவு: "
                f"{data['transaction_count']} பரிவர்த்தனைகளில் {format_inr(data['total_expense'])}.",
                f"{data['period']['start_date']} to {data['period']['end_date']} selavu: "
                f"{data['transaction_count']} transaction(s) la {format_inr(data['total_expense'])}.",
            )
        )
        if data["largest_categories"]:
            top = data["largest_categories"][0]
            lines.append(
                _pick(
                    language,
                    f"Largest category: {top['category']} {format_inr(top['amount'])} ({top['percent_of_total']}%).",
                    f"அதிக செலவு வகை: {top['category']} {format_inr(top['amount'])} ({top['percent_of_total']}%).",
                    f"Biggest category: {top['category']} {format_inr(top['amount'])} ({top['percent_of_total']}%).",
                )
            )
        if data.get("comparison_percent") is not None:
            lines.append(
                _pick(
                    language,
                    f"Compared with {data['comparison_period']['start_date']} to {data['comparison_period']['end_date']}: "
                    f"change {format_inr(data['comparison_change'])} ({data['comparison_percent']}%).",
                    f"ஒப்பீட்டு காலத்துடன் ( {data['comparison_period']['start_date']} - {data['comparison_period']['end_date']} ) "
                    f"வேறுபாடு: {format_inr(data['comparison_change'])} ({data['comparison_percent']}%).",
                    f"Comparison period {data['comparison_period']['start_date']} to {data['comparison_period']['end_date']}: "
                    f"change {format_inr(data['comparison_change'])} ({data['comparison_percent']}%).",
                )
            )
        if data["recurring_payments"]:
            recurring = data["recurring_payments"][0]
            lines.append(
                _pick(
                    language,
                    f"Recurring payment detected: {recurring['title']} around {format_inr(Decimal(recurring['median_amount']))} "
                    f"({recurring['occurrences']} occurrences).",
                    f"தொடர் கட்டணம் கண்டறியப்பட்டது: {recurring['title']} சுமார் {format_inr(Decimal(recurring['median_amount']))} "
                    f"({recurring['occurrences']} முறை).",
                    f"Recurring payment: {recurring['title']} around {format_inr(Decimal(recurring['median_amount']))} "
                    f"({recurring['occurrences']} times).",
                )
            )
        discretionary = data.get("discretionary", {})
        if discretionary.get("total"):
            lines.append(
                _pick(
                    language,
                    f"Potential discretionary spending in configured categories: "
                    f"{format_inr(Decimal(discretionary['total']))} ({discretionary.get('percent_of_total') or 0}%). "
                    "Categories are user-configurable; essential spending is not auto-labelled.",
                    f"அமைக்கப்பட்ட விரும்பத்தக்க வகைகளில்: {format_inr(Decimal(discretionary['total']))} "
                    f"({discretionary.get('percent_of_total') or 0}%). முக்கிய செலவுகள் தானாக வகைப்படுத்தப்படாது.",
                    f"Configured discretionary categories la: {format_inr(Decimal(discretionary['total']))} "
                    f"({discretionary.get('percent_of_total') or 0}%). Essential spending auto-label panna maatom.",
                )
            )
    card = {
        "type": "spending_patterns",
        "intent": GET_SPENDING_PATTERNS,
        "language": language,
        "title": _card_title("spending_patterns", language),
        "data": {
            "start_date": data["period"]["start_date"],
            "end_date": data["period"]["end_date"],
            "total_expense": data["total_expense"],
            "transaction_count": data["transaction_count"],
            "largest_categories": data["largest_categories"],
            "comparison_change": data["comparison_change"],
            "comparison_percent": data["comparison_percent"],
            "weekday_weekend": data["weekday_weekend"],
            "recurring_payments": data["recurring_payments"][:6],
            "discretionary": data["discretionary"],
            "insights": data["insights"][:4],
        },
    }
    return "\n".join(lines), card, data


def _anomalies_answer(details, user_id, language, today):
    include_decided = bool(details.get("include_decided"))
    data = detect_anomalies(user_id, today=today, include_decided=include_decided)
    lines = []
    if not data:
        lines.append(
            _pick(
                language,
                "No unusual transaction candidates were detected from your current-month data and sample sizes.",
                "இந்த மாத தரவு மற்றும் மாதிரி அளவுகளின் அடிப்படையில் அசாதாரண பரிவர்த்தனைகள் எதுவும் கண்டறியப்படவில்லை.",
                "Current month data and sample size base la unusual transaction candidate onnum illa.",
            )
        )
    else:
        lines.append(
            _pick(
                language,
                f"{len(data)} unusual transaction candidate(s) detected. These are statistical flags, not confirmed fraud.",
                f"{len(data)} அசாதாரண பரிவர்த்தனை வேட்பாளர்(கள்) கண்டறியப்பட்டன. இவை புள்ளிவிவரக் குறியீடுகள்; மோசடி உறுதிப்படுத்தப்படவில்லை.",
                f"{len(data)} unusual transaction candidate(s) found. Idhu statistical flags; fraud confirmed illa.",
            )
        )
        for item in data[:5]:
            lines.append(f"- [{item['severity']}] {item['message']}")
            lines.append(
                _pick(
                    language,
                    f"  Basis: {item['explanation']}",
                    f"  அடிப்படை: {item['explanation']}",
                    f"  Basis: {item['explanation']}",
                )
            )
    card = {
        "type": "anomalies",
        "intent": GET_SPENDING_ANOMALIES,
        "language": language,
        "title": _card_title("anomalies", language),
        "data": {
            "as_of_date": today.isoformat(),
            "count": len(data),
            "anomalies": data[:10],
            "note": "Statistical anomaly candidates only; no fraud determination.",
        },
    }
    return "\n".join(lines), card, {"anomalies": data}


def _health_answer(details, user_id, language, today):
    data = financial_health_score(user_id, today=today, include_trend=True)
    lines = []
    if data["score"] is None:
        lines.append(
            _pick(
                language,
                "Not enough essential financial data is recorded to calculate an internal health indicator.",
                "உள் ஆரோக்கியக் குறியீட்டை கணக்கிட போதுமான அத்தியாவசிய நிதித் தரவு பதிவு செய்யப்படவில்லை.",
                "Internal health indicator calculate panna enough essential financial data illa.",
            )
        )
    else:
        lines.append(
            _pick(
                language,
                f"Internal financial health indicator: {data['score']} / 100 ({data['band']}). "
                f"Data completeness: {data['data_completeness_percent']}%.",
                f"உள் நிதி ஆரோக்கியக் குறியீடு: {data['score']} / 100 ({data['band']}). "
                f"தரவு நிறைவு: {data['data_completeness_percent']}%.",
                f"Internal financial health indicator: {data['score']} / 100 ({data['band']}). "
                f"Data completeness: {data['data_completeness_percent']}%.",
            )
        )
        for component in data["components"]:
            if component["available"]:
                lines.append(
                    f"- {component['name'].replace('_', ' ')}: {component['points']}/{component['max_points']}"
                )
        if data.get("score_change") is not None:
            lines.append(
                _pick(
                    language,
                    f"Change from previous month: {data['score_change']:+.1f} points.",
                    f"முந்தைய மாதத்திலிருந்து மாற்றம்: {data['score_change']:+.1f} புள்ளிகள்.",
                    f"Previous month change: {data['score_change']:+.1f} points.",
                )
            )
    lines.append(
        _pick(
            language,
            data["disclaimer"],
            "இது Cloud Expense Tracker-இன் உள் ஆரோக்கியக் குறியீடு மட்டுமே; அதிகாரப்பூர்வ கிரெடிட் ஸ்கோர், CIBIL ஸ்கோர் அல்லது தொழில்முறை நிதி மதிப்பீடு அல்ல.",
            "Idhu Cloud Expense Tracker internal indicator only; official credit score, CIBIL score illa.",
        )
    )
    card = {
        "type": "health",
        "intent": GET_FINANCIAL_HEALTH,
        "language": language,
        "title": _card_title("health", language),
        "data": {
            "as_of_date": data["period_end"],
            "score": data["score"],
            "band": data["band"],
            "data_completeness_percent": data["data_completeness_percent"],
            "components": data["components"],
            "factors": data["factors"],
            "suggestions": data["suggestions"],
            "score_change": data["score_change"],
            "previous_month_score": data["previous_month_score"],
            "trend": data["trend"],
            "disclaimer": data["disclaimer"],
        },
    }
    return "\n".join(lines), card, data


def _savings_intel_answer(details, user_id, language, today):
    data = savings_intelligence(user_id, today=today, include_trend=True)
    lines = []
    if not data["data_complete"]:
        lines.append(
            _pick(
                language,
                "There is not enough received income and expense history to estimate savings capacity reliably.",
                "சேமிப்புத் திறனை நம்பகமாக மதிப்பிட போதுமான வருமானம் மற்றும் செலவு வரலாறு இல்லை.",
                "Savings capacity estimate panna enough income and expense history illa.",
            )
        )
    else:
        lines.append(
            _pick(
                language,
                f"Estimated monthly savings capacity: {format_inr(Decimal(data['estimated_savings_capacity']))} "
                f"(savings rate {data['savings_rate_percent']}%) based on {', '.join(data['basis_months'])}.",
                f"மதிப்பிடப்பட்ட மாதாந்திர சேமிப்புத் திறன்: {format_inr(Decimal(data['estimated_savings_capacity']))} "
                f"(சேமிப்பு விகிதம் {data['savings_rate_percent']}%), அடிப்படை மாதங்கள் {', '.join(data['basis_months'])}.",
                f"Estimated monthly savings capacity: {format_inr(Decimal(data['estimated_savings_capacity']))} "
                f"(savings rate {data['savings_rate_percent']}%), basis {', '.join(data['basis_months'])}.",
            )
        )
    emergency = data["emergency_fund"]
    if emergency.get("months_covered") is not None:
        lines.append(
            _pick(
                language,
                f"Emergency savings {format_inr(Decimal(emergency['emergency_saved']))} cover "
                f"{emergency['months_covered']} month(s) of essential spending.",
                f"அவசர சேமிப்பு {format_inr(Decimal(emergency['emergency_saved']))} "
                f"{emergency['months_covered']} மாத அத்தியாவசிய செலவை ஈடுசெய்கிறது.",
                f"Emergency savings {format_inr(Decimal(emergency['emergency_saved']))} covers "
                f"{emergency['months_covered']} month(s) essential spending.",
            )
        )
    for scenario in data["scenarios"][:4]:
        lines.append(
            f"- {scenario['label']}: {format_inr(Decimal(scenario['estimated_monthly_savings']))}/month "
            f"({format_inr(Decimal(scenario['estimated_annual_savings']))}/year estimated)."
        )
    lines.append(
        _pick(
            language,
            "Scenarios are illustrative estimates from recorded data, not guaranteed outcomes.",
            "காட்சிகள் பதிவு செய்யப்பட்ட தரவின் விளக்க மதிப்பீடுகள்; உத்தரவாதமான முடிவுகள் அல்ல.",
            "Scenarios recorded data base pannina illustrative estimates; guaranteed outcome illa.",
        )
    )
    card = {
        "type": "savings_intel",
        "intent": GET_SAVINGS_INTELLIGENCE,
        "language": language,
        "title": _card_title("savings_intel", language),
        "data": {
            "estimated_savings_capacity": data["estimated_savings_capacity"],
            "savings_rate_percent": data["savings_rate_percent"],
            "basis_months": data["basis_months"],
            "data_complete": data["data_complete"],
            "recorded_monthly_cash_flow": data["recorded_monthly_cash_flow"],
            "goals": data["goals"],
            "emergency_fund": emergency,
            "scenarios": data["scenarios"],
            "savings_trend": data["savings_trend"],
            "capacity_note": data["capacity_note"],
        },
    }
    return "\n".join(lines), card, data


def _debt_intel_answer(details, user_id, language, today):
    extra = details.get("extra_monthly")
    method = details.get("method")
    data = debt_intelligence(
        user_id,
        today=today,
        extra_monthly=extra,
        include_savings=True,
    )
    lines = []
    if data["active_loan_count"] == 0:
        lines.append(
            _pick(
                language,
                "You have no active outstanding debts recorded, so there is no repayment plan to simulate.",
                "செயலில் உள்ள நிலுவை கடன்கள் எதுவும் இல்லை; எனவே திருப்பிச் செலுத்தும் திட்டம் இல்லை.",
                "Active outstanding debt onnum illa; so repayment plan simulate panna nothing.",
            )
        )
    else:
        lines.append(
            _pick(
                language,
                f"Outstanding principal: {format_inr(Decimal(data['total_outstanding_principal']))} across "
                f"{data['active_loan_count']} active debt(s); monthly obligations "
                f"{format_inr(Decimal(data['monthly_emi_obligations']))}.",
                f"நிலுவை அசல்: {data['active_loan_count']} கடன்களில் {format_inr(Decimal(data['total_outstanding_principal']))}; "
                f"மாத கட்டணம் {format_inr(Decimal(data['monthly_emi_obligations']))}.",
                f"Outstanding principal: {format_inr(Decimal(data['total_outstanding_principal']))} across "
                f"{data['active_loan_count']} debt(s); monthly obligations {format_inr(Decimal(data['monthly_emi_obligations']))}.",
            )
        )
        if data.get("debt_to_income_percent") is not None:
            lines.append(
                _pick(
                    language,
                    f"Debt-to-income indicator: {data['debt_to_income_percent']}% ({data['debt_to_income_band']}).",
                    f"கடன்-வருமான விகிதம்: {data['debt_to_income_percent']}% ({data['debt_to_income_band']}).",
                    f"Debt-to-income: {data['debt_to_income_percent']}% ({data['debt_to_income_band']}).",
                )
            )
        if data["overdue_count"]:
            lines.append(
                _pick(
                    language,
                    f"{data['overdue_count']} overdue installment(s) need attention.",
                    f"{data['overdue_count']} தாமதமான தவணை(கள்) கவனம் தேவை.",
                    f"{data['overdue_count']} overdue installment(s) இருக்கு.",
                )
            )
        for label, plan in (
            ("Existing schedule", data["comparison"]["existing"]),
            ("Snowball", data["comparison"]["snowball"]),
            ("Avalanche", data["comparison"]["avalanche"]),
        ):
            if plan.get("insufficient"):
                lines.append(
                    f"- {label}: {plan.get('error') or 'Insufficient payment capacity.'}"
                )
            elif plan.get("months") is not None:
                lines.append(
                    _pick(
                        language,
                        f"- {label}: {plan['months']} month(s) to debt-free on {plan['debt_free_date']}; "
                        f"estimated interest {format_inr(Decimal(plan['total_interest'] or '0'))}.",
                        f"- {label}: {plan['months']} மாதங்களில் {plan['debt_free_date']} அன்று கடன் முடிவடையும்; "
                        f"மதிப்பிடப்பட்ட வட்டி {format_inr(Decimal(plan['total_interest'] or '0'))}.",
                        f"- {label}: {plan['months']} month(s), debt-free {plan['debt_free_date']}; "
                        f"estimated interest {format_inr(Decimal(plan['total_interest'] or '0'))}.",
                    )
                )
        if extra is not None:
            scenario = data.get("selected_extra_monthly_scenario")
            if scenario:
                if scenario.get("insufficient"):
                    lines.append(
                        _pick(
                            language,
                            f"With extra {format_inr(Decimal(scenario['extra_monthly']))}/month: "
                            f"{scenario.get('error') or 'not enough payment capacity.'}",
                            f"கூடுதல் {format_inr(Decimal(scenario['extra_monthly']))}/மாதம்: "
                            f"{scenario.get('error') or 'போதுமான கட்டண திறன் இல்லை.'}",
                            f"Extra {format_inr(Decimal(scenario['extra_monthly']))}/month: "
                            f"{scenario.get('error') or 'enough payment capacity illa.'}",
                        )
                    )
                else:
                    lines.append(
                        _pick(
                            language,
                            f"With extra {format_inr(Decimal(scenario['extra_monthly']))}/month: "
                            f"{scenario['months']} month(s) to debt-free on {scenario['debt_free_date']}; "
                            f"interest saved vs existing schedule "
                            f"{format_inr(Decimal(scenario['interest_saved_vs_existing'] or '0'))}.",
                            f"கூடுதல் {format_inr(Decimal(scenario['extra_monthly']))}/மாதம்: "
                            f"{scenario['months']} மாதங்களில் {scenario['debt_free_date']} அன்று முடியும்; "
                            f"மிச்ச வட்டி {format_inr(Decimal(scenario['interest_saved_vs_existing'] or '0'))}.",
                            f"Extra {format_inr(Decimal(scenario['extra_monthly']))}/month: "
                            f"{scenario['months']} month(s), debt-free {scenario['debt_free_date']}; "
                            f"interest saved {format_inr(Decimal(scenario['interest_saved_vs_existing'] or '0'))}.",
                        )
                    )
    lines.append(
        _pick(
            language,
            "These are illustrative simulations from recorded terms; no payment is initiated automatically and outcomes are not guaranteed.",
            "இவை பதிவு செய்யப்பட்ட விதிமுறைகளின் விளக்க உருவகப்படுத்தல்கள்; தானாக எந்த கட்டணமும் எடுக்கப்படாது; முடிவுகள் உத்தரவாதம் அல்ல.",
            "Idhu recorded terms base pannina illustrative simulations; auto payment onnum nadakkadhu; guaranteed outcome illa.",
        )
    )
    card = {
        "type": "debt_intel",
        "intent": GET_DEBT_REPAYMENT_INTELLIGENCE,
        "language": language,
        "title": _card_title("debt_intel", language),
        "data": {
            "active_loan_count": data["active_loan_count"],
            "total_outstanding_principal": data["total_outstanding_principal"],
            "monthly_emi_obligations": data["monthly_emi_obligations"],
            "debt_to_income_percent": data["debt_to_income_percent"],
            "debt_to_income_band": data["debt_to_income_band"],
            "overdue_count": data["overdue_count"],
            "baseline_existing_schedule": data["baseline_existing_schedule"],
            "comparison": data["comparison"],
            "selected_extra_monthly_scenario": data.get("selected_extra_monthly_scenario"),
            "savings_capacity": data.get("savings_capacity"),
            "assumptions": data["assumptions"],
            "note": data["note"],
        },
    }
    return "\n".join(lines), card, data


def _alerts_answer(details, user_id, language, today):
    pref = AIAlertPreference.query.filter_by(user_id=user_id).first()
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
                "last_triggered_at": row.last_triggered_at.isoformat()
                if row.last_triggered_at
                else None,
            }
        )
        if row.status == "unread" and not snoozed:
            unread += 1
    lines = []
    if not active:
        lines.append(
            _pick(
                language,
                "No active alerts right now. Open ASTRA Insights and refresh alerts to check budgets, EMIs, savings goals, cash flow and unusual transactions.",
                "இப்போது செயலில் உள்ள எச்சரிக்கைகள் இல்லை. பட்ஜெட், EMI, சேமிப்பு, பணப்புழக்கம் மற்றும் அசாதாரண பரிவர்த்தனைகளுக்கு ASTRA Insights-இல் எச்சரிக்கைகளை புதுப்பிக்கவும்.",
                "Ippo active alerts onnum illa. ASTRA Insights la alerts refresh pannunga.",
            )
        )
    else:
        lines.append(
            _pick(
                language,
                f"You have {unread} unread alert(s) and {len(active)} active alert(s).",
                f"{unread} படிக்காத எச்சரிக்கை(கள்) மற்றும் {len(active)} செயலில் உள்ள எச்சரிக்கை(கள்) உள்ளன.",
                f"Ungaluku {unread} unread alert(s) and {len(active)} active alert(s) irukku.",
            )
        )
        for item in active[:6]:
            lines.append(
                f"- [{item['priority']}] {item['title']}: {item['message']}"
            )
    card = {
        "type": "alerts",
        "intent": GET_ALERTS,
        "language": language,
        "title": _card_title("alerts", language),
        "data": {
            "as_of_date": today.isoformat(),
            "unread_count": unread,
            "active_count": len(active),
            "alerts": active[:15],
            "timezone": pref.timezone,
        },
    }
    return "\n".join(lines), card, {"alerts": active, "unread_count": unread}


def _monthly_summary_answer(details, user_id, language, today):
    preset = details.get("date_preset") or "previous_month"
    year = month = None
    if preset == "current_month" or details.get("summary_month") == "current":
        year, month = today.year, today.month
    summary = generate_monthly_summary(
        user_id,
        year=year,
        month=month,
        today=today,
        language=language,
        use_local_ai=False,
        persist=False,
        allow_rewrite=False,
    )
    data = summary["data"]
    lines = []
    if language == "en":
        lines.append(summary["narrative"])
    elif language == "ta":
        lines = [
            f"{summary['label']} மாத நிதிச் சுருக்கம்" + (" (இந்த மாதம் இதுவரை)." if data['period']['partial'] else "."),
            f"- செலவு: {format_inr(Decimal(data['expenses']['total']))} ({data['expenses']['transaction_count']} பரிவர்த்தனைகள்).",
            f"- பெறப்பட்ட வருமானம்: {format_inr(Decimal(data['income']['received']))}; கடன் கட்டணம்: {format_inr(Decimal(data['debt']['payments']))}.",
            f"- சேமிப்பு வைப்பு: {format_inr(Decimal(data['savings']['contributions']))}; திரும்ப எடுத்தது: {format_inr(Decimal(data['savings']['withdrawals']))}.",
            f"- கண்காணிக்கப்பட்ட பணப்புழக்கம்: {format_inr(Decimal(data['tracked_cash_flow']))}.",
            (
                f"- உள் நிதி ஆரோக்கியக் குறியீடு: {data['financial_health']['score']} / 100 ({data['financial_health']['band']})."
                if data['financial_health']['score'] is not None
                else "- நிதி ஆரோக்கியத்திற்கு போதுமான தரவு இல்லை."
            ),
            f"- அடுத்த மாத மதிப்பிடப்பட்ட செலவு: {format_inr(Decimal(data['forward_outlook']['next_month']))} "
            f"(நம்பகத்தன்மை: {data['forward_outlook']['reliability']}).",
            "இவை பதிவு செய்யப்பட்ட தரவின் அடிப்படையிலான மதிப்பீடுகள்; உத்தரவாதம் அல்ல.",
        ]
    else:
        lines = [
            f"{summary['label']} monthly financial summary" + (" (month to date)." if data['period']['partial'] else "."),
            f"- Expenses: {format_inr(Decimal(data['expenses']['total']))} ({data['expenses']['transaction_count']} transactions).",
            f"- Received income: {format_inr(Decimal(data['income']['received']))}; debt payments: {format_inr(Decimal(data['debt']['payments']))}.",
            f"- Savings contributions: {format_inr(Decimal(data['savings']['contributions']))}; withdrawals: {format_inr(Decimal(data['savings']['withdrawals']))}.",
            f"- Tracked cash flow: {format_inr(Decimal(data['tracked_cash_flow']))}.",
            (
                f"- Internal financial health indicator: {data['financial_health']['score']} / 100 ({data['financial_health']['band']})."
                if data['financial_health']['score'] is not None
                else "- Not enough essential data for a financial health indicator."
            ),
            f"- Next month projected spending: {format_inr(Decimal(data['forward_outlook']['next_month']))} "
            f"(reliability: {data['forward_outlook']['reliability']}).",
            "Estimates are based on recorded data and are not guarantees.",
        ]
    card = {
        "type": "monthly_summary",
        "intent": GET_MONTHLY_SUMMARY,
        "language": language,
        "title": _card_title("monthly_summary", language),
        "data": {
            "start_date": data["period"]["start_date"],
            "end_date": data["period"]["end_date"],
            "label": summary["label"],
            "partial": data["period"]["partial"],
            **data,
        },
    }
    return "\n".join(lines), card, summary


def answer_for_intelligence_intent(intent, details, user_id, language="en", today=None):
    language = normalize_language(language, fallback="en")
    today = today or today_ist()
    details = details or {}
    if intent == GET_EXPENSE_FORECAST:
        answer, card, data = _forecast_answer(details, user_id, language, today)
    elif intent == GET_SPENDING_PATTERNS:
        answer, card, data = _spending_patterns_answer(details, user_id, language, today)
    elif intent == GET_SPENDING_ANOMALIES:
        answer, card, data = _anomalies_answer(details, user_id, language, today)
    elif intent == GET_FINANCIAL_HEALTH:
        answer, card, data = _health_answer(details, user_id, language, today)
    elif intent == GET_SAVINGS_INTELLIGENCE:
        answer, card, data = _savings_intel_answer(details, user_id, language, today)
    elif intent == GET_DEBT_REPAYMENT_INTELLIGENCE:
        answer, card, data = _debt_intel_answer(details, user_id, language, today)
    elif intent == GET_ALERTS:
        answer, card, data = _alerts_answer(details, user_id, language, today)
    elif intent == GET_MONTHLY_SUMMARY:
        answer, card, data = _monthly_summary_answer(details, user_id, language, today)
    else:
        raise ValueError("Unsupported intelligence intent.")
    return {"answer": answer, "card": card, "data": data, "intent": intent}
