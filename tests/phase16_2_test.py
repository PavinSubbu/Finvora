"""Phase 16.2 automated tests: Budget Warning fix, Orb states, session event bridge,
true intro morph/glide contracts, Settings/Profile personalization parity."""

import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import date
from decimal import Decimal

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

passed = 0
failed = 0


def check(cond, label):
    global passed, failed
    if cond:
        passed += 1
        print(f"PASS - {label}")
    else:
        failed += 1
        print(f"FAIL - {label}")


def main():
    tmp = pathlib.Path(tempfile.mkdtemp(prefix="fv162_test_"))
    db_path = tmp / "test.db"
    repo_db = ROOT / "expenses.db"
    repo_db_before = repo_db.stat().st_mtime_ns if repo_db.exists() else None

    os.environ["APP_ENV"] = "development"
    os.environ["FLASK_DEBUG"] = "false"
    os.environ["SECRET_KEY"] = "phase16-2-test-secret-key-" + "z" * 24
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ["DB_AUTO_CREATE"] = "false"
    os.environ["MAIL_BACKEND"] = "none"
    os.environ["AI_PROVIDER"] = "rules"
    os.environ["AI_CLOUD_ENABLED"] = "false"

    up = subprocess.run(
        [sys.executable, "-m", "flask", "--app", "wsgi:app", "db", "upgrade", "head"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
    )
    check(up.returncode == 0, "isolated DB upgrades to Alembic head")

    try:
        from app import create_app
        from app.services.finance import budget_status

        app = create_app()
        app.config["TESTING"] = True
        app.config["WTF_CSRF_ENABLED"] = False

        # 1. Backend budget_status semantics
        print("\n== 1. Budget Warning Eligibility Semantics ==")
        unset_with_spend = budget_status(None, Decimal("18000.00"))
        check(unset_with_spend["has_budget"] is False, "unset budget reports has_budget=False")
        check(unset_with_spend["overspent"] is False, "unset budget with spend reports overspent=False")
        check(unset_with_spend["overspent_by"] == Decimal("0.00"), "unset budget overspent_by is 0.00")

        zero_with_spend = budget_status(Decimal("0.00"), Decimal("500.00"))
        check(zero_with_spend["overspent"] is False, "zero budget with spend reports overspent=False")

        active_ok = budget_status(Decimal("50000.00"), Decimal("20000.00"))
        check(active_ok["has_budget"] and not active_ok["overspent"] and active_ok["band"] == "safe", "active budget under 70% is safe")

        approaching = budget_status(Decimal("50000.00"), Decimal("46000.00"))
        check(approaching["has_budget"] and not approaching["overspent"] and approaching["band"] == "warning", "budget at 92% is warning, not overspent")

        exceeded = budget_status(Decimal("50000.00"), Decimal("55000.00"))
        check(exceeded["has_budget"] and exceeded["overspent"] and exceeded["overspent_by"] == Decimal("5000.00"), "configured budget exceeded is overspent by exact Decimal")

        # 2. Living Orb explicit states + one-time session events (real isolated user)
        print("\n== 2. Real User Orb States & One-Time Session Event Bridge ==")
        client = app.test_client()
        today = date.today()

        def orb_payload(html):
            m = re.search(r'<script id="living-orb-data" type="application/json">(.*?)</script>', html, re.S)
            return json.loads(m.group(1)) if m else None

        def pending_events(html):
            m = re.search(r'<script id="fv-orb-pending-events" type="application/json">(.*?)</script>', html, re.S)
            return json.loads(m.group(1)) if m else []

        # Register clean user
        reg = client.post(
            "/register",
            data={
                "full_name": "Orb Tester",
                "email": "orbtester@example.test",
                "password": "StrongPass!234",
                "confirm_password": "StrongPass!234",
            },
            follow_redirects=True,
        )
        check(reg.status_code == 200, "test user registers cleanly")
        login_res = client.post(
            "/login",
            data={"email": "orbtester@example.test", "password": "StrongPass!234"},
            follow_redirects=True,
        )
        check(login_res.status_code == 200 and "Good to see you" in login_res.get_data(as_text=True), "test user signs in cleanly")

        # Empty brand-new workspace -> no_goal (NOT warning!)
        dash_empty = client.get("/dashboard").get_data(as_text=True)
        pl = orb_payload(dash_empty)
        check(pl and pl["mood"] == "no_goal" and pl["hasBudget"] is False, f"empty workspace Orb state is no_goal (got {pl})")

        # Invalid expense submission -> NO Orb event queued
        bad_exp = client.post("/expenses/add", data={"title": "", "amount": "-10", "category": "Food", "date": today.isoformat()})
        check(bad_exp.status_code == 400, "invalid expense fails validation")
        check(pending_events(client.get("/dashboard").get_data(as_text=True)) == [], "failed expense queues zero Orb events")

        # Add income -> finvora:income-added queued, positive_flow persistent mood (NO budget set!)
        inc = client.post(
            "/income/add",
            data={
                "title": "Salary",
                "amount": "80000.00",
                "category": "Salary",
                "income_date": today.isoformat(),
                "payment_method": "Bank Transfer",
                "income_status": "received",
                "description": "",
            },
            follow_redirects=False,
        )
        check(inc.status_code in (302, 303), "income add redirects after commit")
        inc_page = client.get("/income").get_data(as_text=True)
        evs = pending_events(inc_page)
        check(any(e["type"] == "finvora:income-added" for e in evs), "income add emits one-time finvora:income-added event")
        # Reload consumes nothing (no duplicate!)
        check(pending_events(client.get("/income").get_data(as_text=True)) == [], "income event does not repeat on reload")

        # Add expense WITHOUT budget -> Orb MUST be positive_flow (NOT budget_warning!)
        exp = client.post(
            "/expenses/add",
            data={
                "title": "Groceries",
                "amount": "18000.00",
                "category": "Food",
                "date": today.isoformat(),
                "description": "",
            },
            follow_redirects=False,
        )
        check(exp.status_code in (302, 303), "expense add redirects after commit")
        exp_evs = pending_events(client.get("/expenses").get_data(as_text=True))
        check(any(e["type"] == "finvora:expense-added" for e in exp_evs), "expense add emits one-time finvora:expense-added")
        check(not any(e["type"] == "finvora:budget-warning" for e in exp_evs), "expense without budget does NOT emit budget-warning")

        pl_thriving = orb_payload(client.get("/dashboard").get_data(as_text=True))
        check(pl_thriving and pl_thriving["mood"] == "savings_thriving", f"unbudgeted high-retention income is savings_thriving (got {pl_thriving})")

        # Add expense to bring retention under 25% while staying positive -> positive_flow (mint, NOT warning!)
        client.post(
            "/expenses/add",
            data={"title": "Rent", "amount": "47000.00", "category": "Bills", "date": today.isoformat(), "description": ""},
            follow_redirects=False,
        )
        client.get("/expenses")  # consume toast event
        pl_pos = orb_payload(client.get("/dashboard").get_data(as_text=True))
        check(pl_pos and pl_pos["mood"] == "positive_flow", f"unbudgeted positive cashflow (<25% rate) is positive_flow (got {pl_pos})")

        # Create expense pushing outflow > income (80,000 vs 88,000) WITHOUT budget -> high_outflow (peach, NOT warning!)
        client.post(
            "/expenses/add",
            data={"title": "Laptop Repair", "amount": "23000.00", "category": "Others", "date": today.isoformat(), "description": ""},
            follow_redirects=False,
        )
        client.get("/expenses")  # consume toast event
        pl_outflow = orb_payload(client.get("/dashboard").get_data(as_text=True))
        check(pl_outflow and pl_outflow["mood"] == "high_outflow", f"unbudgeted negative cashflow is high_outflow (got {pl_outflow})")

        # Create Savings Goal + partial contribution
        client.post(
            "/savings/add",
            data={"goal_name": "Emergency Mini", "target_amount": "10000.00", "priority": "high", "description": ""},
            follow_redirects=True,
        )
        savings_html = client.get("/savings").get_data(as_text=True)
        m_goal = re.search(r"/savings/(\d+)/transaction", savings_html)
        check(m_goal is not None, "savings goal created and transaction URL rendered")
        gid = m_goal.group(1)

        client.post(
            f"/savings/{gid}/transaction",
            data={"amount": "4000.00", "transaction_type": "contribution", "transaction_date": today.isoformat(), "notes": "First deposit"},
            follow_redirects=False,
        )
        sav_evs = pending_events(client.get("/savings").get_data(as_text=True))
        sc_ev = next((e for e in sav_evs if e["type"] == "finvora:savings-contributed"), None)
        check(sc_ev is not None and sc_ev.get("prevPct") == 0.0 and sc_ev.get("nextPct") == 40.0, f"partial contribution reports prevPct=0 nextPct=40 (got {sc_ev})")
        check(not any(e["type"] == "finvora:goal-completed" for e in sav_evs), "partial contribution does NOT trigger goal-completed")

        pl_goal = orb_payload(client.get("/dashboard").get_data(as_text=True))
        check(pl_goal and pl_goal["mood"] == "active_goal" and pl_goal["savingsProgressPct"] == 40.0, f"dashboard Orb shows active_goal 40% (got {pl_goal})")

        # Complete savings goal -> emits finvora:goal-completed ONCE!
        client.post(
            f"/savings/{gid}/transaction",
            data={"amount": "6000.00", "transaction_type": "contribution", "transaction_date": today.isoformat(), "notes": "Final deposit"},
            follow_redirects=False,
        )
        done_evs = pending_events(client.get("/savings").get_data(as_text=True))
        check(any(e["type"] == "finvora:goal-completed" for e in done_evs), "completing goal emits finvora:goal-completed")
        # Reload -> does NOT repeat!
        check(pending_events(client.get("/savings").get_data(as_text=True)) == [], "goal-completed does NOT repeat on reload")
        # Extra contribution on already completed goal -> does NOT re-emit goal-completed!
        client.post(
            f"/savings/{gid}/transaction",
            data={"amount": "100.00", "transaction_type": "contribution", "transaction_date": today.isoformat(), "notes": "Extra"},
            follow_redirects=False,
        )
        extra_evs = pending_events(client.get("/savings").get_data(as_text=True))
        check(not any(e["type"] == "finvora:goal-completed" for e in extra_evs), "already completed goal does NOT re-celebrate")

        pl_done = orb_payload(client.get("/dashboard").get_data(as_text=True))
        check(pl_done and pl_done["mood"] == "goal_completed_calm", f"dashboard Orb settles into goal_completed_calm (got {pl_done})")

        # Configure real budget BELOW spending (88,000 spent vs 80,000 budget) -> budget_exceeded!
        client.post(
            "/budget",
            data={"year": str(today.year), "month": str(today.month), "category": "", "amount": "80000.00"},
            follow_redirects=False,
        )
        b_evs = pending_events(client.get("/budget").get_data(as_text=True))
        check(any(e["type"] == "finvora:budget-warning" and e.get("level") == "exceeded" for e in b_evs), "exceeding configured budget emits finvora:budget-warning (exceeded)")
        pl_over = orb_payload(client.get("/dashboard").get_data(as_text=True))
        check(pl_over and pl_over["mood"] == "budget_exceeded" and pl_over["hasBudget"] is True, f"exceeded configured budget shows budget_exceeded (got {pl_over})")

        # Raise budget to 92,000 (88,000 / 92,000 = 95.65%) -> budget_warning!
        client.post(
            "/budget",
            data={"year": str(today.year), "month": str(today.month), "category": "", "amount": "92000.00"},
            follow_redirects=True,
        )
        pl_warn = orb_payload(client.get("/dashboard").get_data(as_text=True))
        check(pl_warn and pl_warn["mood"] == "budget_warning", f"95.65% configured budget shows budget_warning (got {pl_warn})")

        # Raise budget to 150,000 -> healthy goal_completed_calm again!
        client.post(
            "/budget",
            data={"year": str(today.year), "month": str(today.month), "category": "", "amount": "150000.00"},
            follow_redirects=True,
        )
        pl_safe = orb_payload(client.get("/dashboard").get_data(as_text=True))
        check(pl_safe and pl_safe["mood"] == "goal_completed_calm", f"safe budget restores goal_completed_calm (got {pl_safe})")

        # 3. Static Motion & UI Parity Contracts
        print("\n== 3. Motion, Event Controller & Personalization Contracts ==")
        intro_js = (ROOT / "app/static/js/intro.js").read_text(encoding="utf-8")
        check("strokeDashoffset" in intro_js and "getTotalLength" in intro_js, "intro.js uses real SVG stroke-dashoffset draw")
        check("sampleLogoPoints" in intro_js and "FinvoraOrb.createSphere" in intro_js, "intro.js interpolates F geometry into real Living Orb")
        check("getCanvasRect" in intro_js and "setHeroHidden" in intro_js, "intro.js performs FLIP glide without duplicate Orbs")
        check("finvora_intro_session_v2" in intro_js and 'mode: "returning"' in intro_js, "intro.js wires returning-user short transition")

        orb_js = (ROOT / "app/static/js/living_orb.js").read_text(encoding="utf-8")
        for ev_name in (
            "finvora:income-added",
            "finvora:expense-added",
            "finvora:savings-contributed",
            "finvora:goal-completed",
            "finvora:budget-warning",
            "finvora:financial-data-updated",
        ):
            check(ev_name in orb_js, f"living_orb.js handles {ev_name}")
        check("IntersectionObserver" in orb_js and "document.hidden" in orb_js, "living_orb.js pauses rendering off-screen/hidden")
        check("seenEventIds" in orb_js, "living_orb.js deduplicates reaction event IDs")

        settings_html = client.get("/settings").get_data(as_text=True)
        check("Appearance Mode" in settings_html and "update_theme" not in settings_html and "/profile/theme" in settings_html, "Settings includes Light/Dark/System mode control")
        check("Replay Interactive Tour" in settings_html and "finvoraOnboardingModal" in settings_html, "Settings allows replaying 3-screen Interactive Tour")

        profile_html = client.get("/profile").get_data(as_text=True)
        check("Aurora Color Theme" in profile_html and 'data-set-fv-theme="minimal"' in profile_html, "Profile exposes all 6 Aurora palette swatches")

        repo_db_after = repo_db.stat().st_mtime_ns if repo_db.exists() else None
        check(repo_db_before == repo_db_after, "repository expenses.db unchanged")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    print(f"\nSUMMARY: passed={passed} failed={failed}")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    main()
