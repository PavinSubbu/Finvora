"""Phase 18 Regression Suite: DB Query Count, OCR Rotation, Self-Hosted Vendor, CSP & SW v7."""

import io
import os
import re
import subprocess
import sys
import tempfile
import time
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

passed = 0
failed = 0


def check(cond, label, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS - {label}")
    else:
        failed += 1
        print(f"FAIL - {label}: {detail}")


print("== 1. Self-Hosted Vendor Assets & Zero JS/CSS CDN Links ==")
for rel in [
    "app/static/vendor/bootstrap/bootstrap.min.css",
    "app/static/vendor/bootstrap/bootstrap.bundle.min.js",
    "app/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
    "app/static/vendor/bootstrap-icons/fonts/bootstrap-icons.woff2",
    "app/static/vendor/chartjs/chart.umd.min.js",
    "app/static/vendor/LICENSES.md",
]:
    p = ROOT / rel
    check(p.exists() and p.stat().st_size > 200, f"vendor file exists: {rel}")

cdn_hits = []
inline_handlers = []
for tpl in (ROOT / "app" / "templates").rglob("*.html"):
    txt = tpl.read_text(encoding="utf-8", errors="ignore")
    if "cdn.jsdelivr.net" in txt:
        cdn_hits.append(str(tpl.relative_to(ROOT)))
    if re.search(r"\bon(click|change|submit|input|load|keyup|keydown)=", txt):
        inline_handlers.append(str(tpl.relative_to(ROOT)))
check(not cdn_hits, "zero cdn.jsdelivr.net references in templates", cdn_hits)
check(not inline_handlers, "zero inline event handlers in templates", inline_handlers)

sw_js = (ROOT / "app" / "static" / "sw.js").read_text(encoding="utf-8")
check("finvora-public-shell-v8" in sw_js, "sw.js bumped to finvora-public-shell-v8")
check("/static/vendor/bootstrap/bootstrap.min.css" in sw_js, "sw.js pre-caches self-hosted Bootstrap")
check("/static/vendor/chartjs/chart.umd.min.js" in sw_js, "sw.js pre-caches self-hosted Chart.js")
check('"/api/"' in sw_js and '"/dashboard"' in sw_js and '"/demo"' in sw_js, "sw.js excludes private routes")

print("\n== 2. Content Security Policy, Nonce & Request-Scoped Query Count ==")
with tempfile.TemporaryDirectory() as td:
    db_path = os.path.join(td, "phase18_test.db")
    os.environ["APP_ENV"] = "development"
    os.environ["DB_AUTO_CREATE"] = "false"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ["SECRET_KEY"] = "phase18-test-secret-0123456789abcdef"
    os.environ["MAIL_BACKEND"] = "none"

    up = subprocess.run(
        [sys.executable, "-m", "flask", "--app", "wsgi:app", "db", "upgrade", "head"],
        cwd=ROOT, capture_output=True, text=True,
    )
    check(up.returncode == 0, "Alembic upgrade head succeeds", up.stderr[:200])

    from sqlalchemy import event
    from app import create_app
    from app.extensions import db
    from app.ai.alerts_engine import refresh_alerts
    from app.ai.insights_service import get_insights_data, persist_insights_snapshots
    from app.ai.request_snapshot import invalidate_request_snapshot
    from app.models import Expense, User

    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False})
    client = app.test_client()

    r1 = client.get("/login")
    r2 = client.get("/login")
    csp1 = r1.headers.get("Content-Security-Policy", "")
    csp2 = r2.headers.get("Content-Security-Policy", "")
    check("default-src 'self'" in csp1, "CSP header sets default-src 'self'", csp1)
    check("object-src 'none'" in csp1, "CSP header sets object-src 'none'", csp1)
    m1 = re.search(r"'nonce-([^']+)'", csp1)
    m2 = re.search(r"'nonce-([^']+)'", csp2)
    check(bool(m1 and m2 and m1.group(1) != m2.group(1)), "CSP nonce is unique per response")
    check("'unsafe-inline'" not in re.search(r"script-src[^;]+", csp1).group(0), "script-src omits 'unsafe-inline'")
    check(f'nonce="{m1.group(1)}"' in r1.get_data(as_text=True), "HTML inline scripts carry matching nonce")

    # Vendor static serving checks
    for path in [
        "/static/vendor/bootstrap/bootstrap.min.css",
        "/static/vendor/bootstrap/bootstrap.bundle.min.js",
        "/static/vendor/bootstrap-icons/bootstrap-icons.min.css",
        "/static/vendor/bootstrap-icons/fonts/bootstrap-icons.woff2",
        "/static/vendor/chartjs/chart.umd.min.js",
        "/static/icons/icon-maskable.svg",
    ]:
        rv = client.get(path)
        check(rv.status_code == 200 and len(rv.data) > 200, f"GET {path} -> 200")

    # /astra/insights query-count regression (warm demo)
    demo_resp = client.post("/demo", follow_redirects=True)
    check(demo_resp.status_code == 200, "guest demo started")
    with app.app_context():
        client.get("/astra/insights")  # prime snapshots
        qcount = [0]
        def _count(conn, cursor, statement, parameters, context, executemany):
            qcount[0] += 1
        event.listen(db.engine, "before_cursor_execute", _count)
        resp_i = client.get("/astra/insights")
        event.remove(db.engine, "before_cursor_execute", _count)
        check(resp_i.status_code == 200, "/astra/insights returns 200")
        check(qcount[0] <= 15, f"/astra/insights warm queries <= 15 (actual={qcount[0]})", qcount[0])

        # Constant O(1) query count across 0 vs 200 txns (uncached force=True)
        u = User(full_name="O1 User", email="o1@example.test", password_hash="scrypt:32768:8:1$x$y", is_active=True, email_verified=True)
        db.session.add(u)
        db.session.commit()
        counts = []
        today = date.today()
        for idx, add_n in enumerate((0, 200)):
            if add_n:
                db.session.bulk_save_objects([
                    Expense(user_id=u.id, title=f"O1 {i}", amount=Decimal("50.00"), category="Food", date=today - timedelta(days=i % 200))
                    for i in range(add_n)
                ])
                db.session.commit()
            with app.test_request_context("/astra/insights"):
                refresh_alerts(u.id)
                persist_insights_snapshots(u.id, get_insights_data(u.id, preset="current_month", force=True))
            with app.test_request_context("/astra/insights"):
                qc = [0]
                def _c2(conn, cursor, statement, parameters, context, executemany):
                    qc[0] += 1
                event.listen(db.engine, "before_cursor_execute", _c2)
                refresh_alerts(u.id)
                d = get_insights_data(u.id, preset="current_month", force=True)
                persist_insights_snapshots(u.id, d)
                event.remove(db.engine, "before_cursor_execute", _c2)
                counts.append(qc[0])
        check(counts[0] <= 20 and counts[1] <= 20 and abs(counts[0] - counts[1]) <= 2, f"uncached full refresh+persist O(1) across 0 vs 200 txns ({counts})", counts)
        db.engine.dispose()

print("\n== 3. OCR Status TTL Cache & Orientation Recovery (0/90/180/270) ==")
from PIL import Image, ImageDraw, ImageFont
from werkzeug.datastructures import FileStorage
from app.receipts.config import load_receipt_config
from app.receipts.ocr_engine import get_ocr_status, run_ocr_on_pages
from app.receipts.parser import parse_receipt_text
from app.receipts.preprocessing import prepare_receipt_pages
from app.receipts.validation import validate_upload

cfg = load_receipt_config()
st = get_ocr_status(cfg)
if st.get("available"):
    t0 = time.perf_counter()
    get_ocr_status(cfg)
    warm_ms = (time.perf_counter() - t0) * 1000
    check(warm_ms < 5.0, f"get_ocr_status() TTL cache hit < 5ms ({warm_ms:.3f}ms)")
    font = ImageFont.truetype(str(ROOT / "app/static/fonts/DejaVuSans.ttf"), 24)
    for angle, exp_amt in [(0, "110.25"), (90, "250.00"), (180, "320.00"), (270, "415.00")]:
        img = Image.new("RGB", (680, 320), "white")
        dr = ImageDraw.Draw(img)
        y = 30
        for ln in ["TEST STORE", "Date: 20/12/2026", f"Item {exp_amt}", f"TOTAL: Rs {exp_amt}"]:
            dr.text((35, y), ln, fill="black", font=font)
            y += 40
        if angle:
            img = img.rotate(angle, expand=True, fillcolor="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        val = validate_upload(FileStorage(stream=io.BytesIO(buf.getvalue()), filename=f"r{angle}.png", content_type="image/png"), cfg)
        pages, _, _ = prepare_receipt_pages(val.data, val.is_pdf, "standard", cfg)
        ocr = run_ocr_on_pages(pages, "eng", cfg)
        parsed = parse_receipt_text(ocr.text)
        check(str(parsed.total) == exp_amt and (ocr.confidence or 0) >= 85.0, f"OCR {angle}deg extracts {exp_amt} (got {parsed.total}, conf={ocr.confidence})")
else:
    print("SKIP - local Tesseract unavailable")

print(f"\nSUMMARY - {passed} passed, {failed} failed, 0 skipped")
sys.exit(1 if failed else 0)
