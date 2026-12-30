"""Deterministic natural-language transaction parser for ASTRA.

Extracts multiple transactions, Indian currency formats, dates and payment
methods without calling a language model. Model output is never trusted to
write directly to the database: parsed items are validated and always become
a preview that requires explicit user confirmation.
"""

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from app.ai.category_engine import (
    normalize_keyword,
    suggest_category,
    suggest_income_category,
)
from app.ai.language_parser import (
    extract_payment_method,
    parse_date_expression,
    today_ist,
)
from app.ai.validators import validate_transaction_amount

_TWO_PLACES = Decimal("0.01")

_AMOUNT_RE = re.compile(
    r"(?<![\d.,])"
    r"(?P<sign>-)?"
    r"(?:(?:₹|rs\.?|inr)\s*)?"
    r"(?P<num>(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d{1,2})?)"
    r"(?:\s*(?P<mult>k|thousand|lakhs?|lacs?))?"
    r"(?:\s*(?:rupees?|rs\.?|ரூபாய்|ரூ\.?))?",
    re.IGNORECASE,
)

_UNIT_AFTER_RE = re.compile(
    r"^\s*(?:%|percent|per\s*cent|months?|days?|years?|weeks?|installments?|"
    r"emis?|kg|kgs|g|gm|grams?|l|litre|litres?|liter|liters?|ml|km|kms|"
    r"hours?|hrs?|mins?|minutes?|times|people|persons?|items?|pcs|pieces?|"
    r"plates?|cups?|bottles?|packs?|packets?|servings?|tables?|rooms?|"
    r"மாதம்|மாதங்கள்|நாள்|நாட்கள்|ஆண்டு|ஆண்டுகள்|சதவீதம்|பேர்|பொருட்கள்)\b",
    re.IGNORECASE,
)

_SEGMENT_SPLIT_RE = re.compile(
    r"\s*[;\n]\s*|\s*,\s*(?!\d)|\s+(?:and|&|மற்றும்)\s+",
    re.IGNORECASE,
)

_FILLER_WORDS = (
    "i spent", "spent", "i paid", "paid", "pay", "purchase", "bought",
    "for", "on", "towards", "to", "at", "in", "the", "a", "an", "of", "my",
    "today", "yesterday", "day before yesterday", "innaiku", "inniku",
    "innaikku", "innikku", "nethu", "netthu", "nethikku", "netthikku",
    "mundhanethu", "munnethu", "இன்று", "நேற்று",
    "முன்தினம்", "pannaen", "panren", "poten", "potan", "ku", "la",
    "selavu", "செலவு", "save",
    "saved", "add", "added", "received", "got", "credited",
    "credit", "income", "expense", "amount", "rs", "inr", "and",
)
_FILLER_RE = re.compile(
    r"^(?:" + "|".join(re.escape(word) for word in sorted(_FILLER_WORDS, key=len, reverse=True)) + r")\b[\s,:-]*",
    re.IGNORECASE,
)
_FILLER_TAIL_RE = re.compile(
    r"[\s,:-]*(?:\b(?:" + "|".join(re.escape(word) for word in sorted(_FILLER_WORDS, key=len, reverse=True)) + r")\b)$",
    re.IGNORECASE,
)


def _clean_title(raw):
    text = re.sub(r"\s+", " ", (raw or "").strip())
    text = text.strip(" .,;:-–—/")
    for _ in range(4):
        updated = _FILLER_RE.sub("", text).strip(" .,;:-–—/")
        if updated == text:
            break
        text = updated
    for _ in range(2):
        updated = _FILLER_TAIL_RE.sub("", text).strip(" .,;:-–—/")
        if updated == text:
            break
        text = updated
    return re.sub(r"\s+", " ", text).strip()[:120]


_ENTITY_FILLER = (
    "i paid", "paid", "i pay", "pay", "i spent", "spent", "pannaen", "panren",
    "poten", "potan", "saved", "save", "added", "add", "for", "on", "towards",
    "to", "at", "in", "the", "a", "an", "of", "my", "from", "via", "using",
    "and", "please", "ku", "la", "rs", "inr", "rupees", "amount",
)
_ENTITY_FILLER_RE = re.compile(
    r"^(?:" + "|".join(re.escape(w) for w in sorted(_ENTITY_FILLER, key=len, reverse=True)) + r")\b[\s,:-]*",
    re.IGNORECASE,
)
_ENTITY_TAIL_RE = re.compile(
    r"[\s,:-]*(?:\b(?:" + "|".join(re.escape(w) for w in sorted(_ENTITY_FILLER, key=len, reverse=True)) + r")\b)$",
    re.IGNORECASE,
)


def _clean_entity_target(raw):
    """Clean surrounding action words without stripping entity names like 'Credit card'."""

    text = re.sub(r"\s+", " ", (raw or "").strip())
    text = text.strip(" .,;:-–—/")
    for _ in range(4):
        updated = _ENTITY_FILLER_RE.sub("", text).strip(" .,;:-–—/")
        if updated == text:
            break
        text = updated
    for _ in range(3):
        updated = _ENTITY_TAIL_RE.sub("", text).strip(" .,;:-–—/")
        if updated == text:
            break
        text = updated
    return re.sub(r"\s+", " ", text).strip()[:200]


def _amount_from_match(match):
    if match.groupdict().get("sign"):
        return None, "invalid_amount"
    num_text = (match.group("num") or "").replace(",", "")
    mult = (match.group("mult") or "").lower()
    try:
        value = Decimal(num_text)
    except (InvalidOperation, ValueError):
        return None, "invalid_amount"
    if mult in {"k", "thousand"}:
        value *= Decimal("1000")
    elif mult in {"lakh", "lakhs", "lac", "lacs"}:
        value *= Decimal("100000")
    amount, error = validate_transaction_amount(str(value))
    if error:
        return None, error
    return amount.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP), None


def _should_skip_number(segment, match):
    num_raw = match.group("num") or ""
    after = segment[match.end() :]
    before = segment[: match.start()]
    if _UNIT_AFTER_RE.match(after):
        return True, "unit_or_percentage"
    # Reject malformed three-decimal input instead of silently truncating it.
    if re.match(r"^\d", after):
        return True, "malformed_number"
    if re.match(r"^\.\d", after):
        return True, "malformed_number"
    if after.startswith("%") or after.startswith("％"):
        return True, "unit_or_percentage"
    digits = re.sub(r"\D", "", num_raw)
    # 10+ digit numbers are phone/account numbers unless explicitly marked ₹/Rs.
    has_currency = bool(
        re.search(r"(?:₹|rs\.?|inr|rupees?|ரூபாய்)\s*$", before[-10:], re.IGNORECASE)
        or re.match(r"^\s*(?:rupees?|ரூபாய்)", after, re.IGNORECASE)
    )
    if len(digits) >= 10 and not has_currency:
        return True, "phone_or_account_number"
    return False, ""


def contains_amount(text):
    """Return True when text contains at least one plausible money token."""

    if not isinstance(text, str):
        return False
    for match in _AMOUNT_RE.finditer(text):
        skipped, _ = _should_skip_number(text, match)
        if skipped:
            continue
        amount, error = _amount_from_match(match)
        if amount is not None and not error:
            return True
    return False


def _category_for(user_id, title, description, action_type, raw_text):
    if action_type == "income":
        return suggest_income_category(title, description, raw_text)
    category, source = suggest_category(user_id, title, description)
    return category


def parse_transactions(
    text,
    user_id=None,
    action_type="expense",
    today=None,
    default_date=None,
    payment_method=None,
):
    """Parse natural language into validated preview items.

    Returns a dict with keys: items, date, date_phrase, date_ambiguous,
    payment_method, warnings, needs_clarification, reason.
    """

    if today is None:
        today = today_ist()
    original = (text or "").strip()
    warnings = []
    result = {
        "items": [],
        "date": (default_date or today).isoformat(),
        "date_phrase": "",
        "date_ambiguous": False,
        "payment_method": payment_method or "",
        "warnings": warnings,
        "needs_clarification": False,
        "reason": "",
        "action_type": action_type,
    }
    if not original:
        result["needs_clarification"] = True
        result["reason"] = "empty_message"
        return result

    date_info = parse_date_expression(original, today=today)
    working = date_info["remaining"]
    if date_info["phrase"]:
        result["date_phrase"] = date_info["phrase"]
    if date_info["ambiguous"]:
        result["date_ambiguous"] = True
        warnings.append(f"date_{date_info['reason'] or 'ambiguous'}")
    if date_info["date"] is not None and not date_info["ambiguous"]:
        result["date"] = date_info["date"].isoformat()
    elif date_info["date"] is not None and default_date is None:
        # Future/ambiguous dates retain the parsed date only for display; the
        # caller requires clarification before any preview or save.
        result["date"] = date_info["date"].isoformat()

    method, working, payment_found = extract_payment_method(working)
    if payment_method is None and payment_found:
        result["payment_method"] = method
    elif payment_method is not None:
        result["payment_method"] = payment_method
    working = working.strip()
    if not working:
        result["needs_clarification"] = True
        result["reason"] = "missing_description"
        return result

    segments = [seg.strip() for seg in _SEGMENT_SPLIT_RE.split(working) if seg.strip()]
    parsed_items = []
    invalid_found = False
    has_currency_marker = bool(re.search(r"(?:₹|rs\.?|inr|rupees?|ரூபாய்)", original, re.IGNORECASE))

    for segment in segments:
        matches = list(_AMOUNT_RE.finditer(segment))
        if not matches:
            continue
        cursor = 0
        for match in matches:
            skipped, skip_reason = _should_skip_number(segment, match)
            if skipped:
                if skip_reason == "malformed_number":
                    invalid_found = True
                    warnings.append("invalid_amount")
                continue
            amount, error = _amount_from_match(match)
            if error:
                invalid_found = True
                warnings.append("invalid_amount")
                continue
            prefix = segment[cursor : match.start()]
            suffix = segment[match.end() :]
            title = _clean_title(prefix)
            if not title:
                title = _clean_title(suffix)
            if not title:
                # Try prefix before the first amount only if cursor logic gave
                # an empty title after consuming fillers.
                title = _clean_title(prefix + " " + suffix)
            if not title:
                result["needs_clarification"] = True
                result["reason"] = "missing_description"
            local_description = title
            category = _category_for(
                user_id, title, local_description, action_type, original
            )
            description = re.sub(r"\s+", " ", segment).strip()[:200]
            parsed_items.append(
                {
                    "title": title or "",
                    "amount": f"{amount:.2f}",
                    "category": category,
                    "date": result["date"],
                    "payment_method": result["payment_method"] or (
                        "Bank Transfer" if action_type == "income" else "Cash"
                    ),
                    "description": description,
                    "raw_text": original[:200],
                }
            )
            cursor = match.end()

    result["items"] = parsed_items
    if not parsed_items:
        result["needs_clarification"] = True
        if invalid_found:
            result["reason"] = "invalid_amount"
        elif has_currency_marker:
            result["reason"] = "missing_amount"
        else:
            result["reason"] = "no_transaction_detected"
        return result
    if result["date_ambiguous"]:
        result["needs_clarification"] = True
        result["reason"] = "ambiguous_date"
    elif any(not item["title"] for item in parsed_items):
        result["needs_clarification"] = True
        result["reason"] = "missing_description"
    elif invalid_found:
        result["needs_clarification"] = True
        result["reason"] = "invalid_amount"
    return result


def parse_entity_action(text, today=None, allow_future=False):
    """Parse amount/date for savings contribution, debt payment or reminder.

    Returns a dict with amount, date, target_text, payment_type, needs_clarification.
    Entity lookup happens separately against the authenticated user's records.
    """

    if today is None:
        today = today_ist()
    original = (text or "").strip()
    date_info = parse_date_expression(original, today=today, allow_future=allow_future)
    working = date_info["remaining"]
    method, _, _ = ("", "", False)
    lowered = working.lower()
    expected = bool(
        re.search(
            r"\b(?:expected|will\s+receive|upcoming|salary\s+varum|varuvadhu|expect)\b",
            lowered,
        )
    )
    borrowed = bool(
        re.search(
            r"\b(?:borrowed|borrow|loan\s+from|kadan\s+vang|கடன்\s+வாங்க)\b",
            lowered,
        )
    )
    matches = []
    for match in _AMOUNT_RE.finditer(working):
        skipped, _ = _should_skip_number(working, match)
        if skipped:
            continue
        amount, error = _amount_from_match(match)
        if amount is not None:
            matches.append((match, amount))
    result = {
        "amount": None,
        "date": (date_info["date"] or today).isoformat(),
        "date_ambiguous": bool(date_info["ambiguous"]),
        "date_phrase": date_info["phrase"],
        "target_text": working,
        "payment_method": method or "Cash",
        "expected": expected,
        "borrowed": borrowed,
        "needs_clarification": False,
        "reason": "",
    }
    if date_info["ambiguous"]:
        result["needs_clarification"] = True
        result["reason"] = "ambiguous_date"
    if not matches:
        result["needs_clarification"] = True
        result["reason"] = "missing_amount"
        return result
    match, amount = matches[0]
    result["amount"] = f"{amount:.2f}"
    prefix = _clean_entity_target(working[: match.start()])
    suffix = _clean_entity_target(working[match.end() :])
    target = suffix or prefix
    # Keep original phrase around the amount for entity matching; remove date
    # tokens already stripped above.
    result["target_text"] = re.sub(r"\s+", " ", target or working).strip()[:200]
    if not result["target_text"]:
        result["needs_clarification"] = True
        result["reason"] = "missing_description"
    payment_type = "emi"
    if re.search(r"\b(?:extra\s+principal|prepay|prepayment|part\s*payment|partial)\b", lowered):
        payment_type = "extra_principal" if re.search(r"\b(?:extra|prepay)", lowered) else "partial"
    elif not re.search(r"\bemi\b", lowered) and re.search(r"\bcredit\s*card\b", lowered):
        payment_type = "partial"
    elif re.search(r"\bsettled\b", lowered):
        payment_type = "settlement"
    result["payment_type"] = payment_type
    return result
