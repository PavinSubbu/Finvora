"""Deterministic offline rule-based provider for ASTRA.

This provider performs no network calls and never fabricates financial data. It
answers a small set of supported financial questions from verified context
passed by the application, with English, Tanglish and Tamil templates.
"""

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, Iterator, List, Optional

from app.ai.base_provider import AIProvider, AIProviderBadRequest, check_cancelled
from app.ai.privacy import sanitize_model_output
from app.ai.prompts import detect_language, normalize_language
from app.ai.validators import extract_json_payload, validate_messages, validate_transaction_amount

_ZERO = Decimal("0.00")


def _to_decimal(value: Any) -> Optional[Decimal]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if isinstance(value, (int, float, str)):
        try:
            dec = Decimal(str(value))
            if not dec.is_finite():
                return None
            return dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except (InvalidOperation, ValueError):
            return None
    return None


def format_inr(value: Any) -> Optional[str]:
    """Format a value using Indian digit grouping and the rupee symbol."""

    amount = _to_decimal(value)
    if amount is None:
        return None
    negative = amount < 0
    amount = abs(amount)
    formatted = f"{amount:.2f}"
    whole, fraction = formatted.split(".")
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
    prefix = "-₹" if negative else "₹"
    return f"{prefix}{whole}.{fraction}"


def _context_value(context: Any, *paths: str) -> Any:
    if not isinstance(context, dict):
        return None
    for path in paths:
        current: Any = context
        found = True
        for part in path.split("."):
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                found = False
                break
        if found and current is not None:
            return current
    return None


_LANGUAGE_TEXTS = {
    "en": {
        "expenses": "Total expenses for this month are {amount}.",
        "income": "Total income received this month is {amount}.",
        "budget": "Current budget is {budget} and remaining budget is {remaining} (used {used}).",
        "remaining_budget": "Your remaining budget this month is {remaining}.",
        "debt": "Total outstanding debt principal is {amount}.",
        "emi": "Total upcoming EMI obligations are {amount}.",
        "savings": "Savings progress: {summary}.",
        "highest": "Your highest spending category this month is {category} at {amount}.",
        "comparison": "This month's spending is {current} compared with {previous} last month ({change}).",
        "missing": "I don't have verified data for that yet. Try again after adding records.",
        "cash_flow": "Your available cash flow this month is {amount}.",
        "category_breakdown": "Your category-wise spending this month is: {breakdown}.",
        "upcoming_payments": "Upcoming payments due soon: {summary}.",
        "greeting": "Hello! I am Finvora AI in offline rule-based mode (external AI is currently unavailable). I can answer verified questions about your income, expenses, budgets, savings, debt, EMIs, cash flow, category spending, upcoming payments and monthly comparisons.",
        "help": "In offline rule-based mode I can answer total expenses, total income, budget, remaining budget, outstanding debt, upcoming EMI, savings progress, highest category and monthly comparisons. I can also prepare a basic expense preview for confirmation.",
        "preview": "Expense preview: {items}. Total: {total}. Nothing has been saved yet; please confirm in Finvora AI.",
        "unsupported": "I can only answer supported financial questions in offline rule-based mode. Advanced AI is unavailable right now.",
        "edu_expense_tracker": "An expense tracker is a simple record of money going out: what you spent, when, the category and the amount. It helps you see spending patterns, compare months and stay within a budget. In Finvora you add each expense once and the dashboard summarises it.",
        "edu_budget": "Monthly budgeting means planning how your income will be used before the month starts. A common starting point is needs, wants and savings. List fixed bills first, estimate variable costs like food and travel, then decide a realistic savings target. Review actual spending at month end and adjust the next month.",
        "edu_savings": "To plan savings, start with a clear goal and target amount, set aside a fixed amount each month, and build a small emergency fund first. Automate transfers if possible, track contributions regularly, and avoid locking money you may need for essentials.",
        "edu_emi": "An EMI (Equated Monthly Instalment) is a fixed monthly payment that repays loan principal plus interest over a set tenure. The standard formula is EMI = P × r × (1+r)^n / ((1+r)^n − 1), where P is the loan amount, r is the monthly interest rate (annual rate ÷ 12 ÷ 100) and n is the number of months.",
        "edu_expense_management": "To manage expenses better: categorise every purchase, separate needs from wants, set a monthly limit per category, review spending weekly, cancel unused subscriptions, and build a small buffer for irregular bills. Small consistent changes usually work better than sudden cuts.",
    },
    "tanglish": {
        "expenses": "Indha maasam total selavu {amount}.",
        "income": "Indha maasam vandha total income {amount}.",
        "budget": "Current budget {budget}, remaining budget {remaining} (used {used}).",
        "remaining_budget": "Indha maasam remaining budget {remaining}.",
        "debt": "Total outstanding debt principal {amount}.",
        "emi": "Upcoming EMI obligations total {amount}.",
        "savings": "Savings progress: {summary}.",
        "highest": "Indha maasam highest spending category {category}, amount {amount}.",
        "comparison": "Indha maasam selavu {current}; last month {previous} ({change}).",
        "missing": "Indha question ku verified data innum illa. Records add pannitu try pannunga.",
        "cash_flow": "Indha maasam available cash flow {amount}.",
        "category_breakdown": "Indha maasam category-wise spending: {breakdown}.",
        "upcoming_payments": "Seekiram vara koodiya payments: {summary}.",
        "greeting": "Vanakkam! Naan Finvora AI offline rule-based mode (external AI ippothu available illa). Income, expense, budget, debt, EMI, savings, cash flow, monthly comparison pathi verified answers solla mudiyum.",
        "help": "Offline rule-based mode la total expense, income, budget, remaining budget, outstanding debt, upcoming EMI, savings progress, highest category, monthly comparison kekkalaam. Basic expense preview kum prepare pannalaam.",
        "preview": "Expense preview: {items}. Total: {total}. Ithu innum save aagala; Finvora AI la confirm pannunga.",
        "unsupported": "Offline rule-based mode la supported financial questions ku mattum answer solla mudiyum. Advanced AI ippothu available illa.",
        "edu_expense_tracker": "Expense tracker na, neenga selavu pannadha money pathi record: enna, eppo, entha category, evlo amount. Ithu spending pattern paakka, month compare panna, budget la irukka help pannum. Finvora la each expense add pannina dashboard summary kaatum.",
        "edu_budget": "Monthly budget na, month start aagum munnadi income eppadi use pannanum nu plan panradhu. Fixed bills first list pannunga, food/travel madhiri variable cost estimate pannunga, aprom realistic savings target decide pannunga. Month end la actual spending paathu next month adjust pannunga.",
        "edu_savings": "Savings plan panna, clear goal and target amount vaikkanum, every month fixed amount save pannanum, first emergency fund build pannunga. Mudinja auto-transfer use pannunga, contributions regular ah track pannunga, essentials ku venum money la lock pannaadhinga.",
        "edu_emi": "EMI (Equated Monthly Instalment) na loan principal plus interest ah fixed tenure la repay panna monthly fixed payment. Formula: EMI = P × r × (1+r)^n / ((1+r)^n − 1). Inga P loan amount, r monthly interest rate (annual rate ÷ 12 ÷ 100), n total months.",
        "edu_expense_management": "Expenses better ah manage panna: every purchase ah category pannunga, needs vs wants separate pannunga, category ku monthly limit vaikkanum, weekly ah spending review pannunga, use aagadha subscriptions cancel pannunga, irregular bills ku small buffer vaikkanum. Chinna consistent changes periya sudden cuts ah vida better.",
    },
    "ta": {
        "expenses": "இந்த மாதம் மொத்த செலவு {amount}.",
        "income": "இந்த மாதம் பெற்ற மொத்த வருமானம் {amount}.",
        "budget": "தற்போதைய பட்ஜெட் {budget}, மீதமுள்ள பட்ஜெட் {remaining} (பயன்படுத்தியது {used}).",
        "remaining_budget": "இந்த மாதம் மீதமுள்ள பட்ஜெட் {remaining}.",
        "debt": "மொத்த நிலுவை கடன் அசல் {amount}.",
        "emi": "வரவிருக்கும் மொத்த EMI கடமைகள் {amount}.",
        "savings": "சேமிப்பு முன்னேற்றம்: {summary}.",
        "highest": "இந்த மாதம் அதிக செலவு செய்த பிரிவு {category}, தொகை {amount}.",
        "comparison": "இந்த மாத செலவு {current}; கடந்த மாதம் {previous} ({change}).",
        "missing": "இந்தக் கேள்விக்கு உறுதிப்படுத்தப்பட்ட தரவு இன்னும் இல்லை. பதிவுகளைச் சேர்த்த பிறகு முயற்சிக்கவும்.",
        "cash_flow": "இந்த மாதம் கிடைக்கும் பணப்புழக்கம் (cash flow) {amount}.",
        "category_breakdown": "இந்த மாத பிரிவு வாரியான செலவு: {breakdown}.",
        "upcoming_payments": "விரைவில் செலுத்த வேண்டியவை: {summary}.",
        "greeting": "வணக்கம்! நான் ஆஃப்லைன் விதி அடிப்படையிலான Finvora AI (வெளிப்புற AI இப்போது கிடைக்கவில்லை). வருமானம், செலவு, பட்ஜெட், கடன், EMI, சேமிப்பு, பணப்புழக்கம், மாத ஒப்பீடு பற்றிய உறுதிப்படுத்தப்பட்ட பதில்களை வழங்க முடியும்.",
        "help": "ஆஃப்லைன் விதி முறையில் மொத்த செலவு, வருமானம், பட்ஜெட், மீதமுள்ள பட்ஜெட், நிலுவை கடன், வரவிருக்கும் EMI, சேமிப்பு முன்னேற்றம், அதிக செலவு பிரிவு, மாத ஒப்பீடு ஆகியவற்றுக்கு பதில் அளிக்க முடியும். அடிப்படை செலவு முன்னோட்டத்தையும் தயார் செய்ய முடியும்.",
        "preview": "செலவு முன்னோட்டம்: {items}. மொத்தம்: {total}. இன்னும் சேமிக்கப்படவில்லை; Finvora AI-ல் உறுதிப்படுத்தவும்.",
        "unsupported": "ஆஃப்லைன் விதி முறையில் ஆதரிக்கப்படும் நிதி கேள்விகளுக்கு மட்டுமே பதில் அளிக்க முடியும். மேம்பட்ட AI இப்போது கிடைக்கவில்லை.",
        "edu_expense_tracker": "செலவு கண்காணிப்பு என்பது எங்கு, எப்போது, எந்தப் பிரிவில், எவ்வளவு பணம் செலவழித்தீர்கள் என்பதைப் பதிவு செய்வது. இது செலவுப் பழக்கங்களைப் பார்க்கவும், மாதங்களை ஒப்பிடவும், பட்ஜெட்டில் இருக்கவும் உதவுகிறது. Finvora-இல் ஒவ்வொரு செலவையும் பதிவு செய்தால் டாஷ்போர்டு சுருக்கத்தைக் காட்டும்.",
        "edu_budget": "மாதாந்திர பட்ஜெட் என்பது மாதம் தொடங்கும் முன் உங்கள் வருமானத்தை எப்படி பயன்படுத்துவது என்பதைத் திட்டமிடுவது. முதலில் நிலையான பில்களைப் பட்டியலிடுங்கள், உணவு மற்றும் பயணம் போன்ற மாறும் செலவுகளை மதிப்பிடுங்கள், பிறகு நடைமுறை சேமிப்பு இலக்கை நிர்ணயியுங்கள். மாத இறுதியில் உண்மையான செலவைப் பார்த்து அடுத்த மாதத்திற்குத் திருத்துங்கள்.",
        "edu_savings": "சேமிப்பைத் திட்டமிட தெளிவான இலக்கும் தொகையும் வைத்துக்கொள்ளுங்கள், ஒவ்வொரு மாதமும் நிலையான தொகையைச் சேமியுங்கள், முதலில் அவசர நிதியை உருவாக்குங்கள். முடிந்தால் தானியங்கி பணப்பரிமாற்றத்தைப் பயன்படுத்துங்கள், சேமிப்பைத் தொடர்ந்து கண்காணியுங்கள், அத்தியாவசியத் தேவைகளுக்கான பணத்தை பூட்டி வைக்க வேண்டாம்.",
        "edu_emi": "EMI (சம மாதாந்திர தவணை) என்பது கடன் அசல் மற்றும் வட்டியைக் குறிப்பிட்ட காலத்தில் திருப்பிச் செலுத்தும் நிலையான மாதாந்திர தொகை. சூத்திரம்: EMI = P × r × (1+r)^n / ((1+r)^n − 1). இங்கு P கடன் தொகை, r மாத வட்டி விகிதம் (ஆண்டு விகிதம் ÷ 12 ÷ 100), n மொத்த மாதங்கள்.",
        "edu_expense_management": "செலவுகளை சிறப்பாக நிர்வகிக்க: ஒவ்வொரு கொள்முதலையும் பிரிவுகளாகப் பிரிக்கவும், தேவை மற்றும் ஆசையை வேறுபடுத்தவும், ஒவ்வொரு பிரிவுக்கும் மாத வரம்பு வைக்கவும், வாரந்தோறும் செலவை மதிப்பாய்வு செய்யவும், பயன்படுத்தாத சந்தாக்களை ரத்து செய்யவும், ஒழுங்கற்ற பில்களுக்கு சிறிய இருப்பு வைக்கவும். சிறிய தொடர்ச்சியான மாற்றங்கள் திடீர் குறைப்புகளை விட சிறந்தவை.",
    },
}


def _texts(language: str) -> Dict[str, str]:
    return _LANGUAGE_TEXTS.get(normalize_language(language), _LANGUAGE_TEXTS["en"])


class RulesProvider(AIProvider):
    name = "rules"
    supports_streaming = True

    def generate_response(self, messages, stop_event=None, **options) -> str:
        try:
            validated = validate_messages(messages, max_chars=16000)
        except ValueError as exc:
            raise AIProviderBadRequest(str(exc)) from exc
        check_cancelled(stop_event)
        user_text = ""
        for item in reversed(validated):
            if item["role"] == "user":
                user_text = item["content"]
                break
        if not user_text:
            raise AIProviderBadRequest("No user message to answer.")
        context = options.get("financial_context")
        response = self._answer(user_text, context, options)
        notice = options.get("notice")
        if notice:
            response = f"{str(notice).strip()}\n\n{response}"
        return sanitize_model_output(response)

    def stream_response(self, messages, stop_event=None, **options) -> Iterator[str]:
        full = self.generate_response(messages, stop_event=stop_event, **options)
        # Yield small chunks while honouring cancellation between chunks.
        size = 28
        for index in range(0, len(full), size):
            check_cancelled(stop_event)
            yield full[index : index + size]

    def check_health(self) -> Dict[str, Any]:
        return {
            "provider": "rules",
            "ok": True,
            "available": True,
            "status_code": "rules",
            "label": "Rule-based Mode",
            "reason": "Deterministic offline rules are active.",
        }

    def get_model_info(self) -> Dict[str, Any]:
        return {
            "provider": "rules",
            "model": "rule-based-v1",
            "installed": True,
            "deterministic": True,
        }

    def extract_structured_data(self, prompt, schema=None, stop_event=None, **options) -> Any:
        check_cancelled(stop_event)
        if not isinstance(prompt, str) or not prompt.strip():
            raise AIProviderBadRequest("Prompt is required.")
        items = self._extract_basic_expenses(prompt)
        if not items:
            raise AIProviderBadRequest("Could not extract structured expense items.")
        result: Dict[str, Any] = {"items": items, "total": str(sum((Decimal(i["amount"]) for i in items), _ZERO))}
        if isinstance(schema, dict) and "required" in schema:
            missing = [key for key in (schema.get("required") or []) if key not in result]
            if missing:
                raise AIProviderBadRequest("Extracted JSON is missing required fields.")
        return result

    # -- deterministic intent handling ------------------------------------
    def _answer(self, text: str, context: Any, options: Dict[str, Any]) -> str:
        language = options.get("language") or detect_language(text)
        lang = normalize_language(language)
        t = _texts(lang)
        lowered = text.lower()
        is_tamil = lang == "ta"

        def contains(*words: str) -> bool:
            return any(word in lowered for word in words)

        stripped = lowered.strip(" .!?")
        if (
            contains("hello", "hi ", "vanakkam", "வணக்கம்")
            or stripped in {"hi", "help", "what can you do", "what can you help with"}
            or contains("உதவி")
        ):
            return (
                t["help"]
                if stripped == "help" or contains("what can you", "உதவி")
                else t["greeting"]
            )

        if self._looks_like_expense_entry(text):
            preview = self._format_expense_preview(text, lang, t)
            if preview:
                return preview

        educational = self._education_answer(lowered, t)
        if educational:
            return educational

        # Expense total
        expense_markers = (
            "how much did i spend", "total expense", "total spend", "my expenses",
            "evlo selavu", "evvalavu selavu", "selavu pannirukken", "செலவு", "செலவு செய்துள்ளேன்",
        )
        if contains(*expense_markers) and not contains("category", "highest", "budget"):
            value = _context_value(
                context,
                "current_month.total_expenses",
                "total_expenses",
                "expenses.current_month",
            )
            amount = format_inr(value)
            return t["expenses"].format(amount=amount) if amount else t["missing"]

        # Income total
        income_markers = ("how much did i earn", "total income", "my income", "income evlo", "வருமானம்")
        if contains(*income_markers):
            value = _context_value(context, "current_month.total_income", "total_income", "income.current_month")
            amount = format_inr(value)
            return t["income"].format(amount=amount) if amount else t["missing"]

        # Remaining budget / budget
        if contains("remaining budget", "budget left", "budget balance", "meethi budget", "மீதமுள்ள பட்ஜெட்"):
            remaining = format_inr(_context_value(context, "current_month.remaining_budget", "remaining_budget"))
            return t["remaining_budget"].format(remaining=remaining) if remaining else t["missing"]
        if contains("budget", "பட்ஜெட்", "பட்ஜெட்"):
            budget = format_inr(_context_value(context, "current_month.budget_total", "budget_total", "budget"))
            remaining = format_inr(_context_value(context, "current_month.remaining_budget", "remaining_budget"))
            used = format_inr(_context_value(context, "current_month.budget_used", "budget_used"))
            if budget and remaining:
                return t["budget"].format(budget=budget, remaining=remaining, used=used or format_inr(0))
            return t["missing"]

        # Category-wise breakdown
        if contains("category-wise", "category wise", "by category", "category breakdown", "category spending", "all categories"):
            breakdown = _context_value(context, "current_month.category_breakdown", "category_breakdown")
            if isinstance(breakdown, list) and breakdown:
                parts = []
                for item in breakdown[:8]:
                    if not isinstance(item, dict):
                        continue
                    cat = str(item.get("category") or "Others")
                    amt = format_inr(item.get("amount"))
                    if amt:
                        parts.append(f"{cat} {amt}")
                if parts:
                    return t["category_breakdown"].format(breakdown="; ".join(parts))
            return t["missing"]

        # Highest category
        if contains("highest category", "highest spending", "most spent", "adhigam selavu", "அதிக செலவு"):
            category = _context_value(context, "current_month.highest_category.category", "highest_category.category")
            amount = format_inr(_context_value(context, "current_month.highest_category.amount", "highest_category.amount"))
            if category and amount:
                return t["highest"].format(category=category, amount=amount)
            return t["missing"]

        # Monthly comparison
        if contains("compare", "comparison", "last month", "previous month", "last maasam", "கடந்த மாதம்", "ஒப்பீடு"):
            current = format_inr(_context_value(context, "monthly_comparison.current", "comparison.current"))
            previous = format_inr(_context_value(context, "monthly_comparison.previous", "comparison.previous"))
            change = _context_value(context, "monthly_comparison.change_text", "comparison.change_text")
            if current and previous and change:
                return t["comparison"].format(current=current, previous=previous, change=change)
            return t["missing"]

        # Debt total
        if contains("outstanding debt", "total debt", "debt total", "how much debt", "kadam", "கடன்"):
            if contains("emi") or "emi" in lowered:
                value = format_inr(_context_value(context, "upcoming_emi_total", "current_month.upcoming_emi_total"))
                return t["emi"].format(amount=value) if value else t["missing"]
            value = format_inr(_context_value(context, "total_outstanding_debt", "debt.total_outstanding"))
            return t["debt"].format(amount=value) if value else t["missing"]

        # Available cash flow
        if contains("cash flow", "cashflow", "available cash", "surplus", "net cash"):
            value = format_inr(
                _context_value(
                    context,
                    "current_month.available_cash_flow",
                    "available_cash_flow",
                    "cash_flow",
                )
            )
            return t["cash_flow"].format(amount=value) if value else t["missing"]

        # Upcoming payments (distinct from EMI total when detailed data exists)
        if contains("upcoming payment", "upcoming bills", "due soon", "next payment"):
            summary_txt = _context_value(context, "upcoming_payments_text", "upcoming_payments_summary")
            if summary_txt:
                return t["upcoming_payments"].format(summary=str(summary_txt))
            total_due = format_inr(_context_value(context, "upcoming_payments_total", "upcoming_emi_total", "current_month.upcoming_emi_total"))
            if total_due:
                return t["emi"].format(amount=total_due)
            return t["missing"]

        # Upcoming EMI
        if contains("emi", "upcoming obligation"):
            value = format_inr(_context_value(context, "upcoming_emi_total", "current_month.upcoming_emi_total"))
            return t["emi"].format(amount=value) if value else t["missing"]

        # Savings progress / total savings
        if contains("savings progress", "savings goal", "emergency fund", "total savings", "my savings", "savings evlo", "சேமிப்பு"):
            summary = _context_value(context, "savings_summary_text", "savings.summary")
            if summary:
                return t["savings"].format(summary=summary)
            progress = _context_value(context, "savings_goals")
            if isinstance(progress, list) and progress:
                parts = []
                for goal in progress[:3]:
                    if not isinstance(goal, dict):
                        continue
                    name = str(goal.get("goal_name") or goal.get("name") or "Goal")
                    saved = format_inr(goal.get("saved_amount", goal.get("current_amount")))
                    target = format_inr(goal.get("target_amount"))
                    if saved and target:
                        parts.append(f"{name}: {saved} / {target}")
                if parts:
                    return t["savings"].format(summary="; ".join(parts))
            return t["missing"]

        return t["unsupported"]

    @staticmethod
    def _education_answer(lowered: str, texts: Dict[str, str]) -> Optional[str]:
        """Deterministic financial education replies that never use personal data."""

        def has(*phrases: str) -> bool:
            return any(phrase in lowered for phrase in phrases)

        if has(
            "what is an expense tracker", "what is expense tracker",
            "expense tracker", "expense என்றால்", "expense tracker na enna",
        ):
            return texts["edu_expense_tracker"]
        if has(
            "manage expenses", "manage my expenses", "expense management",
            "track expenses", "control expenses", "செலவுகளை நிர்வகிக்க",
            "selavu manage",
        ):
            return texts["edu_expense_management"]
        if has(
            "monthly budgeting", "budgeting", "what is a budget",
            "what is budget", "how to budget", "how to make a budget",
            "budget plan", "budget na enna", "budget என்றால்",
            "பட்ஜெட் என்றால்", "பட்ஜெட் என்பது",
        ):
            return texts["edu_budget"]
        if has(
            "plan my savings", "help me plan my savings", "plan savings",
            "how to save", "how to start saving", "what is savings",
            "what are savings", "savings என்றால்", "savings na enna",
            "சேமிப்பு என்றால்", "சேமிப்பு என்பது",
        ):
            return texts["edu_savings"]
        if has(
            "emi calculation", "emi calculations", "what is emi",
            "explain emi", "emi formula", "how is emi", "how emi",
            "emi என்றால்", "emi na enna", "emi பற்றி",
        ):
            return texts["edu_emi"]
        return None

    def _looks_like_expense_entry(self, text: str) -> bool:
        return bool(self._extract_basic_expenses(text))

    def _extract_basic_expenses(self, text: str) -> List[Dict[str, str]]:
        items: List[Dict[str, str]] = []
        # Ignore obvious question forms; this is only for basic entry statements.
        lowered = text.lower()
        if any(marker in lowered for marker in ("how much", "evlo", "evvalavu", "எவ்வளவு", "?")):
            return items
        segments = re.split(r"[,;\n]+|\band\b", text, flags=re.IGNORECASE)
        for segment in segments:
            piece = segment.strip().strip(".")
            if not piece:
                continue
            match = re.search(r"(?:₹|rs\.?\s*)?(\d+(?:\.\d{1,2})?)\s*(?:rupees?)?", piece, flags=re.IGNORECASE)
            if not match:
                continue
            amount, error = validate_transaction_amount(match.group(1))
            if error or amount is None:
                continue
            title = (piece[: match.start()] + " " + piece[match.end() :]).strip(" -:for")
            # Remove common lead-in verbs/date words for a readable title.
            title = re.sub(
                r"(?i)\b(innaiku|inniku|today|nethu|yesterday|i spent|spent|paid|for|on)\b",
                " ",
                title,
            )
            title = re.sub(r"\s+", " ", title).strip(" .,-:")
            if not title:
                continue
            items.append({"title": title[:120], "amount": str(amount)})
        return items

    def _format_expense_preview(self, text: str, lang: str, t: Dict[str, str]) -> str:
        items = self._extract_basic_expenses(text)
        if not items:
            return ""
        parts = []
        total = _ZERO
        for item in items:
            amount = Decimal(item["amount"])
            total += amount
            parts.append(f"{item['title']} {format_inr(amount)}")
        return t["preview"].format(items=", ".join(parts), total=format_inr(total))
