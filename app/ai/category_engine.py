"""Deterministic category suggestion engine with per-user learned corrections.

Existing Cloud Expense Tracker categories are used unchanged:
Food, Travel, Shopping, Bills, Others (with income categories from models).
Priority: user-specific correction -> deterministic keywords -> fallback.
"""

import re
from typing import Optional

from app.utils.database import db
from app.models import CATEGORIES, AICategoryPreference

# Keywords map to the project's existing expense categories. Sub-categories
# such as Transport / Utilities / Housing / Healthcare are represented by the
# closest existing bucket so budgets and reports stay consistent.
CATEGORY_KEYWORDS = {
    "Food": (
        "swiggy", "zomato", "biryani", "tea", "coffee", "lunch", "breakfast",
        "dinner", "snack", "snacks", "grocery", "groceries", "restaurant",
        "cafe", "bakery", "milk", "vegetable", "vegetables", "fruit", "fruits",
        "food", "meal", "pizza", "burger", "dosa", "idli", "hotel", "mess",
        "canteen", "juice", "chips", "chocolate", "ice cream",
        "உணவு", "சாப்பாடு", "டீ", "காபி", "பிரியாணி", "மளிகை", "சிற்றுண்டி",
    ),
    "Travel": (
        "petrol", "diesel", "rapido", "uber", "ola", "metro", "bus", "train",
        "auto", "cab", "taxi", "flight", "travel", "fuel", "parking", "toll",
        "bike", "car", "ticket", "tickets", "ferry", "irctc",
        "பெட்ரோல்", "டீசல்", "பஸ்", "ரயில்", "மெட்ரோ", "பயணம்", "ஆட்டோ", "டிக்கெட்",
    ),
    "Shopping": (
        "amazon", "flipkart", "myntra", "ajio", "meesho", "clothes", "dress",
        "shoes", "shopping", "mall", "gadget", "electronics", "laptop",
        "mobile", "phone", "headphones", "furniture", "decor", "gift",
        "அமேசான்", "ஷாப்பிங்", "துணி", "ஆடை", "கடை",
    ),
    "Bills": (
        "jio", "airtel", "vi", "bsnl", "electricity", "current bill", "power bill",
        "water bill", "gas bill", "internet", "broadband", "wifi", "recharge",
        "mobile bill", "phone bill", "mobile recharge", "rent", "maintenance", "insurance", "bill", "bills",
        "postpaid", "prepaid", "dth", "piped gas", "utility",
        "மின்சாரம்", "ரீசார்ஜ்", "இணையம்", "வாடகை", "பில்",
    ),
    "Others": (
        "netflix", "spotify", "prime video", "hotstar", "movie", "cinema",
        "pharmacy", "hospital", "doctor", "medicine", "medical", "clinic",
        "lab", "gym", "education", "school", "college", "course", "book",
        "books", "donation", "repair", "salon", "subscription",
        "மருந்து", "மருத்துவர்", "மருத்துவம்", "சினிமா", "படம்", "புத்தகம்",
    ),
}

_INCOME_KEYWORDS = (
    ("Salary", ("salary", "payroll", "wage", "wages", "சம்பளம்")),
    ("Freelancing", ("freelance", "freelancer", "freelancing", "consulting", "consultancy", "project payment")),
    ("Delivery Partner", ("delivery", "swiggy delivery", "zomato delivery", "zepto", "blinkit", "courier")),
    ("Business", ("business", "shop sales", "sales income", "client payment", "வணிகம்")),
    ("Bonus", ("bonus", "incentive", "appraisal", "gift", "போனஸ்")),
    ("Interest", ("interest", "fd interest", "savings interest", "வட்டி")),
    ("Rental Income", ("rental", "rent received", "house rent", "வாடகை வருமானம்")),
)

_EMPTY_WORDS = {
    "spent", "spend", "paid", "pay", "for", "on", "to", "towards", "at", "in",
    "the", "a", "an", "of", "my", "today", "yesterday", "innaiku", "nethu",
    "mudhanethu", "i", "we", "pannaen", "panren", "potan", "poten", "ku",
    "save", "saved", "add", "added", "received", "got", "credited", "credit",
    "income", "expense", "amount", "rs", "inr",
}


def normalize_keyword(text: str) -> str:
    cleaned = re.sub(r"[^\w\u0b80-\u0bff\s]", " ", (text or "").lower())
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:120]


def _keyword_in_text(keyword: str, normalized_text: str) -> bool:
    if not keyword:
        return False
    if keyword in normalized_text:
        # ASCII keywords use word boundaries to avoid 'tea' inside 'steam'.
        if keyword.isascii():
            return bool(
                re.search(r"(?<![a-z0-9])" + re.escape(keyword) + r"(?![a-z0-9])", normalized_text)
            )
        return True
    return False


def load_user_preferences(user_id):
    if not user_id:
        return []
    try:
        rows = (
            AICategoryPreference.query.filter_by(user_id=user_id)
            .order_by(AICategoryPreference.updated_at.desc())
            .all()
        )
        return [(row.keyword, row.category) for row in rows if row.category in CATEGORIES]
    except Exception:
        return []


def suggest_category(user_id, title, description=""):
    """Return (category, source) using learned prefs then deterministic keywords."""

    combined = normalize_keyword(f"{title or ''} {description or ''}")
    if not combined:
        return "Others", "fallback"
    for keyword, category in load_user_preferences(user_id):
        if _keyword_in_text(keyword, combined) or combined == keyword:
            return category, "user_preference"
    tokens = [token for token in combined.split() if token not in _EMPTY_WORDS]
    search_text = " ".join(tokens) if tokens else combined
    category_order = ("Food", "Travel", "Shopping", "Bills", "Others")
    matches = []
    for category_index, category in enumerate(category_order):
        for keyword in CATEGORY_KEYWORDS.get(category, ()):
            if _keyword_in_text(keyword, search_text) or _keyword_in_text(keyword, combined):
                # Prefer longer/more specific keywords (e.g. "mobile recharge"
                # over "mobile") while keeping deterministic category order as
                # the tie-breaker.
                matches.append((len(keyword), -category_index, category))
    if matches:
        matches.sort(reverse=True)
        return matches[0][2], "keyword"
    return "Others", "fallback"


def detect_expense_category_mention(text):
    """Return an existing expense category mentioned in a query, or None."""

    normalized = normalize_keyword(text)
    if not normalized:
        return None
    # Check explicit category names first, then domain keywords.
    for category in CATEGORIES:
        if _keyword_in_text(category.lower(), normalized):
            return category
    for category in ("Food", "Travel", "Shopping", "Bills", "Others"):
        for keyword in CATEGORY_KEYWORDS.get(category, ()):
            if _keyword_in_text(keyword, normalized):
                return category
    # "Petrol" etc. should resolve to Travel, never Food due to substring hits.
    return None


def suggest_income_category(title, description="", raw_text=""):
    combined = normalize_keyword(f"{title or ''} {description or ''} {raw_text or ''}")
    for category, keywords in _INCOME_KEYWORDS:
        for keyword in keywords:
            if _keyword_in_text(keyword, combined):
                return category
    return "Other"


def record_category_correction(user_id, title, category):
    """Persist a user correction (no commit here; caller commits transaction)."""

    if category not in CATEGORIES or not user_id:
        return None
    keyword = normalize_keyword(title)
    if not keyword:
        return None
    row = AICategoryPreference.query.filter_by(
        user_id=user_id, keyword=keyword
    ).first()
    if row is None:
        row = AICategoryPreference(
            user_id=user_id, keyword=keyword, category=category
        )
        db.session.add(row)
    else:
        row.category = category
    return row


def clear_user_preferences(user_id):
    AICategoryPreference.query.filter_by(user_id=user_id).delete(
        synchronize_session=False
    )
