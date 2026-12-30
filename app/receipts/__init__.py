"""Phase 11 Receipt Scanner and OCR package (local-only, no cloud OCR)."""

from app.receipts.config import ReceiptConfig, load_receipt_config
from app.receipts.ocr_engine import get_ocr_status
from app.receipts.parser import parse_receipt_text

__all__ = [
    "ReceiptConfig",
    "load_receipt_config",
    "get_ocr_status",
    "parse_receipt_text",
]
