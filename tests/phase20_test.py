"""Phase 20 focused regression suite: pagination, CSV export, CLS, cache delete, PWA & branding."""

import json
import os
import pathlib
import sys
import tempfile
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

passed = 0
failed = 0


def check(cond, msg, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS - {msg}")
    else:
        failed += 1
        print(f"FAIL - {msg}" + (f" ({detail})" if detail else ""))


# 1. PWA Manifest & Icon Assets
manifest_path = ROOT / "app/static/manifest.webmanifest"
manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
check(manifest.get("display") == "standalone", "Manifest display is standalone")
check(manifest.get("scope") == "/", "Manifest scope is /")
check(manifest.get("start_url") == "/dashboard", "Manifest start_url is /dashboard")

icon_entries = manifest.get("icons", [])
icon_keys = {(i.get("sizes"), i.get("type"), i.get("purpose")) for i in icon_entries}
for req_key in [
    ("192x192", "image/png", "any"),
    ("512x512", "image/png", "any"),
    ("192x192", "image/png", "maskable"),
    ("512x512", "image/png", "maskable"),
]:
    check(req_key in icon_keys, f"Manifest includes PNG icon {req_key}")

for fname in [
    "apple-touch-icon-180x180.png",
    "icon-192x192.png",
    "icon-512x512.png",
    "icon-maskable-192x192.png",
    "icon-maskable-512x512.png",
    "favicon-16x16.png",
    "favicon-32x32.png",
    "favicon.ico",
]:
    fpath = ROOT / "app/static/icons" / fname
    check(fpath.exists() and fpath.stat().st_size > 200, f"Icon asset exists and non-empty: {fname}")

# 2. Service Worker privacy & cache bump
sw_text = (ROOT / "app/static/sw.js").read_text(encoding="utf-8")
check('SHELL_CACHE = "finvora-public-shell-v8"' in sw_text, "Service worker bumped to v8")
for priv in ('"/api/"', '"/expenses"', '"/dashboard"', '"/receipts"', '"/statements"', '"/astra"'):
    check(priv in sw_text, f"Service worker excludes private prefix {priv}")
check("apple-touch-icon-180x180.png" in sw_text, "Service worker precaches Apple touch icon")

# 3. Brand consistency check
sec_text = (ROOT / "app/utils/security.py").read_text(encoding="utf-8")
check("CloudExpenseTracker" not in sec_text, "security.py removes legacy CloudExpenseTracker User-Agent")
check('"Finvora/1.0"' in sec_text, "security.py sets Finvora/1.0 User-Agent")

astra_js = (ROOT / "app/static/js/astra.js").read_text(encoding="utf-8")
check("all Finvora AI conversations" in astra_js, "astra.js delete confirmation uses Finvora AI")

# 4. CSS / Template hardening checks
style_css = (ROOT / "app/static/css/style.css").read_text(encoding="utf-8")
check(".demo-banner {" in style_css and "min-height: 62px;" in style_css, "demo-banner reserves desktop min-height")
check("min-height: 112px;" in style_css, "demo-banner reserves mobile min-height")
check(".insights-compact-table" in style_css, "insights-compact-table rule present for WebKit table fix")
base_html = (ROOT / "app/templates/base.html").read_text(encoding="utf-8")
check("viewport-fit=cover" in base_html, "viewport-fit=cover enabled for iOS safe areas")
check("{{ demo_remaining_label }}" in base_html, "Guest demo timer server-rendered before first paint")
check("apple-touch-icon-180x180.png" in base_html, "base.html links 180x180 PNG apple-touch-icon")

# 5. Live Flask integration tests: pagination, DB totals, CSV export, delete cache hook, guest demo label
with tempfile.TemporaryDirectory(prefix="fv_p20_test_") as tmp:
    os.environ["APP_ENV"] = "development"
    os.environ["SECRET_KEY"] = "p20-test-secret-" + "z" * 24
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp}/p20.db"
    os.environ["DB_AUTO_CREATE"] = "true"

    from app import create_app
    from app.extensions import db
    from app.models import Expense, User

    app = create_app()
    app.config["TESTING"] = True
    app.config["WTF_CSRF_ENABLED"] = False
    app.config["SESSION_COOKIE_SECURE"] = False

    with app.app_context():
        db.create_all()
        u = User(full_name="P20 Alice", email="p20_alice@example.com", currency="INR")
        u.set_password("AlicePass123!")
        u_bob = User(full_name="P20 Bob", email="p20_bob@example.com", currency="INR")
        u_bob.set_password("BobPass123!")
        db.session.add_all([u, u_bob])
        db.session.commit()

        # Insert 120 expenses for Alice (amounts 1..120) and 5 for Bob
        base_d = date(2026, 12, 31)
        for i in range(1, 121):
            db.session.add(Expense(
                user_id=u.id,
                title=f"Entry {i:03d}" + (" Coffee" if i % 4 == 0 else ""),
                amount=float(i * 10),
                category="Food" if i % 2 == 0 else "Travel",
                date=base_d - timedelta(days=i % 30),
                description=f"Desc {i}",
            ))
        for j in range(5):
            db.session.add(Expense(
                user_id=u_bob.id, title=f"Bob Private {j}", amount=999.0, category="Food", date=base_d
            ))
        db.session.commit()
        bob_id = u_bob.id

        # Regression test: deleting a User MUST NOT raise ObjectDeletedError in insights_cache.py
        tmp_u = User(full_name="Temp Del", email="p20_del@example.com", currency="INR")
        tmp_u.set_password("DelPass123!")
        db.session.add(tmp_u)
        db.session.commit()
        tmp_uid = tmp_u.id
        db.session.add(Expense(user_id=tmp_uid, title="Gone", amount=10.0, category="Food", date=base_d))
        db.session.commit()
        try:
            db.session.delete(tmp_u)
            db.session.commit()
            del_ok = User.query.get(tmp_uid) is None
        except Exception as exc:
            del_ok = False
            print("  delete error:", exc)
        check(del_ok, "Deleting User succeeds without ObjectDeletedError in insights_cache")

    client = app.test_client()
    r_login = client.post("/login", data={"email": "p20_alice@example.com", "password": "AlicePass123!"})
    check(r_login.status_code == 302, "Alice login succeeds")

    # Default page size = 25
    r1 = client.get("/expenses")
    html1 = r1.get_data(as_text=True)
    check(r1.status_code == 200, "GET /expenses returns 200")
    check(html1.count('class="btn btn-sm btn-icon-action btn-icon-danger js-delete-trigger"') == 25, "Default page renders exactly 25 rows")
    check("Showing 1&ndash;25 of 120 matching" in html1, "Pagination header shows 1-25 of 120")
    check("72,600.00" in html1, "Summary strip shows full 120-row total (₹72,600.00), not page-1 total")
    check("Bob Private" not in html1, "User isolation preserved on paginated /expenses")

    # Page size 50 and 100
    r50 = client.get("/expenses?per_page=50").get_data(as_text=True)
    check(r50.count('class="btn btn-sm btn-icon-action btn-icon-danger js-delete-trigger"') == 50, "per_page=50 renders 50 rows")
    r100 = client.get("/expenses?per_page=100").get_data(as_text=True)
    check(r100.count('class="btn btn-sm btn-icon-action btn-icon-danger js-delete-trigger"') == 100, "per_page=100 renders 100 rows")

    # Invalid per_page / out-of-range page clamping
    r_bad = client.get("/expenses?per_page=9999&page=999").get_data(as_text=True)
    check("Showing 101&ndash;120 of 120 matching" in r_bad, "Invalid per_page falls back to 25 and page clamps to last page (5)")

    # Deterministic sorting (amount-desc -> Entry 120 = 1200.00 first; amount-asc -> Entry 001 = 10.00 first)
    r_hi = client.get("/expenses?sort=amount-desc&per_page=25").get_data(as_text=True)
    check("Entry 120" in r_hi and "Entry 001" not in r_hi, "sort=amount-desc returns highest items on page 1")
    r_lo = client.get("/expenses?sort=amount-asc&per_page=25").get_data(as_text=True)
    check("Entry 001" in r_lo and "Entry 120" not in r_lo, "sort=amount-asc returns lowest items on page 1")

    # CSV export includes ALL matching records (NOT just page 1!)
    r_csv_all = client.get("/reports/export?category=Food")
    csv_all_lines = [ln for ln in r_csv_all.get_data(as_text=True).splitlines() if ln.strip()]
    check(len(csv_all_lines) == 61, "CSV export returns ALL 60 matching Food rows (+ header), ignoring pagination", f"got {len(csv_all_lines)}")

    r_csv_q = client.get("/reports/export?q=Coffee")
    csv_q_lines = [ln for ln in r_csv_q.get_data(as_text=True).splitlines() if ln.strip()]
    check(len(csv_q_lines) == 31, "CSV export supports search query q (30 Coffee rows + header)", f"got {len(csv_q_lines)}")

    # Guest demo server-rendered countdown
    g_client = app.test_client()
    r_demo = g_client.get("/demo", follow_redirects=True)
    demo_html = r_demo.get_data(as_text=True)
    check(r_demo.status_code == 200 and 'id="demoCountdown">--:--<' not in demo_html, "Guest demo banner renders real server-side countdown instead of --:--")

print(f"\nPhase 20 Suite Summary: {passed} passed, {failed} failed")
sys.exit(0 if failed == 0 else 1)
