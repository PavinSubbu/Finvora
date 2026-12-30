"""Strict file validation, magic-byte inspection, and filename sanitization."""

import hashlib
import os
import re
from dataclasses import dataclass
from typing import Optional

from app.receipts.config import ReceiptConfig

ALLOWED_EXTENSIONS = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".tif": "image/tiff",
    ".tiff": "image/tiff",
    ".pdf": "application/pdf",
}

ALLOWED_OCR_LANGUAGES = ("eng", "tam", "eng+tam")
ALLOWED_PREPROCESSING_PROFILES = ("auto", "thermal", "clean", "original")

_UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._\- ]+")
_CONTROL_RE = re.compile(r"[\x00-\x1f\x7f]")


class ReceiptValidationError(ValueError):
    """Raised when an uploaded receipt file fails safety/format validation."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True)
class ValidatedReceipt:
    original_filename: str
    extension: str
    content_type: str
    data: bytes
    sha256_hash: str
    is_pdf: bool


def sanitize_filename(raw_name: Optional[str]) -> str:
    """Strip path separators, traversal markers, and control characters."""
    name = (raw_name or "").replace("\\", "/").split("/")[-1]
    name = _CONTROL_RE.sub("", name).strip()
    name = _UNSAFE_FILENAME_RE.sub("_", name).strip(" .")
    if not name:
        return "receipt"
    if len(name) > 180:
        stem, ext = os.path.splitext(name)
        ext = ext[:12]
        name = stem[: 180 - len(ext)] + ext
    return name


def detect_magic_type(data: bytes) -> Optional[str]:
    """Identify image/PDF format from magic bytes rather than trusting headers."""
    if not data or len(data) < 4:
        return None
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith(b"BM"):
        return "image/bmp"
    if data.startswith((b"II*\x00", b"MM\x00*")):
        return "image/tiff"
    if data.startswith(b"%PDF-"):
        return "application/pdf"
    return None


def validate_language(raw_lang: Optional[str], default: str = "eng") -> str:
    lang = (raw_lang or default or "eng").strip().lower()
    if lang not in ALLOWED_OCR_LANGUAGES:
        raise ReceiptValidationError(
            "Unsupported OCR language. Choose English, Tamil, or English + Tamil."
        )
    return lang


def validate_profile(raw_profile: Optional[str], default: str = "auto") -> str:
    profile = (raw_profile or default or "auto").strip().lower()
    if profile not in ALLOWED_PREPROCESSING_PROFILES:
        raise ReceiptValidationError(
            "Unsupported preprocessing profile. Choose auto, thermal, clean, or original."
        )
    return profile


def validate_upload(file_storage, config: ReceiptConfig) -> ValidatedReceipt:
    """Read and thoroughly validate an uploaded receipt file."""
    if file_storage is None:
        raise ReceiptValidationError("Please choose a receipt image or PDF to scan.")
    raw_filename = getattr(file_storage, "filename", "") or ""
    if not raw_filename.strip():
        raise ReceiptValidationError("Please choose a receipt image or PDF to scan.")

    safe_name = sanitize_filename(raw_filename)
    _, ext = os.path.splitext(safe_name.lower())
    if ext not in ALLOWED_EXTENSIONS:
        raise ReceiptValidationError(
            "Unsupported file type. Upload JPG, PNG, WEBP, BMP, TIFF, or PDF receipts."
        )

    stream = file_storage.stream
    hard_cap = max(config.max_upload_bytes, config.max_pdf_bytes)
    data = stream.read(hard_cap + 1)
    if not data:
        raise ReceiptValidationError("The uploaded file is empty.")
    if len(data) > hard_cap:
        raise ReceiptValidationError(
            f"File exceeds the maximum limit ({config.max_upload_mb} MB for images, {config.max_pdf_mb} MB for PDFs).",
            status_code=413,
        )

    detected_type = detect_magic_type(data)
    if detected_type is None:
        raise ReceiptValidationError(
            "File contents do not match a valid image or PDF receipt."
        )

    expected_type = ALLOWED_EXTENSIONS[ext]
    is_pdf = detected_type == "application/pdf"
    if is_pdf and expected_type != "application/pdf":
        raise ReceiptValidationError("File extension does not match PDF contents.")
    if not is_pdf and expected_type == "application/pdf":
        raise ReceiptValidationError("File extension is .pdf but contents are not a PDF.")

    # Enforce per-type upload limits (10 MB images, 15 MB PDFs by default).
    if is_pdf and len(data) > config.max_pdf_bytes:
        raise ReceiptValidationError(
            f"PDF receipt exceeds the {config.max_pdf_mb} MB limit.",
            status_code=413,
        )
    if not is_pdf and len(data) > config.max_upload_bytes:
        raise ReceiptValidationError(
            f"Receipt image exceeds the {config.max_upload_mb} MB limit.",
            status_code=413,
        )

    # Verify image integrity and pixel cap before OCR runs.
    if not is_pdf:
        from io import BytesIO
        from PIL import Image, UnidentifiedImageError

        original_max = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = config.max_image_pixels
        try:
            with Image.open(BytesIO(data)) as img:
                width, height = img.size
                if width < 20 or height < 20:
                    raise ReceiptValidationError(
                        "Image is too small to read reliably (minimum 20×20 pixels)."
                    )
                if width * height > config.max_image_pixels:
                    raise ReceiptValidationError(
                        "Image resolution is too large to process safely."
                    )
                img.verify()
        except Image.DecompressionBombError as exc:
            raise ReceiptValidationError(
                "Image dimensions exceed safe processing limits."
            ) from exc
        except (UnidentifiedImageError, OSError, SyntaxError) as exc:
            raise ReceiptValidationError(
                "Could not decode the uploaded image. Try a JPG or PNG file."
            ) from exc
        finally:
            Image.MAX_IMAGE_PIXELS = original_max

    digest = hashlib.sha256(data).hexdigest()
    return ValidatedReceipt(
        original_filename=safe_name,
        extension=ext,
        content_type=detected_type,
        data=data,
        sha256_hash=digest,
        is_pdf=is_pdf,
    )
