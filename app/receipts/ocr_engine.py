"""Local-only Tesseract OCR engine wrapper with graceful degradation."""

import importlib.util
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from app.ai.privacy import redact_sensitive_text, strip_control_chars
from app.receipts.config import ReceiptConfig, load_receipt_config
from app.receipts.preprocessing import CV2_AVAILABLE, PYMUPDF_AVAILABLE, PreparedPage

try:
    import pytesseract

    PYTESSERACT_AVAILABLE = True
except Exception:
    pytesseract = None
    PYTESSERACT_AVAILABLE = False

SUPPORTED_UI_LANGS = ("eng", "tam", "eng+tam")


class OCRError(RuntimeError):
    """Raised when local OCR execution fails or is unavailable."""

    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class OCRResult:
    text: str
    confidence: float
    engine: str
    language: str
    page_confidences: List[float] = field(default_factory=list)
    used_embedded_pdf_text: bool = False
    warnings: List[str] = field(default_factory=list)


def _configure_tesseract(tesseract_cmd: str) -> None:
    if not PYTESSERACT_AVAILABLE:
        raise OCRError("pytesseract is not installed in this Python environment.", 503)
    if not tesseract_cmd:
        raise OCRError(
            "Local Tesseract OCR binary was not found. Configure RECEIPT_TESSERACT_CMD or install Tesseract.",
            503,
        )
    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd


def get_ocr_status(config: Optional[ReceiptConfig] = None) -> Dict[str, object]:
    """Return safe local OCR readiness metadata without invoking cloud services."""
    cfg = config or load_receipt_config()
    pillow_ok = importlib.util.find_spec("PIL") is not None
    version = ""
    languages: List[str] = []
    available = False
    message = ""

    if not cfg.enabled:
        message = "Receipt OCR is disabled by configuration."
    elif not PYTESSERACT_AVAILABLE:
        message = "pytesseract Python package is not installed."
    elif not cfg.tesseract_cmd:
        message = "Local Tesseract executable not found."
    else:
        try:
            _configure_tesseract(cfg.tesseract_cmd)
            version = str(pytesseract.get_tesseract_version())
            raw_langs = pytesseract.get_languages(config="")
            languages = sorted({str(lang).strip() for lang in raw_langs if lang})
            available = True
            message = f"Local Tesseract {version} ready (offline, no cloud OCR)."
        except Exception as exc:
            message = f"Local Tesseract could not be initialized ({exc.__class__.__name__})."

    usable_languages = []
    if "eng" in languages:
        usable_languages.append("eng")
    if "tam" in languages:
        usable_languages.append("tam")
    if "eng" in languages and "tam" in languages:
        usable_languages.append("eng+tam")

    return {
        "enabled": cfg.enabled,
        "persist_files": cfg.persist_files,
        "available": available,
        "engine": "tesseract" if available else "none",
        "version": version,
        "installed_languages": languages,
        "supported_languages": usable_languages or ["eng"],
        "default_language": cfg.default_lang,
        "opencv_available": CV2_AVAILABLE,
        "pillow_available": pillow_ok,
        "pymupdf_available": PYMUPDF_AVAILABLE,
        "max_upload_mb": cfg.max_upload_mb,
        "max_image_mb": cfg.max_upload_mb,
        "max_pdf_mb": cfg.max_pdf_mb,
        "max_pdf_pages": cfg.max_pdf_pages,
        "cloud_ocr": False,
        "local_only": True,
        "message": message,
    }


def _validate_lang_installed(lang: str, config: ReceiptConfig) -> str:
    requested_parts = [part.strip().lower() for part in lang.split("+") if part.strip()]
    if not requested_parts or any(part not in {"eng", "tam"} for part in requested_parts):
        raise OCRError("Unsupported OCR language requested.", 400)
    installed = set(pytesseract.get_languages(config=""))
    missing = [part for part in requested_parts if part not in installed]
    if missing:
        raise OCRError(
            f"Requested OCR language pack not installed locally: {', '.join(missing)}.",
            400,
        )
    return "+".join(requested_parts)


def _mean_word_confidence(data: dict) -> float:
    confs = []
    texts = data.get("text") or []
    raw_confs = data.get("conf") or []
    for text, conf in zip(texts, raw_confs):
        if not str(text or "").strip():
            continue
        try:
            score = float(conf)
        except (TypeError, ValueError):
            continue
        if score >= 0:
            confs.append(score)
    if not confs:
        return 0.0
    return round(sum(confs) / len(confs), 2)


def run_ocr_on_pages(
    pages: List[PreparedPage],
    language: str = "eng",
    config: Optional[ReceiptConfig] = None,
) -> OCRResult:
    """Extract text and confidence across prepared receipt pages locally."""
    cfg = config or load_receipt_config()
    if not cfg.enabled:
        raise OCRError("Receipt OCR is disabled by configuration.", 503)
    if not pages:
        raise OCRError("No readable pages were found in the uploaded receipt.", 400)

    # Check if every page has clean embedded PDF text (fast path, no Tesseract call needed).
    all_embedded = all(len((p.embedded_text or "").strip()) >= 40 for p in pages)
    if all_embedded:
        joined = "\n\n".join(p.embedded_text.strip() for p in pages if p.embedded_text.strip())
        cleaned = redact_sensitive_text(strip_control_chars(joined))[:20000]
        return OCRResult(
            text=cleaned,
            confidence=96.0,
            engine="pdf_text",
            language=language,
            page_confidences=[96.0 for _ in pages],
            used_embedded_pdf_text=True,
        )

    _configure_tesseract(cfg.tesseract_cmd)
    validated_lang = _validate_lang_installed(language, cfg)

    # --oem 3: default LSTM engine; --psm 6: uniform block of text (ideal for receipts)
    tess_config = "--oem 3 --psm 6"
    texts: List[str] = []
    page_confs: List[float] = []
    warnings: List[str] = []
    used_embedded = False

    for idx, page in enumerate(pages, start=1):
        embedded = (page.embedded_text or "").strip()
        if len(embedded) >= 40:
            texts.append(embedded)
            page_confs.append(96.0)
            used_embedded = True
            continue
        try:
            data = pytesseract.image_to_data(
                page.image,
                lang=validated_lang,
                config=tess_config,
                output_type=pytesseract.Output.DICT,
                timeout=cfg.ocr_timeout_seconds,
            )
            page_text = pytesseract.image_to_string(
                page.image,
                lang=validated_lang,
                config=tess_config,
                timeout=cfg.ocr_timeout_seconds,
            )
            conf = _mean_word_confidence(data)
            # If PSM 6 yields very little text or weak confidence, try PSM 4 (single column).
            if len((page_text or "").strip()) < 25 or (conf > 0 and conf < 45):
                alt_text = pytesseract.image_to_string(
                    page.image,
                    lang=validated_lang,
                    config="--oem 3 --psm 4",
                    timeout=cfg.ocr_timeout_seconds,
                )
                if len((alt_text or "").strip()) > len((page_text or "").strip()) * 1.15:
                    page_text = alt_text
                    alt_data = pytesseract.image_to_data(
                        page.image,
                        lang=validated_lang,
                        config="--oem 3 --psm 4",
                        output_type=pytesseract.Output.DICT,
                        timeout=cfg.ocr_timeout_seconds,
                    )
                    alt_conf = _mean_word_confidence(alt_data)
                    if alt_conf > conf:
                        conf = alt_conf
        except RuntimeError as exc:
            # pytesseract raises RuntimeError on timeout.
            warnings.append(f"OCR timed out on page {idx}.")
            raise OCRError(
                "Receipt OCR took too long to process. Try a smaller or clearer image.",
                504,
            ) from exc
        except Exception as exc:
            raise OCRError(
                f"Local OCR failed to process the receipt ({exc.__class__.__name__}).",
                500,
            ) from exc

        cleaned_page = redact_sensitive_text(strip_control_chars(page_text or "")).strip()
        if cleaned_page:
            texts.append(cleaned_page)
        page_confs.append(conf)

    full_text = "\n\n".join(texts).strip()
    if len(full_text) > 20000:
        full_text = full_text[:20000].rstrip()
        warnings.append("Extracted OCR text was truncated to 20,000 characters.")

    valid_confs = [c for c in page_confs if c > 0]
    overall_conf = round(sum(valid_confs) / len(valid_confs), 2) if valid_confs else 0.0
    if not full_text:
        warnings.append("No readable text was detected in this receipt.")
    elif overall_conf and overall_conf < 55:
        warnings.append("OCR confidence is low; please carefully review all extracted fields.")

    engine_name = "pdf_text+tesseract" if used_embedded else "tesseract"
    return OCRResult(
        text=full_text,
        confidence=overall_conf,
        engine=engine_name,
        language=validated_lang,
        page_confidences=page_confs,
        used_embedded_pdf_text=used_embedded,
        warnings=warnings,
    )
