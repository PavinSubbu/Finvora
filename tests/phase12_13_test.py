"""Phase 12 & 13 automated test suite (isolated SQLite, no production access)."""

import hashlib
import io
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from datetime import date
from decimal import Decimal
from pathlib import Path

from PIL import Image, ImageDraw
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas as pdf_canvas

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

EXPENSES_DB = ROOT / "expenses.db"
EXPENSES_SHA_BEFORE = hashlib.sha256(EXPENSES_DB.read_bytes()).hexdigest() if EXPENSES_DB.exists() else None

TMP_DIR = Path(tempfile.mkdtemp(prefix="phase12_13_test_"))
TEST_DB = TMP_DIR / "phase12_13.db"
TEST_STORAGE = TMP_DIR / "receipts"

os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
os.environ["DB_AUTO_CREATE"] = "true"
os.environ["SEED_DEMO_DATA"] = "false"
os.environ["SECRET_KEY"] = "phase12-13-test-secret-key-not-production"
os.environ["AI_ENABLED"] = "false"
os.environ["AI_CLOUD_ENABLED"] = "false"
os.environ["RECEIPT_STORAGE_DIR"] = str(TEST_STORAGE)

from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
app = create_app()
from app.models import Expense, Income, RecurringDecision, Reminder, StatementImport, User  # noqa: E402
from app.receipts.config import load_receipt_config  # noqa: E402
from app.receipts.preprocessing import optimize_receipt_image  # noqa: E402
from app.receipts.validation import ReceiptValidationError, validate_upload  # noqa: E402
from app.services.reporting import SUPPORTED_FORMATS, build_report_data, build_report_xlsx  # noqa: E402
from app.statements.parser import parse_statement_bytes  # noqa: E402
from werkzeug.datastructures import FileStorage  # noqa: E402
from app.services.xlsx_export import sanitize_excel_text  # noqa: E402

passed = 0
failed = 0
failures = []


def check(cond, label, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  PASS: {label}")
    else:
        failed += 1
        msg = label + (f" ({detail})" if detail else "")
        failures.append(msg)
        print(f"  FAIL: {msg}")


def csrf_of(html):
    m = re.search(r'name="csrf-token"\s+content="([^"]+)"', html)
    return m.group(1) if m else ""


def login(client, email, password="Password123!"):
    r = client.get("/login")
    tok = csrf_of(r.get_data(as_text=True))
    client.post("/login", data={"email": email, "password": password, "csrf_token": tok}, follow_redirects=True)
    p = client.get("/dashboard")
    return csrf_of(p.get_data(as_text=True))


def make_large_noisy_png(size=(2600, 1800)):
    import numpy as np
    rng = np.random.default_rng(42)
    arr = rng.integers(200, 255, size=(size[1], size[0], 3), dtype=np.uint8)
    img = Image.fromarray(arr)
    d = ImageDraw.Draw(img)
    d.rectangle([100, 100, size[0] - 100, size[1] - 100], outline=(30, 30, 30), width=6)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def make_pdf(lines):
    buf = io.BytesIO()
    c = pdf_canvas.Canvas(buf, pagesize=letter)
    c.setFont("Helvetica", 11)
    y = 750
    for l in lines:
        c.drawString(50, y, l)
        y -= 18
    c.save()
    return buf.getvalue()


try:
    print("\n1. Receipt Scanner Phase 12 upload limits (10 MB image / 15 MB PDF) & compression")
    cfg = load_receipt_config()
    check(cfg.max_upload_mb == 10 and cfg.max_pdf_mb == 15, "default limits are 10 MB image / 15 MB PDF")
    check(app.config["MAX_CONTENT_LENGTH"] == 1024 * 1024, "global unrelated route limit stays 1 MB")
    check(cfg.max_request_bytes > 15 * 1024 * 1024, "receipt request headroom > 15 MB")

    # 10.5 MB fake PNG rejected with 413
    too_big_img = b"\x89PNG\r\n\x1a\n" + b"0" * (10 * 1024 * 1024 + 512 * 1024)
    try:
        validate_upload(FileStorage(stream=io.BytesIO(too_big_img), filename="big.png"), cfg)
        check(False, "10.5 MB image rejected with 413")
    except ReceiptValidationError as e:
        check(e.status_code == 413 and "10 MB" in e.message, "10.5 MB image rejected with 413")

    # 12 MB valid-header PDF passes size check (< 15 MB)
    ok_pdf = b"%PDF-1.4\n" + b"0" * (12 * 1024 * 1024)
    v_pdf = validate_upload(FileStorage(stream=io.BytesIO(ok_pdf), filename="big.pdf"), cfg)
    check(v_pdf.is_pdf and len(v_pdf.data) == len(ok_pdf), "12 MB PDF accepted within 15 MB limit")

    # 15.5 MB PDF rejected with 413
    too_big_pdf = b"%PDF-1.4\n" + b"0" * (15 * 1024 * 1024 + 512 * 1024)
    try:
        validate_upload(FileStorage(stream=io.BytesIO(too_big_pdf), filename="huge.pdf"), cfg)
        check(False, "15.5 MB PDF rejected with 413")
    except ReceiptValidationError as e:
        check(e.status_code == 413, "15.5 MB PDF rejected with 413")

    large_png = make_large_noisy_png()
    comp_bytes, comp_ext, was_comp = optimize_receipt_image(large_png, ".png", cfg)
    check(was_comp and comp_ext == ".jpg" and len(comp_bytes) < len(large_png), "large image auto-resized/compressed", f"{len(large_png)} -> {len(comp_bytes)}")

    print("\n2. Bank Statement Import (CSV Indian formats, PDF, dedupe, transfer, atomic)")
    hdfc_csv = (
        "Date,Narration,Chq./Ref.No.,Value Dt,Withdrawal Amt.,Deposit Amt.,Closing Balance\n"
        "01/12/2026,UPI/SWIGGY FOOD ORDER/1234567890,1234567890,01/12/2026,450.00,,50000.00\n"
        "02/12/2026,NEFT/SALARY CREDIT/SAL202612,SAL202612,02/12/2026,,65000.00,115000.00\n"
        "03/12/2026,SELF TRANSFER TO OWN ACCOUNT,TRF001,03/12/2026,5000.00,,110000.00\n"
        "01/12/2026,UPI/SWIGGY FOOD ORDER/1234567890,1234567890,01/12/2026,450.00,,50000.00\n"
    ).encode("utf-8")
    rows, ftype, bank = parse_statement_bytes(hdfc_csv, "hdfc_dec.csv")
    check(ftype == "csv" and bank == "hdfc", "HDFC CSV detected", bank)
    check(len(rows) == 4, "HDFC CSV parsed 4 rows")
    check(rows[0].debit == Decimal("450.00") and rows[1].credit == Decimal("65000.00"), "debit/credit parsed")
    check(rows[2].is_internal_transfer is True, "internal transfer detected")

    stmt_pdf = make_pdf([
        "State Bank of India Account Statement",
        "05/12/2026 METRO PETROL PUMP 1200.00 Dr 48800.00",
        "06/12/2026 SALARY CREDIT 50000.00 Cr 98800.00",
    ])
    prows, ptype, pbank = parse_statement_bytes(stmt_pdf, "sbi_dec.pdf")
    check(ptype == "pdf" and pbank == "sbi" and len(prows) == 2, "SBI digital PDF statement parsed", f"{ptype}/{pbank}/{len(prows)}")

    with app.app_context():
        alice = User(email="alice.p12@example.com", full_name="Alice P12", currency="INR")
        alice.set_password("Password123!")
        bob = User(email="bob.p12@example.com", full_name="Bob P12", currency="INR")
        bob.set_password("Password123!")
        db.session.add_all([alice, bob])
        db.session.commit()
        alice_id = alice.id

        # Seed 3 months of recurring Netflix expenses
        for m in (9, 10, 11):
            db.session.add(Expense(user_id=alice_id, title="Netflix Subscription", amount=649.0, category="Others", date=date(2026, m, 15)))
        db.session.commit()

    ac = app.test_client()
    bc = app.test_client()
    a_csrf = login(ac, "alice.p12@example.com")
    b_csrf = login(bc, "bob.p12@example.com")

    # Upload CSV statement via API (CSRF protected)
    bad_csrf = ac.post("/statements/api/upload", data={"statement": (io.BytesIO(hdfc_csv), "s.csv")}, content_type="multipart/form-data")
    check(bad_csrf.status_code == 400, "statement upload enforces CSRF")

    up = ac.post("/statements/api/upload", data={"statement": (io.BytesIO(hdfc_csv), "hdfc_dec.csv")}, headers={"X-CSRFToken": a_csrf}, content_type="multipart/form-data")
    check(up.status_code == 201, "statement upload returns 201")
    stmt_json = up.get_json()["statement"]
    stmt_id = stmt_json["id"]
    txs = stmt_json["transactions"]
    check(any(t["is_duplicate"] for t in txs), "within-statement duplicate flagged")
    check(any(t["is_internal_transfer"] for t in txs), "internal transfer flagged in preview")
    check(bc.get(f"/statements/api/imports/{stmt_id}").status_code == 404, "Bob blocked (404) from Alice statement")

    conf = ac.post(f"/statements/api/imports/{stmt_id}/confirm", json={}, headers={"X-CSRFToken": a_csrf})
    check(conf.status_code == 200 and conf.get_json()["statement"]["imported_count"] == 2, "atomic import saved 2 non-dup/non-transfer rows")
    check(ac.post(f"/statements/api/imports/{stmt_id}/confirm", json={}, headers={"X-CSRFToken": a_csrf}).status_code == 409, "re-import blocked with 409")

    with app.app_context():
        check(Expense.query.filter_by(user_id=alice_id, title="UPI/SWIGGY FOOD ORDER/1234567890").count() == 1, "expense row created")
        check(Income.query.filter_by(user_id=alice_id).count() == 1, "income row created")

    print("\n3. Recurring Transactions detection & duplicate-safe confirmation")
    rec_page = ac.get("/recurring")
    check(rec_page.status_code == 200 and "Netflix" in rec_page.get_data(as_text=True), "/recurring renders detected Netflix")
    rec_ok = ac.post(
        "/recurring/api/decide",
        json={"pattern_key": "netflix subscription", "title": "Netflix Subscription", "amount": "649.00", "category": "Others", "next_due_date": "2026-12-15", "status": "confirmed", "create_reminder": True},
        headers={"X-CSRFToken": a_csrf},
    )
    check(rec_ok.status_code == 200 and rec_ok.get_json()["reminder_id"] is not None, "recurring confirm created reminder")
    ac.post(
        "/recurring/api/decide",
        json={"pattern_key": "netflix subscription", "title": "Netflix Subscription", "amount": "649.00", "category": "Others", "next_due_date": "2026-12-15", "status": "confirmed", "create_reminder": True},
        headers={"X-CSRFToken": a_csrf},
    )
    with app.app_context():
        check(Reminder.query.filter_by(user_id=alice_id, title="Netflix Subscription").count() == 1, "recurring reminder creation is duplicate-safe")

    print("\n4. Excel (.xlsx) export & formula-injection prevention")
    check("xlsx" in SUPPORTED_FORMATS, "xlsx format enabled in reporting.py")
    check(sanitize_excel_text("=CMD|' /C calc'!A0").startswith("'="), "Excel formula '=' neutralized")
    check(sanitize_excel_text("+1+1").startswith("'+"), "Excel formula '+' neutralized")
    check(sanitize_excel_text("@SUM(A1)").startswith("'@"), "Excel formula '@' neutralized")
    xlsx_resp = ac.get("/reports/download?report_type=expenses&format=xlsx")
    check(xlsx_resp.status_code == 200 and "spreadsheetml" in xlsx_resp.mimetype, "Excel download returns 200 xlsx")
    zf = zipfile.ZipFile(io.BytesIO(xlsx_resp.data))
    check("xl/worksheets/sheet1.xml" in zf.namelist(), "xlsx contains valid worksheet XML")
    sheet_xml = zf.read("xl/worksheets/sheet1.xml").decode("utf-8")
    ET.fromstring(sheet_xml)  # Well-formed XML check
    check("<f>" not in sheet_xml, "xlsx contains zero executable formula tags")

    print("\n5. PWA manifest, safe service worker & offline fallback")
    off = ac.get("/offline")
    check(off.status_code == 200 and "never cached offline" in off.get_data(as_text=True), "/offline fallback renders")
    sw = ac.get("/sw.js")
    sw_txt = sw.get_data(as_text=True)
    check(sw.status_code == 200 and sw.headers.get("Cache-Control") == "no-store", "/sw.js served with no-store")
    check('"/astra"' in sw_txt and '"/receipts"' in sw_txt and '"/statements"' in sw_txt, "SW excludes private financial routes")
    check(ac.get("/static/manifest.webmanifest").status_code == 200, "manifest served")

    print("\n6. ASTRA Phase 12 read-only integration")
    with app.app_context():
        from app.ai.phase12_context import build_phase12_astra_answer
        r_rec = build_phase12_astra_answer(alice_id, "show my recurring subscriptions")
        r_st = build_phase12_astra_answer(alice_id, "check my bank statement imports")
        r_rc = build_phase12_astra_answer(alice_id, "what about my receipts?")
        check(r_rec and "Netflix" in r_rec["text"], "ASTRA answers recurring subscription queries")
        check(r_st and "hdfc_dec.csv" in r_st["text"], "ASTRA answers bank statement queries")
        check(r_rc and "receipts" in r_rc["text"].lower(), "ASTRA answers receipt scan queries")

    print("\n7. Phase 13 production readiness, /readyz, configs & JS checks")
    hz = ac.get("/healthz")
    rz = ac.get("/readyz")
    check(hz.status_code == 200 and rz.status_code == 200, "/healthz and /readyz return 200")
    check(rz.get_json().get("cloud_ocr") is False, "/readyz confirms cloud_ocr=false")
    for cfg_file in ("Dockerfile", ".dockerignore", "config/gunicorn.conf.py", "render.yaml", "Procfile", "requirements-ocr.txt"):
        check((ROOT / cfg_file).is_file(), f"production file exists: {cfg_file}")
    stmt_js = (ROOT / "app" / "static" / "js" / "statements.js").read_text(encoding="utf-8")
    check("innerHTML" not in stmt_js, "statements.js uses DOM-only rendering")
    if shutil.which("node"):
        check(subprocess.run(["node", "--check", str(ROOT / "app" / "static" / "js" / "statements.js")], capture_output=True).returncode == 0, "statements.js passes node --check")
        check(subprocess.run(["node", "--check", str(ROOT / "app" / "static" / "js" / "receipts.js")], capture_output=True).returncode == 0, "receipts.js passes node --check")
        check(subprocess.run(["node", "--check", str(ROOT / "app" / "static" / "sw.js")], capture_output=True).returncode == 0, "sw.js passes node --check")

    print("\n8. Reversible Alembic migration 0008 -> 0009 -> 0008 -> 0009")
    mig_db = TMP_DIR / "mig12.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = f"sqlite:///{mig_db}"
    env["DB_AUTO_CREATE"] = "false"
    env["FLASK_APP"] = "wsgi:app"
    def fcli(*args):
        return subprocess.run([sys.executable, "-m", "flask", *args], cwd=str(ROOT), env=env, capture_output=True, text=True)

    check(fcli("db", "upgrade", "0008_phase11_receipts").returncode == 0, "upgrade to 0008 succeeds")
    conn = sqlite3.connect(mig_db)
    conn.execute("INSERT INTO users (id, full_name, email, password_hash, created_at, updated_at, is_active, email_verified, currency, theme, session_version) VALUES (1,'M','m@e.com','h','2026-12-01','2026-12-01',1,0,'INR','light',1)")
    conn.commit()
    conn.close()
    check(fcli("db", "upgrade", "0009_phase12_final").returncode == 0, "upgrade 0008 -> 0009 succeeds")
    conn = sqlite3.connect(mig_db)
    rev = conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
    tabs = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.close()
    check(rev == "0009_phase12_final", "revision at step is 0009_phase12_final", rev)
    check({"statement_imports", "statement_transactions", "recurring_decisions"} <= tabs, "Phase 12 tables created")
    check(fcli("db", "downgrade", "0008_phase11_receipts").returncode == 0, "downgrade 0009 -> 0008 succeeds")
    check(fcli("db", "upgrade", "0009_phase12_final").returncode == 0, "re-upgrade to 0009 succeeds")
    check(fcli("db", "upgrade", "head").returncode == 0, "upgrade 0009 -> head succeeds")

    if EXPENSES_SHA_BEFORE is not None:
        check(hashlib.sha256(EXPENSES_DB.read_bytes()).hexdigest() == EXPENSES_SHA_BEFORE, "repository expenses.db untouched")
    else:
        check(not EXPENSES_DB.exists(), "no repository expenses.db created")
finally:
    shutil.rmtree(TMP_DIR, ignore_errors=True)

print(f"\n=== Phase 12 & 13 test summary: {passed} passed, {failed} failed ===")
if failures:
    for f in failures:
        print(f"  - {f}")
    sys.exit(1)
