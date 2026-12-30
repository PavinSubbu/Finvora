"""High-level Phase 11 Receipt Scanner service orchestration."""

import json
import time
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Dict, List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError

from app.ai.category_engine import record_category_correction
from app.utils.database import db
from app.models import (
    CATEGORIES,
    CURRENCIES,
    INCOME_PAYMENT_METHODS,
    Expense,
    ReceiptLineItem,
    ReceiptScan,
    utcnow,
)
from app.receipts.config import ReceiptConfig, load_receipt_config
from app.receipts.ocr_engine import OCRError, run_ocr_on_pages
from app.receipts.parser import ParsedReceipt, parse_receipt_text
from app.receipts.preprocessing import optimize_receipt_image, prepare_receipt_pages
from app.receipts.storage import delete_receipt_file, read_receipt_file, save_receipt_file
from app.receipts.validation import (
    ReceiptValidationError,
    validate_language,
    validate_profile,
    validate_upload,
)

MAX_EXPENSE_AMOUNT = Decimal("1000000000.00")
ALLOWED_PAYMENT_METHODS = ("Cash",) + tuple(
    m for m in INCOME_PAYMENT_METHODS if m != "Cash"
) + ("Net Banking",)


class ReceiptServiceError(Exception):
    """Domain error with HTTP status code for clean API responses."""

    def __init__(self, message: str, status_code: int = 400, code: str = "receipt_error"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


def _safe_json_loads(raw: str, fallback):
    try:
        return json.loads(raw or "")
    except Exception:
        return fallback


def serialize_scan(scan: ReceiptScan, include_raw_text: bool = True) -> dict:
    """Serialize a ReceiptScan owned by the caller into safe JSON."""
    payload = {
        "id": scan.id,
        "status": scan.status,
        "expense_id": scan.expense_id,
        "original_filename": scan.original_filename,
        "has_file": bool(scan.stored_filename),
        "file_url": f"/receipts/{scan.id}/file" if scan.stored_filename else None,
        "content_type": scan.content_type,
        "file_size": scan.file_size,
        "is_pdf": scan.content_type == "application/pdf",
        "image_width": scan.image_width,
        "image_height": scan.image_height,
        "page_count": scan.page_count,
        "ocr_engine": scan.ocr_engine,
        "ocr_language": scan.ocr_language,
        "preprocessing_profile": scan.preprocessing_profile,
        "parsed_merchant": scan.parsed_merchant,
        "parsed_date": scan.parsed_date.isoformat() if scan.parsed_date else "",
        "parsed_total": f"{scan.parsed_total:.2f}" if scan.parsed_total is not None else "",
        "parsed_subtotal": f"{scan.parsed_subtotal:.2f}" if scan.parsed_subtotal is not None else "",
        "parsed_tax": f"{scan.parsed_tax:.2f}" if scan.parsed_tax is not None else "",
        "parsed_discount": f"{scan.parsed_discount:.2f}" if scan.parsed_discount is not None else "",
        "parsed_currency": scan.parsed_currency,
        "parsed_payment_method": scan.parsed_payment_method,
        "parsed_invoice_number": scan.parsed_invoice_number,
        "parsed_category": scan.parsed_category,
        "category_source": scan.category_source,
        "confidence_score": float(scan.confidence_score or 0),
        "field_confidence": _safe_json_loads(scan.field_confidence_json, {}),
        "warnings": _safe_json_loads(scan.warnings_json, []),
        "duplicate_of_scan_id": scan.duplicate_of_scan_id,
        "duplicate_expense_id": scan.duplicate_expense_id,
        "processing_ms": scan.processing_ms,
        "error_message": scan.error_message,
        "confirmed_at": scan.confirmed_at.isoformat() if scan.confirmed_at else None,
        "created_at": scan.created_at.isoformat() if scan.created_at else None,
        "updated_at": scan.updated_at.isoformat() if scan.updated_at else None,
        "line_items": [
            {
                "id": item.id,
                "description": item.description,
                "quantity": (
                    f"{item.quantity:.3f}".rstrip("0").rstrip(".")
                    if item.quantity is not None
                    else None
                ),
                "unit_price": f"{item.unit_price:.2f}" if item.unit_price is not None else None,
                "amount": f"{item.amount:.2f}" if item.amount is not None else None,
            }
            for item in scan.line_items
        ],
    }
    if include_raw_text:
        payload["raw_text"] = scan.raw_text or ""
    return payload


def _find_duplicates(
    user_id: int,
    sha256_hash: str,
    parsed: ParsedReceipt,
    exclude_scan_id: Optional[int] = None,
) -> Tuple[Optional[int], Optional[int], List[str]]:
    """Detect exact duplicate file uploads and probable matching expenses."""
    warnings: List[str] = []
    dup_scan_id = None
    dup_expense_id = None

    if sha256_hash:
        query = ReceiptScan.query.filter(
            ReceiptScan.user_id == user_id,
            ReceiptScan.sha256_hash == sha256_hash,
            ReceiptScan.status != "discarded",
        )
        if exclude_scan_id is not None:
            query = query.filter(ReceiptScan.id != exclude_scan_id)
        existing_scan = query.order_by(ReceiptScan.created_at.desc()).first()
        if existing_scan is not None:
            dup_scan_id = existing_scan.id
            warnings.append(
                f"Possible duplicate receipt: this exact file matches scan #{existing_scan.id}."
            )

    if parsed.total is not None and parsed.receipt_date is not None:
        target = float(parsed.total)
        start_d = parsed.receipt_date - timedelta(days=1)
        end_d = parsed.receipt_date + timedelta(days=1)
        candidates = Expense.query.filter(
            Expense.user_id == user_id,
            Expense.date >= start_d,
            Expense.date <= end_d,
        ).all()
        for exp in candidates:
            if abs(float(exp.amount or 0) - target) <= 0.01:
                dup_expense_id = exp.id
                warnings.append(
                    f"Possible duplicate expense: matches '{exp.title}' ({exp.amount:.2f} on {exp.date.isoformat()})."
                )
                break

    return dup_scan_id, dup_expense_id, warnings


def _replace_line_items(scan: ReceiptScan, user_id: int, parsed: ParsedReceipt) -> None:
    ReceiptLineItem.query.filter_by(scan_id=scan.id).delete(synchronize_session=False)
    for idx, item in enumerate(parsed.line_items):
        db.session.add(
            ReceiptLineItem(
                scan_id=scan.id,
                user_id=user_id,
                description=item.description[:200],
                quantity=item.quantity,
                unit_price=item.unit_price,
                amount=item.amount,
                sort_order=idx,
            )
        )


def scan_receipt_upload(
    user,
    file_storage,
    language: Optional[str] = None,
    profile: Optional[str] = None,
    store_image: bool = True,
    config: Optional[ReceiptConfig] = None,
) -> ReceiptScan:
    """Validate, preprocess, OCR, parse, and save a preview ReceiptScan.

    Never creates an Expense automatically; explicit user confirmation is required.
    """
    cfg = config or load_receipt_config()
    started = time.perf_counter()

    try:
        validated = validate_upload(file_storage, cfg)
        chosen_lang = validate_language(language, default=cfg.default_lang)
        chosen_profile = validate_profile(profile, default="auto")
    except ReceiptValidationError as exc:
        raise ReceiptServiceError(exc.message, exc.status_code, "invalid_file") from exc

    try:
        pages, total_pages, prep_warnings = prepare_receipt_pages(
            validated.data, validated.is_pdf, chosen_profile, cfg
        )
    except RuntimeError as exc:
        raise ReceiptServiceError(str(exc), 503, "preprocessing_unavailable") from exc
    except Exception as exc:
        raise ReceiptServiceError(
            "Could not decode receipt image or PDF for processing.",
            400,
            "decode_failed",
        ) from exc

    try:
        ocr_result = run_ocr_on_pages(pages, language=chosen_lang, config=cfg)
    except OCRError as exc:
        raise ReceiptServiceError(exc.message, exc.status_code, "ocr_failed") from exc

    parsed = parse_receipt_text(
        ocr_result.text,
        user_id=user.id,
        ocr_confidence=ocr_result.confidence,
        default_currency=getattr(user, "currency", "INR") or "INR",
    )

    dup_scan_id, dup_expense_id, dup_warnings = _find_duplicates(
        user.id, validated.sha256_hash, parsed
    )

    combined_warnings = []
    for msg in prep_warnings + ocr_result.warnings + parsed.warnings + dup_warnings:
        if msg and msg not in combined_warnings:
            combined_warnings.append(msg)

    stored_name = None
    stored_content_type = validated.content_type
    stored_size = len(validated.data)
    if store_image and cfg.persist_files:
        try:
            store_bytes, store_ext, was_compressed = optimize_receipt_image(
                validated.data, validated.extension, cfg
            )
            if was_compressed:
                stored_content_type = "image/jpeg"
                stored_size = len(store_bytes)
                combined_warnings.append(
                    "Large image was automatically resized/compressed for faster storage and OCR."
                )
            stored_name = save_receipt_file(
                cfg, user.id, store_ext, store_bytes
            )
        except OSError:
            combined_warnings.append("Could not save receipt image copy locally; OCR result is still ready.")
            stored_name = None
    elif store_image and not cfg.persist_files:
        combined_warnings.append(
            "Persistent receipt file storage is disabled on this server; OCR text and parsed fields were saved in the database without retaining the uploaded file."
        )

    first_page = pages[0] if pages else None
    elapsed_ms = int((time.perf_counter() - started) * 1000)

    scan = ReceiptScan(
        user_id=user.id,
        original_filename=validated.original_filename,
        stored_filename=stored_name,
        content_type=stored_content_type,
        file_size=stored_size,
        sha256_hash=validated.sha256_hash,
        image_width=first_page.width if first_page else None,
        image_height=first_page.height if first_page else None,
        page_count=total_pages,
        status="parsed",
        ocr_engine=ocr_result.engine,
        ocr_language=ocr_result.language,
        preprocessing_profile=chosen_profile,
        raw_text=ocr_result.text,
        parsed_merchant=parsed.merchant[:160],
        parsed_date=parsed.receipt_date,
        parsed_total=parsed.total,
        parsed_subtotal=parsed.subtotal,
        parsed_tax=parsed.tax,
        parsed_discount=parsed.discount,
        parsed_currency=parsed.currency,
        parsed_payment_method=parsed.payment_method[:40],
        parsed_invoice_number=parsed.invoice_number[:80],
        parsed_category=parsed.category if parsed.category in CATEGORIES else "Others",
        category_source=parsed.category_source,
        confidence_score=parsed.confidence_score,
        field_confidence_json=json.dumps(parsed.field_confidence),
        warnings_json=json.dumps(combined_warnings[:20]),
        duplicate_of_scan_id=dup_scan_id,
        duplicate_expense_id=dup_expense_id,
        processing_ms=elapsed_ms,
    )

    try:
        db.session.add(scan)
        db.session.flush()
        _replace_line_items(scan, user.id, parsed)
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        if stored_name:
            delete_receipt_file(cfg, user.id, stored_name)
        raise ReceiptServiceError(
            "Could not save receipt scan to the local database.", 500, "db_error"
        ) from exc

    return scan


def rescan_receipt(
    user,
    scan: ReceiptScan,
    language: Optional[str] = None,
    profile: Optional[str] = None,
    config: Optional[ReceiptConfig] = None,
) -> ReceiptScan:
    """Re-run OCR on an existing stored receipt with new language/profile."""
    if scan.status == "confirmed":
        raise ReceiptServiceError(
            "This receipt has already been saved as an expense and cannot be rescanned.",
            409,
            "already_confirmed",
        )
    cfg = config or load_receipt_config()
    if not scan.stored_filename:
        raise ReceiptServiceError(
            "No stored receipt image is available for rescanning.", 404, "file_missing"
        )
    raw_bytes = read_receipt_file(cfg, user.id, scan.stored_filename)
    if not raw_bytes:
        raise ReceiptServiceError(
            "Stored receipt file could not be found locally.", 404, "file_missing"
        )

    try:
        chosen_lang = validate_language(language or scan.ocr_language, default=cfg.default_lang)
        chosen_profile = validate_profile(profile or scan.preprocessing_profile, default="auto")
    except ReceiptValidationError as exc:
        raise ReceiptServiceError(exc.message, exc.status_code, "invalid_option") from exc

    started = time.perf_counter()
    is_pdf = scan.content_type == "application/pdf"
    pages, total_pages, prep_warnings = prepare_receipt_pages(raw_bytes, is_pdf, chosen_profile, cfg)
    try:
        ocr_result = run_ocr_on_pages(pages, language=chosen_lang, config=cfg)
    except OCRError as exc:
        raise ReceiptServiceError(exc.message, exc.status_code, "ocr_failed") from exc

    parsed = parse_receipt_text(
        ocr_result.text,
        user_id=user.id,
        ocr_confidence=ocr_result.confidence,
        default_currency=getattr(user, "currency", "INR") or "INR",
    )
    dup_scan_id, dup_expense_id, dup_warnings = _find_duplicates(
        user.id, scan.sha256_hash, parsed, exclude_scan_id=scan.id
    )
    combined_warnings = []
    for msg in prep_warnings + ocr_result.warnings + parsed.warnings + dup_warnings:
        if msg and msg not in combined_warnings:
            combined_warnings.append(msg)

    scan.status = "parsed"
    scan.page_count = total_pages
    scan.ocr_engine = ocr_result.engine
    scan.ocr_language = ocr_result.language
    scan.preprocessing_profile = chosen_profile
    scan.raw_text = ocr_result.text
    scan.parsed_merchant = parsed.merchant[:160]
    scan.parsed_date = parsed.receipt_date
    scan.parsed_total = parsed.total
    scan.parsed_subtotal = parsed.subtotal
    scan.parsed_tax = parsed.tax
    scan.parsed_discount = parsed.discount
    scan.parsed_currency = parsed.currency
    scan.parsed_payment_method = parsed.payment_method[:40]
    scan.parsed_invoice_number = parsed.invoice_number[:80]
    scan.parsed_category = parsed.category if parsed.category in CATEGORIES else "Others"
    scan.category_source = parsed.category_source
    scan.confidence_score = parsed.confidence_score
    scan.field_confidence_json = json.dumps(parsed.field_confidence)
    scan.warnings_json = json.dumps(combined_warnings[:20])
    scan.duplicate_of_scan_id = dup_scan_id
    scan.duplicate_expense_id = dup_expense_id
    scan.processing_ms = int((time.perf_counter() - started) * 1000)
    scan.updated_at = utcnow()

    try:
        _replace_line_items(scan, user.id, parsed)
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise ReceiptServiceError(
            "Could not update receipt scan.", 500, "db_error"
        ) from exc

    return scan


def confirm_receipt_scan(user, scan: ReceiptScan, payload: dict) -> Expense:
    """Validate user-reviewed fields and create an Expense atomically."""
    if scan.status == "confirmed" or scan.expense_id is not None:
        raise ReceiptServiceError(
            "This receipt has already been saved as an expense.",
            409,
            "already_confirmed",
        )

    errors: Dict[str, str] = {}
    title = " ".join(str(payload.get("title") or "").split())
    if not title:
        errors["title"] = "Expense title is required."
    elif len(title) > 120:
        errors["title"] = "Expense title must be 120 characters or fewer."

    raw_amount = str(payload.get("amount") or "").strip().replace(",", "")
    amount_dec: Optional[Decimal] = None
    if not raw_amount:
        errors["amount"] = "Amount is required."
    else:
        try:
            amount_dec = Decimal(raw_amount).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            if not amount_dec.is_finite() or amount_dec <= 0:
                errors["amount"] = "Amount must be greater than zero."
            elif amount_dec > MAX_EXPENSE_AMOUNT:
                errors["amount"] = "Amount is too large."
        except (InvalidOperation, ValueError):
            errors["amount"] = "Please enter a valid numeric amount."

    category = str(payload.get("category") or "").strip()
    if category not in CATEGORIES:
        errors["category"] = "Please select a valid category."

    raw_date = str(payload.get("date") or "").strip()
    expense_date: Optional[date] = None
    if not raw_date:
        errors["date"] = "Expense date is required."
    else:
        try:
            expense_date = date.fromisoformat(raw_date)
        except ValueError:
            errors["date"] = "Date must be in YYYY-MM-DD format."

    payment_method = str(payload.get("payment_method") or "Cash").strip() or "Cash"
    if payment_method not in ALLOWED_PAYMENT_METHODS:
        payment_method = "Other"

    description = str(payload.get("description") or "").strip()[:300]
    learn_category = bool(payload.get("learn_category", True))

    if errors:
        first_msg = next(iter(errors.values()))
        err = ReceiptServiceError(first_msg, 400, "validation_failed")
        err.field_errors = errors  # type: ignore[attr-defined]
        raise err

    expense = Expense(
        user_id=user.id,
        title=title,
        amount=float(amount_dec),  # type: ignore[arg-type]
        category=category,
        date=expense_date,
        payment_method=payment_method,
        description=description,
    )

    previous_category = scan.parsed_category
    try:
        db.session.add(expense)
        db.session.flush()
        scan.expense_id = expense.id
        scan.status = "confirmed"
        scan.parsed_merchant = title[:160]
        scan.parsed_total = amount_dec
        scan.parsed_date = expense_date
        scan.parsed_category = category
        scan.parsed_payment_method = payment_method[:40]
        scan.confirmed_at = utcnow()
        scan.updated_at = utcnow()
        if learn_category and title and category != previous_category:
            record_category_correction(user.id, title, category)
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise ReceiptServiceError(
            "Could not save the confirmed expense.", 500, "db_error"
        ) from exc

    return expense


def discard_receipt_scan(scan: ReceiptScan) -> ReceiptScan:
    if scan.status == "confirmed":
        raise ReceiptServiceError(
            "Cannot discard a receipt that is already linked to a saved expense.",
            409,
            "already_confirmed",
        )
    scan.status = "discarded"
    scan.updated_at = utcnow()
    db.session.commit()
    return scan


def delete_receipt_scan(
    user_id: int, scan: ReceiptScan, config: Optional[ReceiptConfig] = None
) -> None:
    cfg = config or load_receipt_config()
    stored = scan.stored_filename
    try:
        db.session.delete(scan)
        db.session.commit()
    except SQLAlchemyError as exc:
        db.session.rollback()
        raise ReceiptServiceError(
            "Could not delete receipt scan.", 500, "db_error"
        ) from exc
    if stored:
        delete_receipt_file(cfg, user_id, stored)


def list_user_scans(
    user_id: int, status: Optional[str] = None, search: str = "", limit: int = 50
) -> List[ReceiptScan]:
    query = ReceiptScan.query.filter(ReceiptScan.user_id == user_id)
    if status and status in {"pending", "parsed", "confirmed", "discarded", "failed"}:
        query = query.filter(ReceiptScan.status == status)
    cleaned_search = (search or "").strip()[:100]
    if cleaned_search:
        like_term = f"%{cleaned_search.lower()}%"
        query = query.filter(
            db.or_(
                func.lower(ReceiptScan.parsed_merchant).like(like_term),
                func.lower(ReceiptScan.original_filename).like(like_term),
                func.lower(ReceiptScan.parsed_invoice_number).like(like_term),
            )
        )
    limit = max(1, min(int(limit or 50), 100))
    return query.order_by(ReceiptScan.created_at.desc(), ReceiptScan.id.desc()).limit(limit).all()
