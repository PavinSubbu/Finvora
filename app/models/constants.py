"""Domain constants and shared UTC helper for AstraFinance-AI models."""

from datetime import datetime, timezone

CATEGORIES = ("Food", "Travel", "Shopping", "Bills", "Others")
INCOME_CATEGORIES = (
    "Salary",
    "Freelancing",
    "Business",
    "Rental Income",
    "Investments",
    "Interest",
    "Delivery Partner",
    "Bonus",
    "Other",
)
INCOME_PAYMENT_METHODS = (
    "Bank Transfer",
    "UPI",
    "Cash",
    "Cheque",
    "Debit Card",
    "Credit Card",
    "Wallet",
    "Other",
)
INCOME_STATUSES = ("received", "expected")
RECURRING_FREQUENCIES = ("weekly", "monthly", "quarterly", "yearly")
SAVINGS_PRIORITIES = ("high", "medium", "low")
SAVINGS_STATUSES = ("active", "completed", "archived")
SAVINGS_TRANSACTION_TYPES = ("contribution", "withdrawal")
LOAN_TYPES = (
    "Personal Loan",
    "Credit Card",
    "Gold Loan",
    "Vehicle Loan",
    "Education Loan",
    "Home Loan",
    "Friends and Family",
    "Buy Now Pay Later",
    "Other",
)
INTEREST_METHODS = ("reducing_balance", "flat_rate", "revolving")
DEBT_STATUSES = ("active", "closed", "archived")
DEBT_PAYMENT_TYPES = ("emi", "partial", "extra_principal", "settlement")
REMINDER_TYPES = (
    "emi",
    "credit_card",
    "rent",
    "electricity",
    "internet",
    "subscription",
    "custom",
    "other",
)
REMINDER_STATUSES = ("pending", "paid", "dismissed")
REMINDER_FREQUENCIES = ("none", "weekly", "monthly", "quarterly", "yearly")
CURRENCIES = {
    "INR": "₹",
    "USD": "$",
    "EUR": "€",
    "GBP": "£",
}
THEMES = ("light", "dark", "system")
AI_LANGUAGES = ("auto", "en", "ta", "tanglish")
AI_MESSAGE_ROLES = ("user", "assistant")
RECEIPT_STATUSES = ("pending", "parsed", "confirmed", "discarded", "failed")
RECEIPT_OCR_LANGUAGES = ("eng", "tam", "eng+tam")
RECEIPT_PREPROCESSING_PROFILES = ("auto", "thermal", "clean", "original")


def utcnow():
    """Return a naive UTC timestamp (portable across SQLite and PostgreSQL)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
