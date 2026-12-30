"""Idempotent local development/demo data seeding for Phase 8 and Phase 9.

Only runs in development when SEED_DEMO_DATA=true. Creates (or extends) one
demo account with 12 months of fictional income, expenses, budgets, savings
goals, loans/repayments, and reminders. Never overwrites existing local users or
records and never logs the password.
"""

import os
from datetime import date, timedelta
from decimal import Decimal

from app.utils.database import db
from app.models import (
    Budget,
    Debt,
    DebtPayment,
    Expense,
    Income,
    RecurringIncome,
    Reminder,
    SavingsGoal,
    SavingsTransaction,
    User,
    utcnow,
)
from app.services.planning import (
    ZERO,
    add_months,
    calculate_emi,
    iter_recurring_dates,
    q2,
    shift_month,
)


def seed_demo_data(app):
    """Seed demo data idempotently. Returns True if any data was created."""
    if app.config.get("TESTING"):
        return False
    email = os.environ.get("DEV_DEMO_EMAIL", "demo@example.com").strip().lower()
    password = os.environ.get("DEV_DEMO_PASSWORD", "DemoPass123!")
    full_name = os.environ.get("DEV_DEMO_NAME", "Demo User").strip() or "Demo User"

    with app.app_context():
        created = {"user": False, "records": False}
        user = User.query.filter_by(email=email).first()
        if user is None:
            user = User(
                full_name=full_name,
                email=email,
                email_verified=True,
                is_active=True,
                currency="INR",
                theme="light",
            )
            user.set_password(password)
            db.session.add(user)
            db.session.flush()
            created["user"] = True

        today = date.today()
        months = [
            shift_month(today.year, today.month, -offset) for offset in range(11, -1, -1)
        ]

        def ensure_expense(title, amount, category, expense_date, description):
            exists = Expense.query.filter_by(
                user_id=user.id, title=title, date=expense_date
            ).first()
            if exists:
                return False
            db.session.add(
                Expense(
                    user_id=user.id,
                    title=title,
                    amount=float(amount),
                    category=category,
                    date=expense_date,
                    description=description,
                )
            )
            return True

        def safe_day(year, month, desired_day):
            if (year, month) == (today.year, today.month):
                return date(year, month, max(1, min(desired_day, today.day)))
            import calendar as _calendar

            last = _calendar.monthrange(year, month)[1]
            return date(year, month, min(desired_day, last))

        # ------------------------------------------------------------------
        # Phase 8 sample expenses and budgets (preserved + multi-month demo)
        # ------------------------------------------------------------------
        month_start = date(today.year, today.month, 1)
        prev_year, prev_month = shift_month(today.year, today.month, -1)
        safe_day_prev = min(today.day, 20)
        phase8_samples = [
            ("Morning Coffee & Breakfast", "180.50", "Food", today, "Latte and breakfast"),
            ("Metro & Commute Pass", "250.00", "Travel", month_start, "Monthly transit pass"),
            (
                "Monthly Internet Bill",
                "799.00",
                "Bills",
                month_start + timedelta(days=min(3, max(0, (today - month_start).days))),
                "Home fiber plan",
            ),
            ("Notebook & Office Supplies", "640.25", "Shopping", month_start, "Desk supplies"),
            (
                "Grocery Market Run",
                "1850.40",
                "Food",
                month_start + timedelta(days=min(5, max(0, (today - month_start).days))),
                "Weekly produce",
            ),
            (
                "Cloud Storage Plan",
                "299.00",
                "Others",
                date(prev_year, prev_month, safe_day_prev),
                "Monthly backup",
            ),
        ]
        for title, amount, category, expense_date, description in phase8_samples:
            if ensure_expense(title, Decimal(amount), category, expense_date, description):
                created["records"] = True

        def ensure_budget(year, month, category, amount):
            exists = Budget.query.filter_by(
                user_id=user.id, year=year, month=month, category=category
            ).first()
            if exists:
                return False
            db.session.add(
                Budget(
                    user_id=user.id,
                    year=year,
                    month=month,
                    category=category,
                    amount=Decimal(amount),
                )
            )
            return True

        # 12 months of fictional expenses across multiple categories.
        monthly_expense_templates = [
            (2, "Groceries & Produce", "Food", "7600.00", "Monthly grocery run"),
            (4, "Cab & Fuel", "Travel", "2400.00", "Commute and fuel"),
            (6, "Household Essentials", "Shopping", "3200.00", "Home supplies"),
            (8, "Electricity Bill", "Bills", "2300.00", "Monthly power bill"),
            (11, "Dining Out", "Others", "1800.00", "Weekend dining"),
        ]
        for idx, (year, month) in enumerate(months):
            for day, template_title, category, amount, description in monthly_expense_templates:
                expense_date = safe_day(year, month, day)
                title = f"{template_title} {year}-{month:02d}"
                if ensure_expense(
                    title, Decimal(amount), category, expense_date, description
                ):
                    created["records"] = True
            if ensure_budget(year, month, "", "60000.00"):
                created["records"] = True
            for category, amount in (
                ("Food", "10000.00"),
                ("Travel", "5000.00"),
                ("Shopping", "7000.00"),
                ("Bills", "6000.00"),
                ("Others", "4000.00"),
            ):
                if ensure_budget(year, month, category, amount):
                    created["records"] = True

        # ------------------------------------------------------------------
        # Phase 9 income: 12 months received salary + recurring schedule,
        # freelance/bonus/interest entries, and an expected future entry.
        # ------------------------------------------------------------------
        salary_start = date(months[0][0], months[0][1], 1)
        schedule = RecurringIncome.query.filter_by(
            user_id=user.id,
            title="Monthly Salary",
            category="Salary",
            amount=Decimal("85000.00"),
            frequency="monthly",
            start_date=salary_start,
        ).first()
        if schedule is None:
            schedule = RecurringIncome(
                user_id=user.id,
                title="Monthly Salary",
                amount=Decimal("85000.00"),
                category="Salary",
                payment_method="Bank Transfer",
                description="Fictional monthly salary credit",
                frequency="monthly",
                start_date=salary_start,
                is_active=True,
            )
            db.session.add(schedule)
            db.session.flush()
            created["records"] = True

        for year, month in months:
            occurrence_date = date(year, month, 1)
            existing_salary = Income.query.filter_by(
                recurring_income_id=schedule.id, income_date=occurrence_date
            ).first()
            if existing_salary is None:
                db.session.add(
                    Income(
                        user_id=user.id,
                        title="Monthly Salary",
                        amount=Decimal("85000.00"),
                        category="Salary",
                        income_date=occurrence_date,
                        payment_method="Bank Transfer",
                        description="Fictional monthly salary credit",
                        is_recurring=True,
                        recurring_frequency="monthly",
                        recurring_start_date=salary_start,
                        recurring_income_id=schedule.id,
                        income_status="received",
                    )
                )
                created["records"] = True

        extra_income = [
            (7, "Freelance Design Project", "Freelancing", "18000.00", "UPI"),
            (5, "Freelance Mobile App Sprint", "Freelancing", "24000.00", "Bank Transfer"),
            (3, "Weekend Delivery Incentives", "Delivery Partner", "6500.00", "UPI"),
            (1, "Quarterly Interest Payout", "Interest", "1450.00", "Bank Transfer"),
            (8, "Festival Bonus", "Bonus", "15000.00", "Bank Transfer"),
            (10, "Rental Income - Parking Space", "Rental Income", "3500.00", "UPI"),
        ]
        for offset, title, category, amount, method in extra_income:
            year, month = shift_month(today.year, today.month, -offset)
            income_date = safe_day(year, month, 10)
            exists = Income.query.filter_by(
                user_id=user.id, title=title, income_date=income_date
            ).first()
            if exists is None:
                db.session.add(
                    Income(
                        user_id=user.id,
                        title=title,
                        amount=Decimal(amount),
                        category=category,
                        income_date=income_date,
                        payment_method=method,
                        description="Fictional demo income",
                        is_recurring=False,
                        income_status="received",
                    )
                )
                created["records"] = True

        expected_date = add_months(today.replace(day=1), 1)
        if not Income.query.filter_by(
            user_id=user.id,
            title="Expected Freelance Retainer",
            income_date=expected_date,
        ).first():
            db.session.add(
                Income(
                    user_id=user.id,
                    title="Expected Freelance Retainer",
                    amount=Decimal("15000.00"),
                    category="Freelancing",
                    income_date=expected_date,
                    payment_method="Bank Transfer",
                    description="Scheduled but not yet received",
                    is_recurring=False,
                    income_status="expected",
                )
            )
            created["records"] = True

        # ------------------------------------------------------------------
        # Phase 9 savings goals, contributions and a withdrawal
        # ------------------------------------------------------------------
        goal_specs = [
            (
                "Emergency Fund",
                "300000.00",
                add_months(today, 12),
                "high",
                "active",
                "Six months of essential expenses",
                "10000.00",
            ),
            (
                "Vacation Fund",
                "60000.00",
                add_months(today, 8),
                "medium",
                "active",
                "Family holiday in Goa",
                "4000.00",
            ),
            (
                "New Laptop",
                "80000.00",
                add_months(today, 10),
                "medium",
                "active",
                "Work and study laptop upgrade",
                "3000.00",
            ),
            (
                "Tax Reserve",
                "20000.00",
                add_months(today, -1),
                "high",
                "completed",
                "Advance tax set-aside",
                "2000.00",
            ),
            (
                "Old Car Repair",
                "15000.00",
                add_months(today, 3),
                "low",
                "archived",
                "Completed repair fund (archived example)",
                "5000.00",
            ),
        ]
        for (
            goal_name,
            target_amount,
            target_date,
            priority,
            status,
            description,
            monthly_amount,
        ) in goal_specs:
            goal = SavingsGoal.query.filter_by(
                user_id=user.id, goal_name=goal_name
            ).first()
            if goal is None:
                goal = SavingsGoal(
                    user_id=user.id,
                    goal_name=goal_name,
                    target_amount=Decimal(target_amount),
                    target_date=target_date,
                    description=description,
                    priority=priority,
                    status=status,
                )
                db.session.add(goal)
                db.session.flush()
                created["records"] = True

            existing_tx = SavingsTransaction.query.filter_by(
                user_id=user.id, goal_id=goal.id
            ).count()
            if existing_tx == 0:
                if goal_name == "Old Car Repair":
                    tx_date = safe_day(today.year, today.month, 3)
                    db.session.add(
                        SavingsTransaction(
                            user_id=user.id,
                            goal_id=goal.id,
                            amount=Decimal("5000.00"),
                            transaction_type="contribution",
                            transaction_date=tx_date,
                            notes="Initial repair fund transfer",
                        )
                    )
                else:
                    for idx, (year, month) in enumerate(months):
                        tx_date = safe_day(year, month, 5)
                        contribution = Decimal(monthly_amount)
                        # Vacation Fund includes a small withdrawal example.
                        if (
                            goal_name == "Vacation Fund"
                            and idx == 7
                        ):
                            db.session.add(
                                SavingsTransaction(
                                    user_id=user.id,
                                    goal_id=goal.id,
                                    amount=Decimal("3000.00"),
                                    transaction_type="withdrawal",
                                    transaction_date=tx_date,
                                    notes="Withdrawal for advance booking",
                                )
                            )
                            contribution = q2(contribution - Decimal("3000.00"))
                            if contribution <= 0:
                                continue
                        db.session.add(
                            SavingsTransaction(
                                user_id=user.id,
                                goal_id=goal.id,
                                amount=contribution,
                                transaction_type="contribution",
                                transaction_date=tx_date,
                                notes="Monthly savings transfer",
                            )
                        )
                created["records"] = True

        # ------------------------------------------------------------------
        # Phase 9 debts and repayment history across multiple loan types
        # ------------------------------------------------------------------
        debt_specs = [
            {
                "lender_name": "HDFC Home Loan",
                "loan_type": "Home Loan",
                "original_principal": "3000000.00",
                "opening_outstanding_balance": "2350000.00",
                "annual_interest_rate": "8.500",
                "interest_method": "reducing_balance",
                "tenure_months": 240,
                "start_date": add_months(today, -48),
                "due_date": today + timedelta(days=5),
                "notes": "Fictional home loan",
            },
            {
                "lender_name": "Axis Personal Loan",
                "loan_type": "Personal Loan",
                "original_principal": "400000.00",
                "opening_outstanding_balance": "310000.00",
                "annual_interest_rate": "13.500",
                "interest_method": "reducing_balance",
                "tenure_months": 48,
                "start_date": add_months(today, -14),
                "due_date": today - timedelta(days=3),
                "notes": "Overdue demo payment",
            },
            {
                "lender_name": "Muthoot Gold Loan",
                "loan_type": "Gold Loan",
                "original_principal": "120000.00",
                "opening_outstanding_balance": "98000.00",
                "annual_interest_rate": "10.500",
                "interest_method": "reducing_balance",
                "tenure_months": 24,
                "start_date": add_months(today, -8),
                "due_date": today + timedelta(days=2),
                "notes": "Fictional gold loan",
            },
            {
                "lender_name": "ICICI Credit Card",
                "loan_type": "Credit Card",
                "original_principal": "45000.00",
                "opening_outstanding_balance": "45000.00",
                "annual_interest_rate": "36.000",
                "interest_method": "revolving",
                "tenure_months": 12,
                "start_date": add_months(today, -10),
                "due_date": today + timedelta(days=6),
                "notes": "Revolving credit card balance",
            },
        ]

        for spec in debt_specs:
            debt = Debt.query.filter_by(
                user_id=user.id, lender_name=spec["lender_name"]
            ).first()
            if debt is None:
                if spec["interest_method"] == "revolving":
                    emi_amount = ZERO
                    minimum_payment = Decimal("4500.00")
                else:
                    calc = calculate_emi(
                        Decimal(spec["opening_outstanding_balance"]),
                        Decimal(spec["annual_interest_rate"]),
                        spec["tenure_months"],
                        start_date=spec["start_date"],
                    )
                    emi_amount = calc["monthly_emi"]
                    minimum_payment = ZERO
                debt = Debt(
                    user_id=user.id,
                    lender_name=spec["lender_name"],
                    loan_type=spec["loan_type"],
                    original_principal=Decimal(spec["original_principal"]),
                    opening_outstanding_balance=Decimal(
                        spec["opening_outstanding_balance"]
                    ),
                    annual_interest_rate=Decimal(spec["annual_interest_rate"]),
                    interest_method=spec["interest_method"],
                    tenure_months=spec["tenure_months"],
                    start_date=spec["start_date"],
                    due_date=spec["due_date"],
                    emi_amount=emi_amount,
                    minimum_payment=minimum_payment,
                    notes=spec["notes"],
                    status="active",
                )
                db.session.add(debt)
                db.session.flush()
                created["records"] = True

            existing_payments = DebtPayment.query.filter_by(
                user_id=user.id, debt_id=debt.id
            ).count()
            if existing_payments == 0:
                outstanding = q2(debt.opening_outstanding_balance)
                emi = q2(debt.emi_amount)
                if debt.interest_method == "revolving":
                    monthly_payment = Decimal("4500.00")
                    history_months = 4
                else:
                    monthly_payment = emi
                    history_months = 6
                for i in range(history_months, 0, -1):
                    payment_date = add_months(today.replace(day=5), -i)
                    if payment_date > today:
                        payment_date = today
                    if debt.interest_method == "revolving":
                        interest = ZERO
                        principal = min(monthly_payment, outstanding)
                    else:
                        monthly_rate = debt.annual_interest_rate / Decimal("1200")
                        interest = q2(outstanding * monthly_rate)
                        if monthly_payment <= interest:
                            principal = ZERO
                        else:
                            principal = q2(monthly_payment - interest)
                        if principal > outstanding:
                            principal = outstanding
                        if principal <= 0 and interest <= 0:
                            continue
                    amount = q2(principal + interest)
                    if amount <= 0:
                        continue
                    db.session.add(
                        DebtPayment(
                            user_id=user.id,
                            debt_id=debt.id,
                            amount=amount,
                            principal_component=q2(principal),
                            interest_component=q2(interest),
                            payment_type="emi" if debt.interest_method != "revolving" else "partial",
                            payment_date=payment_date,
                            notes="Fictional demo repayment",
                        )
                    )
                    outstanding = q2(max(outstanding - principal, ZERO))
                    if outstanding <= 0:
                        break
                created["records"] = True

        # ------------------------------------------------------------------
        # Phase 9 reminders: upcoming, overdue, recurring, and paid history
        # ------------------------------------------------------------------
        reminder_specs = [
            {
                "title": "Electricity Bill",
                "reminder_type": "electricity",
                "due_date": today - timedelta(days=2),
                "amount": Decimal("2300.00"),
                "status": "pending",
                "is_recurring": True,
                "frequency": "monthly",
                "notes": "Overdue demo utility bill",
                "is_read": False,
            },
            {
                "title": "Monthly House Rent",
                "reminder_type": "rent",
                "due_date": today + timedelta(days=4),
                "amount": Decimal("22000.00"),
                "status": "pending",
                "is_recurring": True,
                "frequency": "monthly",
                "notes": "Recurring rent reminder",
                "is_read": False,
            },
            {
                "title": "Home Fiber Internet",
                "reminder_type": "internet",
                "due_date": today + timedelta(days=1),
                "amount": Decimal("999.00"),
                "status": "pending",
                "is_recurring": True,
                "frequency": "monthly",
                "notes": "Internet bill reminder",
                "is_read": False,
            },
            {
                "title": "Streaming Subscription",
                "reminder_type": "subscription",
                "due_date": today + timedelta(days=15),
                "amount": Decimal("649.00"),
                "status": "pending",
                "is_recurring": True,
                "frequency": "monthly",
                "notes": "Upcoming subscription",
                "is_read": True,
            },
            {
                "title": "Gym Membership",
                "reminder_type": "subscription",
                "due_date": today - timedelta(days=12),
                "amount": Decimal("1800.00"),
                "status": "paid",
                "is_recurring": True,
                "frequency": "monthly",
                "notes": "Completed demo payment",
                "is_read": True,
                "paid_at": utcnow(),
            },
        ]
        for spec in reminder_specs:
            exists = Reminder.query.filter_by(
                user_id=user.id,
                title=spec["title"],
                reminder_type=spec["reminder_type"],
            ).first()
            if exists:
                continue
            db.session.add(
                Reminder(
                    user_id=user.id,
                    title=spec["title"],
                    reminder_type=spec["reminder_type"],
                    due_date=spec["due_date"],
                    amount=spec["amount"],
                    notes=spec["notes"],
                    status=spec["status"],
                    is_recurring=spec["is_recurring"],
                    frequency=spec["frequency"],
                    recurrence_end_date=None,
                    is_read=spec["is_read"],
                    paid_at=spec.get("paid_at"),
                )
            )
            created["records"] = True

        db.session.commit()
        if created["user"] or created["records"]:
            app.logger.info(
                "Seeded local demo account and Phase 8/9 sample data."
            )
        return created["user"] or created["records"]
