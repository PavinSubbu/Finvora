"""Deterministic, Decimal-accurate receipt parser for Indian and global receipts."""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Dict, List, Optional, Tuple

from app.ai.category_engine import suggest_category

_TWO_PLACES = Decimal("0.01")
_MAX_AMOUNT = Decimal("100000000.00")

# Currency detection patterns.
_CURRENCY_PATTERNS = (
    ("INR", re.compile(r"(?:₹|\bINR\b|\bRs\.?(?=\s*\d)|\bRupees?\b|ரூ\.?)", re.IGNORECASE)),
    ("USD", re.compile(r"(?:\$(?=\s*\d)|\bUSD\b)", re.IGNORECASE)),
    ("EUR", re.compile(r"(?:€|\bEUR\b)", re.IGNORECASE)),
    ("GBP", re.compile(r"(?:£|\bGBP\b)", re.IGNORECASE)),
)

# Amount token supporting Indian (1,23,456.78) and Western (123,456.78) grouping.
_AMOUNT_RE = re.compile(
    r"(?:₹|\$|€|£|\bRs\.?|\bINR\b|\bUSD\b|\bEUR\b|\bGBP\b|ரூ\.?)?\s*"
    r"([+-]?(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d{1,2})?)(?!\d)",
    re.IGNORECASE,
)

# Header lines to skip when selecting merchant name.
_SKIP_MERCHANT_RE = re.compile(
    r"(?i)^(?:"
    r"tax\s+invoice|invoice|cash\s+memo|bill\s+of\s+supply|retail\s+invoice|"
    r"receipt|sales\s+receipt|duplicate|original\s+for\s+recipient|customer\s+copy|"
    r"welcome(?:\s+to)?|thank\s+you|gstin?\b|gst\s*no|cin\b|fssai|pan\b|tin\b|"
    r"ph(?:one)?\b|tel\b|mob(?:ile)?\b|call\b|email\b|www\.|https?://|"
    r"date\b|time\b|bill\s*no|inv(?:oice)?\s*no|order\s*(?:id|no)|"
    r"receipt\s*(?:no|#)|pos\b|cashier|operator|table\s*no|token\s*no|"
    r"qty\b|item\b|particulars|description|rate\b|amount\b|mrp\b|hsn\b|"
    r"[-=*_:#/\\.|]+$"
    r")"
)
_ADDRESS_LIKE_RE = re.compile(
    r"(?i)\b(?:road|rd\.?|street|st\.?|nagar|avenue|ave\.?|lane|floor|pin\s*code|pincode|"
    r"chennai|bengaluru|bangalore|mumbai|delhi|hyderabad|kolkata|pune|coimbatore|"
    r"madurai|tamil\s*nadu|karnataka|maharashtra|india)\b"
)
_PHONE_LIKE_RE = re.compile(r"(?:\+?\d[\d\-\s()]{7,}\d)")

# Total / subtotal / tax / discount label matchers.
_EXCLUDE_TOTAL_RE = re.compile(
    r"(?i)\b(?:sub\s*[-]?\s*total|subtotal|total\s+(?:qty|quantity|items?|pcs|pieces|units?|"
    r"savings?|saved|discount|tax|gst|cgst|sgst|igst|vat|count|weight|wt))\b|"
    r"\b(?:you\s+saved|savings?|change\s+due|cash\s+tendered|balance\s+due\s+later|round\s*off)\b"
)
_GRAND_TOTAL_RE = re.compile(
    r"(?i)(?:\b(?:grand\s*total|net\s*(?:total|payable|amount)|amount\s*payable|"
    r"total\s*(?:payable|amount|due|inr|rs|bill)|bill\s*total|amount\s*paid|"
    r"total\s*paid|final\s*total|payable\s*amount)\b|மொத்தம்)"
)
_PLAIN_TOTAL_RE = re.compile(r"(?i)(?:^|[^a-z])total(?:\s*[:₹$€£\-]|\s+(?:rs|inr)\b|\s+\d)")
_SUBTOTAL_RE = re.compile(r"(?i)\b(?:sub\s*[-]?\s*total|subtotal|taxable\s*(?:value|amount))\b")
_TAX_RE = re.compile(
    r"(?i)\b(?:total\s*gst|total\s*tax|gst|cgst|sgst|igst|utgst|vat|sales\s*tax|service\s*tax|tax)\b"
)
_DISCOUNT_RE = re.compile(r"(?i)\b(?:discount|disc\.?|coupon|promo|offer\s*discount|less\s*:?)\b")

# Date matchers.
_MONTH_MAP = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}
_ISO_DATE_RE = re.compile(r"\b(20\d{2})[/\-.](\d{1,2})[/\-.](\d{1,2})\b")
_DMY_DATE_RE = re.compile(r"\b(\d{1,2})[/\-.](\d{1,2})[/\-.](20\d{2}|\d{2})\b")
_TEXT_DMY_RE = re.compile(
    r"\b(\d{1,2})[\s\-/,.]+(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
    r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?)[\s\-/,.]+(20\d{2}|\d{2})\b",
    re.IGNORECASE,
)
_TEXT_MDY_RE = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|"
    r"jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t|tember)?|oct(?:ober)?|nov(?:ember)?|"
    r"dec(?:ember)?)[\s\-/.]+(\d{1,2})[,\s\-/.]+(20\d{2}|\d{2})\b",
    re.IGNORECASE,
)
_DATE_LABEL_RE = re.compile(r"(?i)(?:\b(?:date|dt|dated|bill\s*date|inv(?:oice)?\s*date)\b|தேதி)")

# Payment method matchers.
_PAYMENT_PATTERNS = (
    ("UPI", re.compile(r"(?i)\b(?:upi|gpay|google\s*pay|phonepe|paytm|bhim|upi\s*ref|vpa)\b")),
    ("Credit Card", re.compile(r"(?i)\b(?:credit\s*card|cc\s*payment|visa\s*credit|master\s*credit)\b")),
    ("Debit Card", re.compile(r"(?i)\b(?:debit\s*card|dc\s*payment)\b")),
    ("Card", re.compile(r"(?i)\b(?:visa|mastercard|rupay|amex|card\s*(?:no|ending|payment|xxxx))\b")),
    ("Net Banking", re.compile(r"(?i)\b(?:net\s*banking|neft|rtgs|imps)\b")),
    ("Wallet", re.compile(r"(?i)\b(?:wallet|amazon\s*pay|mobikwik|freecharge)\b")),
    ("Cash", re.compile(r"(?i)\b(?:cash\s*(?:paid|tendered|memo)?|paid\s+by\s+cash|mode\s*[:\-]?\s*cash)\b")),
)

# Invoice / receipt number matcher.
_INVOICE_RE = re.compile(
    r"(?i)\b(?:invoice\s*(?:no\.?|number|#)|inv\s*(?:no\.?|#)|bill\s*(?:no\.?|number|#)|"
    r"receipt\s*(?:no\.?|number|#)|order\s*(?:id|no\.?|#)|txn\s*(?:id|no\.?|ref))\s*[:\-]?\s*"
    r"([A-Za-z0-9][A-Za-z0-9\-/]{2,36})"
)

# Line item extractors.
_ITEM_QTY_PRICE_TOTAL_RE = re.compile(
    r"^(.{2,100}?)\s+(\d+(?:\.\d{1,3})?)\s*[xX*×]\s*(?:₹|Rs\.?|\$|€|£)?\s*"
    r"(\d[\d,]*\.?\d{0,2})\s+(?:₹|Rs\.?|\$|€|£)?\s*(\d[\d,]*\.\d{2})\s*$"
)
_ITEM_TRAILING_THREE_NUMS_RE = re.compile(
    r"^(.{2,100}?)\s+(\d+(?:\.\d{1,2})?)\s+(\d[\d,]*\.\d{2})\s+(\d[\d,]*\.\d{2})\s*$"
)
_ITEM_TRAILING_AMOUNT_RE = re.compile(
    r"^([A-Za-z\u0b80-\u0bff].{1,90}?)\s+(?:₹|Rs\.?|\$|€|£)?\s*(\d[\d,]*\.\d{2})\s*$"
)
_NON_ITEM_LINE_RE = re.compile(
    r"(?i)\b(?:sub\s*[-]?\s*total|subtotal|grand\s*total|net\s*total|amount\s*payable|"
    r"amount\s*paid|total\s*due|total\s*paid|total\b|cgst|sgst|igst|gst\b|vat\b|tax\b|"
    r"discount|round\s*off|change\b|tendered|balance|savings?|cash\b|upi\b|card\b|"
    r"qty\b|rate\b|price\b|description|particulars|hsn\b|sac\b|invoice|bill\s*no|"
    r"gstin|phone|mobile|thank\s*you|visit\s*again)\b"
)


@dataclass
class ParsedLineItem:
    description: str
    quantity: Optional[Decimal] = None
    unit_price: Optional[Decimal] = None
    amount: Optional[Decimal] = None

    def to_dict(self) -> dict:
        return {
            "description": self.description,
            "quantity": f"{self.quantity:.3f}".rstrip("0").rstrip(".") if self.quantity is not None else None,
            "unit_price": f"{self.unit_price:.2f}" if self.unit_price is not None else None,
            "amount": f"{self.amount:.2f}" if self.amount is not None else None,
        }


@dataclass
class ParsedReceipt:
    merchant: str = ""
    receipt_date: Optional[date] = None
    total: Optional[Decimal] = None
    subtotal: Optional[Decimal] = None
    tax: Optional[Decimal] = None
    discount: Optional[Decimal] = None
    currency: str = "INR"
    payment_method: str = ""
    invoice_number: str = ""
    category: str = "Others"
    category_source: str = "fallback"
    line_items: List[ParsedLineItem] = field(default_factory=list)
    confidence_score: Decimal = Decimal("0.00")
    field_confidence: Dict[str, int] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)


def _to_decimal(raw: str) -> Optional[Decimal]:
    cleaned = (raw or "").strip().replace(" ", "")
    if not cleaned:
        return None
    # Handle European decimal commas and thermal OCR glitches (e.g. "100,00").
    # Thousands separators always group 3 digits at the end, never 2.
    if "," in cleaned and "." not in cleaned and re.search(r",\d{2}$", cleaned):
        head, tail = cleaned.rsplit(",", 1)
        cleaned = head.replace(",", "") + "." + tail
    else:
        cleaned = cleaned.replace(",", "")
    try:
        value = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None
    if not value.is_finite():
        return None
    if abs(value) > _MAX_AMOUNT:
        return None
    return value.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)


def _extract_amounts(line: str) -> List[Decimal]:
    results = []
    for match in _AMOUNT_RE.finditer(line):
        raw = match.group(1)
        # Skip plain 4-digit years when there's no currency symbol or decimal.
        if re.fullmatch(r"20\d{2}", raw) and "." not in raw and match.group(0).strip() == raw:
            continue
        val = _to_decimal(raw)
        if val is not None:
            results.append(val)
    return results


def _detect_currency(text: str, default_currency: str = "INR") -> str:
    best_code = None
    best_count = 0
    for code, pattern in _CURRENCY_PATTERNS:
        hits = len(pattern.findall(text))
        if hits > best_count:
            best_count = hits
            best_code = code
    return best_code or (default_currency if default_currency in {"INR", "USD", "EUR", "GBP"} else "INR")


def _clean_line(line: str) -> str:
    return re.sub(r"\s+", " ", (line or "").strip())


def _extract_merchant(lines: List[str]) -> Tuple[str, int]:
    """Select the most likely merchant/store name from the top receipt lines."""
    top_lines = lines[:10]
    for idx, raw in enumerate(top_lines):
        line = _clean_line(raw)
        if len(line) < 2 or len(line) > 100:
            continue
        if _SKIP_MERCHANT_RE.search(line):
            continue
        if _PHONE_LIKE_RE.search(line) and sum(c.isdigit() for c in line) >= 8:
            continue
        if re.search(r"[@]|https?://|www\.", line, re.IGNORECASE):
            continue
        # Reject mostly numeric/punctuation lines.
        letters = sum(1 for c in line if c.isalpha() or ("\u0b80" <= c <= "\u0bff"))
        digits = sum(1 for c in line if c.isdigit())
        if letters < 2 or digits > letters:
            continue
        # Prefer lines that don't look like street addresses.
        if _ADDRESS_LIKE_RE.search(line) and idx > 0 and ("," in line or re.search(r"\d{5,6}", line)):
            continue
        # Reject lines containing receipt amount patterns like "Item 100.00".
        if re.search(r"\d+\.\d{2}\s*$", line):
            continue
        clean_name = line.strip(" -:*#|")
        if len(clean_name) >= 2:
            conf = 88 if idx <= 2 else 74
            return clean_name[:120], conf
    return "", 0


def _normalize_year(year_str: str) -> int:
    year = int(year_str)
    if year < 100:
        return 2000 + year
    return year


def _safe_date(year: int, month: int, day: int) -> Optional[date]:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _extract_date(lines: List[str]) -> Tuple[Optional[date], int, List[str]]:
    today = date.today()
    warnings: List[str] = []
    candidates: List[Tuple[int, date]] = []

    for line in lines:
        priority = 10 if _DATE_LABEL_RE.search(line) else 1

        for m in _ISO_DATE_RE.finditer(line):
            d = _safe_date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if d:
                candidates.append((priority + 2, d))

        for m in _TEXT_DMY_RE.finditer(line):
            month = _MONTH_MAP.get(m.group(2).lower())
            if month:
                d = _safe_date(_normalize_year(m.group(3)), month, int(m.group(1)))
                if d:
                    candidates.append((priority + 3, d))

        for m in _TEXT_MDY_RE.finditer(line):
            month = _MONTH_MAP.get(m.group(1).lower())
            if month:
                d = _safe_date(_normalize_year(m.group(3)), month, int(m.group(2)))
                if d:
                    candidates.append((priority + 3, d))

        for m in _DMY_DATE_RE.finditer(line):
            first, second, yr = int(m.group(1)), int(m.group(2)), _normalize_year(m.group(3))
            # Prefer Indian DD/MM/YYYY ordering; swap only if day<=12 and month>12.
            d = _safe_date(yr, second, first)
            if d is None and second > 12 and first <= 12:
                d = _safe_date(yr, first, second)
            if d:
                candidates.append((priority + 1, d))

    plausible = [
        (score, d)
        for score, d in candidates
        if date(2000, 1, 1) <= d <= today + timedelta(days=30)
    ]
    if not plausible:
        if candidates:
            warnings.append("Detected receipt date looks unusual; please verify the date.")
        return None, 0, warnings

    plausible.sort(key=lambda item: (item[0], item[1]), reverse=True)
    best_score, best_date = plausible[0]
    conf = 92 if best_score >= 11 else 78
    return best_date, conf, warnings


def _extract_totals(lines: List[str]) -> Tuple[Optional[Decimal], Optional[Decimal], Optional[Decimal], Optional[Decimal], int, List[str]]:
    """Extract (total, subtotal, tax, discount, confidence, warnings)."""
    warnings: List[str] = []
    grand_totals: List[Tuple[int, Decimal]] = []
    plain_totals: List[Tuple[int, Decimal]] = []
    subtotals: List[Decimal] = []
    tax_parts: List[Tuple[str, Decimal]] = []
    discounts: List[Decimal] = []
    all_decimal_amounts: List[Decimal] = []

    for idx, raw in enumerate(lines):
        line = _clean_line(raw)
        if not line:
            continue
        amounts = [a for a in _extract_amounts(line) if a >= Decimal("0.00")]
        if not amounts:
            # Handle labels on the previous line with amount alone on the next line? Skip bare empty.
            continue

        # Capture decimal-formatted values as last-resort fallback.
        if re.search(r"\d+\.\d{2}", line):
            all_decimal_amounts.extend(a for a in amounts if a > Decimal("0.00"))

        last_val = amounts[-1]
        is_excluded = bool(_EXCLUDE_TOTAL_RE.search(line))

        if _SUBTOTAL_RE.search(line) and last_val > 0:
            subtotals.append(last_val)
            continue

        if _DISCOUNT_RE.search(line) and not _GRAND_TOTAL_RE.search(line):
            disc = abs(amounts[-1])
            if disc > 0:
                discounts.append(disc)
            continue

        if _TAX_RE.search(line) and not _GRAND_TOTAL_RE.search(line):
            lower = line.lower()
            label = "total_tax" if re.search(r"total\s*(?:gst|tax)", lower) else (
                "cgst" if "cgst" in lower else
                "sgst" if "sgst" in lower else
                "igst" if "igst" in lower else "tax"
            )
            if last_val > 0:
                tax_parts.append((label, last_val))
            continue

        if _GRAND_TOTAL_RE.search(line) and not is_excluded and last_val > 0:
            grand_totals.append((idx, last_val))
            continue

        if _PLAIN_TOTAL_RE.search(line) and not is_excluded and last_val > 0:
            plain_totals.append((idx, last_val))

    subtotal = subtotals[-1] if subtotals else None

    # Tax consolidation: prefer explicit "Total GST/Tax"; otherwise sum distinct CGST+SGST/IGST.
    tax: Optional[Decimal] = None
    explicit_total_tax = [v for k, v in tax_parts if k == "total_tax"]
    if explicit_total_tax:
        tax = explicit_total_tax[-1]
    elif tax_parts:
        cgst = [v for k, v in tax_parts if k == "cgst"]
        sgst = [v for k, v in tax_parts if k == "sgst"]
        igst = [v for k, v in tax_parts if k == "igst"]
        if cgst or sgst:
            tax = (cgst[-1] if cgst else Decimal("0.00")) + (sgst[-1] if sgst else Decimal("0.00"))
        elif igst:
            tax = igst[-1]
        else:
            tax = tax_parts[-1][1]

    discount = discounts[-1] if discounts else None

    total: Optional[Decimal] = None
    conf = 0
    if grand_totals:
        # Prefer the last grand/payable total (usually bottom of receipt).
        total = grand_totals[-1][1]
        conf = 94
    elif plain_totals:
        total = plain_totals[-1][1]
        conf = 84
    elif subtotal is not None:
        computed = subtotal + (tax or Decimal("0.00")) - (discount or Decimal("0.00"))
        if computed > 0:
            total = computed.quantize(_TWO_PLACES, rounding=ROUND_HALF_UP)
            conf = 68
            warnings.append("Total was derived from subtotal/tax because no explicit total line matched.")
    elif all_decimal_amounts:
        total = max(all_decimal_amounts)
        conf = 42
        warnings.append("No total label found; prefilled largest amount for your review.")

    # Arithmetic cross-check boosts or cautions confidence.
    if total is not None and subtotal is not None:
        expected = subtotal + (tax or Decimal("0.00")) - (discount or Decimal("0.00"))
        diff = abs(expected - total)
        if diff <= Decimal("1.50"):
            conf = min(98, conf + 4)
        elif diff > Decimal("2.00"):
            warnings.append(
                f"Check totals: subtotal ({subtotal:.2f}) + tax ({(tax or 0):.2f}) "
                f"- discount ({(discount or 0):.2f}) = {expected:.2f}, receipt total = {total:.2f}."
            )
            conf = max(40, conf - 12)

    return total, subtotal, tax, discount, conf, warnings


def _extract_payment_method(text: str) -> str:
    for label, pattern in _PAYMENT_PATTERNS:
        if pattern.search(text):
            return label
    return ""


def _extract_invoice_number(text: str) -> str:
    match = _INVOICE_RE.search(text)
    if not match:
        return ""
    candidate = match.group(1).strip(" .,:;")
    # Avoid matching plain words like "Date" or "Amount".
    if candidate.isalpha() and len(candidate) < 5:
        return ""
    return candidate[:60]


def _extract_line_items(lines: List[str], total: Optional[Decimal]) -> List[ParsedLineItem]:
    items: List[ParsedLineItem] = []
    for raw in lines:
        line = _clean_line(raw)
        if not line or len(line) < 5:
            continue
        if _NON_ITEM_LINE_RE.search(line):
            continue

        item: Optional[ParsedLineItem] = None
        m = _ITEM_QTY_PRICE_TOTAL_RE.match(line)
        if m:
            desc = m.group(1).strip(" -:*|.")
            qty = _to_decimal(m.group(2))
            unit = _to_decimal(m.group(3))
            amt = _to_decimal(m.group(4))
            if desc and amt and amt > 0:
                item = ParsedLineItem(
                    description=desc[:180], quantity=qty, unit_price=unit, amount=amt
                )
        if item is None:
            m2 = _ITEM_TRAILING_THREE_NUMS_RE.match(line)
            if m2:
                desc = m2.group(1).strip(" -:*|.")
                qty = _to_decimal(m2.group(2))
                unit = _to_decimal(m2.group(3))
                amt = _to_decimal(m2.group(4))
                if desc and qty and unit and amt and abs((qty * unit) - amt) <= Decimal("1.00"):
                    item = ParsedLineItem(
                        description=desc[:180], quantity=qty, unit_price=unit, amount=amt
                    )
        if item is None:
            m3 = _ITEM_TRAILING_AMOUNT_RE.match(line)
            if m3:
                desc = m3.group(1).strip(" -:*|.")
                amt = _to_decimal(m3.group(2))
                # Skip address/phone/header artifacts and lines equal to the grand total if only letters.
                if (
                    desc
                    and amt
                    and amt > 0
                    and len(desc) >= 3
                    and not _ADDRESS_LIKE_RE.search(desc)
                    and not (total is not None and amt == total and len(items) == 0 and " " not in desc)
                ):
                    item = ParsedLineItem(description=desc[:180], amount=amt)

        if item is not None:
            items.append(item)
        if len(items) >= 40:
            break
    return items


def parse_receipt_text(
    raw_text: str,
    user_id: Optional[int] = None,
    ocr_confidence: float = 0.0,
    default_currency: str = "INR",
) -> ParsedReceipt:
    """Parse OCR text into structured expense fields with confidence scores."""
    text = (raw_text or "").strip()
    if not text:
        return ParsedReceipt(
            currency=default_currency if default_currency in {"INR", "USD", "EUR", "GBP"} else "INR",
            warnings=["No text extracted from receipt. Please enter fields manually."],
            field_confidence={"merchant": 0, "date": 0, "total": 0, "category": 0},
        )

    lines = [line for line in text.splitlines() if line.strip()]
    warnings: List[str] = []

    currency = _detect_currency(text, default_currency=default_currency)
    merchant, merch_conf = _extract_merchant(lines)
    receipt_date, date_conf, date_warnings = _extract_date(lines)
    warnings.extend(date_warnings)

    total, subtotal, tax, discount, total_conf, total_warnings = _extract_totals(lines)
    warnings.extend(total_warnings)

    payment_method = _extract_payment_method(text)
    invoice_number = _extract_invoice_number(text)
    line_items = _extract_line_items(lines, total)

    item_text = " ".join(item.description for item in line_items[:10])
    category, category_source = suggest_category(user_id, merchant, item_text or text[:300])
    cat_conf = 90 if category_source == "user_preference" else (80 if category_source == "keyword" else 45)

    field_conf = {
        "merchant": merch_conf,
        "date": date_conf,
        "total": total_conf,
        "category": cat_conf,
        "ocr": int(round(max(0.0, min(100.0, ocr_confidence)))),
    }

    # Weighted overall confidence score.
    weighted = (
        total_conf * 0.40
        + merch_conf * 0.20
        + date_conf * 0.15
        + cat_conf * 0.10
        + field_conf["ocr"] * 0.15
    )
    overall = Decimal(str(round(max(0.0, min(100.0, weighted)), 2)))

    if total is None:
        warnings.append("Could not detect the total amount; please enter it before saving.")
    if not merchant:
        warnings.append("Could not detect the merchant name; please enter a title.")
    if receipt_date is None:
        warnings.append("Could not detect a receipt date; please pick the expense date.")

    return ParsedReceipt(
        merchant=merchant,
        receipt_date=receipt_date,
        total=total,
        subtotal=subtotal,
        tax=tax,
        discount=discount,
        currency=currency,
        payment_method=payment_method,
        invoice_number=invoice_number,
        category=category,
        category_source=category_source,
        line_items=line_items,
        confidence_score=overall,
        field_confidence=field_conf,
        warnings=warnings,
    )
