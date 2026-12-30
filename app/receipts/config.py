"""Environment-backed configuration for local-only Receipt Scanner and OCR."""

import os
import shutil
import tempfile
from dataclasses import dataclass

from config.settings import PROJECT_ROOT as BASE_DIR
LOCAL_TESSERACT_PATH = os.path.join(BASE_DIR, ".local", "tesseract", "tesseract")
DEFAULT_STORAGE_DIR = os.path.join(tempfile.gettempdir(), "cloud-expense-receipts")


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int = 1, maximum: int = 100000) -> int:
    try:
        value = int(os.environ.get(name, str(default)).strip())
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))


def discover_tesseract_cmd() -> str:
    """Locate a local Tesseract executable without modifying system state."""
    explicit = (os.environ.get("RECEIPT_TESSERACT_CMD") or "").strip()
    if explicit:
        expanded = os.path.abspath(os.path.expanduser(explicit))
        if os.path.isfile(expanded) and os.access(expanded, os.X_OK):
            return expanded
        return ""
    if os.path.isfile(LOCAL_TESSERACT_PATH) and os.access(LOCAL_TESSERACT_PATH, os.X_OK):
        return LOCAL_TESSERACT_PATH
    system_cmd = shutil.which("tesseract")
    return system_cmd or ""


@dataclass(frozen=True)
class ReceiptConfig:
    enabled: bool = True
    persist_files: bool = True
    max_upload_mb: int = 10
    max_pdf_mb: int = 15
    storage_dir: str = DEFAULT_STORAGE_DIR
    tesseract_cmd: str = ""
    default_lang: str = "eng"
    max_pdf_pages: int = 5
    max_image_pixels: int = 36_000_000
    max_stored_dimension: int = 2400
    compress_threshold_bytes: int = 2 * 1024 * 1024
    ocr_timeout_seconds: int = 30
    pdf_render_dpi: int = 220
    ai_refine_enabled: bool = False
    rate_limit_scans: int = 20
    rate_limit_window_minutes: int = 5

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def max_pdf_bytes(self) -> int:
        return self.max_pdf_mb * 1024 * 1024

    @property
    def max_request_bytes(self) -> int:
        # Headroom for multipart form headers/fields around the largest allowed upload.
        return max(self.max_upload_bytes, self.max_pdf_bytes) + 512 * 1024

    def safe_summary(self) -> dict:
        return {
            "enabled": self.enabled,
            "persist_files": self.persist_files,
            "max_upload_mb": self.max_upload_mb,
            "max_image_mb": self.max_upload_mb,
            "max_pdf_mb": self.max_pdf_mb,
            "max_upload_bytes": self.max_upload_bytes,
            "max_pdf_bytes": self.max_pdf_bytes,
            "default_lang": self.default_lang,
            "max_pdf_pages": self.max_pdf_pages,
            "ocr_timeout_seconds": self.ocr_timeout_seconds,
            "ai_refine_enabled": self.ai_refine_enabled,
            "cloud_ocr": False,
        }


def load_receipt_config() -> ReceiptConfig:
    default_lang = (os.environ.get("RECEIPT_DEFAULT_LANG", "eng") or "eng").strip().lower()
    if default_lang not in {"eng", "tam", "eng+tam"}:
        default_lang = "eng"
    storage_raw = (os.environ.get("RECEIPT_STORAGE_DIR") or DEFAULT_STORAGE_DIR).strip()
    storage_dir = os.path.abspath(os.path.expanduser(storage_raw))
    # Support both legacy RECEIPT_MAX_UPLOAD_MB and explicit RECEIPT_MAX_IMAGE_MB.
    image_mb_raw = os.environ.get("RECEIPT_MAX_IMAGE_MB") or os.environ.get("RECEIPT_MAX_UPLOAD_MB")
    try:
        max_image_mb = max(1, min(25, int(str(image_mb_raw).strip()))) if image_mb_raw else 10
    except (TypeError, ValueError):
        max_image_mb = 10
    return ReceiptConfig(
        enabled=_env_bool("RECEIPT_OCR_ENABLED", True),
        persist_files=_env_bool("RECEIPT_PERSIST_FILES", True),
        max_upload_mb=max_image_mb,
        max_pdf_mb=_env_int("RECEIPT_MAX_PDF_MB", 15, minimum=1, maximum=30),
        storage_dir=storage_dir,
        tesseract_cmd=discover_tesseract_cmd(),
        default_lang=default_lang,
        max_pdf_pages=_env_int("RECEIPT_MAX_PDF_PAGES", 5, minimum=1, maximum=15),
        max_image_pixels=_env_int(
            "RECEIPT_MAX_IMAGE_PIXELS", 36_000_000, minimum=1_000_000, maximum=80_000_000
        ),
        max_stored_dimension=_env_int(
            "RECEIPT_MAX_STORED_DIMENSION", 2400, minimum=1000, maximum=4000
        ),
        ocr_timeout_seconds=_env_int("RECEIPT_OCR_TIMEOUT_SECONDS", 30, minimum=5, maximum=120),
        pdf_render_dpi=_env_int("RECEIPT_PDF_RENDER_DPI", 220, minimum=120, maximum=350),
        ai_refine_enabled=_env_bool("RECEIPT_AI_REFINE_ENABLED", False),
        rate_limit_scans=_env_int("RECEIPT_RATE_LIMIT_SCANS", 20, minimum=1, maximum=200),
        rate_limit_window_minutes=_env_int(
            "RECEIPT_RATE_LIMIT_WINDOW_MINUTES", 5, minimum=1, maximum=60
        ),
    )
