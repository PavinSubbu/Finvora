"""Phase 11 Receipt Scanner & OCR comprehensive automated test suite.

Runs strictly against isolated temporary SQLite databases and temporary receipt
storage directories. Never touches repository expenses.db, .env, or production.
"""

import hashlib
import io
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from unittest import mock

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import letter
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as pdf_canvas

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

EXPENSES_DB = ROOT / "expenses.db"
EXPENSES_DB_SHA_BEFORE = (
    hashlib.sha256(EXPENSES_DB.read_bytes()).hexdigest()
    if EXPENSES_DB.exists()
    else None
)

TMP_DIR = Path(tempfile.mkdtemp(prefix="phase11_test_"))
TEST_DB = TMP_DIR / "phase11.db"
TEST_STORAGE = TMP_DIR / "receipt_storage"

os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
os.environ["DB_AUTO_CREATE"] = "true"
os.environ["SEED_DEMO_DATA"] = "false"
os.environ["SECRET_KEY"] = "phase11-test-secret-key-not-production"
os.environ["AI_ENABLED"] = "false"
os.environ["AI_CLOUD_ENABLED"] = "false"
os.environ["RECEIPT_STORAGE_DIR"] = str(TEST_STORAGE)
os.environ["RECEIPT_MAX_UPLOAD_MB"] = "2"
os.environ["RECEIPT_RATE_LIMIT_SCANS"] = "25"
os.environ["RECEIPT_RATE_LIMIT_WINDOW_MINUTES"] = "5"

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
app = create_app()
from app.models import AICategoryPreference, Expense, RateLimit, ReceiptScan, User  # noqa: E402
from app.receipts.config import load_receipt_config  # noqa: E402
from app.receipts.ocr_engine import OCRError, get_ocr_status, run_ocr_on_pages  # noqa: E402
from app.receipts.parser import parse_receipt_text  # noqa: E402
from app.receipts.storage import (  # noqa: E402
    _resolve_user_path,
    delete_receipt_file,
    read_receipt_file,
    save_receipt_file,
)
from app.receipts.validation import (  # noqa: E402
    ReceiptValidationError,
    sanitize_filename,
    validate_language,
    validate_profile,
    validate_upload,
)
from werkzeug.datastructures import FileStorage  # noqa: E402

passed = 0
failed = 0
failures = []


def check(condition, label, detail=""):
    global passed, failed
    if condition:
        passed += 1
        print(f"  PASS: {label}")
    else:
        failed += 1
        msg = f"{label}" + (f" ({detail})" if detail else "")
        failures.append(msg)
        print(f"  FAIL: {msg}")


def load_font(size=26, bold=False, tamil=False):
    candidates = []
    if tamil:
        candidates = [
            "/usr/share/fonts/truetype/noto/NotoSansTamil-Bold.ttf"
            if bold
            else "/usr/share/fonts/truetype/noto/NotoSansTamil-Regular.ttf",
            "/usr/share/fonts/truetype/noto/NotoSerifTamil-Regular.ttf",
        ]
    else:
        candidates = [
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf"
            if bold
            else "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
            if bold
            else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    for path in candidates:
        if os.path.isfile(path):
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def make_receipt_image(
    lines,
    fmt="PNG",
    bg=(255, 255, 255),
    fg=(20, 20, 20),
    rotate=0,
    font_size=26,
    tamil=False,
    width=900,
):
    font = load_font(size=font_size, tamil=tamil)
    line_h = int(font_size * 1.65)
    height = max(240, 80 + line_h * len(lines))
    img = Image.new("RGB", (width, height), bg)
    draw = ImageDraw.Draw(img)
    y = 40
    for line in lines:
        draw.text((48, y), line, fill=fg, font=font)
        y += line_h
    if rotate:
        img = img.rotate(rotate, expand=True, fillcolor=bg)
    buf = io.BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def make_digital_pdf(lines):
    buf = io.BytesIO()
    c = pdf_canvas.Canvas(buf, pagesize=letter)
    c.setFont("Helvetica", 12)
    y = 750
    for line in lines:
        c.drawString(60, y, line)
        y -= 20
    c.save()
    return buf.getvalue()


def make_scanned_pdf(png_bytes):
    buf = io.BytesIO()
    c = pdf_canvas.Canvas(buf, pagesize=letter)
    img_reader = ImageReader(io.BytesIO(png_bytes))
    c.drawImage(img_reader, 40, 180, width=520, preserveAspectRatio=True, mask="auto")
    c.save()
    return buf.getvalue()


def extract_csrf(html):
    m = re.search(r'name="csrf-token"\s+content="([^"]+)"', html)
    if m:
        return m.group(1)
    m = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    return m.group(1) if m else ""


def flask_cli(db_path, *args):
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{db_path}"
    env["APP_ENV"] = "development"
    env["DB_AUTO_CREATE"] = "false"
    env["FLASK_APP"] = "wsgi:app"
    return subprocess.run(
        [sys.executable, "-m", "flask", *args],
        cwd=str(ROOT),
        env=env,
        capture_output=True,
        text=True,
    )


def create_user(email, full_name, password="Password123!"):
    user = User(email=email, full_name=full_name, currency="INR")
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def login_and_csrf(client, email, password="Password123!"):
    login_page = client.get("/login")
    token = extract_csrf(login_page.get_data(as_text=True))
    resp = client.post(
        "/login",
        data={"email": email, "password": password, "csrf_token": token},
        follow_redirects=True,
    )
    page = client.get("/receipts")
    return resp, extract_csrf(page.get_data(as_text=True))


def reset_scan_rate_limits():
    RateLimit.query.filter_by(scope="receipt_scan").delete(synchronize_session=False)
    db.session.commit()


try:
    print("\n1. OCR capability & config")
    cfg = load_receipt_config()
    status = get_ocr_status(cfg)
    check(status["available"] is True, "local Tesseract OCR is detected and available", str(status))
    check(status["cloud_ocr"] is False and status["local_only"] is True, "OCR reports strictly local-only")
    check("eng" in status["supported_languages"], "English language pack available")
    check("tam" in status["supported_languages"], "Tamil language pack available")
    check("eng+tam" in status["supported_languages"], "Combined eng+tam language available")
    check(status["opencv_available"] is True, "OpenCV preprocessing available")
    check(status["pdf_available"] is True and status["pdf_engine"] == "pypdfium2", "pypdfium2 PDF support available")

    print("\n2. File validation, sanitization & storage security")
    check(sanitize_filename("../../etc/passwd.png") == "passwd.png", "path traversal stripped from filename")
    check(sanitize_filename("..\\evil\\bill\x00.jpg") == "bill.jpg", "backslash and null bytes stripped")
    check(validate_language("eng+tam") == "eng+tam", "valid language accepted")
    try:
        validate_language("eng --psm 1; rm -rf /")
        check(False, "malicious language string rejected")
    except ReceiptValidationError:
        check(True, "malicious language string rejected")
    try:
        validate_profile("hacked")
        check(False, "invalid profile rejected")
    except ReceiptValidationError:
        check(True, "invalid profile rejected")

    valid_png = make_receipt_image(["DEMO STORE", "Total 100.00"])
    v = validate_upload(
        FileStorage(stream=io.BytesIO(valid_png), filename="receipt.png"), cfg
    )
    check(v.content_type == "image/png" and not v.is_pdf and len(v.sha256_hash) == 64, "valid PNG accepted")

    for bad_name, bad_bytes, label in [
        ("empty.png", b"", "empty file rejected"),
        ("fake.jpg", b"<html><script>alert(1)</script></html>", "HTML spoofed as JPG rejected"),
        ("malware.exe", b"MZ\x90\x00executable", "EXE rejected"),
        ("note.pdf", valid_png, "PNG spoofed as PDF rejected"),
    ]:
        try:
            validate_upload(FileStorage(stream=io.BytesIO(bad_bytes), filename=bad_name), cfg)
            check(False, label)
        except ReceiptValidationError:
            check(True, label)

    oversized = b"\x89PNG\r\n\x1a\n" + b"0" * (cfg.max_upload_bytes + 100)
    try:
        validate_upload(FileStorage(stream=io.BytesIO(oversized), filename="big.png"), cfg)
        check(False, "oversized receipt rejected with 413")
    except ReceiptValidationError as exc:
        check(exc.status_code == 413, "oversized receipt rejected with 413")

    stored = save_receipt_file(cfg, 99, ".png", valid_png)
    stored_path = _resolve_user_path(cfg, 99, stored)
    check(stored_path is not None and os.path.isfile(stored_path), "private receipt saved")
    check((os.stat(stored_path).st_mode & 0o777) == 0o600, "saved receipt file has 0600 permissions")
    check(_resolve_user_path(cfg, 99, "../../etc/passwd") is None, "storage rejects path traversal read")
    check(read_receipt_file(cfg, 99, stored) == valid_png, "saved receipt reads back identically")
    check(read_receipt_file(cfg, 100, stored) is None, "storage isolates users")
    check(delete_receipt_file(cfg, 99, stored) is True, "saved receipt deleted cleanly")
    check(not os.path.exists(stored_path), "deleted file no longer exists on disk")

    print("\n3. Deterministic receipt parser tests")
    with app.app_context():
        indian_text = """
        TAX INVOICE
        Reliance Fresh Mart
        12 Anna Salai, Chennai 600002
        GSTIN: 33AABCR1234F1Z5
        Invoice No: INV-2026-8841
        Date: 28/12/2026
        Rice 5kg             1 x 350.00   350.00
        Cooking Oil 1L       2 x 165.00   330.00
        Fresh Milk 1L                     60.00
        Sub Total                         740.00
        CGST 9%                           66.60
        SGST 9%                           66.60
        Total Savings                     40.00
        Total Qty: 4
        Grand Total               Rs. 873.20
        Paid via UPI GPay
        Thank you for shopping!
        """
        p1 = parse_receipt_text(indian_text, ocr_confidence=91.0)
        check(p1.merchant == "Reliance Fresh Mart", "Indian merchant extracted", p1.merchant)
        check(p1.receipt_date == date(2026, 12, 28), "Indian DD/MM/YYYY date extracted", str(p1.receipt_date))
        check(p1.total == Decimal("873.20"), "Indian Grand Total disambiguated", str(p1.total))
        check(p1.subtotal == Decimal("740.00"), "subtotal extracted", str(p1.subtotal))
        check(p1.tax == Decimal("133.20"), "CGST + SGST summed", str(p1.tax))
        check(p1.currency == "INR", "currency detected as INR", p1.currency)
        check(p1.payment_method == "UPI", "payment method detected as UPI", p1.payment_method)
        check(p1.invoice_number == "INV-2026-8841", "invoice number extracted", p1.invoice_number)
        check(len(p1.line_items) >= 3, "line items extracted", str(len(p1.line_items)))
        check(p1.category == "Food", "category inferred as Food", p1.category)
        check(p1.confidence_score >= Decimal("80.00"), "high confidence score", str(p1.confidence_score))

        indian_big = """
        Metro Electronics
        Date: 2026-11-15
        Laptop                        1,23,456.50
        Discount                         3,456.50
        Net Payable                  ₹1,20,000.00
        Credit Card Payment
        """
        p_big = parse_receipt_text(indian_big, ocr_confidence=88.0)
        check(p_big.total == Decimal("120000.00"), "Indian lakh comma grouping parsed", str(p_big.total))
        check(p_big.discount == Decimal("3456.50"), "discount parsed", str(p_big.discount))
        check(p_big.payment_method == "Credit Card", "credit card detected", p_big.payment_method)
        check(p_big.receipt_date == date(2026, 11, 15), "ISO date parsed", str(p_big.receipt_date))

        usd_text = """
        Coffee House Roasters
        Dec 20, 2026
        Cappuccino                     $5.50
        Bagel                          $4.25
        Tax                            $0.75
        Total                         $10.50
        VISA card ending 4242
        """
        p_usd = parse_receipt_text(usd_text, ocr_confidence=90.0)
        check(p_usd.currency == "USD", "USD detected", p_usd.currency)
        check(p_usd.total == Decimal("10.50"), "USD total parsed", str(p_usd.total))
        check(p_usd.receipt_date == date(2026, 12, 20), "MMM DD, YYYY date parsed", str(p_usd.receipt_date))
        check(p_usd.payment_method == "Card", "Card payment detected", p_usd.payment_method)

        tamil_text = """
        அன்னபூர்ணா உணவகம்
        தேதி: 25/12/2026
        இட்லி தோசை          120.00
        காபி                  30.00
        மொத்தம்           ரூ 150.00
        """
        p_ta = parse_receipt_text(tamil_text, ocr_confidence=82.0)
        check(p_ta.total == Decimal("150.00"), "Tamil total label parsed", str(p_ta.total))
        check(p_ta.currency == "INR", "Tamil ரூ detected as INR", p_ta.currency)
        check(p_ta.receipt_date == date(2026, 12, 25), "Tamil date parsed", str(p_ta.receipt_date))

        mismatch = """
        Test Shop
        Date: 20/12/2026
        Subtotal 100.00
        Tax 18.00
        Grand Total 150.00
        """
        p_mm = parse_receipt_text(mismatch, ocr_confidence=85.0)
        check(any("Check totals" in w for w in p_mm.warnings), "arithmetic mismatch flagged", str(p_mm.warnings))

        future_date = (date.today() + timedelta(days=365)).strftime("%d/%m/%Y")
        p_fut = parse_receipt_text(f"Old Shop\nDate: {future_date}\nTotal 50.00")
        check(p_fut.receipt_date is None and any("unusual" in w.lower() for w in p_fut.warnings), "implausible future date flagged")

        p_empty = parse_receipt_text("")
        check(p_empty.total is None and len(p_empty.warnings) >= 1, "empty OCR text handled gracefully")

        # Learned user preference overrides keyword category.
        u_pref = create_user("pref@example.com", "Pref User")
        db.session.add(AICategoryPreference(user_id=u_pref.id, keyword="coffee house", category="Bills"))
        db.session.commit()
        p_learned = parse_receipt_text("Coffee House\nTotal 120.00", user_id=u_pref.id)
        check(
            p_learned.category == "Bills" and p_learned.category_source == "user_preference",
            "user learned category overrides default keyword",
            f"{p_learned.category} ({p_learned.category_source})",
        )

    print("\n4. Real end-to-end local Tesseract OCR & PyMuPDF tests")
    with app.app_context():
        alice = create_user("alice.p11@example.com", "Alice Phase11")
        bob = create_user("bob.p11@example.com", "Bob Phase11")
        alice_id = alice.id

        # 4a. Clean English supermarket PNG
        eng_lines = [
            "GREEN VALLEY SUPERMARKET",
            "Invoice No: GV-1042",
            "Date: 29/12/2026",
            "Organic Milk 1L        65.00",
            "Brown Bread           45.00",
            "Fresh Apples         180.00",
            "Subtotal             290.00",
            "GST 5%                14.50",
            "Grand Total          304.50",
            "Paid via UPI GPay",
        ]
        eng_png = make_receipt_image(eng_lines)
        t0 = time.perf_counter()
        from app.receipts.service import scan_receipt_upload
        scan_eng = scan_receipt_upload(
            alice,
            FileStorage(stream=io.BytesIO(eng_png), filename="green_valley.png"),
            language="eng",
            profile="auto",
            config=cfg,
        )
        t_eng = (time.perf_counter() - t0) * 1000
        check(scan_eng.status == "parsed", "clean English PNG scanned as parsed")
        check(scan_eng.parsed_total == Decimal("304.50"), "English OCR extracted exact total 304.50", str(scan_eng.parsed_total))
        check(scan_eng.parsed_date == date(2026, 12, 29), "English OCR extracted exact date", str(scan_eng.parsed_date))
        check("GREEN VALLEY" in scan_eng.parsed_merchant.upper(), "English OCR extracted merchant", scan_eng.parsed_merchant)
        check(scan_eng.parsed_payment_method == "UPI", "English OCR extracted UPI", scan_eng.parsed_payment_method)
        check(Expense.query.filter_by(user_id=alice.id).count() == 0, "scanning never auto-creates an Expense")
        print(f"    (English PNG OCR elapsed: {t_eng:.0f} ms, conf: {scan_eng.confidence_score}%)")

        # 4b. Low-contrast thermal receipt JPEG with thermal profile
        thermal_jpg = make_receipt_image(
            [
                "CITY BAKERY CAFE",
                "Date: 27/12/2026",
                "Masala Tea            40.00",
                "Veg Puff              60.00",
                "Grand Total          100.00",
                "Cash Paid",
            ],
            fmt="JPEG",
            bg=(238, 236, 228),
            fg=(118, 118, 118),
        )
        scan_thermal = scan_receipt_upload(
            alice,
            FileStorage(stream=io.BytesIO(thermal_jpg), filename="thermal.jpg"),
            language="eng",
            profile="thermal",
            config=cfg,
        )
        check(scan_thermal.parsed_total == Decimal("100.00"), "faded thermal JPEG extracted 100.00", str(scan_thermal.parsed_total))

        # 4c. Slightly skewed receipt images (+4 deg CCW and -4 deg CW)
        skewed_png = make_receipt_image(
            [
                "APOLLO PHARMACY",
                "Date: 26/12/2026",
                "Vitamins             250.00",
                "Grand Total          250.00",
            ],
            rotate=4,
        )
        scan_skew = scan_receipt_upload(
            alice,
            FileStorage(stream=io.BytesIO(skewed_png), filename="skewed.png"),
            language="eng",
            profile="auto",
            config=cfg,
        )
        check(scan_skew.parsed_total == Decimal("250.00"), "skewed +4-deg receipt extracted 250.00", str(scan_skew.parsed_total))

        skewed_cw_png = make_receipt_image(
            [
                "MEDPLUS PHARMACY",
                "Date: 26/12/2026",
                "Tablets              180.00",
                "Grand Total          180.00",
            ],
            rotate=-4,
        )
        scan_skew_cw = scan_receipt_upload(
            alice,
            FileStorage(stream=io.BytesIO(skewed_cw_png), filename="skewed_cw.png"),
            language="eng",
            profile="auto",
            config=cfg,
        )
        check(scan_skew_cw.parsed_total == Decimal("180.00"), "skewed -4-deg receipt extracted 180.00", str(scan_skew_cw.parsed_total))

        # 4d. Tamil receipt PNG with NotoSansTamil
        if os.path.isfile("/usr/share/fonts/truetype/noto/NotoSansTamil-Regular.ttf"):
            tamil_png = make_receipt_image(
                [
                    "அன்னபூர்ணா உணவகம்",
                    "தேதி: 24/12/2026",
                    "காபி 30.00",
                    "மொத்தம் 150.00",
                ],
                tamil=True,
                font_size=30,
            )
            scan_ta = scan_receipt_upload(
                alice,
                FileStorage(stream=io.BytesIO(tamil_png), filename="tamil_bill.png"),
                language="eng+tam",
                profile="clean",
                config=cfg,
            )
            check(len(scan_ta.raw_text) > 10, "Tamil eng+tam OCR extracted text", repr(scan_ta.raw_text[:80]))
            check(scan_ta.parsed_date == date(2026, 12, 24), "Tamil receipt extracted date", str(scan_ta.parsed_date))

        # 4e. Digital PDF invoice (PyMuPDF fast embedded-text path)
        pdf_bytes = make_digital_pdf(
            [
                "BLUE DART COURIER SERVICES",
                "Invoice No: BD-99201",
                "Date: 22/12/2026",
                "Express Parcel Delivery        450.00",
                "Subtotal                       450.00",
                "GST 18%                         81.00",
                "Grand Total                    531.00",
                "Paid by Net Banking",
            ]
        )
        scan_pdf = scan_receipt_upload(
            alice,
            FileStorage(stream=io.BytesIO(pdf_bytes), filename="courier.pdf"),
            language="eng",
            profile="auto",
            config=cfg,
        )
        check(scan_pdf.ocr_engine == "pdf_text", "digital PDF used embedded text fast path", scan_pdf.ocr_engine)
        check(scan_pdf.parsed_total == Decimal("531.00"), "digital PDF extracted 531.00", str(scan_pdf.parsed_total))
        check(scan_pdf.parsed_invoice_number == "BD-99201", "digital PDF extracted invoice no", scan_pdf.parsed_invoice_number)

        # 4f. Scanned image-only PDF (PyMuPDF rasterization + Tesseract)
        scanned_pdf = make_scanned_pdf(eng_png)
        scan_img_pdf = scan_receipt_upload(
            alice,
            FileStorage(stream=io.BytesIO(scanned_pdf), filename="scanned_receipt.pdf"),
            language="eng",
            profile="auto",
            config=cfg,
        )
        check(scan_img_pdf.ocr_engine == "tesseract", "scanned image-only PDF fell back to Tesseract", scan_img_pdf.ocr_engine)
        check(scan_img_pdf.parsed_total == Decimal("304.50"), "scanned image-only PDF extracted 304.50", str(scan_img_pdf.parsed_total))

        # 4g. Exact duplicate file detection
        scan_dup = scan_receipt_upload(
            alice,
            FileStorage(stream=io.BytesIO(eng_png), filename="green_valley_copy.png"),
            language="eng",
            profile="auto",
            config=cfg,
        )
        check(scan_dup.duplicate_of_scan_id == scan_eng.id, "exact SHA-256 duplicate scan detected")

        # 4h. Graceful degradation when Tesseract unavailable
        with mock.patch("app.receipts.ocr_engine.PYTESSERACT_AVAILABLE", False):
            unavail = get_ocr_status(cfg)
            check(unavail["available"] is False, "unavailable pytesseract reported honestly")

    print("\n5. Flask routes, CSRF, headers, ownership isolation & full confirm lifecycle")
    app.config["WTF_CSRF_ENABLED"] = True
    anon = app.test_client()
    for method, path in [
        ("GET", "/receipts"),
        ("GET", "/receipts/api/status"),
        ("GET", "/receipts/api/scans"),
    ]:
        r = anon.open(path, method=method)
        check(r.status_code in {301, 302} and "/login" in r.headers.get("Location", ""), f"anon {method} {path} redirects to login")
    anon_post = anon.post("/receipts/api/scan")
    check(
        (anon_post.status_code in {301, 302} and "/login" in anon_post.headers.get("Location", ""))
        or (anon_post.status_code == 400 and (anon_post.get_json() or {}).get("code") == "csrf_failed"),
        "anon POST /receipts/api/scan is blocked",
        f"status={anon_post.status_code}",
    )

    alice_client = app.test_client()
    bob_client = app.test_client()
    _, alice_csrf = login_and_csrf(alice_client, "alice.p11@example.com")
    _, bob_csrf = login_and_csrf(bob_client, "bob.p11@example.com")

    page_resp = alice_client.get("/receipts")
    check(page_resp.status_code == 200, "/receipts page returns 200")
    check(
        page_resp.headers.get("Permissions-Policy") == "camera=(self), microphone=(self), geolocation=()",
        "/receipts allows same-origin camera",
        page_resp.headers.get("Permissions-Policy", ""),
    )
    check(page_resp.headers.get("Cache-Control") == "no-store", "/receipts sets no-store")
    check(page_resp.headers.get("X-Content-Type-Options") == "nosniff", "/receipts sets nosniff")
    page_html = page_resp.get_data(as_text=True)
    for marker in ('id="receiptDropzone"', 'id="confirmReceiptForm"', 'id="recentScansTbody"', 'id="cameraCaptureModal"'):
        check(marker in page_html, f"UI marker present: {marker}")

    # Verify /astra keeps Phase 10E exact Permissions-Policy untouched.
    astra_resp = alice_client.get("/astra")
    check(
        astra_resp.headers.get("Permissions-Policy") == "camera=(), microphone=(self), geolocation=()",
        "/astra retains Phase 10E Permissions-Policy",
    )

    # CSRF enforcement
    no_csrf = alice_client.post(
        "/receipts/api/scan",
        data={"receipt": (io.BytesIO(eng_png), "bill.png")},
        content_type="multipart/form-data",
    )
    check(no_csrf.status_code == 400 and no_csrf.get_json().get("code") == "csrf_failed", "missing CSRF returns JSON 400")

    # API upload -> confirm lifecycle
    with app.app_context():
        reset_scan_rate_limits()
    up_resp = alice_client.post(
        "/receipts/api/scan",
        data={"receipt": (io.BytesIO(eng_png), "api_bill.png"), "language": "eng", "profile": "auto"},
        headers={"X-CSRFToken": alice_csrf},
        content_type="multipart/form-data",
    )
    check(up_resp.status_code == 201, "API scan upload returns 201", up_resp.get_data(as_text=True)[:200])
    up_json = up_resp.get_json()
    scan_id = up_json["scan"]["id"]
    check(up_json["scan"]["status"] == "parsed", "API upload returns parsed preview")

    # Serve file headers
    file_resp = alice_client.get(f"/receipts/{scan_id}/file")
    check(file_resp.status_code == 200, "owner can fetch private receipt file")
    check("sandbox" in file_resp.headers.get("Content-Security-Policy", ""), "served receipt file uses CSP sandbox")
    check(file_resp.headers.get("Cache-Control") == "no-store", "served receipt file uses no-store")
    check(file_resp.headers.get("X-Content-Type-Options") == "nosniff", "served receipt file uses nosniff")

    # Ownership isolation (Bob gets 404 on every endpoint for Alice's scan)
    for method, url in [
        ("GET", f"/receipts/{scan_id}"),
        ("GET", f"/receipts/{scan_id}/file"),
        ("GET", f"/receipts/api/scans/{scan_id}"),
        ("POST", f"/receipts/api/scans/{scan_id}/rescan"),
        ("POST", f"/receipts/api/scans/{scan_id}/confirm"),
        ("POST", f"/receipts/api/scans/{scan_id}/discard"),
        ("DELETE", f"/receipts/api/scans/{scan_id}"),
    ]:
        r = bob_client.open(url, method=method, headers={"X-CSRFToken": bob_csrf})
        check(r.status_code == 404, f"Bob blocked (404) from Alice {method} {url}")

    # Rescan endpoint
    rescan_resp = alice_client.post(
        f"/receipts/api/scans/{scan_id}/rescan",
        json={"language": "eng", "profile": "thermal"},
        headers={"X-CSRFToken": alice_csrf},
    )
    check(rescan_resp.status_code == 200 and rescan_resp.get_json()["scan"]["preprocessing_profile"] == "thermal", "rescan updates profile")

    # Validation error on confirm
    bad_confirm = alice_client.post(
        f"/receipts/api/scans/{scan_id}/confirm",
        json={"title": "", "amount": "-5", "category": "InvalidCat", "date": "bad-date"},
        headers={"X-CSRFToken": alice_csrf},
    )
    check(bad_confirm.status_code == 400 and "field_errors" in bad_confirm.get_json(), "invalid confirm returns 400 with field_errors")

    # Valid confirm creates exactly 1 Expense and learns category correction
    confirm_resp = alice_client.post(
        f"/receipts/api/scans/{scan_id}/confirm",
        json={
            "title": "Green Valley Supermarket",
            "amount": "304.50",
            "category": "Shopping",
            "date": "2026-12-29",
            "payment_method": "UPI",
            "description": "Weekly groceries",
            "learn_category": True,
        },
        headers={"X-CSRFToken": alice_csrf},
    )
    check(confirm_resp.status_code == 200, "confirm succeeds")
    exp_id = confirm_resp.get_json()["expense"]["id"]
    with app.app_context():
        exp = db.session.get(Expense, exp_id)
        check(exp is not None and exp.user_id == alice_id and abs(exp.amount - 304.50) < 0.001, "Expense created with exact values")
        learned = AICategoryPreference.query.filter_by(user_id=alice_id, keyword="green valley supermarket").first()
        check(learned is not None and learned.category == "Shopping", "category correction learned on confirm")

    # Double-confirm rejected (idempotent)
    dup_confirm = alice_client.post(
        f"/receipts/api/scans/{scan_id}/confirm",
        json={"title": "Green Valley Supermarket", "amount": "304.50", "category": "Shopping", "date": "2026-12-29"},
        headers={"X-CSRFToken": alice_csrf},
    )
    check(dup_confirm.status_code == 409, "double-confirm blocked with 409")

    # Discard & Delete lifecycle on a fresh scan
    up2 = alice_client.post(
        "/receipts/api/scan",
        data={"receipt": (io.BytesIO(thermal_jpg), "discard_me.jpg")},
        headers={"X-CSRFToken": alice_csrf},
        content_type="multipart/form-data",
    )
    scan2_id = up2.get_json()["scan"]["id"]
    with app.app_context():
        s2_stored = db.session.get(ReceiptScan, scan2_id).stored_filename
        s2_path = _resolve_user_path(cfg, alice_id, s2_stored)
        check(s2_path is not None and os.path.isfile(s2_path), "second scan file stored privately")

    disc = alice_client.post(f"/receipts/api/scans/{scan2_id}/discard", headers={"X-CSRFToken": alice_csrf})
    check(disc.status_code == 200 and disc.get_json()["scan"]["status"] == "discarded", "discard marks scan discarded")

    dele = alice_client.delete(f"/receipts/api/scans/{scan2_id}", headers={"X-CSRFToken": alice_csrf})
    check(dele.status_code == 200, "delete succeeds")
    check(not os.path.exists(s2_path), "delete removes private stored file")

    # Rate limiting check
    with app.app_context():
        from app.models import utcnow

        RateLimit.query.filter_by(scope="receipt_scan").delete(synchronize_session=False)
        db.session.add(
            RateLimit(
                scope="receipt_scan",
                key=f"user:{alice_id}",
                attempts=0,
                window_started_at=utcnow(),
                locked_until=utcnow() + timedelta(minutes=1),
            )
        )
        db.session.commit()
    rl_resp = alice_client.post(
        "/receipts/api/scan",
        data={"receipt": (io.BytesIO(thermal_jpg), "rl.jpg")},
        headers={"X-CSRFToken": alice_csrf},
        content_type="multipart/form-data",
    )
    check(rl_resp.status_code == 429 and "Retry-After" in rl_resp.headers, "rate limit returns 429 with Retry-After")

    # CSP-safe JS check & syntax check
    js_src = (ROOT / "app" / "static" / "js" / "receipts.js").read_text(encoding="utf-8")
    check("innerHTML" not in js_src and "insertAdjacentHTML" not in js_src, "receipts.js uses DOM-only rendering (no innerHTML)")
    if shutil.which("node"):
        node_chk = subprocess.run(["node", "--check", str(ROOT / "app" / "static" / "js" / "receipts.js")], capture_output=True, text=True)
        check(node_chk.returncode == 0, "receipts.js passes node --check", node_chk.stderr)

    print("\n6. Reversible Alembic migration 0008_phase11_receipts tests")
    mig_db = TMP_DIR / "phase11_mig.db"
    res = flask_cli(mig_db, "db", "upgrade", "0007_phase10e_astra")
    check(res.returncode == 0, "migration upgrades to 0007_phase10e_astra", res.stderr[-250:])

    # Seed an existing user & expense at 0007 before upgrading to 0008
    conn = sqlite3.connect(mig_db)
    conn.execute(
        "INSERT INTO users (id, full_name, email, password_hash, created_at, updated_at, is_active, email_verified, currency, theme, session_version) "
        "VALUES (1, 'Mig User', 'mig@example.com', 'hash', '2026-12-01', '2026-12-01', 1, 0, 'INR', 'light', 1)"
    )
    conn.execute(
        "INSERT INTO expenses (id, user_id, title, amount, category, date, payment_method, description, created_at) "
        "VALUES (1, 1, 'Existing Coffee', 50.0, 'Food', '2026-12-01', 'Cash', '', '2026-12-01')"
    )
    conn.commit()
    conn.close()

    res = flask_cli(mig_db, "db", "upgrade", "0008_phase11_receipts")
    check(res.returncode == 0, "migration upgrades 0007 -> 0008 head", res.stderr[-250:])
    conn = sqlite3.connect(mig_db)
    rev = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    existing_exp = conn.execute("SELECT title, amount FROM expenses WHERE id=1").fetchone()
    conn.close()
    check(rev == "0008_phase11_receipts", "head revision is 0008_phase11_receipts", rev)
    check({"receipt_scans", "receipt_line_items"} <= tables, "Phase 11 tables created")
    check(existing_exp == ("Existing Coffee", 50.0), "upgrade preserves existing expense data")

    res = flask_cli(mig_db, "db", "downgrade", "0007_phase10e_astra")
    check(res.returncode == 0, "downgrade back to 0007_phase10e_astra succeeds", res.stderr[-250:])
    conn = sqlite3.connect(mig_db)
    tables_after_down = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    check({"receipt_scans", "receipt_line_items"}.isdisjoint(tables_after_down), "downgrade removes Phase 11 tables")

    res = flask_cli(mig_db, "db", "upgrade", "0008_phase11_receipts")
    check(res.returncode == 0, "re-upgrade to 0008_phase11_receipts succeeds", res.stderr[-250:])

    # Ensure repository expenses.db was never touched.
    if EXPENSES_DB_SHA_BEFORE is not None:
        after_sha = hashlib.sha256(EXPENSES_DB.read_bytes()).hexdigest()
        check(after_sha == EXPENSES_DB_SHA_BEFORE, "repository expenses.db SHA-256 unchanged")

finally:
    shutil.rmtree(TMP_DIR, ignore_errors=True)

print(f"\n=== Phase 11 test summary: {passed} passed, {failed} failed ===")
if failures:
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
