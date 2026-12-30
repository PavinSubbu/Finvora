"""Guest Demo Mode, onboarding, MAIL_BACKEND=none, isolation & conversion test suite.

Runs strictly against an isolated temporary SQLite database. Never accesses .env
production DATABASE_URL or modifies existing financial data.
"""

import io
import json
import os
import re
import shutil
import sys
import tempfile
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TMP_DIR = Path(tempfile.mkdtemp(prefix="finvora_guest_demo_test_"))
TEST_DB = TMP_DIR / "guest_demo.db"

os.environ["APP_ENV"] = "development"
os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB}"
os.environ["DB_AUTO_CREATE"] = "false"
os.environ["SEED_DEMO_DATA"] = "false"
os.environ["SECRET_KEY"] = "guest-demo-test-secret-key-" + "g" * 24
os.environ["MAIL_BACKEND"] = "none"
os.environ["AI_ENABLED"] = "true"
os.environ["AI_PROVIDER"] = "ollama"
os.environ["OLLAMA_BASE_URL"] = "http://127.0.0.1:19999"
os.environ["AI_CLOUD_ENABLED"] = "false"
os.environ["AI_CLOUD_FALLBACK"] = "false"
os.environ["RECEIPT_STORAGE_DIR"] = str(TMP_DIR / "receipts")

from flask_migrate import downgrade, upgrade  # noqa: E402
from app import create_app  # noqa: E402
from app.extensions import db  # noqa: E402
from app.models import (  # noqa: E402
    Budget,
    Debt,
    Expense,
    Income,
    RateLimit,
    ReceiptScan,
    SavingsGoal,
    User,
    utcnow,
)
from app.services.demo import cleanup_expired_guests  # noqa: E402

passed = 0
failed = 0
failures = []


def check(cond, name, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"  PASS: {name}")
    else:
        failed += 1
        msg = name + (f" ({detail})" if detail else "")
        failures.append(msg)
        print(f"  FAIL: {msg}")


def csrf_of(html):
    m = re.search(r'name="csrf-token"\s+content="([^"]+)"', html)
    if m:
        return m.group(1)
    m = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
    return m.group(1) if m else ""


try:
    app = create_app()
    with app.app_context():
        print("\n1. Reversible Alembic migration (0009 -> 0010 -> 0009 -> 0010)")
        upgrade(directory=str(ROOT / "migrations"), revision="0009_phase12_final")
        upgrade(directory=str(ROOT / "migrations"), revision="head")
        from sqlalchemy import text
        head = db.session.execute(text("SELECT version_num FROM alembic_version")).scalar()
        check(head == "0010_guest_demo_mode", "migrates to 0010_guest_demo_mode", head)
        downgrade(directory=str(ROOT / "migrations"), revision="0009_phase12_final")
        rev_down = db.session.execute(text("SELECT version_num FROM alembic_version")).scalar()
        check(rev_down == "0009_phase12_final", "downgrades cleanly to 0009_phase12_final", rev_down)
        upgrade(directory=str(ROOT / "migrations"), revision="head")
        head2 = db.session.execute(text("SELECT version_num FROM alembic_version")).scalar()
        check(head2 == "0010_guest_demo_mode", "re-upgrades cleanly to 0010_guest_demo_mode", head2)

    print("\n2. Login & Register pages offer 3 options + MAIL_BACKEND=none")
    pub = app.test_client()
    login_html = pub.get("/login").get_data(as_text=True)
    check(
        "Sign In" in login_html and "Create Free Account" in login_html and "Try Live Demo" in login_html,
        "login page has Sign In, Create Free Account, and Try Live Demo",
    )
    check("Recovery unavailable" in login_html, "login hides active forgot link when MAIL_BACKEND=none")
    reg_html = pub.get("/register").get_data(as_text=True)
    check(
        "Sign In" in reg_html and "Create Free Account" in reg_html and "Try Live Demo" in reg_html,
        "register page has Sign In, Create Free Account, and Try Live Demo",
    )
    check("No confirmation email is sent" in reg_html, "register page is honest about no email")
    fp_get = pub.get("/forgot-password")
    check(
        fp_get.status_code == 200 and "unavailable" in fp_get.get_data(as_text=True).lower(),
        "forgot-password GET gracefully disabled when MAIL_BACKEND=none",
    )
    fp_post = pub.post(
        "/forgot-password",
        data={"email": "nobody@example.com", "csrf_token": csrf_of(fp_get.get_data(as_text=True))},
    )
    check(fp_post.status_code == 503, "forgot-password POST returns 503 when MAIL_BACKEND=none")

    print("\n3. Passwordless /demo access & realistic 3-month Indian sample data")
    g1 = app.test_client()
    r_demo = g1.get("/demo", follow_redirects=False)
    check(r_demo.status_code == 302 and "/dashboard" in (r_demo.headers.get("Location") or ""), "GET /demo starts isolated guest session")
    d1_html = g1.get("/dashboard").get_data(as_text=True)
    check("LIVE DEMO" in d1_html and "Reset Demo" in d1_html and "Create Account" in d1_html, "demo banner visible with Reset Demo and Create Account")
    check("demoCountdown" in d1_html and "data-demo-remaining=" in d1_html, "demo banner includes countdown timer")

    with app.app_context():
        guests = User.query.filter_by(is_guest=True).all()
        check(len(guests) == 1, "one isolated guest account created")
        guest1 = guests[0]
        g1_id = guest1.id
        g1_email = guest1.email
        check(guest1.email.endswith("@demo.finvora.invalid"), "guest email uses .invalid domain")
        check(1700 <= guest1.demo_remaining_seconds <= 1805, "guest session TTL is ~30 minutes", str(guest1.demo_remaining_seconds))

        # Check 3 months of sample income (₹50,000/month) and expenses (₹33,000/month)
        incomes = Income.query.filter_by(user_id=g1_id).all()
        expenses = Expense.query.filter_by(user_id=g1_id).all()
        check(len(incomes) == 3 and all(i.amount == Decimal("50000.00") and i.is_demo_sample for i in incomes), "3 months of ₹50,000 sample income")
        total_exp = sum(e.amount for e in expenses)
        check(round(total_exp, 2) == 99000.00 and all(e.is_demo_sample for e in expenses), "3 months of ₹33,000/mo sample expenses (₹99,000 total)", str(total_exp))
        check(Budget.query.filter_by(user_id=g1_id).count() == 6, "sample budgets seeded")
        check(SavingsGoal.query.filter_by(user_id=g1_id).count() == 2, "sample savings goals seeded")
        check(Debt.query.filter_by(user_id=g1_id).count() == 1, "sample loan seeded")
        check(ReceiptScan.query.filter_by(user_id=g1_id).count() == 2, "sample OCR receipts seeded")

    # Guest cannot log in via /login even knowing email
    bad_login = pub.post(
        "/login",
        data={"email": g1_email, "password": "any-password", "csrf_token": csrf_of(login_html)},
    )
    check(bad_login.status_code == 401, "cannot sign in to guest account via /login")

    # Key demo pages load
    for route in ["/dashboard", "/analytics", "/budget", "/savings", "/emi-calculator", "/receipts", "/astra", "/expenses", "/income"]:
        resp = g1.get(route)
        check(resp.status_code == 200, f"guest can view {route}", str(resp.status_code))

    # Real uploads disabled for guests
    tok1 = csrf_of(g1.get("/receipts").get_data(as_text=True))
    up_r = g1.post(
        "/receipts/api/scan",
        data={"receipt": (io.BytesIO(b"\x89PNG\r\n\x1a\n1234"), "r.png")},
        headers={"X-CSRFToken": tok1},
        content_type="multipart/form-data",
    )
    check(up_r.status_code == 403, "guest receipt file upload blocked with 403")
    up_s = g1.post(
        "/statements/api/upload",
        data={"statement": (io.BytesIO(b"date,amount\n2026-12-01,10\n"), "s.csv")},
        headers={"X-CSRFToken": tok1},
        content_type="multipart/form-data",
    )
    check(up_s.status_code == 403, "guest bank statement upload blocked with 403")

    # Guest security endpoints blocked
    cp = g1.get("/change-password", follow_redirects=False)
    check(cp.status_code == 302 and "/demo/convert" in (cp.headers.get("Location") or ""), "guest blocked from /change-password")
    prof_post = g1.post("/profile", data={"full_name": "Hack", "currency": "INR", "theme": "dark", "csrf_token": tok1}, follow_redirects=False)
    check(prof_post.status_code == 302 and "/demo/convert" in (prof_post.headers.get("Location") or ""), "guest blocked from POST /profile")

    # Guest Finvora AI runs offline rules without Ollama/cloud
    ai_st = g1.get("/astra/api/status").get_json() or {}
    check(ai_st.get("status", {}).get("provider") == "rules" and ai_st.get("status", {}).get("demo_mode") is True, "guest AI status forced to offline rules")
    ai_chat = g1.post(
        "/astra/api/chat",
        data=json.dumps({"content": "How much did I spend this month?"}),
        headers={"X-CSRFToken": tok1, "Content-Type": "application/json"},
    )
    check(ai_chat.status_code == 200 and "33,000" in ai_chat.get_data(as_text=True), "guest Finvora AI responds with offline rules")

    print("\n4. Guest-to-guest isolation & visitor-created transaction tracking")
    # Add custom expense & income in guest 1
    tok1 = csrf_of(g1.get("/expenses/add").get_data(as_text=True))
    g1.post("/expenses/add", data={
        "title": "Guest1 Unique Chai",
        "amount": "99.00",
        "category": "Food",
        "date": date.today().isoformat(),
        "description": "Visitor entry",
        "csrf_token": tok1,
    })
    g1.post("/income/add", data={
        "title": "Guest1 Freelance Gig",
        "amount": "4500.00",
        "category": "Freelancing",
        "income_date": date.today().isoformat(),
        "payment_method": "UPI",
        "income_status": "received",
        "description": "Visitor income",
        "csrf_token": tok1,
    })

    g2 = app.test_client()
    g2.get("/demo")
    g2_exp = g2.get("/expenses").get_data(as_text=True)
    check("Guest1 Unique Chai" not in g2_exp, "guest2 cannot see guest1 expenses")
    with app.app_context():
        check(User.query.filter_by(is_guest=True).count() == 2, "each visitor receives distinct guest account")

    print("\n5. Reset demo wipes visitor entries and restores clean sample set")
    tok2 = csrf_of(g2.get("/expenses/add").get_data(as_text=True))
    g2.post("/expenses/add", data={
        "title": "Guest2 Throwaway Item",
        "amount": "777.00",
        "category": "Shopping",
        "date": date.today().isoformat(),
        "description": "",
        "csrf_token": tok2,
    }, follow_redirects=True)
    g2.post("/demo/reset", data={"csrf_token": tok2}, follow_redirects=True)
    g2_after = g2.get("/expenses").get_data(as_text=True)
    with app.app_context():
        g2_rows = Expense.query.filter(Expense.title == "Guest2 Throwaway Item").count()
        g2_samples = Expense.query.filter(Expense.title == "Monthly Apartment Rent").count()
    check("Guest2 Throwaway Item" not in g2_after and g2_rows == 0 and g2_samples >= 3, "reset demo clears visitor rows and restores samples", f"rows={g2_rows} samples={g2_samples}")

    print("\n6. Guest-to-registered conversion (with explicit opt-in, no sample leak, no duplicate)")
    conv_page = g1.get("/demo/convert").get_data(as_text=True)
    check("Keep the transactions I added during this demo." in conv_page, "conversion page shows exact opt-in checkbox")
    check("checked" not in re.search(r'id="keep_demo_data"[^>]*>', conv_page).group(0), "opt-in checkbox is unchecked by default")

    conv_tok = csrf_of(conv_page)
    conv_resp = g1.post("/demo/convert", data={
        "full_name": "Real Alice",
        "email": "alice.converted@example.com",
        "password": "StrongPassword123",
        "confirm_password": "StrongPassword123",
        "keep_demo_data": "1",
        "csrf_token": conv_tok,
    }, follow_redirects=False)
    check(conv_resp.status_code == 302 and "/dashboard" in (conv_resp.headers.get("Location") or ""), "conversion succeeds and redirects to dashboard")

    with app.app_context():
        alice = User.query.filter_by(email="alice.converted@example.com").first()
        check(alice is not None and not alice.is_guest and not alice.email_verified, "permanent account created with honest unverified flag")
        check(alice.onboarding_completed is False, "new converted account shows onboarding")
        check(db.session.get(User, g1_id) is None, "guest account deleted atomically after conversion")
        a_exps = Expense.query.filter_by(user_id=alice.id).all()
        a_incs = Income.query.filter_by(user_id=alice.id).all()
        check([e.title for e in a_exps] == ["Guest1 Unique Chai"], "only visitor-created expense transferred (no sample leak)")
        check([i.title for i in a_incs] == ["Guest1 Freelance Gig"], "only visitor-created income transferred (no sample leak)")
        check(all(not e.is_demo_sample for e in a_exps) and all(not i.is_demo_sample for i in a_incs), "transferred rows are non-sample")

    # Replay conversion attempt on same session redirects to /register (no duplicate)
    replay = g1.post("/demo/convert", data={
        "full_name": "Real Alice",
        "email": "alice2@example.com",
        "password": "StrongPassword123",
        "confirm_password": "StrongPassword123",
        "keep_demo_data": "1",
        "csrf_token": csrf_of(g1.get("/dashboard").get_data(as_text=True)),
    }, follow_redirects=False)
    check(replay.status_code == 302 and "/register" in (replay.headers.get("Location") or ""), "duplicate conversion prevented after guest invalidation")

    print("\n7. Regular registration starts empty, persists across logout/login, isolates from guests")
    reg_client = app.test_client()
    r_tok = csrf_of(reg_client.get("/register").get_data(as_text=True))
    reg_client.post("/register", data={
        "full_name": "Fresh Bob",
        "email": "bob@example.com",
        "password": "StrongPassword123",
        "confirm_password": "StrongPassword123",
        "csrf_token": r_tok,
    })
    l_tok = csrf_of(reg_client.get("/login").get_data(as_text=True))
    reg_client.post("/login", data={"email": "bob@example.com", "password": "StrongPassword123", "csrf_token": l_tok})
    bob_dash = reg_client.get("/dashboard").get_data(as_text=True)
    check("Set up your private finance workspace" in bob_dash, "new registered user sees onboarding card")
    with app.app_context():
        bob = User.query.filter_by(email="bob@example.com").first()
        check(Expense.query.filter_by(user_id=bob.id).count() == 0 and Income.query.filter_by(user_id=bob.id).count() == 0, "new registered account starts empty")
    b_tok = csrf_of(bob_dash)
    reg_client.post("/expenses/add", data={
        "title": "Bob Private Expense",
        "amount": "555.00",
        "category": "Bills",
        "date": date.today().isoformat(),
        "description": "Permanent record",
        "csrf_token": b_tok,
    })
    reg_client.post("/onboarding/dismiss", data={"csrf_token": b_tok})
    reg_client.post("/logout", data={"csrf_token": b_tok})
    # Re-login persists data & onboarding dismissal
    l_tok2 = csrf_of(reg_client.get("/login").get_data(as_text=True))
    reg_client.post("/login", data={"email": "bob@example.com", "password": "StrongPassword123", "csrf_token": l_tok2})
    bob_dash2 = reg_client.get("/dashboard").get_data(as_text=True)
    check("Bob Private Expense" in bob_dash2 and "Set up your private finance workspace" not in bob_dash2, "registered user data persists and onboarding stays dismissed after re-login")
    check("Guest1 Unique Chai" not in bob_dash2 and "Monthly Apartment Rent" not in bob_dash2, "registered user isolated from demo/other accounts")

    print("\n8. Guest expiration enforcement & automatic cleanup")
    with app.app_context():
        g2_user = User.query.filter_by(is_guest=True).first()
        g2_id = g2_user.id
        g2_user.demo_expires_at = utcnow() - timedelta(minutes=1)
        db.session.commit()
    exp_resp = g2.get("/dashboard", follow_redirects=False)
    check(exp_resp.status_code == 302 and "/login" in (exp_resp.headers.get("Location") or ""), "expired guest redirected to /login immediately")
    with app.app_context():
        check(db.session.get(User, g2_id) is None, "expired guest user deleted automatically")
        check(Expense.query.filter_by(user_id=g2_id).count() == 0, "expired guest expenses cascade-deleted")

        # Also test throttled/forced sweep directly
        from app.services.demo import create_guest_user
        g_stale = create_guest_user()
        g_stale_id = g_stale.id
        g_stale.demo_expires_at = utcnow() - timedelta(seconds=5)
        db.session.commit()
        purged = cleanup_expired_guests(force=True)
        check(purged >= 1 and db.session.get(User, g_stale_id) is None, "cleanup_expired_guests purges stale accounts")

    print("\n9. Service worker never caches /demo or /onboarding")
    sw_text = (ROOT / "app" / "static" / "sw.js").read_text(encoding="utf-8")
    check('"/demo"' in sw_text and '"/onboarding"' in sw_text, "sw.js excludes /demo and /onboarding from caching")

finally:
    shutil.rmtree(TMP_DIR, ignore_errors=True)

print(f"\nSUMMARY: passed={passed} failed={failed}")
if failed:
    print("FAILURES:", failures)
    raise SystemExit(1)
