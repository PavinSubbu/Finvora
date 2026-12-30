"""Deterministic lightweight intent router for ASTRA financial requests.

The router never executes database operations and never calls an LLM. It maps
English, Tamil and Tanglish messages into a closed set of intents so common
queries and entry flows are served by the fast local rule engine.
"""

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from app.ai.category_engine import detect_expense_category_mention
from app.ai.language_parser import (
    detect_date_preset,
    extract_payment_method,
    parse_date_expression,
    today_ist,
)
from app.ai.prompts import detect_language, normalize_language
from app.ai.transaction_parser import contains_amount, parse_entity_action

ADD_EXPENSE = "ADD_EXPENSE"
ADD_INCOME = "ADD_INCOME"
ADD_SAVINGS = "ADD_SAVINGS"
RECORD_DEBT_PAYMENT = "RECORD_DEBT_PAYMENT"
CREATE_REMINDER = "CREATE_REMINDER"
GET_EXPENSE_SUMMARY = "GET_EXPENSE_SUMMARY"
GET_INCOME_SUMMARY = "GET_INCOME_SUMMARY"
GET_BUDGET_STATUS = "GET_BUDGET_STATUS"
GET_SAVINGS_STATUS = "GET_SAVINGS_STATUS"
GET_DEBT_STATUS = "GET_DEBT_STATUS"
GET_EMI_DETAILS = "GET_EMI_DETAILS"
GET_CASH_FLOW = "GET_CASH_FLOW"
COMPARE_MONTHS = "COMPARE_MONTHS"
CATEGORY_ANALYSIS = "CATEGORY_ANALYSIS"
LIST_TRANSACTIONS = "LIST_TRANSACTIONS"
GET_EXPENSE_FORECAST = "GET_EXPENSE_FORECAST"
GET_SPENDING_PATTERNS = "GET_SPENDING_PATTERNS"
GET_SPENDING_ANOMALIES = "GET_SPENDING_ANOMALIES"
GET_FINANCIAL_HEALTH = "GET_FINANCIAL_HEALTH"
GET_SAVINGS_INTELLIGENCE = "GET_SAVINGS_INTELLIGENCE"
GET_DEBT_REPAYMENT_INTELLIGENCE = "GET_DEBT_REPAYMENT_INTELLIGENCE"
GET_ALERTS = "GET_ALERTS"
GET_MONTHLY_SUMMARY = "GET_MONTHLY_SUMMARY"
GENERAL_AI_QUESTION = "GENERAL_AI_QUESTION"
AMBIGUOUS_REQUEST = "AMBIGUOUS_REQUEST"

ALL_INTENTS = (
    ADD_EXPENSE,
    ADD_INCOME,
    ADD_SAVINGS,
    RECORD_DEBT_PAYMENT,
    CREATE_REMINDER,
    GET_EXPENSE_SUMMARY,
    GET_INCOME_SUMMARY,
    GET_BUDGET_STATUS,
    GET_SAVINGS_STATUS,
    GET_DEBT_STATUS,
    GET_EMI_DETAILS,
    GET_CASH_FLOW,
    COMPARE_MONTHS,
    CATEGORY_ANALYSIS,
    LIST_TRANSACTIONS,
    GET_EXPENSE_FORECAST,
    GET_SPENDING_PATTERNS,
    GET_SPENDING_ANOMALIES,
    GET_FINANCIAL_HEALTH,
    GET_SAVINGS_INTELLIGENCE,
    GET_DEBT_REPAYMENT_INTELLIGENCE,
    GET_ALERTS,
    GET_MONTHLY_SUMMARY,
    GENERAL_AI_QUESTION,
    AMBIGUOUS_REQUEST,
)

ACTION_INTENTS = {
    ADD_EXPENSE,
    ADD_INCOME,
    ADD_SAVINGS,
    RECORD_DEBT_PAYMENT,
    CREATE_REMINDER,
}

FINANCIAL_QUERY_INTENTS = {
    GET_EXPENSE_SUMMARY,
    GET_INCOME_SUMMARY,
    GET_BUDGET_STATUS,
    GET_SAVINGS_STATUS,
    GET_DEBT_STATUS,
    GET_EMI_DETAILS,
    GET_CASH_FLOW,
    COMPARE_MONTHS,
    CATEGORY_ANALYSIS,
    LIST_TRANSACTIONS,
    GET_EXPENSE_FORECAST,
    GET_SPENDING_PATTERNS,
    GET_SPENDING_ANOMALIES,
    GET_FINANCIAL_HEALTH,
    GET_SAVINGS_INTELLIGENCE,
    GET_DEBT_REPAYMENT_INTELLIGENCE,
    GET_ALERTS,
    GET_MONTHLY_SUMMARY,
}


@dataclass
class IntentResult:
    intent: str
    confidence: float = 0.9
    language: str = "en"
    details: Dict[str, Any] = field(default_factory=dict)
    requires_ai: bool = False
    reason: str = ""

    def to_dict(self):
        return {
            "intent": self.intent,
            "confidence": self.confidence,
            "language": self.language,
            "details": dict(self.details),
            "requires_ai": self.requires_ai,
            "reason": self.reason,
        }


_EDUCATION_PATTERNS = (
    "what is an expense tracker",
    "what is expense tracker",
    "explain monthly budgeting",
    "explain budgeting",
    "help me plan my savings",
    "plan my savings",
    "explain emi calculation",
    "explain emi calculations",
    "explain emi",
    "what is emi",
    "how emi",
    "how can i manage expenses",
    "how can i manage my expenses",
    "manage my expenses",
    "what is a budget",
    "how to budget",
    "how to make a budget",
    "what is savings",
    "what are savings",
    "how to start saving",
    "how to save money",
    "expense tracker na enna",
    "budget na enna",
    "savings na enna",
    "emi na enna",
    "selavu manage",
    "செலவு கண்காணிப்பு",
    "செமிப்பு என்றால்",
    "சேமிப்பு என்றால்",
    "பட்ஜெட் என்றால்",
    "emi என்றால்",
    "செலவுகளை நிர்வகிக்க",
)

_HELP_GREETINGS = {
    "hello",
    "hi",
    "vanakkam",
    "வணக்கம்",
    "help",
    "what can you do",
    "what can you help with",
}

_QUESTION_MARKERS = (
    "?",
    "how much",
    "how many",
    "how much",
    "what is my",
    "what's my",
    "which ",
    "when ",
    "show ",
    "list ",
    "total ",
    "compare",
    "difference",
    "summary",
    "status",
    "balance",
    "remaining",
    "evlo",
    "evvalavu",
    "enna",
    "eppo",
    "epdi",
    "irukku",
    "iruka",
    "pannirukken",
    "panniruken",
    "எவ்வளவு",
    "என்ன",
    "எப்போது",
    "எத்தனை",
    "இருக்கிறது",
)

_EXPENSE_WORDS = (
    "spend",
    "spent",
    "expense",
    "expenses",
    "selavu",
    "செலவு",
    "செலவழித்த",
)
_INCOME_WORDS = (
    "income",
    "salary",
    "credited",
    "credit aachu",
    "received",
    "freelanc",
    "bonus",
    "delivery income",
    "business income",
    "interest",
    "rental income",
    "earn",
    "earned",
    "earnings",
    "வருமானம்",
    "சம்பளம்",
)
_DEBT_WORDS = (
    "emi",
    "loan",
    "debt",
    "credit card",
    "kadan",
    "கடன்",
    "bike loan",
    "personal loan",
    "home loan",
    "car loan",
)
_SAVINGS_WORDS = (
    "save",
    "saved",
    "saving",
    "savings",
    "emergency fund",
    "சேமிப்பு",
    "சேமி",
)


def _contains_any(lowered, markers):
    return any(marker in lowered for marker in markers)


def _extract_extra_amount(text):
    """Extract an explicit extra payment amount from a debt scenario query."""

    lowered = (text or "").lower()
    patterns = (
        r"(?:extra|additional|more|prepay|pre-pay|prepayment)\s*(?:of|by|rs\.?|₹|inr)?\s*([\d,]+(?:\.\d+)?)",
        r"(?:what\s+if\s+i\s+pay|if\s+i\s+pay|pay)\s*(?:rs\.?|₹|inr)?\s*([\d,]+(?:\.\d+)?)\s*(?:extra|additional|more)",
        r"([\d,]+(?:\.\d+)?)\s*(?:rupees|rs|₹)?\s*(?:extra|additional)\s*(?:per\s*month|monthly|a month|/month)?",
    )
    for pattern in patterns:
        match = re.search(pattern, lowered)
        if match:
            try:
                value = float(match.group(1).replace(",", ""))
            except ValueError:
                continue
            if value > 0:
                return value
    return None


def _looks_like_question(lowered):
    return _contains_any(lowered, _QUESTION_MARKERS)


def _is_education(lowered):
    stripped = lowered.strip(" .!?")
    if stripped in _HELP_GREETINGS:
        return True
    return any(pattern in lowered for pattern in _EDUCATION_PATTERNS)


def _follow_up(text, lowered, context):
    """Resolve context-dependent follow-ups before normal classification."""

    if not isinstance(context, dict) or not context:
        return None
    ctx_intent = context.get("intent")
    ctx_category = context.get("category")
    ctx_preset = context.get("date_preset") or "current_month"
    stripped = lowered.strip(" .!?")
    if any(
        phrase in lowered
        for phrase in (
            "difference",
            "diff evlo",
            "difference evlo",
            "what's the difference",
            "வித்தியாசம்",
            "delta",
        )
    ) and ctx_intent in {GET_EXPENSE_SUMMARY, CATEGORY_ANALYSIS, COMPARE_MONTHS}:
        return IntentResult(
            COMPARE_MONTHS,
            0.92,
            details={
                "follow_up": True,
                "date_preset": ctx_preset,
                "category": ctx_category,
            },
        )
    category_only = any(
        marker in lowered for marker in ("mattum", "only", "மட்டும்")
    )
    mentioned_category = detect_expense_category_mention(text)
    if category_only and mentioned_category and ctx_intent in {
        GET_EXPENSE_SUMMARY,
        CATEGORY_ANALYSIS,
        GET_CASH_FLOW,
    }:
        return IntentResult(
            CATEGORY_ANALYSIS,
            0.93,
            details={
                "follow_up": True,
                "category": mentioned_category,
                "date_preset": ctx_preset,
            },
        )
    if stripped in {
        "last month",
        "last month?",
        "previous month",
        "previous month?",
        "last maasam",
        "last maasam?",
        "kada maasam",
        "கடந்த மாதம்",
        "கடந்த மாதம்?",
        "same for last month",
        "same for last month?",
    } and ctx_intent in FINANCIAL_QUERY_INTENTS:
        if ctx_category and ctx_intent in {GET_EXPENSE_SUMMARY, CATEGORY_ANALYSIS}:
            return IntentResult(
                CATEGORY_ANALYSIS,
                0.93,
                details={
                    "follow_up": True,
                    "category": ctx_category,
                    "date_preset": "previous_month",
                },
            )
        return IntentResult(
            ctx_intent if ctx_intent in FINANCIAL_QUERY_INTENTS else GET_EXPENSE_SUMMARY,
            0.9,
            details={
                "follow_up": True,
                "date_preset": "previous_month",
                "category": ctx_category,
            },
        )
    if ctx_intent == GET_DEBT_REPAYMENT_INTELLIGENCE:
        entity_type = str(context.get("selected_entity_type") or "")
        entity_id = context.get("selected_entity_id")
        method = None
        if entity_type.startswith("debt_scenario_"):
            method = entity_type[len("debt_scenario_"):] or None
        lowered_extra = _extract_extra_amount(stripped_original)
        method_mention = None
        if "avalanche" in lowered:
            method_mention = "avalanche"
        elif "snowball" in lowered:
            method_mention = "snowball"
        if lowered_extra is not None or method_mention:
            details = {
                "follow_up": True,
                "topics": ["debt_repayment"],
                "extra_monthly": lowered_extra
                if lowered_extra is not None
                else (entity_id if entity_id else None),
                "method": method_mention or method,
                "date_preset": ctx_preset,
            }
            return IntentResult(GET_DEBT_REPAYMENT_INTELLIGENCE, 0.94, details=details)
    return None


def classify_intent(text, language=None, context=None, today=None):
    """Classify a user message deterministically.

    `language` may be 'auto' or a supported code; `context` is an optional
    dict with the user's short-lived conversation context (same user only).
    """

    original = text if isinstance(text, str) else ""
    stripped_original = original.strip()
    lowered = stripped_original.lower()
    if today is None:
        today = today_ist()
    detected = detect_language(stripped_original)
    if language and str(language).strip().lower() not in {"", "auto"}:
        resolved_language = normalize_language(language, fallback=detected)
    else:
        resolved_language = detected

    if not lowered:
        return IntentResult(AMBIGUOUS_REQUEST, 0.5, resolved_language, reason="empty_message")

    # 1. Educational / general finance concepts always remain general AI.
    if _is_education(lowered):
        return IntentResult(GENERAL_AI_QUESTION, 0.95, resolved_language, reason="education")

    follow_up = _follow_up(stripped_original, lowered, context)
    if follow_up is not None:
        follow_up.language = resolved_language
        return follow_up

    date_preset = detect_date_preset(stripped_original) or "current_month"
    mentioned_category = detect_expense_category_mention(stripped_original)
    has_amount = contains_amount(stripped_original)
    has_question = _looks_like_question(lowered)
    details_base = {
        "date_preset": date_preset,
        "category": mentioned_category,
    }
    if has_amount:
        details_base["has_amount"] = True

    # 2. Deterministic write intents (never executed without preview + confirm).
    reminder_command = (
        ("remind" in lowered or "reminder" in lowered or "நினைவூட்டு" in lowered)
        and not any(word in lowered for word in ("show", "list", "upcoming", "delete", "remove"))
    )
    if reminder_command:
        return IntentResult(
            CREATE_REMINDER, 0.9, resolved_language, dict(details_base)
        )

    debt_scenario_query = any(
        marker in lowered
        for marker in (
            "pay off",
            "payoff",
            "debt free",
            "debt-free",
            "snowball",
            "avalanche",
            "extra emi",
            "extra payment",
            "prepay",
            "prepayment",
            "what if i pay",
            "if i pay",
            "clear my debt",
            "clear debt",
            "loan faster",
            "debt faster",
            "which loan should",
            "which debt should",
        )
    ) or (
        _contains_any(lowered, _DEBT_WORDS)
        and bool(re.search(r"\b(?:extra|additional|prepay|pre-pay)\b", lowered))
    )
    savings_scenario_query = any(
        marker in lowered
        for marker in (
            "what if i save",
            "how much can i save",
            "savings capacity",
            "save more",
            "saving more",
            "increase savings",
            "increase my savings",
            "savings scenario",
            "savings scenarios",
        )
    )
    debt_action = _contains_any(lowered, _DEBT_WORDS) and any(
        marker in lowered
        for marker in (
            "paid",
            "pay ",
            "pay pannaen",
            "pay pannirukken",
            "pannaen",
            "settled",
            "repaid",
            "payment",
            "செலுத்த",
            "கட்டிய",
        )
    )
    if (
        _contains_any(lowered, _DEBT_WORDS)
        and not debt_scenario_query
        and not has_question
        and any(
            marker in lowered
            for marker in ("paid", "pay pannaen", "pay pannirukken", "settled", "repaid", "payment", "pannaen", "செலுத்த", "கட்டிய")
        )
        and has_amount
    ):
        return IntentResult(
            RECORD_DEBT_PAYMENT,
            0.9,
            resolved_language,
            dict(details_base),
        )
    if debt_action and has_amount and not has_question and not debt_scenario_query:
        return IntentResult(RECORD_DEBT_PAYMENT, 0.82, resolved_language, dict(details_base))

    savings_action = _contains_any(lowered, _SAVINGS_WORDS) and has_amount and not has_question and any(
        marker in lowered
        for marker in (
            "save pannaen",
            "save pannirukken",
            "saved",
            "save pannu",
            "save ",
            "add ",
            "contribute",
            "contribution",
            "savings ku",
            "savings la",
            "to ",
            "ku ",
            " சேமி",
            "சேமித்த",
        )
    )
    if savings_action and not savings_scenario_query and any(
        marker in lowered
        for marker in ("save pannaen", "save pannirukken", "saved", "save ", "add ", "to ", "ku ", "contribute", "சேமி", "சேமித்த")
    ):
        return IntentResult(ADD_SAVINGS, 0.9, resolved_language, dict(details_base))

    income_markers = _contains_any(lowered, _INCOME_WORDS)
    income_query_markers = any(
        marker in lowered
        for marker in (
            "how much",
            "total",
            "summary",
            "this month",
            "last month",
            "indha maasam",
            "pona maasam",
            "show income",
            "show my income",
            "income status",
            "income this",
            "income for",
            "received this",
            "did i receive",
            "income evlo",
            "evlo income",
            "வருமானம்",
            "எவ்வளவு",
        )
    )
    income_question = income_markers and not has_amount and (
        (has_question and income_query_markers)
        or income_query_markers
        or date_preset != "current_month"
    ) and (
        has_question
        or date_preset != "current_month"
        or not any(
            marker in lowered
            for marker in (
                "salary credited",
                "received",
                "credited",
                "credit aachu",
                "income",
                "சம்பளம்",
            )
        )
        or income_query_markers
    )
    if income_question:
        return IntentResult(
            GET_INCOME_SUMMARY,
            0.92,
            resolved_language,
            dict(details_base),
        )

    borrowed = bool(
        re.search(r"\b(?:borrowed|borrow|loan\s+from|kadan\s+vang|கடன்\s+வாங்க)\b", lowered)
    )
    if borrowed and has_amount:
        return IntentResult(
            AMBIGUOUS_REQUEST,
            0.9,
            resolved_language,
            dict(details_base, reason="borrowed_not_income"),
            reason="borrowed_not_income",
        )

    income_action = income_markers and (
        has_amount
        or (
            not has_question
            and any(
                marker in lowered
                for marker in (
                    "salary credited",
                    "received",
                    "credited",
                    "credit aachu",
                    "income",
                    "சம்பளம்",
                )
            )
        )
    )
    if income_action and not has_question:
        parsed = parse_entity_action(stripped_original, today=today)
        details = dict(details_base)
        details["expected"] = bool(parsed.get("expected"))
        return IntentResult(ADD_INCOME, 0.9, resolved_language, details)

    if any(
        marker in lowered
        for marker in ("add an expense", "add expense", "record expense", "log expense", "new expense")
    ):
        return IntentResult(ADD_EXPENSE, 0.9, resolved_language, details_base)

    # 3. Phase 10D deterministic intelligence read intents.
    if any(
        marker in lowered
        for marker in (
            "alert",
            "alerts",
            "smart alert",
            "financial alert",
            "எச்சரிக்கை",
            "எச்சரிக்கைகள்",
            "notification",
            "notifications",
            "warnings",
        )
    ) and not any(
        marker in lowered
        for marker in ("create alert", "set alert", "turn off alert", "disable alert")
    ):
        return IntentResult(GET_ALERTS, 0.94, resolved_language, dict(details_base))

    if any(
        marker in lowered
        for marker in (
            "forecast",
            "predict",
            "projection",
            "projected",
            "next month spending",
            "next month expense",
            "next month expenses",
            "next month selavu",
            "next month estimate",
            "next month estimate",
            "next month estimate kudu",
            "next 3 months",
            "next 6 months",
            "month-end",
            "month end spending",
            "month end estimate",
            "how much will i spend",
            "how much will i spend next month",
            "budget overrun",
            "overrun risk",
            "spending estimate",
            "expense estimate",
            "selavu estimate",
            "evlo selavu aagum",
            "முன்னறிவிப்பு",
            "மதிப்பீடு",
            "அடுத்த மாத செலவு",
            "அடுத்த மாதம் செலவு",
            "estimates next month",
        )
    ):
        details = dict(details_base)
        if "next 3" in lowered or "3 month" in lowered or "three month" in lowered:
            details["assigned"] = "next_3_month"
        elif "next 6" in lowered or "6 month" in lowered or "six month" in lowered:
            details["assigned"] = "next_6_month"
        return IntentResult(GET_EXPENSE_FORECAST, 0.94, resolved_language, details)

    if any(
        marker in lowered
        for marker in (
            "spending pattern",
            "spending patterns",
            "spending analysis",
            "spending trend",
            "spending trends",
            "spending habit",
            "spending habits",
            "where is my money going",
            "where does my money go",
            "recurring payment",
            "recurring payments",
            "recurring expense",
            "subscription",
            "subscriptions",
            "weekend spending",
            "weekday spending",
            "highest spending day",
            "top spending days",
            "frequent transactions",
            "discretionary spending",
            "selavu pattern",
            "selavu patterns",
            "selavu trend",
            "spending habits",
            "engae selavu",
            "enga selavu",
            "செலவு முறை",
            "செலவு முறைகள்",
            "செலவு போக்கு",
            "எங்கே செலவு",
            "சந்தா",
        )
    ):
        return IntentResult(GET_SPENDING_PATTERNS, 0.93, resolved_language, dict(details_base))

    if any(
        marker in lowered
        for marker in (
            "unusual",
            "anomaly",
            "anomalies",
            "suspicious transaction",
            "suspicious transactions",
            "suspicious charge",
            "duplicate charge",
            "duplicate transaction",
            "duplicate expense",
            "unexpected transaction",
            "large transaction",
            "large expense",
            "unexpected expense",
            "unexpected spending",
            "duplicate payment",
            "அசாதாரண",
            "சந்தேக",
            "அதிர்ச்சி செலவு",
        )
    ):
        details = dict(details_base)
        details["include_decided"] = any(
            marker in lowered for marker in ("all anomalies", "include dismissed", "decided")
        )
        return IntentResult(GET_SPENDING_ANOMALIES, 0.93, resolved_language, details)

    if any(
        marker in lowered
        for marker in (
            "financial health",
            "health score",
            "financial wellness",
            "financial fitness",
            "money health",
            "financial health check",
            "நிதி ஆரோக்கியம்",
            "நிதி ஆரோக்கிய",
            "நிதி நலம்",
        )
    ):
        return IntentResult(GET_FINANCIAL_HEALTH, 0.94, resolved_language, dict(details_base))

    if any(
        marker in lowered
        for marker in (
            "savings capacity",
            "savings intelligence",
            "save more",
            "saving more",
            "increase savings",
            "increase my savings",
            "how much can i save",
            "how much can i save monthly",
            "emergency fund",
            "emergency savings",
            "savings rate",
            "savings plan",
            "savings scenario",
            "savings scenarios",
            "cut spending",
            "reduce spending",
            "reduce my expenses",
            "what if i save",
            "save 10%",
            "evlo save pannalam",
            "evvalavu save pannalam",
            "save panna evlo",
            "emergency fund evlo",
            "சேமிப்பு திறன்",
            "அதிகம் சேமிக்க",
            "எவ்வளவு சேமிக்க",
            "அவசர நிதி",
            "சேமிப்பு திட்டம்",
        )
    ) and not has_amount or (
        _contains_any(lowered, _SAVINGS_WORDS)
        and any(
            marker in lowered
            for marker in (
                "savings capacity",
                "savings intelligence",
                "save more",
                "increase savings",
                "how much can i save",
                "emergency fund",
                "savings rate",
                "savings plan",
                "savings scenario",
                "cut spending",
                "reduce spending",
                "what if i save",
                "save 10%",
                "evlo save pannalam",
                "evvalavu save pannalam",
                "save panna evlo",
                "சேமிப்பு திறன்",
                "அதிகம் சேமிக்க",
                "எவ்வளவு சேமிக்க",
                "அவசர நிதி",
                "சேமிப்பு திட்டம்",
            )
        )
    ):
        return IntentResult(GET_SAVINGS_INTELLIGENCE, 0.93, resolved_language, dict(details_base))

    if any(
        marker in lowered
        for marker in (
            "pay off",
            "payoff",
            "pay off my",
            "debt free",
            "debt-free",
            "become debt free",
            "repayment plan",
            "repayment strategy",
            "repayment intelligence",
            "snowball",
            "avalanche",
            "extra emi",
            "extra payment",
            "extra monthly",
            "what if i pay",
            "if i pay",
            "extra per month",
            "additional payment",
            "prepay",
            "prepayment",
            "interest saved",
            "save interest",
            "clear my debt",
            "clear my loan",
            "clear debt",
            "close my loan",
            "loan faster",
            "debt faster",
            "which loan should i",
            "which debt should i",
            "kadan mudikka",
            "kadan clear",
            "loan mudikka",
            "kadan fast ah",
            "கடன் முடிக்க",
            "கடன் விரைவாக",
            "விரைவாக கடன்",
            "கடன் தீர்க்க",
            "கடன் அடைக்க",
        )
    ) or (
        _contains_any(lowered, _DEBT_WORDS)
        and re.search(r"\b(?:extra|additional|prepay|pre-pay)\b", lowered)
    ):
        details = dict(details_base)
        method = None
        if "avalanche" in lowered:
            method = "avalanche"
        elif "snowball" in lowered:
            method = "snowball"
        details["method"] = method
        extra = _extract_extra_amount(stripped_original)
        if extra is not None:
            details["extra_monthly"] = extra
        return IntentResult(GET_DEBT_REPAYMENT_INTELLIGENCE, 0.94, resolved_language, details)

    if any(
        marker in lowered
        for marker in (
            "monthly summary",
            "monthly financial summary",
            "monthly report",
            "month summary",
            "monthly summary report",
            "summarize my month",
            "summarise my month",
            "summarize this month",
            "summarize last month",
            "this month summary",
            "last month summary",
            "month report",
            "maasa summary",
            "month summary kudu",
            "மாத சுருக்கம்",
            "மாதாந்திர சுருக்கம்",
            "மாத அறிக்கை",
        )
    ):
        details = dict(details_base)
        if any(
            marker in lowered
            for marker in ("this month", "current month", "இந்த மாதம்", "month to date", "so far")
        ):
            details["date_preset"] = "current_month"
            details["summary_month"] = "current"
        else:
            details["date_preset"] = "previous_month"
        return IntentResult(GET_MONTHLY_SUMMARY, 0.94, resolved_language, details)

    # 3b. Deterministic read intents.
    if _contains_any(
        lowered,
        ("cash flow", "cashflow", "tracked cash flow", "net cash flow", "remaining cash"),
    ):
        return IntentResult(GET_CASH_FLOW, 0.94, resolved_language, details_base)

    if any(
        marker in lowered
        for marker in (
            "budget",
            "பட்ஜெட்",
            "budget balance",
            "remaining budget",
            "budget left",
            "budget status",
            "check my budget",
        )
    ) and not any(
        marker in lowered
        for marker in ("monthly budgeting", "what is a budget", "budget na enna", "budget என்றால்")
    ):
        return IntentResult(GET_BUDGET_STATUS, 0.93, resolved_language, details_base)

    if any(
        marker in lowered
        for marker in (
            "highest spending",
            "highest category",
            "most spent",
            "which category",
            "category analysis",
            "category breakdown",
            "top category",
            "அதிக செலவு",
        )
    ):
        return IntentResult(
            CATEGORY_ANALYSIS,
            0.93,
            resolved_language,
            dict(details_base, highest=True),
        )

    if mentioned_category and any(
        marker in lowered
        for marker in (
            "spend",
            "spent",
            "expense",
            "expenses",
            "selavu",
            "செலவு",
            "evlo",
            "evvalavu",
            "how much",
            "எவ்வளவு",
        )
    ) and has_question:
        return IntentResult(
            CATEGORY_ANALYSIS,
            0.92,
            resolved_language,
            details_base,
        )

    if any(
        marker in lowered
        for marker in ("compare", "comparison", "vs last month", "vs previous month", "ஒப்பீடு")
    ) or (
        "difference" in lowered
        and any(marker in lowered for marker in ("month", "spend", "expense", "selavu"))
    ):
        return IntentResult(COMPARE_MONTHS, 0.92, resolved_language, details_base)

    if any(
        marker in lowered
        for marker in (
            "show my last",
            "last 10 transactions",
            "recent transactions",
            "list transactions",
            "list expenses",
            "show transactions",
            "transaction list",
            "recent expenses",
        )
    ):
        match = re.search(r"\blast\s+(\d{1,3})\b", lowered)
        count = int(match.group(1)) if match else 10
        count = max(1, min(count, 50))
        return IntentResult(
            LIST_TRANSACTIONS,
            0.93,
            resolved_language,
            dict(details_base, limit=count),
        )

    if _contains_any(lowered, _DEBT_WORDS):
        if any(
            marker in lowered
            for marker in (
                "next emi",
                "emi eppo",
                "upcoming emi",
                "emi date",
                "emi due",
                "total emi",
                "emi total",
                "emi evlo",
                "emi details",
                "emi schedule",
                "show upcoming emi",
                "emi",
            )
        ):
            next_only = any(
                marker in lowered for marker in ("next emi", "emi eppo", "upcoming emi", "emi date", "emi due", "show upcoming emi")
            )
            return IntentResult(
                GET_EMI_DETAILS,
                0.92,
                resolved_language,
                dict(details_base, next_only=next_only),
            )
        if has_question or any(
            marker in lowered
            for marker in (
                "outstanding",
                "debt",
                "debts",
                "kadan",
                "கடன்",
                "status",
                "summary",
                "show",
                "total",
                "how much",
                "evlo",
            )
        ):
            return IntentResult(GET_DEBT_STATUS, 0.92, resolved_language, details_base)

    if _contains_any(lowered, _SAVINGS_WORDS):
        if has_question or any(
            marker in lowered
            for marker in (
                "savings status",
                "savings goal",
                "how much money did i save",
                "how much did i save",
                "savings evlo",
                "savings progress",
                "total savings",
                "saved so far",
                "சேமிப்பு",
            )
        ):
            return IntentResult(GET_SAVINGS_STATUS, 0.92, resolved_language, details_base)

    expense_query_markers = (
        "how much did i spend",
        "how much spent",
        "total expense",
        "total expenses",
        "monthly expenses",
        "show monthly expenses",
        "show expenses",
        "expense summary",
        "spending summary",
        "daily average",
        "average spending",
        "average expense",
        "indha maasam",
        "intha maasam",
        "innaiku evlo spend",
        "evlo spend",
        "evvalavu spend",
        "spend pannaen",
        "spend pannirukken",
        "spent pannaen",
        "selavu pannirukken",
        "evlo selavu",
        "evvalavu selavu",
        "selavu evlo",
        "panna selavu",
        "how much have i spent",
        "செலவு",
        "செலவழித்த",
    )
    relative_expense_query = (
        _contains_any(lowered, _EXPENSE_WORDS)
        and not has_amount
        and (has_question or date_preset != "current_month")
    )
    if relative_expense_query or (
        any(marker in lowered for marker in expense_query_markers)
        and (
            has_question
            or "selavu pannirukken" in lowered
            or "spend pannaen" in lowered
            or "spend pannirukken" in lowered
            or "spent pannaen" in lowered
            or "monthly expenses" in lowered
            or "expense summary" in lowered
            or "spending summary" in lowered
            or "daily average" in lowered
            or "average spending" in lowered
        )
    ):
        details = dict(details_base)
        details["daily_average"] = any(
            marker in lowered for marker in ("daily average", "average spending", "average expense", "daily average spending")
        )
        if "last month" in lowered or "previous month" in lowered or "last maasam" in lowered or "கடந்த மாதம்" in lowered:
            details["date_preset"] = "previous_month"
        return IntentResult(GET_EXPENSE_SUMMARY, 0.93, resolved_language, details)

    # 4. Natural-language expense entry.
    expense_entry_words = any(
        marker in lowered
        for marker in (
            "spent",
            "spend",
            "paid",
            "bought",
            "purchase",
            "selavu",
            "செலவு",
            "innaiku",
            "inniku",
            "nethu",
            "netthu",
            "yesterday",
            "today",
            "இன்று",
            "நேற்று",
        )
    )
    if has_amount and not has_question:
        return IntentResult(ADD_EXPENSE, 0.9, resolved_language, details_base)
    if any(marker in lowered for marker in ("spent ", "paid ", "bought ")) and not has_question:
        return IntentResult(
            AMBIGUOUS_REQUEST,
            0.85,
            resolved_language,
            dict(details_base, reason="missing_amount"),
            reason="missing_amount",
        )
    if expense_entry_words and not has_question:
        return IntentResult(
            AMBIGUOUS_REQUEST,
            0.75,
            resolved_language,
            dict(details_base, reason="missing_amount"),
            reason="missing_amount",
        )

    # 5. Generic financial-action verbs without enough info -> ask clarification.
    if has_amount and not has_question:
        return IntentResult(ADD_EXPENSE, 0.65, resolved_language, details_base)

    return IntentResult(GENERAL_AI_QUESTION, 0.6, resolved_language, reason="general")


def requires_clarification(result):
    return result.intent == AMBIGUOUS_REQUEST
