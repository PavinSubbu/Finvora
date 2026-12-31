"""Strictly request-scoped, per-user financial snapshot loader (Phase 18.2).

Eliminates repeated SQL queries across Finvora AI intelligence engines within
a single HTTP request while preserving:
- Strict per-user isolation (never shared across users or requests)
- Exact Decimal arithmetic
- Immune to SQLAlchemy expire_on_commit (stores lightweight plain objects)
- Fresh data after any mutation via invalidate_request_snapshot()
"""

from contextlib import contextmanager
from types import SimpleNamespace

from flask import g, has_request_context

from app.models import (
    AIAlertPreference,
    AIAnomalyDecision,
    Budget,
    Debt,
    DebtPayment,
    Expense,
    Income,
    Reminder,
    SavingsGoal,
    SavingsTransaction,
)
from app.services.planning import ZERO, q2
from app.utils.database import db

_STORE_ATTR = "_fv_ai_request_snapshots"
_UNSET = object()


def _detach_row(row):
    """Copy SQLAlchemy model columns into a plain SimpleNamespace (expire-proof)."""
    if row is None:
        return None
    return SimpleNamespace(
        **{col.name: getattr(row, col.name) for col in row.__table__.columns}
    )


def _store():
    if not has_request_context():
        return None
    store = getattr(g, _STORE_ATTR, None)
    if store is None:
        store = {}
        setattr(g, _STORE_ATTR, store)
    return store


def invalidate_request_snapshot(user_id=None):
    """Drop cached request-scoped snapshot(s) after a database mutation."""
    store = _store()
    if store is None:
        return
    if user_id is None:
        store.clear()
    else:
        store.pop(user_id, None)


class UserFinancialSnapshot:
    """Lazy per-table batch loader scoped to ONE user inside ONE request.

    Stores plain dicts / SimpleNamespace copies so commits during the same
    request (e.g. alert persistence) NEVER expire cached attributes and trigger
    lazy per-row SQL refreshes.
    """

    def __init__(self, user_id: int):
        self.user_id = user_id
        self._expenses = None
        self._incomes = None
        self._debt_payments = None
        self._savings_tx = None
        self._savings_goals = None
        self._debts = None
        self._budgets = None
        self._reminders = None
        self._alert_pref = _UNSET
        self._anomaly_decisions = None
        self._memo = {}

    @property
    def expenses(self):
        """All expense row dicts ordered by (date ASC, id ASC)."""
        if self._expenses is None:
            rows = (
                db.session.query(
                    Expense.id,
                    Expense.date,
                    Expense.amount,
                    Expense.category,
                    Expense.title,
                    Expense.description,
                    Expense.payment_method,
                )
                .filter(Expense.user_id == self.user_id)
                .order_by(Expense.date.asc(), Expense.id.asc())
                .all()
            )
            self._expenses = [
                {
                    "id": r.id,
                    "date": r.date,
                    "amount": q2(r.amount),
                    "category": r.category or "Others",
                    "title": r.title or "",
                    "description": r.description or "",
                    "payment_method": r.payment_method or "Cash",
                }
                for r in rows
            ]
        return self._expenses

    @property
    def incomes(self):
        if self._incomes is None:
            rows = (
                db.session.query(
                    Income.income_date, Income.amount, Income.income_status
                )
                .filter(Income.user_id == self.user_id)
                .all()
            )
            self._incomes = [(d, q2(a), s or "") for d, a, s in rows]
        return self._incomes

    @property
    def debt_payments(self):
        if self._debt_payments is None:
            self._debt_payments = [
                _detach_row(r)
                for r in DebtPayment.query.filter_by(user_id=self.user_id).all()
            ]
        return self._debt_payments

    @property
    def savings_goals(self):
        if self._savings_goals is None:
            rows = (
                SavingsGoal.query.filter_by(user_id=self.user_id)
                .order_by(SavingsGoal.priority.asc(), SavingsGoal.id.asc())
                .all()
            )
            self._savings_goals = [_detach_row(r) for r in rows]
        return self._savings_goals

    @property
    def savings_transactions_full(self):
        if getattr(self, "_savings_tx_full", None) is None:
            self._savings_tx_full = [
                _detach_row(r)
                for r in SavingsTransaction.query.filter_by(user_id=self.user_id).all()
            ]
        return self._savings_tx_full

    @property
    def savings_transactions(self):
        if self._savings_tx is None:
            goal_names = {g.id: (g.goal_name or "") for g in self.savings_goals}
            self._savings_tx = [
                (tx.transaction_date, q2(tx.amount), tx.transaction_type or "", goal_names.get(tx.goal_id, ""))
                for tx in self.savings_transactions_full
            ]
        return self._savings_tx

    @property
    def debts(self):
        if self._debts is None:
            self._debts = [_detach_row(d) for d in Debt.query.filter_by(user_id=self.user_id).all()]
        return self._debts

    @property
    def budgets(self):
        if self._budgets is None:
            self._budgets = [_detach_row(b) for b in Budget.query.filter_by(user_id=self.user_id).all()]
        return self._budgets

    @property
    def reminders(self):
        if self._reminders is None:
            self._reminders = [_detach_row(r) for r in Reminder.query.filter_by(user_id=self.user_id).all()]
        return self._reminders

    @property
    def alert_preference(self):
        if self._alert_pref is _UNSET:
            row = AIAlertPreference.query.filter_by(user_id=self.user_id).first()
            self._alert_pref = _detach_row(row)
        return self._alert_pref

    @property
    def anomaly_decisions(self):
        if self._anomaly_decisions is None:
            rows = AIAnomalyDecision.query.filter_by(user_id=self.user_id).all()
            self._anomaly_decisions = {
                row.alert_fingerprint: _detach_row(row) for row in rows
            }
        return self._anomaly_decisions

    # --- Pre-indexed Decimal-safe helpers ---
    def expense_rows(self, start, end):
        return [(r["amount"], r["category"]) for r in self.expenses if start <= r["date"] <= end]

    def expense_rows_between(self, start=None, end=None):
        return [
            dict(r)
            for r in self.expenses
            if (start is None or r["date"] >= start)
            and (end is None or r["date"] <= end)
        ]

    def expense_total(self, start, end):
        return q2(sum((r["amount"] for r in self.expenses if start <= r["date"] <= end), ZERO))

    def received_income_total(self, start, end):
        return q2(
            sum(
                (a for d, a, s in self.incomes if s == "received" and start <= d <= end),
                ZERO,
            )
        )

    def debt_payments_total(self, start, end):
        return q2(
            sum((p.amount for p in self.debt_payments if start <= p.payment_date <= end), ZERO)
        )

    def active_debts(self):
        return [d for d in self.debts if d.status == "active"]

    def budgets_for_period(self, year, month):
        return [b for b in self.budgets if b.year == year and b.month == month]

    def reminders_between(self, start, end):
        return [r for r in self.reminders if start <= r.due_date <= end]

    def pending_reminders_with_amount(self):
        return [r for r in self.reminders if r.status == "pending" and r.amount is not None]

    def savings_net_up_to(self, end_date=None, emergency_only=False):
        net = ZERO
        has_emergency = False
        any_goal = False
        for d, value, tx_type, goal_name in self.savings_transactions:
            if end_date is not None and d > end_date:
                continue
            lowered = goal_name.lower()
            is_emergency = "emergency" in lowered or "contingency" in lowered
            any_goal = True
            if emergency_only and not is_emergency:
                continue
            if is_emergency:
                has_emergency = True
            net += -value if tx_type == "withdrawal" else value
        return q2(max(net, ZERO)), has_emergency, any_goal

    def savings_flows_between(self, start, end):
        contributions = ZERO
        withdrawals = ZERO
        for d, a, t, _ in self.savings_transactions:
            if start <= d <= end:
                if t == "contribution":
                    contributions += a
                elif t == "withdrawal":
                    withdrawals += a
        return q2(contributions), q2(withdrawals)

    def memo_get(self, key):
        return self._memo.get(key)

    def memo_set(self, key, value):
        self._memo[key] = value
        return value


def get_request_snapshot(user_id):
    """Return active UserFinancialSnapshot for user_id inside a request, or None."""
    store = _store()
    if store is None:
        return None
    snap = store.get(user_id)
    if snap is None:
        snap = UserFinancialSnapshot(user_id)
        store[user_id] = snap
    return snap


@contextmanager
def snapshot_scope(user_id):
    """Force a fresh scoped snapshot inside/outside Flask request contexts."""
    store = _store()
    if store is not None:
        yield get_request_snapshot(user_id)
        return
    yield UserFinancialSnapshot(user_id)
