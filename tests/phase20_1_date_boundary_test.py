"""Phase 20.1 Date-Boundary & Timezone Regression Suite.

Covers:
- Dec 31 -> Jan 1 year rollover
- Jan 31 -> Feb 1 month rollover
- Feb 28 (non-leap 2026/2027) and Feb 29 (leap 2024/2028)
- Mar 1 (leap & non-leap)
- 30-day (Apr/Jun/Sep/Nov) and 31-day (Jan/Mar/May/Jul/Aug/Oct/Dec) boundaries
- Midnight UTC vs Asia/Kolkata (+05:30) boundary math
- Previous-year financial summaries
- Future-dated transaction exclusion from current_month / previous_month
"""

import os
import pathlib
import sys
import tempfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from zoneinfo import ZoneInfo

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


from app.ai.language_parser import date_range_for_preset
from app.services.planning import add_months
from app.utils.database import _shift_month

# 1. Pure calendar transition checks
check(_shift_month(2026, 12, 1) == (2027, 1), "Dec 2026 +1 month -> Jan 2027")
check(_shift_month(2027, 1, -1) == (2026, 12), "Jan 2027 -1 month -> Dec 2026")
check(add_months(date(2026, 1, 31), 1) == date(2026, 2, 28), "Jan 31 2026 +1 month clamps to Feb 28 (non-leap)")
check(add_months(date(2024, 1, 31), 1) == date(2024, 2, 29), "Jan 31 2024 +1 month clamps to Feb 29 (leap)")
check(add_months(date(2028, 1, 31), 1) == date(2028, 2, 29), "Jan 31 2028 +1 month clamps to Feb 29 (leap)")
check(add_months(date(2024, 2, 29), 1) == date(2024, 3, 29), "Feb 29 2024 +1 month -> Mar 29")
check(add_months(date(2026, 3, 31), 1) == date(2026, 4, 30), "Mar 31 +1 month clamps to Apr 30 (30-day month)")
check(add_months(date(2026, 4, 30), 1) == date(2026, 5, 30), "Apr 30 +1 month -> May 30 (31-day month)")

# 2. date_range_for_preset across critical dates
for label, ref, expected_cur, expected_prev in [
    ("Dec 31 -> Jan 1 eve", date(2026, 12, 31), (date(2026, 12, 1), date(2026, 12, 31)), (date(2026, 11, 1), date(2026, 11, 30))),
    ("Jan 1 rollover", date(2027, 1, 1), (date(2027, 1, 1), date(2027, 1, 31)), (date(2026, 12, 1), date(2026, 12, 31))),
    ("Jan 31", date(2027, 1, 31), (date(2027, 1, 1), date(2027, 1, 31)), (date(2026, 12, 1), date(2026, 12, 31))),
    ("Feb 1 (non-leap)", date(2027, 2, 1), (date(2027, 2, 1), date(2027, 2, 28)), (date(2027, 1, 1), date(2027, 1, 31))),
    ("Feb 28 (non-leap)", date(2027, 2, 28), (date(2027, 2, 1), date(2027, 2, 28)), (date(2027, 1, 1), date(2027, 1, 31))),
    ("Feb 29 (leap 2024)", date(2024, 2, 29), (date(2024, 2, 1), date(2024, 2, 29)), (date(2024, 1, 1), date(2024, 1, 31))),
    ("Mar 1 (after leap)", date(2024, 3, 1), (date(2024, 3, 1), date(2024, 3, 31)), (date(2024, 2, 1), date(2024, 2, 29))),
    ("Mar 1 (after non-leap)", date(2027, 3, 1), (date(2027, 3, 1), date(2027, 3, 31)), (date(2027, 2, 1), date(2027, 2, 28))),
    ("Apr 30 (30-day)", date(2027, 4, 30), (date(2027, 4, 1), date(2027, 4, 30)), (date(2027, 3, 1), date(2027, 3, 31))),
    ("Nov 1 (after 31-day Oct)", date(2027, 11, 1), (date(2027, 11, 1), date(2027, 11, 30)), (date(2027, 10, 1), date(2027, 10, 31))),
]:
    cur = date_range_for_preset("current_month", today=ref)
    prev = date_range_for_preset("previous_month", today=ref)
    check(cur == expected_cur, f"current_month at {label}", f"{cur} != {expected_cur}")
    check(prev == expected_prev, f"previous_month at {label}", f"{prev} != {expected_prev}")

# 3. Midnight UTC vs Asia/Kolkata (+05:30) boundary check
ist = ZoneInfo("Asia/Kolkata")
utc_ny_eve = datetime(2026, 12, 31, 18, 30, 0, tzinfo=timezone.utc)
ist_ny_day = utc_ny_eve.astimezone(ist)
check(utc_ny_eve.date() == date(2026, 12, 31) and ist_ny_day.date() == date(2027, 1, 1), "UTC 2026-12-31 18:30 equals IST 2027-01-01 00:00")
utc_before = datetime(2026, 12, 31, 18, 29, 59, tzinfo=timezone.utc).astimezone(ist)
check(utc_before.date() == date(2026, 12, 31), "UTC 2026-12-31 18:29:59 remains IST 2026-12-31")

# 4. DB-backed previous-year, leap-year, rollover & future-dated summary isolation
with tempfile.TemporaryDirectory(prefix="fv_date_bnd_") as tmp:
    os.environ["APP_ENV"] = "development"
    os.environ["SECRET_KEY"] = "date-bnd-secret-" + "d" * 24
    os.environ["DATABASE_URL"] = f"sqlite:///{tmp}/db.sqlite"
    os.environ["DB_AUTO_CREATE"] = "true"

    from app import create_app
    from app.extensions import db
    from app.models import Expense, User
    from app.ai.financial_context import expense_summary
    from app.services.analytics import build_reports_data, parse_report_filters

    app = create_app()
    with app.app_context():
        db.create_all()
        u = User(full_name="Date User", email="date@example.com", currency="INR")
        u.set_password("DatePass123!")
        db.session.add(u)
        db.session.commit()
        uid = u.id

        db.session.add_all([
            Expense(user_id=uid, title="Leap Day 2024", amount=290.00, category="Others", date=date(2024, 2, 29)),
            Expense(user_id=uid, title="Prev Year 2025", amount=500.00, category="Bills", date=date(2025, 12, 31)),
            Expense(user_id=uid, title="NYE 2026", amount=100.00, category="Food", date=date(2026, 12, 31)),
            Expense(user_id=uid, title="NYD 2027", amount=200.00, category="Food", date=date(2027, 1, 1)),
            Expense(user_id=uid, title="Future 2027-02", amount=9999.00, category="Shopping", date=date(2027, 2, 1)),
        ])
        db.session.commit()

        s_jan = expense_summary(uid, preset="current_month", today=date(2027, 1, 1))
        check(Decimal(s_jan["total"]) == Decimal("200.00"), "Jan 1 2027 current_month includes only 2027-01-01 (excludes Dec 31 & Feb 1)")

        s_prev = expense_summary(uid, preset="previous_month", today=date(2027, 1, 1))
        check(Decimal(s_prev["total"]) == Decimal("100.00"), "Jan 1 2027 previous_month includes only Dec 2026 (excludes 2025 & 2027)")

        s_leap = expense_summary(uid, preset="previous_month", today=date(2024, 3, 1))
        check(Decimal(s_leap["total"]) == Decimal("290.00"), "Mar 1 2024 previous_month captures leap-day Feb 29 2024")

        f_2025, _ = parse_report_filters({"year": "2025"})
        r_2025 = build_reports_data(f_2025, uid)
        check(r_2025["financial_summary"]["transaction_count"] == 1 and Decimal(str(r_2025["financial_summary"]["total_spending"])) == Decimal("500.00"), "Previous-year 2025 report isolates exact 2025 total")

        f_future, _ = parse_report_filters({"start_date": "2027-01-01", "end_date": "2027-01-31"})
        r_jan = build_reports_data(f_future, uid)
        check(r_jan["financial_summary"]["transaction_count"] == 1 and Decimal(str(r_jan["financial_summary"]["total_spending"])) == Decimal("200.00"), "Jan 2027 range excludes future Feb 2027 expense")

print(f"\nDate-Boundary Suite Summary: {passed} passed, {failed} failed")
sys.exit(0 if failed == 0 else 1)
