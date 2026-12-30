"""Read-only, owner-scoped Phase 12 financial summary helpers for Finvora AI.

Provides deterministic answers for receipt scans, bank statement imports, and
recurring subscriptions when Ollama is offline or online. Never executes writes.
"""

import re
from typing import Optional

from app.models import ReceiptScan, RecurringDecision, StatementImport

_RECEIPT_QUERY_RE = re.compile(r"(?i)\b(?:receipts?|scanned\s+bills?|ocr\s+scans?)\b")
_STATEMENT_QUERY_RE = re.compile(r"(?i)\b(?:bank\s+statements?|statement\s+imports?|imported\s+transactions?)\b")
_RECURRING_QUERY_RE = re.compile(r"(?i)\b(?:recurring\s+(?:expenses?|bills?|payments?)|subscriptions?)\b")


def build_phase12_astra_answer(user_id: int, message: str) -> Optional[dict]:
    """Return a deterministic owner-scoped answer for Phase 12 queries, or None."""
    text = (message or "").strip()
    if not text:
        return None

    if _RECEIPT_QUERY_RE.search(text):
        scans = (
            ReceiptScan.query.filter_by(user_id=user_id)
            .order_by(ReceiptScan.created_at.desc())
            .limit(10)
            .all()
        )
        pending = sum(1 for s in scans if s.status == "parsed")
        confirmed = sum(1 for s in scans if s.status == "confirmed")
        if not scans:
            return {
                "intent": "phase12_receipts",
                "text": "You have no scanned receipts yet. Open /receipts to scan a receipt photo or PDF locally.",
            }
        latest = scans[0]
        return {
            "intent": "phase12_receipts",
            "text": (
                f"Recent receipts (last {len(scans)}): {pending} pending review, {confirmed} saved as expenses. "
                f"Latest: {latest.parsed_merchant or latest.original_filename} "
                f"({latest.parsed_currency} {latest.parsed_total or '—'}, status: {latest.status})."
            ),
        }

    if _STATEMENT_QUERY_RE.search(text):
        imps = (
            StatementImport.query.filter_by(user_id=user_id)
            .order_by(StatementImport.created_at.desc())
            .limit(5)
            .all()
        )
        if not imps:
            return {
                "intent": "phase12_statements",
                "text": "No bank statements imported yet. Visit /statements to upload a CSV or text-based PDF statement.",
            }
        latest = imps[0]
        return {
            "intent": "phase12_statements",
            "text": (
                f"You have {len(imps)} recent statement import(s). "
                f"Latest: {latest.filename} ({latest.bank_format.upper()}, {latest.row_count} rows, "
                f"{latest.imported_count} imported, status: {latest.status})."
            ),
        }

    if _RECURRING_QUERY_RE.search(text):
        from app.routes.recurring import build_user_recurring_report

        items = build_user_recurring_report(user_id)
        if not items:
            return {
                "intent": "phase12_recurring",
                "text": "No recurring expenses or subscriptions detected yet. Visit /recurring after recording at least 2 months of bills.",
            }
        confirmed_count = sum(1 for i in items if i["status"] == "confirmed")
        top = ", ".join(f"{i['title']} (₹{i['average_amount']})" for i in items[:4])
        return {
            "intent": "phase12_recurring",
            "text": (
                f"Detected {len(items)} recurring payment(s) ({confirmed_count} confirmed): {top}. "
                "Manage them on /recurring."
            ),
        }

    return None
