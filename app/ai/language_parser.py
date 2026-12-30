"""Deterministic language, date and payment-method parsing for ASTRA.

All dates use Asia/Kolkata (IST) by default. This module performs no network or
database I/O and is shared by the intent router, transaction parser and
financial context helpers.
"""

import re
from datetime import date, datetime, timedelta, timezone

try:  # Python 3.9+ stdlib timezone database
    from zoneinfo import ZoneInfo

    IST = ZoneInfo("Asia/Kolkata")
except Exception:  # pragma: no cover - fallback when tzdata is unavailable
    IST = timezone(timedelta(hours=5, minutes=30), "IST")

_WEEKDAYS = {
    "monday": 0,
    "mon": 0,
    "tuesday": 1,
    "tue": 1,
    "tues": 1,
    "wednesday": 2,
    "wed": 2,
    "thursday": 3,
    "thu": 3,
    "thur": 3,
    "thurs": 3,
    "friday": 4,
    "fri": 4,
    "saturday": 5,
    "sat": 5,
    "sunday": 6,
    "sun": 6,
}

_RELATIVE_DATE_PATTERNS = (
    (
        "day_before_yesterday",
        re.compile(
            r"(?i)(?:\bday\s+before\s+yesterday\b|\bmundhanethu\b|\bmunnethu\b|"
            r"நேற்று\s*முன்தினம்|முன்தினம்)"
        ),
    ),
    (
        "yesterday",
        re.compile(
            r"(?i)(?:\byesterday\b|\bnethu\b|\bnetthu\b|\bnethikku\b|\bnetthikku\b|நேற்று|நேத்து)"
        ),
    ),
    (
        "today",
        re.compile(
            r"(?i)(?:\btoday\b|\binnaiku\b|\binniku\b|\binnaikku\b|\binnikku\b|\bindha\s+naal\b|\bintha\s+naal\b|இன்று|இன்னைக்கு)"
        ),
    ),
    (
        "tomorrow",
        re.compile(
            r"(?i)(?:\btomorrow\b|\bnaalai\b|\bnaalaiku\b|\bnaaliku\b|நாளை|நாளைக்கு)"
        ),
    ),
)

_LAST_WEEKDAY_RE = re.compile(
    r"(?i)\blast\s+(" + "|".join(sorted(_WEEKDAYS, key=len, reverse=True)) + r")\b"
)

_ISO_DATE_RE = re.compile(r"\b(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})\b")
_DMY_DATE_RE = re.compile(r"\b(\d{1,2})[-/.](\d{1,2})[-/.](\d{2,4})\b")
_MONTH_NAMES = {
    "jan": 1,
    "january": 1,
    "feb": 2,
    "february": 2,
    "mar": 3,
    "march": 3,
    "apr": 4,
    "april": 4,
    "may": 5,
    "jun": 6,
    "june": 6,
    "jul": 7,
    "july": 7,
    "aug": 8,
    "august": 8,
    "sep": 9,
    "sept": 9,
    "september": 9,
    "oct": 10,
    "october": 10,
    "nov": 11,
    "november": 11,
    "dec": 12,
    "december": 12,
}
_MONTH_NAMES_RE = "|".join(sorted(_MONTH_NAMES, key=len, reverse=True))
_DMY_MONTH_RE = re.compile(
    r"(?i)\b(\d{1,2})(?:st|nd|rd|th)?\s+(" + _MONTH_NAMES_RE + r")(?:\s+(\d{4}))?\b"
)
_MONTH_DMY_RE = re.compile(
    r"(?i)\b(" + _MONTH_NAMES_RE + r")\s+(\d{1,2})(?:st|nd|rd|th)?(?:\s+(\d{4}))?\b"
)

_PAYMENT_PATTERNS = (
    ("UPI", re.compile(r"(?i)\b(?:upi|gpay|google\s*pay|phonepe|paytm|bhim)\b")),
    ("Debit Card", re.compile(r"(?i)\bdebit\s*card\b")),
    ("Credit Card", re.compile(r"(?i)\bcredit\s*card\b")),
    ("Card", re.compile(r"(?i)\bcard\b")),
    ("Cash", re.compile(r"(?i)\b(?:cash|kasu|பணம்)\b")),
    ("Net Banking", re.compile(r"(?i)\b(?:net\s*banking|neft|imps|bank\s*transfer)\b")),
    ("Wallet", re.compile(r"(?i)\bwallet\b")),
)

_DATE_TOKEN_HINT_RE = re.compile(
    r"(?i)\b(?:tomorrow|next\s+(?:week|month|monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b"
)


def now_ist():
    """Return timezone-aware current datetime in Asia/Kolkata."""

    return datetime.now(IST)


def today_ist():
    """Return today's date in Asia/Kolkata."""

    return now_ist().date()


def _safe_date(year, month, day, ambiguity):
    try:
        return date(int(year), int(month), int(day))
    except (TypeError, ValueError):
        ambiguity.append("invalid_calendar_date")
        return None


def parse_date_expression(text, today=None, allow_future=False):
    """Extract one date expression from text.

    Returns dict:
        date: resolved date or None
        remaining: text with the date phrase removed
        phrase: matched expression (safe to display)
        ambiguous: bool for invalid/unsupported date expressions
        reason: short machine-readable reason when ambiguous
    """

    if today is None:
        today = today_ist()
    original = text if isinstance(text, str) else ""
    working = original
    result = {
        "date": None,
        "remaining": original,
        "phrase": "",
        "ambiguous": False,
        "reason": "",
    }

    # Explicit 4-digit-year date first.
    match = _ISO_DATE_RE.search(working)
    if match:
        ambiguity = []
        parsed = _safe_date(match.group(1), match.group(2), match.group(3), ambiguity)
        result["remaining"] = (working[: match.start()] + " " + working[match.end() :]).strip()
        result["phrase"] = match.group(0)
        if parsed is None:
            result["ambiguous"] = True
            result["reason"] = "invalid_calendar_date"
        result["date"] = parsed
        return result

    # Day-month-year or day-month-year variants.
    for regex, order in ((_DMY_DATE_RE, "dmy"), (_DMY_MONTH_RE, "dmy_month"), (_MONTH_DMY_RE, "month_dmy")):
        match = regex.search(working)
        if not match:
            continue
        ambiguity = []
        if order == "dmy":
            day, month, year = match.group(1), match.group(2), match.group(3)
            if len(year) == 2:
                year = "20" + year
        elif order == "dmy_month":
            day = match.group(1)
            month = _MONTH_NAMES[match.group(2).lower()]
            year = match.group(3) or str(today.year)
        else:
            month = _MONTH_NAMES[match.group(1).lower()]
            day = match.group(2)
            year = match.group(3) or str(today.year)
        parsed = _safe_date(year, month, day, ambiguity)
        if parsed is not None and parsed > today + timedelta(days=366):
            # Year omitted and a future date looks implausible; keep as parsed
            # only if it is close, otherwise treat as ambiguous.
            ambiguity.append("date_in_future")
            parsed = None
        result["remaining"] = (working[: match.start()] + " " + working[match.end() :]).strip()
        result["phrase"] = match.group(0)
        if parsed is None:
            result["ambiguous"] = True
            result["reason"] = ambiguity[0] if ambiguity else "invalid_date"
        result["date"] = parsed
        return result

    match = _LAST_WEEKDAY_RE.search(working)
    if match:
        target = _WEEKDAYS[match.group(1).lower()]
        days_since = (today.weekday() - target) % 7
        if days_since == 0:
            days_since = 7
        result["date"] = today - timedelta(days=days_since)
        result["remaining"] = (working[: match.start()] + " " + working[match.end() :]).strip()
        result["phrase"] = match.group(0)
        return result

    for preset, regex in _RELATIVE_DATE_PATTERNS:
        match = regex.search(working)
        if not match:
            continue
        result["remaining"] = (working[: match.start()] + " " + working[match.end() :]).strip()
        result["phrase"] = match.group(0)
        if preset == "today":
            result["date"] = today
        elif preset == "yesterday":
            result["date"] = today - timedelta(days=1)
        elif preset == "day_before_yesterday":
            result["date"] = today - timedelta(days=2)
        elif preset == "tomorrow":
            result["date"] = today + timedelta(days=1)
            if not allow_future:
                result["ambiguous"] = True
                result["reason"] = "future_relative_date"
        return result

    future = _DATE_TOKEN_HINT_RE.search(working)
    if future:
        result["ambiguous"] = True
        result["reason"] = "unsupported_relative_date"
        result["phrase"] = future.group(0)
        result["remaining"] = (working[: future.start()] + " " + working[future.end() :]).strip()
    return result


def extract_payment_method(text):
    """Return (payment_method, cleaned_text, matched) without altering amounts."""

    working = text if isinstance(text, str) else ""
    for method, regex in _PAYMENT_PATTERNS:
        match = regex.search(working)
        if not match:
            continue
        cleaned = (working[: match.start()] + " " + working[match.end() :]).strip()
        return method, cleaned, True
    return "", working, False


def detect_date_preset(text):
    """Detect a period phrase (not a single transaction date)."""

    normalized = re.sub(r"[?!,.;:]+", " ", (text or "").lower())
    lowered = f" {' '.join(normalized.split())} "
    if any(
        key in lowered
        for key in (
            " last month ",
            " previous month ",
            " last maasam ",
            " last masam ",
            " kada maasam ",
            " kada masam ",
            " pona masam ",
            " கடந்த மாதம் ",
            " கடந்த மாசம் ",
            " முந்தைய மாதம் ",
            " pona maasam ",
        )
    ):
        return "previous_month"
    if any(
        key in lowered
        for key in (
            " this month ",
            " current month ",
            " indha maasam ",
            " intha maasam ",
            " indha masam ",
            " intha masam ",
            " indha month ",
            " this maasam ",
            "antha maasam ",
            " இந்த மாதம் ",
            " இந்த மாசம் ",
        )
    ):
        return "current_month"
    if any(
        key in lowered
        for key in (
            " last week ",
            " previous week ",
            " past week ",
            " kada vaaram ",
            " kada varam ",
            " pona vaaram ",
            " pona varam ",
            " கடந்த வாரம் ",
        )
    ):
        return "last_week"
    if any(
        key in lowered
        for key in (
            " last 3 months ",
            " last three months ",
            " past 3 months ",
            " past three months ",
            " kada 3 maasam ",
            " kada moonu maasam ",
            " கடந்த 3 மாதங்கள் ",
            " கடந்த மூன்று மாதங்கள் ",
        )
    ):
        return "last_3_months"
    if any(
        key in lowered
        for key in (
            " last 6 months ",
            " last six months ",
            " past 6 months ",
            " past six months ",
            " kada 6 maasam ",
            " kada aaru maasam ",
            " கடந்த 6 மாதங்கள் ",
            " கடந்த ஆறு மாதங்கள் ",
        )
    ):
        return "last_6_months"
    if any(
        key in lowered
        for key in (
            " last year ",
            " previous year ",
            " kada varudam ",
            " kada varusham ",
            " last varudam ",
            " கடந்த ஆண்டு ",
        )
    ):
        return "previous_year"
    if any(
        key in lowered
        for key in (
            " this year ",
            " current year ",
            " indha varudam ",
            " intha varudam ",
            " இந்த ஆண்டு ",
        )
    ):
        return "current_year"
    return None


def date_range_for_preset(preset, today=None):
    """Return inclusive (start_date, end_date) for a supported period preset."""

    if today is None:
        today = today_ist()
    if preset == "previous_month":
        year, month = today.year, today.month - 1
        if month == 0:
            year -= 1
            month = 12
        start = date(year, month, 1)
        if month == 12:
            end = date(year, 12, 31)
        else:
            end = date(year, month + 1, 1) - timedelta(days=1)
        return start, end
    if preset == "last_week":
        end = today - timedelta(days=today.weekday() + 1)
        start = end - timedelta(days=6)
        return start, end
    if preset == "previous_year":
        return date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
    if preset == "current_year":
        return date(today.year, 1, 1), date(today.year, 12, 31)
    if preset == "last_3_months":
        year, month = today.year, today.month - 2
        while month <= 0:
            month += 12
            year -= 1
        return date(year, month, 1), today
    if preset == "last_6_months":
        year, month = today.year, today.month - 5
        while month <= 0:
            month += 12
            year -= 1
        return date(year, month, 1), today
    # default: current month
    start = date(today.year, today.month, 1)
    if today.month == 12:
        end = date(today.year, 12, 31)
    else:
        end = date(today.year, today.month + 1, 1) - timedelta(days=1)
    return start, end
