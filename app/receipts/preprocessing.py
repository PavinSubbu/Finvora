"""Image/PDF preprocessing pipeline tuned for phone photos and thermal receipts."""

from dataclasses import dataclass, field
from io import BytesIO
from typing import List, Optional, Tuple

from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from app.receipts.config import ReceiptConfig

try:
    import cv2
    import numpy as np

    CV2_AVAILABLE = True
except Exception:
    cv2 = None
    np = None
    CV2_AVAILABLE = False

try:
    import pypdfium2 as pdfium

    PDF_AVAILABLE = True
    PDF_ENGINE = "pypdfium2"
except Exception:
    pdfium = None
    PDF_AVAILABLE = False
    PDF_ENGINE = "none"


@dataclass
class PreparedPage:
    image: Image.Image
    embedded_text: str = ""
    width: int = 0
    height: int = 0
    warnings: List[str] = field(default_factory=list)
    blur_score: Optional[float] = None
    mean_brightness: Optional[float] = None
    deskew_angle: float = 0.0


def _compute_quality_metrics(gray_array) -> Tuple[Optional[float], Optional[float], List[str]]:
    warnings: List[str] = []
    if not CV2_AVAILABLE or gray_array is None:
        return None, None, warnings
    blur_score = float(cv2.Laplacian(gray_array, cv2.CV_64F).var())
    brightness = float(gray_array.mean())
    if blur_score < 60.0:
        warnings.append("Image appears slightly blurry; double-check extracted numbers.")
    if brightness < 75.0:
        warnings.append("Image appears dark; brighter lighting improves accuracy.")
    elif brightness > 246.0:
        warnings.append("Image looks overexposed or very faint.")
    return round(blur_score, 1), round(brightness, 1), warnings


def _deskew_gray(gray_array):
    """Estimate small skew angle (±15°) and straighten text lines safely."""
    if not CV2_AVAILABLE:
        return gray_array, 0.0
    try:
        inverted = cv2.bitwise_not(
            cv2.threshold(gray_array, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)[1]
        )
        coords = cv2.findNonZero(inverted)
        if coords is None or len(coords) < 200:
            return gray_array, 0.0
        angle = cv2.minAreaRect(coords)[-1]
        # Handle both OpenCV 5.x ([-90, 0)) and OpenCV 4.x ((0, 90]) conventions.
        if angle < -45:
            angle = 90 + angle
        elif angle > 45:
            angle = angle - 90
        if abs(angle) < 0.7 or abs(angle) > 15.0:
            return gray_array, 0.0
        height, width = gray_array.shape[:2]
        center = (width // 2, height // 2)
        matrix = cv2.getRotationMatrix2D(center, angle, 1.0)
        rotated = cv2.warpAffine(
            gray_array,
            matrix,
            (width, height),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )
        return rotated, round(float(angle), 2)
    except Exception:
        return gray_array, 0.0


def _upscale_if_needed(image: Image.Image) -> Tuple[Image.Image, bool]:
    """Upscale small receipts so Tesseract gets comfortable glyph height."""
    width, height = image.size
    if width < 900:
        scale = min(2.2, 1100.0 / max(width, 1))
        new_size = (int(width * scale), int(height * scale))
        if new_size[0] * new_size[1] <= 12_000_000:
            return image.resize(new_size, Image.Resampling.LANCZOS), True
    if max(width, height) > 2800:
        scale = 2800.0 / max(width, height)
        new_size = (max(1, int(width * scale)), max(1, int(height * scale)))
        return image.resize(new_size, Image.Resampling.LANCZOS), False
    return image, False


def preprocess_image(image: Image.Image, profile: str = "auto") -> PreparedPage:
    """Apply selected preprocessing profile and return grayscale/binary PIL image."""
    warnings: List[str] = []
    # Apply EXIF rotation tag from smartphone cameras.
    img = ImageOps.exif_transpose(image)
    orig_width, orig_height = img.size
    if orig_width < 450:
        warnings.append("Low-resolution image detected; OCR accuracy may be reduced.")

    if img.mode not in ("RGB", "L"):
        if img.mode == "RGBA":
            bg = Image.new("RGB", img.size, (255, 255, 255))
            bg.paste(img, mask=img.split()[-1])
            img = bg
        else:
            img = img.convert("RGB")

    img, _ = _upscale_if_needed(img)
    gray_pil = img.convert("L")

    if profile == "original":
        return PreparedPage(
            image=gray_pil,
            width=orig_width,
            height=orig_height,
            warnings=warnings,
        )

    if not CV2_AVAILABLE:
        # Pure Pillow fallback if OpenCV is unavailable.
        enhanced = ImageOps.autocontrast(gray_pil)
        if profile == "thermal":
            enhanced = ImageEnhance.Contrast(enhanced).enhance(2.0)
        elif profile == "auto":
            enhanced = ImageEnhance.Contrast(enhanced).enhance(1.4)
            enhanced = enhanced.filter(ImageFilter.SHARPEN)
        return PreparedPage(
            image=enhanced,
            width=orig_width,
            height=orig_height,
            warnings=warnings,
        )

    gray = np.array(gray_pil)
    blur_score, brightness, q_warnings = _compute_quality_metrics(gray)
    warnings.extend(q_warnings)

    deskew_angle = 0.0
    if profile == "clean":
        # Light contrast normalization works best for sharp digital screenshots.
        clahe = cv2.createCLAHE(clipLimit=1.5, tileGridSize=(8, 8))
        processed = clahe.apply(gray)
        return PreparedPage(
            image=Image.fromarray(processed),
            width=orig_width,
            height=orig_height,
            warnings=warnings,
            blur_score=blur_score,
            mean_brightness=brightness,
            deskew_angle=0.0,
        )

    if profile == "thermal":
        gray, deskew_angle = _deskew_gray(gray)
        denoised = cv2.bilateralFilter(gray, 7, 50, 50)
        clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
        boosted = clahe.apply(denoised)
        processed = cv2.adaptiveThreshold(
            boosted,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            31,
            12,
        )
        return PreparedPage(
            image=Image.fromarray(processed),
            width=orig_width,
            height=orig_height,
            warnings=warnings,
            blur_score=blur_score,
            mean_brightness=brightness,
            deskew_angle=deskew_angle,
        )

    # Default "auto" profile: balanced denoise + CLAHE + deskew without harsh
    # over-binarization that can break crisp digital fonts or Tamil diacritics.
    gray, deskew_angle = _deskew_gray(gray)
    denoised = cv2.medianBlur(gray, 3) if (blur_score or 100.0) < 90.0 else gray
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    processed = clahe.apply(denoised)
    # Apply adaptive thresholding only when dynamic range is genuinely low
    # (faded ink / dim shadow photo) rather than crisp black-on-white receipts
    # where ink covers < 2% of pixels on a white margin.
    dynamic_range = float(processed.max()) - float(processed.min())
    if dynamic_range < 120.0 or (brightness is not None and brightness < 140.0):
        processed = cv2.adaptiveThreshold(
            processed,
            255,
            cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
            cv2.THRESH_BINARY,
            31,
            10,
        )
    return PreparedPage(
        image=Image.fromarray(processed),
        width=orig_width,
        height=orig_height,
        warnings=warnings,
        blur_score=blur_score,
        mean_brightness=brightness,
        deskew_angle=deskew_angle,
    )


def optimize_receipt_image(
    data: bytes, extension: str, config: ReceiptConfig
) -> Tuple[bytes, str, bool]:
    """Auto-orient, resize and compress oversized receipt images for storage & OCR.

    Leaves small crisp images untouched. Returns (bytes, extension, was_compressed).
    """
    ext = (extension or ".jpg").lower()
    if ext == ".pdf":
        return data, ext, False
    if len(data) <= config.compress_threshold_bytes:
        return data, ext, False

    original_max = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = config.max_image_pixels
    try:
        with Image.open(BytesIO(data)) as img:
            img = ImageOps.exif_transpose(img)
            if img.mode not in ("RGB", "L"):
                if img.mode == "RGBA":
                    bg = Image.new("RGB", img.size, (255, 255, 255))
                    bg.paste(img, mask=img.split()[-1])
                    img = bg
                else:
                    img = img.convert("RGB")
            w, h = img.size
            max_dim = config.max_stored_dimension
            if max(w, h) > max_dim:
                scale = max_dim / float(max(w, h))
                img = img.resize(
                    (max(1, int(w * scale)), max(1, int(h * scale))),
                    Image.Resampling.LANCZOS,
                )
            buf = BytesIO()
            img.save(buf, format="JPEG", quality=88, optimize=True)
            compressed = buf.getvalue()
            if len(compressed) < len(data):
                return compressed, ".jpg", True
            return data, ext, False
    except Exception:
        return data, ext, False
    finally:
        Image.MAX_IMAGE_PIXELS = original_max


def prepare_receipt_pages(
    data: bytes, is_pdf: bool, profile: str, config: ReceiptConfig
) -> Tuple[List[PreparedPage], int, List[str]]:
    """Decode an image or PDF into preprocessed PreparedPage entries.

    Returns (pages, total_page_count, warnings).
    For digital PDFs with embedded text, embedded_text is populated so OCR can
    be skipped or supplemented for faster, cleaner results.
    """
    if not is_pdf:
        original_max = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = config.max_image_pixels
        try:
            with Image.open(BytesIO(data)) as img:
                img.load()
                prepared = preprocess_image(img, profile=profile)
                return [prepared], 1, prepared.warnings
        finally:
            Image.MAX_IMAGE_PIXELS = original_max

    if not PDF_AVAILABLE:
        raise RuntimeError(
            "PDF receipt scanning requires pypdfium2, which is not installed in this environment."
        )

    try:
        doc = pdfium.PdfDocument(data)
    except Exception as exc:
        msg = str(exc).lower()
        if "password" in msg:
            raise ValueError("Password-protected PDFs cannot be scanned. Remove the password and try again.") from exc
        raise ValueError("Could not read the uploaded PDF. It may be corrupted or encrypted.") from exc

    try:
        total_pages = len(doc)
        if total_pages <= 0:
            raise ValueError("The uploaded PDF contains no pages.")
        warnings: List[str] = []
        pages_to_process = min(total_pages, config.max_pdf_pages)
        if total_pages > config.max_pdf_pages:
            warnings.append(
                f"PDF has {total_pages} pages; scanned the first {config.max_pdf_pages} pages."
            )
        pages: List[PreparedPage] = []
        for idx in range(pages_to_process):
            page = doc[idx]
            textpage = None
            bitmap = None
            try:
                textpage = page.get_textpage()
                embedded = (textpage.get_text_range() or "").replace("\r\n", "\n").replace("\r", "\n").strip()
                width, height = page.get_size()
                zoom = config.pdf_render_dpi / 72.0
                bitmap = page.render(scale=zoom)
                pil_image = bitmap.to_pil().convert("RGB")
                # If substantial clean embedded text exists, skip heavy thresholding.
                if len(embedded) >= 40:
                    pages.append(
                        PreparedPage(
                            image=pil_image,
                            embedded_text=embedded,
                            width=int(width),
                            height=int(height),
                        )
                    )
                else:
                    prepared = preprocess_image(pil_image, profile=profile)
                    prepared.embedded_text = embedded
                    pages.append(prepared)
                    warnings.extend(prepared.warnings)
            finally:
                if bitmap is not None:
                    bitmap.close()
                if textpage is not None:
                    textpage.close()
                page.close()
        return pages, total_pages, warnings
    finally:
        doc.close()
