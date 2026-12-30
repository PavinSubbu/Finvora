"""Isolated per-visitor Guest Demo Mode lifecycle, seeding, cleanup, and conversion."""

import calendar
import secrets
import time
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.exc import SQLAlchemyError

from app.extensions import db
from app.models import (
    Budget,
    Debt,
    Expense,
    Income,
    RateLimit,
    ReceiptLineItem,
    ReceiptScan,
    Reminder,
    SavingsGoal,
    SavingsTransaction,
    User,
    utcnow,
)

DEMO_SESSION_MINUTES = 30
DEMO_CREATE_RATE_LIMIT = (10, 15, 15)  # max attempts, window mins, lock mins
DEMO_RESET_RATE_LIMIT = (10, 15, 15)
DEMO_AI_RATE_LIMIT = (10, 30, 30)

_CLEANUP_INTERVAL_SECONDS = 60.0
_last_cleanup_monotonic = 0.0


def _shift_month(year: int, month: int, offset: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + offset
    y, m_zero = divmod(total, 12)
    return y, m_zero + 1


def _safe_date(year: int, month: int, day: int, max_date: date | None = None) -> date:
    last_day = calendar.monthrange(year, month)[1]
    d = date(year, month, min(max(1, day), last_day))
    if max_date is not None and d > max_date:
        return max_date
    return d


def _cleanup_user_rate_limits(user_id: int) -> None:
    key_user = f"user:{user_id}"
    key_guest = f"guest:{user_id}"
    RateLimit.query.filter(
        (RateLimit.key == key_user)
        | (RateLimit.key == key_guest)
        | (RateLimit.key == str(user_id))
        | (RateLimit.key.like(f"%{key_user}%"))
    ).delete(synchronize_session=False)


def _delete_user_child_rows(user_id: int) -> None:
    """Explicitly remove all child rows owned by `user_id` in FK-safe order.

    Ensures complete cleanup on both PostgreSQL and SQLite (even when SQLite
    runs without PRAGMA foreign_keys=ON).
    """
    from app.models import (
        AIActionAudit,
        AIAlert,
        AIAlertPreference,
        AIAnomalyDecision,
        AICategoryPreference,
        AIConversation,
        AIConversationContext,
        AIInsight,
        AIMessage,
        AITransactionPreview,
        AIUserMemory,
        AIUserPreference,
        DebtPayment,
        FinancialHealthSnapshot,
        ForecastSnapshot,
        MonthlyFinancialSummary,
        PasswordResetToken,
        RecurringDecision,
        RecurringIncome,
        StatementImport,
        StatementTransaction,
    )

    for model in (
        AITransactionPreview,
        AIConversationContext,
        AIMessage,
        AIConversation,
        AIUserMemory,
        AIUserPreference,
        AICategoryPreference,
        AIActionAudit,
        AIAlertPreference,
        AIAlert,
        AIAnomalyDecision,
        AIInsight,
        FinancialHealthSnapshot,
        ForecastSnapshot,
        MonthlyFinancialSummary,
        ReceiptLineItem,
        ReceiptScan,
        StatementTransaction,
        StatementImport,
        RecurringDecision,
        DebtPayment,
        Reminder,
        Debt,
        SavingsTransaction,
        SavingsGoal,
        Income,
        RecurringIncome,
        Expense,
        Budget,
        PasswordResetToken,
    ):
        model.query.filter_by(user_id=user_id).delete(synchronize_session=False)


def cleanup_expired_guests(force: bool = False, max_batch: int = 50) -> int:
    """Opportunistically purge expired guest accounts without a background worker.

    Throttled to at most once per minute per worker unless `force=True`.
    """
    global _last_cleanup_monotonic
    now_mono = time.monotonic()
    if not force and (now_mono - _last_cleanup_monotonic) < _CLEANUP_INTERVAL_SECONDS:
        return 0
    _last_cleanup_monotonic = now_mono

    now = utcnow()
    deleted = 0
    try:
        expired = (
            User.query.filter(
                User.is_guest.is_(True),
                User.demo_expires_at.isnot(None),
                User.demo_expires_at <= now,
            )
            .limit(max_batch)
            .all()
        )
        if not expired:
            return 0
        for guest in expired:
            _delete_user_child_rows(guest.id)
            _cleanup_user_rate_limits(guest.id)
            db.session.delete(guest)
            deleted += 1
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        return 0
    return deleted


def delete_guest_user(guest_user: User) -> None:
    """Delete a single guest user and all cascaded demo records."""
    if guest_user is None or not guest_user.is_guest:
        return
    try:
        _delete_user_child_rows(guest_user.id)
        _cleanup_user_rate_limits(guest_user.id)
        db.session.delete(guest_user)
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()


def seed_guest_demo_data(guest_user: User, today: date | None = None) -> None:
    """Populate 3 months of realistic Indian sample financial data for one guest.

    Every preloaded Expense and Income row is explicitly flagged `is_demo_sample=True`
    so optional guest-to-registered conversion transfers ONLY visitor-created rows.
    """
    today = today or date.today()
    now = utcnow()
    uid = guest_user.id

    # 3 months: current (0), previous (-1), two months ago (-2)
    # Exact monthly structure:
    #   Income:    ₹50,000
    #   Rent:      ₹12,000 (Bills)
    #   Food:      ₹6,000  (Food)
    #   Transport: ₹3,500  (Travel)
    #   Shopping:  ₹4,000  (Shopping)
    #   Utilities: ₹2,500  (Bills)
    #   EMI:       ₹5,000  (Bills)
    monthly_expense_plan = [
        ("Monthly Apartment Rent", 12000.00, "Bills", 2, "UPI", "2BHK flat rent (sample)"),
        ("Fresh Groceries & Staples", 3600.00, "Food", 4, "UPI", "Monthly supermarket groceries"),
        ("Fiber Broadband & Mobile Plan", 1250.00, "Bills", 6, "UPI", "Internet ₹800 + Mobile ₹450"),
        ("Metro Pass & Auto Commute", 1400.00, "Travel", 8, "UPI", "Daily city transit pass"),
        ("Home Appliance EMI", 5000.00, "Bills", 10, "Bank Transfer", "Consumer durable loan EMI"),
        ("Electricity Bill (EB)", 1250.00, "Bills", 12, "UPI", "Monthly power utility bill"),
        ("Dining Out & Swiggy Orders", 1650.00, "Food", 14, "UPI", "Weekend family dinner and snacks"),
        ("Essentials & Apparel", 2600.00, "Shopping", 16, "Debit Card", "Clothing and personal care"),
        ("Fuel & Petrol Refill", 2100.00, "Travel", 18, "UPI", "Two-wheeler & cab travel"),
        ("Home Supplies & Stationery", 1400.00, "Shopping", 21, "UPI", "Household essentials"),
        ("Tea, Coffee & Breakfast", 750.00, "Food", 24, "Cash", "Morning filter coffee & tiffin"),
    ]

    for offset in (-2, -1, 0):
        year, month = _shift_month(today.year, today.month, offset)
        cap = today if offset == 0 else None

        inc_date = _safe_date(year, month, 1, cap)
        db.session.add(
            Income(
                user_id=uid,
                title="Monthly Salary",
                amount=Decimal("50000.00"),
                category="Salary",
                income_date=inc_date,
                payment_method="Bank Transfer",
                description="Sample monthly salary credit",
                income_status="received",
                is_demo_sample=True,
                created_at=now,
                updated_at=now,
            )
        )

        for title, amount, category, day, payment_method, desc in monthly_expense_plan:
            db.session.add(
                Expense(
                    user_id=uid,
                    title=title,
                    amount=amount,
                    category=category,
                    date=_safe_date(year, month, day, cap),
                    payment_method=payment_method,
                    description=desc,
                    is_demo_sample=True,
                    created_at=now,
                )
            )

    # Current month budgets
    budget_plan = [
        ("", Decimal("36000.00")),
        ("Food", Decimal("6500.00")),
        ("Travel", Decimal("4000.00")),
        ("Shopping", Decimal("4500.00")),
        ("Bills", Decimal("20000.00")),
        ("Others", Decimal("1000.00")),
    ]
    for category, amount in budget_plan:
        db.session.add(
            Budget(
                user_id=uid,
                year=today.year,
                month=today.month,
                category=category,
                amount=amount,
                created_at=now,
                updated_at=now,
            )
        )

    # Savings goals & 3-month contribution history
    emergency_goal = SavingsGoal(
        user_id=uid,
        goal_name="Emergency Fund",
        target_amount=Decimal("150000.00"),
        target_date=today + timedelta(days=270),
        description="6 months of essential living expenses (sample goal)",
        priority="high",
        status="active",
        created_at=now,
        updated_at=now,
    )
    travel_goal = SavingsGoal(
        user_id=uid,
        goal_name="Festival & Travel Fund",
        target_amount=Decimal("40000.00"),
        target_date=today + timedelta(days=150),
        description="Annual family trip and festive budget (sample goal)",
        priority="medium",
        status="active",
        created_at=now,
        updated_at=now,
    )
    db.session.add_all([emergency_goal, travel_goal])
    db.session.flush()

    for offset, em_amt in ((-2, "10000.00"), (-1, "12500.00"), (0, "12500.00")):
        y, m = _shift_month(today.year, today.month, offset)
        cap = today if offset == 0 else None
        db.session.add(
            SavingsTransaction(
                user_id=uid,
                goal_id=emergency_goal.id,
                amount=Decimal(em_amt),
                transaction_type="contribution",
                transaction_date=_safe_date(y, m, 5, cap),
                notes="Monthly emergency savings transfer (sample)",
                created_at=now,
            )
        )
    db.session.add(
        SavingsTransaction(
            user_id=uid,
            goal_id=travel_goal.id,
            amount=Decimal("10000.00"),
            transaction_type="contribution",
            transaction_date=_safe_date(today.year, today.month, 7, today),
            notes="Festival savings deposit (sample)",
            created_at=now,
        )
    )

    # Sample active loan matching ₹5,000 EMI (no separate DebtPayment row in the
    # current month so dashboard totals never double-count the ₹5,000 EMI expense).
    prev_y, prev_m = _shift_month(today.year, today.month, -2)
    db.session.add(
        Debt(
            user_id=uid,
            lender_name="HDFC Consumer Finance (Sample)",
            loan_type="Personal Loan",
            original_principal=Decimal("60000.00"),
            opening_outstanding_balance=Decimal("35000.00"),
            annual_interest_rate=Decimal("10.500"),
            interest_method="reducing_balance",
            tenure_months=12,
            start_date=_safe_date(prev_y, prev_m, 10),
            due_date=today + timedelta(days=10),
            emi_amount=Decimal("5000.00"),
            minimum_payment=Decimal("5000.00"),
            notes="Sample loan for EMI calculator & repayment planner",
            status="active",
            created_at=now,
            updated_at=now,
        )
    )

    # Sample upcoming reminders
    db.session.add_all(
        [
            Reminder(
                user_id=uid,
                title="Home Appliance EMI",
                reminder_type="emi",
                due_date=today + timedelta(days=4),
                amount=Decimal("5000.00"),
                notes="Auto-debit reminder (sample)",
                status="pending",
                is_recurring=True,
                frequency="monthly",
                is_read=False,
                created_at=now,
                updated_at=now,
            ),
            Reminder(
                user_id=uid,
                title="Electricity Bill (EB)",
                reminder_type="electricity",
                due_date=today + timedelta(days=6),
                amount=Decimal("1250.00"),
                notes="Monthly utility payment (sample)",
                status="pending",
                is_recurring=True,
                frequency="monthly",
                is_read=False,
                created_at=now,
                updated_at=now,
            ),
        ]
    )

    # Sample OCR receipts (no disk files, no uploads required for guests)
    sample_scan_1 = ReceiptScan(
        user_id=uid,
        original_filename="sample-fresh-mart-receipt.png",
        stored_filename=None,
        content_type="image/png",
        file_size=0,
        sha256_hash="",
        status="parsed",
        ocr_engine="demo_sample",
        ocr_language="eng",
        preprocessing_profile="auto",
        raw_text=(
            "FRESH MART SUPERMARKET\n"
            f"Date: {today.isoformat()}\n"
            "Rice & Dal 5kg         620.00\n"
            "Fresh Vegetables       380.00\n"
            "Milk & Dairy Pack      240.00\n"
            "GST (5%)                62.00\n"
            "TOTAL                 1302.00\n"
            "Paid via UPI"
        ),
        parsed_merchant="Fresh Mart Supermarket",
        parsed_date=today,
        parsed_total=Decimal("1302.00"),
        parsed_subtotal=Decimal("1240.00"),
        parsed_tax=Decimal("62.00"),
        parsed_currency="INR",
        parsed_payment_method="UPI",
        parsed_invoice_number="DEMO-INV-1042",
        parsed_category="Food",
        category_source="demo_sample",
        confidence_score=Decimal("94.50"),
        field_confidence_json='{"merchant": 0.96, "date": 0.95, "total": 0.98}',
        warnings_json='["Sample receipt preloaded for Guest Demo Mode (real uploads disabled)."]',
        processing_ms=12,
        created_at=now,
        updated_at=now,
    )
    sample_scan_2 = ReceiptScan(
        user_id=uid,
        original_filename="sample-metro-coffee-bill.png",
        stored_filename=None,
        content_type="image/png",
        file_size=0,
        sha256_hash="",
        status="parsed",
        ocr_engine="demo_sample",
        ocr_language="eng+tam",
        preprocessing_profile="thermal",
        raw_text=(
            "CHENNAI FILTER COFFEE (உணவு கடை)\n"
            f"Date: {today.isoformat()}\n"
            "Filter Coffee x2        90.00\n"
            "Masala Dosa x2         160.00\n"
            "TOTAL                  250.00\n"
            "Paid via Cash"
        ),
        parsed_merchant="Chennai Filter Coffee",
        parsed_date=today,
        parsed_total=Decimal("250.00"),
        parsed_subtotal=Decimal("250.00"),
        parsed_currency="INR",
        parsed_payment_method="Cash",
        parsed_invoice_number="DEMO-INV-1088",
        parsed_category="Food",
        category_source="demo_sample",
        confidence_score=Decimal("91.20"),
        field_confidence_json='{"merchant": 0.92, "date": 0.93, "total": 0.96}',
        warnings_json='["Sample bilingual receipt preloaded for Guest Demo Mode (real uploads disabled)."]',
        processing_ms=15,
        created_at=now,
        updated_at=now,
    )
    db.session.add_all([sample_scan_1, sample_scan_2])
    db.session.flush()
    db.session.add_all(
        [
            ReceiptLineItem(
                scan_id=sample_scan_1.id,
                user_id=uid,
                description="Rice & Dal 5kg",
                quantity=Decimal("1.000"),
                unit_price=Decimal("620.00"),
                amount=Decimal("620.00"),
                sort_order=0,
            ),
            ReceiptLineItem(
                scan_id=sample_scan_1.id,
                user_id=uid,
                description="Fresh Vegetables",
                quantity=Decimal("1.000"),
                unit_price=Decimal("380.00"),
                amount=Decimal("380.00"),
                sort_order=1,
            ),
            ReceiptLineItem(
                scan_id=sample_scan_1.id,
                user_id=uid,
                description="Milk & Dairy Pack",
                quantity=Decimal("1.000"),
                unit_price=Decimal("240.00"),
                amount=Decimal("240.00"),
                sort_order=2,
            ),
            ReceiptLineItem(
                scan_id=sample_scan_2.id,
                user_id=uid,
                description="Filter Coffee x2",
                quantity=Decimal("2.000"),
                unit_price=Decimal("45.00"),
                amount=Decimal("90.00"),
                sort_order=0,
            ),
            ReceiptLineItem(
                scan_id=sample_scan_2.id,
                user_id=uid,
                description="Masala Dosa x2",
                quantity=Decimal("2.000"),
                unit_price=Decimal("80.00"),
                amount=Decimal("160.00"),
                sort_order=1,
            ),
        ]
    )


def create_guest_user() -> User:
    """Create a brand-new isolated temporary guest account with 3 months of sample data."""
    now = utcnow()
    token = secrets.token_hex(12)
    guest = User(
        full_name="Demo Visitor",
        email=f"guest-{token}@demo.finvora.invalid",
        is_active=True,
        email_verified=False,
        currency="INR",
        theme="light",
        session_version=1,
        is_guest=True,
        demo_expires_at=now + timedelta(minutes=DEMO_SESSION_MINUTES),
        onboarding_completed=True,
        created_at=now,
        updated_at=now,
    )
    # Random unusable password; /login also explicitly blocks is_guest=True accounts.
    guest.set_password(secrets.token_urlsafe(32))
    db.session.add(guest)
    db.session.flush()
    seed_guest_demo_data(guest)
    db.session.commit()
    return guest


def reset_guest_demo(guest_user: User) -> None:
    """Reset one guest visitor's demo workspace back to fresh 3-month sample data."""
    if guest_user is None or not guest_user.is_guest:
        raise ValueError("Only guest demo accounts can be reset.")

    _delete_user_child_rows(guest_user.id)
    guest_user.demo_expires_at = utcnow() + timedelta(minutes=DEMO_SESSION_MINUTES)
    guest_user.updated_at = utcnow()
    db.session.flush()
    seed_guest_demo_data(guest_user)
    db.session.commit()


def count_visitor_created_transactions(user_id: int) -> tuple[int, int]:
    """Return (expense_count, income_count) created by the visitor (excluding samples)."""
    expense_count = Expense.query.filter_by(
        user_id=user_id, is_demo_sample=False
    ).count()
    income_count = Income.query.filter_by(
        user_id=user_id, is_demo_sample=False
    ).count()
    return expense_count, income_count


def convert_guest_to_registered(
    guest_user: User,
    full_name: str,
    email: str,
    password: str,
    keep_visitor_data: bool = False,
) -> tuple[User, int, int]:
    """Atomically convert an active guest session into a permanent account.

    - Transfers ONLY visitor-created Expense/Income rows (`is_demo_sample=False`)
      when `keep_visitor_data=True`.
    - NEVER transfers preloaded sample data.
    - Deletes the guest user row inside the same transaction so duplicate
      conversion or replay is impossible.
    """
    if guest_user is None or not guest_user.is_guest or guest_user.is_demo_expired:
        raise ValueError("Demo session is invalid or has expired.")

    guest_id = guest_user.id

    # Lock guest row on PostgreSQL to prevent concurrent double-conversion.
    locked_query = User.query.filter_by(id=guest_id, is_guest=True)
    if db.engine.dialect.name == "postgresql":
        locked_query = locked_query.with_for_update()
    locked_guest = locked_query.first()
    if locked_guest is None or locked_guest.is_demo_expired:
        raise ValueError("Demo session has already been converted or expired.")

    now = utcnow()
    new_user = User(
        full_name=full_name,
        email=email,
        is_active=True,
        email_verified=False,
        currency="INR",
        theme=locked_guest.theme if locked_guest.theme in ("light", "dark", "system") else "light",
        session_version=1,
        is_guest=False,
        demo_expires_at=None,
        onboarding_completed=False,
        created_at=now,
        updated_at=now,
    )
    new_user.set_password(password)
    db.session.add(new_user)
    db.session.flush()

    transferred_expenses = 0
    transferred_incomes = 0

    if keep_visitor_data:
        transferred_expenses = (
            Expense.query.filter_by(user_id=guest_id, is_demo_sample=False).update(
                {"user_id": new_user.id}, synchronize_session=False
            )
        )
        transferred_incomes = (
            Income.query.filter_by(user_id=guest_id, is_demo_sample=False).update(
                {"user_id": new_user.id, "recurring_income_id": None},
                synchronize_session=False,
            )
        )

    _delete_user_child_rows(guest_id)
    _cleanup_user_rate_limits(guest_id)
    db.session.delete(locked_guest)
    db.session.commit()
    return new_user, transferred_expenses, transferred_incomes
