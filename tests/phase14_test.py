"""Phase 14 automated regression tests: bug fixes, formatting, branding, a11y, AI & demo.

Uses isolated temporary SQLite databases only. Never touches expenses.db or production.
Run from repository root: .venv/bin/python tests/phase14_test.py
"""

import hashlib
import os
import pathlib
import sqlite3
import subprocess
import sys
import tempfile
from datetime import date
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

REAL_DB = ROOT / "expenses.db"
REAL_HASH_BEFORE = hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None

passed = 0
failed = 0
failures = []


def check(cond, label, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS - {label}")
    else:
        failed += 1
        msg = f"{label}" + (f" ({detail})" if detail else "")
        failures.append(msg)
        print(f"FAIL - {msg}")


# ---------------------------------------------------------------------------
# 1. Anomaly engine Decimal precision (Phase 14A #1)
# ---------------------------------------------------------------------------
print("\n== 1. Anomaly engine Decimal precision ==")
from app.ai.anomaly_engine import _large_expense_candidate, _quartiles

check(_quartiles([]) == (None, None), "empty dataset quartiles return (None, None)")
check(
    _quartiles([Decimal("123.45")]) == (Decimal("123.45"), Decimal("123.45")),
    "single transaction quartiles preserve Decimal",
)
q1_zv, q3_zv = _quartiles([Decimal("100.00")] * 5)
check(
    isinstance(q1_zv, Decimal) and isinstance(q3_zv, Decimal) and q1_zv == q3_zv == Decimal("100.00"),
    "zero variance quartiles stay Decimal",
)
r_zv = _large_expense_candidate(
    {"id": 6, "user_id": 1, "date": date(2026, 12, 15), "amount": Decimal("500.00"), "category": "Food", "title": "Big"},
    [{"id": i, "date": date(2026, 12, i), "amount": Decimal("100.00"), "category": "Food", "title": "T"} for i in range(1, 6)],
)
check(r_zv is not None and r_zv["evidence"]["method"] == "median_zero_variance_fallback", "zero variance uses fallback method")

vals_iqr = ["100.00", "100.00", "100.00", "100.00", "200.00", "200.00"]
q1_i, q3_i = _quartiles([Decimal(v) for v in vals_iqr])
check(
    isinstance(q1_i, Decimal) and isinstance(q3_i, Decimal) and q1_i == Decimal("100.00") and q3_i == Decimal("200.00"),
    "positive IQR quartiles return Decimal",
)
r_iqr = _large_expense_candidate(
    {"id": 7, "user_id": 1, "date": date(2026, 12, 15), "amount": Decimal("500.00"), "category": "Food", "title": "Big"},
    [{"id": i, "date": date(2026, 12, i), "amount": Decimal(v), "category": "Food", "title": "T"} for i, v in enumerate(vals_iqr, 1)],
)
check(
    r_iqr is not None and r_iqr["evidence"]["method"] == "median_iqr" and r_iqr["evidence"]["threshold"] == "350.00",
    "positive IQR candidate computes exact Decimal threshold without TypeError",
)

big_vals = ["1000000.11", "1000000.11", "1000000.11", "1000000.11", "2000000.22", "2000000.22"]
r_big = _large_expense_candidate(
    {"id": 7, "user_id": 1, "date": date(2026, 12, 15), "amount": Decimal("9999999.99"), "category": "Bills", "title": "Huge"},
    [{"id": i, "date": date(2026, 12, i), "amount": Decimal(v), "category": "Bills", "title": "T"} for i, v in enumerate(big_vals, 1)],
)
check(
    r_big is not None and r_big["evidence"]["threshold"] == "3500000.39",
    "large amounts keep exact ROUND_HALF_UP Decimal precision",
)


# ---------------------------------------------------------------------------
# 2. Indian currency & negative sign formatting (Phase 14D)
# ---------------------------------------------------------------------------
print("\n== 2. Currency formatting ==")
from app.services.finance import format_money

check(format_money(Decimal("1000"), "INR") == "₹1,000.00", "₹1,000.00 formatting")
check(format_money(Decimal("10000"), "INR") == "₹10,000.00", "₹10,000.00 formatting")
check(format_money(Decimal("100000"), "INR") == "₹1,00,000.00", "₹1,00,000.00 formatting")
check(format_money(Decimal("1000000"), "INR") == "₹10,00,000.00", "₹10,00,000.00 formatting")
check(format_money(Decimal("-5500"), "INR") == "-₹5,500.00", "negative INR places minus before ₹")
check(format_money(Decimal("-123456.78"), "INR") == "-₹1,23,456.78", "negative lakh INR formatting")
check(format_money(Decimal("-5500"), "USD") == "-$5,500.00", "negative USD places minus before $")


# ---------------------------------------------------------------------------
# 3. Finvora AI offline rules provider (Phase 14F)
# ---------------------------------------------------------------------------
print("\n== 3. Finvora AI offline RulesProvider ==")
from app.ai.rules_provider import RulesProvider

provider = RulesProvider()
ctx = {
    "current_month": {
        "total_income": "50000.00",
        "total_expenses": "33000.00",
        "budget_total": "40000.00",
        "remaining_budget": "7000.00",
        "budget_used": "33000.00",
        "available_cash_flow": "12000.00",
        "highest_category": {"category": "Bills", "amount": "12000.00"},
        "category_breakdown": [
            {"category": "Bills", "amount": "12000.00"},
            {"category": "Food", "amount": "6000.00"},
        ],
    },
    "total_outstanding_debt": "250000.00",
    "upcoming_emi_total": "5000.00",
    "upcoming_payments_text": "Rent ₹12,000.00 (due in 2 days)",
    "savings_summary_text": "Emergency Fund: ₹25,000.00 / ₹1,00,000.00",
    "monthly_comparison": {
        "current": "33000.00",
        "previous": "30000.00",
        "change_text": "+10.0%",
    },
}

def ask(q):
    return provider.generate_response([{"role": "user", "content": q}], financial_context=ctx)

check("₹50,000.00" in ask("What is my total income?"), "rules answers monthly income")
check("₹33,000.00" in ask("What are my total expenses?"), "rules answers monthly expenses")
check("₹7,000.00" in ask("What is my remaining budget?"), "rules answers remaining budget")
check("Emergency Fund" in ask("What is my total savings?"), "rules answers total savings")
check("₹2,50,000.00" in ask("What is my total debt?"), "rules answers outstanding debt")
check("₹5,000.00" in ask("What is my upcoming EMI?"), "rules answers EMI obligations")
check("Bills ₹12,000.00" in ask("Show category-wise spending"), "rules answers category-wise spending")
check("+10.0%" in ask("Compare with previous month"), "rules answers previous month comparison")
check("₹12,000.00" in ask("What is my available cash flow?"), "rules answers available cash flow")
check("Rent" in ask("What are my upcoming payments?"), "rules answers upcoming payments")
check("external ai is currently unavailable" in ask("Hello").lower(), "greeting states external AI unavailable")
ta_greeting = provider.generate_response([{"role": "user", "content": "வணக்கம்"}], financial_context=ctx)
check("Finvora AI" in ta_greeting and "ASTRA" not in ta_greeting, "Tamil greeting uses Finvora AI branding")


# ---------------------------------------------------------------------------
# 4. Static JS, CSS & SW checks (Phase 14A #2/#3, 14H)
# ---------------------------------------------------------------------------
print("\n== 4. JS, CSS & SW static checks ==")
app_js = (ROOT / "app" / "static" / "js" / "app.js").read_text(encoding="utf-8")
check("event.defaultPrevented" in app_js, "app.js respects event.defaultPrevented")
check("checkValidity" in app_js, "app.js checks form validity before disabling submit")
check("data-download-form" in app_js and "URL.revokeObjectURL" in app_js, "app.js handles download forms with Blob/WebKit delay")
check("restoreSubmitButton" in app_js and "finally {" in app_js, "app.js restores download button in finally block")
check("initDemoResetConfirm" in app_js and "initDemoCountdown" in app_js, "app.js includes demo reset confirmation and countdown")

reports_js = (ROOT / "app" / "static" / "js" / "reports.js").read_text(encoding="utf-8")
check('"$" +' not in reports_js and "($" not in reports_js, "reports.js has no hardcoded USD symbol")
check("reportCurrencySymbol" in reports_js and "en-IN" in reports_js, "reports.js uses dynamic currency & Indian grouping")
check("reportThemeColors" in reports_js, "reports.js adapts chart colors for dark mode")

sw_js = (ROOT / "app" / "static" / "sw.js").read_text(encoding="utf-8")
check("finvora-public-shell-v6" in sw_js, "sw.js cache version bumped to v6")
check('"/demo"' in sw_js and '"/api/"' in sw_js and '"/reports"' in sw_js, "sw.js excludes private routes")


# ---------------------------------------------------------------------------
# 5. Live Flask routes, downloads, branding, a11y & demo checks (Phase 14B-F)
# ---------------------------------------------------------------------------
print("\n== 5. Rendered pages, downloads, branding, a11y & demo ==")
with tempfile.TemporaryDirectory(prefix="finvora-p14-") as td:
    db_path = pathlib.Path(td) / "p14.db"
    env_backup = {k: os.environ.get(k) for k in ("APP_ENV", "SECRET_KEY", "DATABASE_URL", "DB_AUTO_CREATE")}
    os.environ["APP_ENV"] = "development"
    os.environ["SECRET_KEY"] = "phase14-test-secret-key-" + "x" * 24
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ["DB_AUTO_CREATE"] = "true"
    try:
        from app import create_app
        from app.services.reporting import REPORT_TYPES

        app = create_app()
        app.config["TESTING"] = True
        client = app.test_client()

        r_login = client.get("/login")
        login_html = r_login.get_data(as_text=True)
        check("auth-choice-group" not in login_html, "login page removes duplicate top action bar")

        r_reg = client.get("/register")
        reg_html = r_reg.get_data(as_text=True)
        check("auth-choice-group" not in reg_html, "register page removes duplicate top action bar")

        r_demo = client.get("/demo", follow_redirects=False)
        check(r_demo.status_code == 302, "guest demo starts cleanly")

        dash_html = client.get("/dashboard").get_data(as_text=True)
        check("Phase 9" not in dash_html and "Planning Tools" in dash_html, "dashboard uses Planning Tools without Phase 9")
        check("btn-outline-dark" not in dash_html, "dashboard replaces low-contrast btn-outline-dark")
        check('data-confirm-message=' in dash_html, "demo reset button asks for confirmation")
        check(dash_html.count("demoCountdown") == 1, "base.html renders single demo countdown target")
        check("SQLite (Local)" not in dash_html and "PostgreSQL (Neon)" not in dash_html, "sidebar hides technical DB label")

        ins_resp = client.get("/astra/insights")
        ins_html = ins_resp.get_data(as_text=True)
        check(ins_resp.status_code == 200 and "Phase 10D" not in ins_html, "insights loads 200 without Phase 10D badge")
        ov_resp = client.get("/astra/insights/api/overview")
        check(ov_resp.status_code == 200 and ov_resp.get_json().get("ok") is True, "insights overview API returns 200 ok")

        rep_html = client.get("/reports").get_data(as_text=True)
        check("CSV, Excel &amp; PDF" in rep_html, "report center badge reads CSV, Excel & PDF")
        check('data-download-form="true"' in rep_html, "report center uses resilient download form handler")
        check('aria-label="Download report"' in rep_html, "report download button has accessible label")

        for rt in REPORT_TYPES:
            for fmt in ("csv", "xlsx", "pdf"):
                dl = client.get(f"/reports/download?report_type={rt}&format={fmt}")
                check(
                    dl.status_code == 200
                    and dl.headers.get("X-Content-Type-Options") == "nosniff"
                    and "attachment;" in (dl.headers.get("Content-Disposition") or ""),
                    f"report download {rt}.{fmt} succeeds with safe headers",
                )

        prof_html = client.get("/profile").get_data(as_text=True)
        check('for="profileEmail"' in prof_html and 'id="profileEmail"' in prof_html, "profile email input has label")
        check("Sign Out of All Devices" in prof_html and "profile-email-display" in prof_html, "profile uses consistent sign-out label and wraps email")

        sett_html = client.get("/settings").get_data(as_text=True)
        check("Sign Out of All Devices" in sett_html and "Logout All" not in sett_html, "settings uses Sign Out of All Devices")
        check("SQLite (Local)" not in sett_html and "settings-email" in sett_html, "settings hides technical DB label and wraps email")

        cal_html = client.get("/calendar").get_data(as_text=True)
        check('role="row"' in cal_html, "calendar grid contains ARIA role=row wrappers")

        plan_html = client.get("/repayment-planner").get_data(as_text=True)
        check("Repayment Planner" in plan_html, "repayment planner renders cleanly")

        rec_html = client.get("/receipts").get_data(as_text=True)
        drop_tag = rec_html.split('id="receiptDropzone"')[1].split(">")[0]
        check('role="button"' not in drop_tag, "receipt dropzone avoids nested interactive role=button")
        check("server-side Tesseract OCR" in rec_html and "100% locally" not in rec_html, "receipt privacy text accurately describes server-side OCR")
        check("Uploads are disabled in Guest Demo Mode" in rec_html, "receipts disables uploads clearly in guest demo")

        stmt_html = client.get("/statements").get_data(as_text=True)
        check("File uploads are disabled in Guest Demo Mode" in stmt_html, "statements disables uploads clearly in guest demo")

        # Legacy DB owner backfill test (Phase 14A #4)
        leg_db = pathlib.Path(td) / "legacy.db"
        conn = sqlite3.connect(leg_db)
        conn.executescript(
            """
            CREATE TABLE expenses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title VARCHAR(120) NOT NULL,
                amount FLOAT NOT NULL,
                category VARCHAR(50) NOT NULL,
                date DATE NOT NULL,
                description TEXT NOT NULL,
                created_at DATETIME NOT NULL
            );
            INSERT INTO expenses (title, amount, category, date, description, created_at) VALUES
                ('Old Rent', 5000.50, 'Bills', '2026-12-01', 'Legacy row', '2026-12-01 10:00:00');
            """
        )
        conn.commit()
        conn.close()
        sub_env = os.environ.copy()
        sub_env.update({
            "APP_ENV": "development",
            "SECRET_KEY": "legacy-test-key-" + "l" * 24,
            "DATABASE_URL": f"sqlite:///{leg_db}",
            "DB_AUTO_CREATE": "false",
            "OWNER_EMAIL": "legowner@example.com",
            "OWNER_FULL_NAME": "Legacy Owner",
            "OWNER_PASSWORD": "LegacyOwnerPass123",
        })
        up1 = subprocess.run([sys.executable, "-m", "flask", "--app", "wsgi", "db", "upgrade", "0001_multiuser_foundation"], cwd=str(ROOT), env=sub_env, capture_output=True, text=True)
        check(up1.returncode == 0, "legacy DB upgrades to 0001")
        mo = subprocess.run([sys.executable, "scripts/manage_owner.py", "setup", "--assign-legacy", "--confirm-owner-email", "legowner@example.com", "--skip-backup"], cwd=str(ROOT), env=sub_env, capture_output=True, text=True)
        check(mo.returncode == 0 and "Verification: PASS" in mo.stdout, "manage_owner.py works without users.is_guest at rev 0001", mo.stderr[-250:])
        up_head = subprocess.run([sys.executable, "-m", "flask", "--app", "wsgi", "db", "upgrade", "head"], cwd=str(ROOT), env=sub_env, capture_output=True, text=True)
        check(up_head.returncode == 0, "legacy DB upgrades cleanly to head after backfill", up_head.stderr[-250:])
        conn = sqlite3.connect(leg_db)
        row = conn.execute("SELECT title, amount, user_id FROM expenses").fetchone()
        conn.close()
        check(row is not None and row[0] == "Old Rent" and row[1] == 5000.50 and row[2] is not None, "legacy row preserved with owner after head upgrade")
    finally:
        for k, v in env_backup.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

real_hash_after = hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
check(REAL_HASH_BEFORE == real_hash_after, "repository expenses.db unchanged")

print(f"\nSUMMARY: passed={passed} failed={failed}")
if failures:
    for f in failures:
        print("  FAIL:", f)
    sys.exit(1)
