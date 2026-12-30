"""Phase 10E isolated SQLite performance benchmark.

Creates fictional, isolated SQLite datasets with 1,000 / 5,000 / 10,000
expenses, multiple users, and long ASTRA chat histories. Measures dashboard
backend time, deterministic financial query/preview latency, conversation
listing, and insights overview latency.

Run from repository root:
    .venv/bin/python tests/phase10e_benchmark.py

No production database, .env values, expenses.db, internet or cloud AI is used.
"""

import atexit
import hashlib
import json
import os
import pathlib
import shutil
import sys
import tempfile
import time
from datetime import date, timedelta

ROOT = pathlib.Path(__file__).resolve().parents[1]
TMP = pathlib.Path(tempfile.mkdtemp(prefix="cloud-expense-phase10e-bench-"))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
DB_PATH = TMP / "phase10e-benchmark.db"
REAL_DB = ROOT / "expenses.db"
real_db_hash_before = (
    hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
)

os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"
os.environ["SECRET_KEY"] = "phase10e-benchmark-secret-" + "b" * 20
os.environ["APP_ENV"] = "development"
os.environ["DB_AUTO_CREATE"] = "false"
os.environ["SEED_DEMO_DATA"] = "false"
os.environ["AI_ENABLED"] = "false"
os.environ["AI_PROVIDER"] = "rules"
os.environ["AI_CLOUD_ENABLED"] = "false"
os.environ["AI_CLOUD_FALLBACK"] = "false"
os.environ["AI_CLOUD_OPT_IN"] = "false"
for _key in (
    "RENDER",
    "AI_MODEL",
    "OLLAMA_BASE_URL",
    "AI_CLOUD_API_KEY",
    "AI_CLOUD_BASE_URL",
    "AI_CLOUD_MODEL",
):
    os.environ.pop(_key, None)

sys.path.insert(0, str(ROOT))

from types import SimpleNamespace  # noqa: E402
from app import create_app  # noqa: E402
import app.routes.core as core_module  # noqa: E402
from app.extensions import db as _ext_db  # noqa: E402
from app.models import PasswordResetToken as _PRT  # noqa: E402
_flask_app = create_app()
app_module = SimpleNamespace(
    app=_flask_app,
    db=_ext_db,
    build_dashboard_data=core_module.build_dashboard_data,
    PasswordResetToken=_PRT,
)
from sqlalchemy import event  # noqa: E402

from app.utils.database import db  # noqa: E402
from app.models import (  # noqa: E402
    AIConversation,
    AIMessage,
    Debt,
    Expense,
    Income,
    Reminder,
    SavingsGoal,
    SavingsTransaction,
    User,
)

app = app_module.app
app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
client = app.test_client()

TODAY = date.today()
CATEGORY_CYCLE = ["Food", "Travel", "Bills", "Shopping", "Entertainment", "Others"]


def create_user(name, email, password="Password123"):
    user = User(
        full_name=name,
        email=email,
        email_verified=True,
        is_active=True,
        currency="INR",
        theme="light",
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user.id


def seed_dataset(user_id, count, label):
    """Insert fictional expenses spread across the trailing 18 months."""
    start = TODAY - timedelta(days=540)
    expense_rows = []
    for index in range(count):
        day = start + timedelta(days=(index * 37) % 540)
        category = CATEGORY_CYCLE[index % len(CATEGORY_CYCLE)]
        amount = round(40 + ((index * 97) % 9500) / 10.0, 2)
        expense_rows.append(
            {
                "user_id": user_id,
                "title": f"{label} item {index % 250}",
                "amount": amount,
                "category": category,
                "date": day,
                "payment_method": "UPI" if index % 3 else "Cash",
                "description": "fictional benchmark row",
                "created_at": datetime_now(),
            }
        )
    for offset in range(0, len(expense_rows), 1000):
        db.session.execute(
            Expense.__table__.insert(), expense_rows[offset : offset + 1000]
        )
    incomes = []
    for month_offset in range(18):
        month_date = TODAY.replace(day=1) - timedelta(days=month_offset * 30)
        incomes.append(
            {
                "user_id": user_id,
                "title": f"{label} salary {month_offset}",
                "amount": 50000.0,
                "category": "Salary",
                "income_date": month_date.replace(day=1),
                "income_status": "received",
                "payment_method": "Bank Transfer",
                "description": "",
                "created_at": datetime_now(),
            }
        )
    db.session.execute(Income.__table__.insert(), incomes)
    db.session.add_all(
        [
            SavingsGoal(
                user_id=user_id,
                goal_name="Emergency Fund",
                target_amount=100000.0,
                target_date=TODAY + timedelta(days=180),
                priority="high",
                status="active",
            ),
            Debt(
                user_id=user_id,
                lender_name="Benchmark Bank",
                loan_type="Personal Loan",
                original_principal=120000.0,
                opening_outstanding_balance=100000.0,
                annual_interest_rate=12.0,
                interest_method="reducing_balance",
                tenure_months=24,
                start_date=TODAY - timedelta(days=120),
                due_date=TODAY + timedelta(days=30),
                emi_amount=5500.0,
                status="active",
            ),
        ]
    )
    db.session.commit()


long_conversation_id = None


def seed_long_chat_history(user_id, conversation_count=40, messages_per=10):
    global long_conversation_id
    now = datetime_now()
    conversation_rows = []
    for c_index in range(conversation_count):
        conversation_rows.append(
            {
                "user_id": user_id,
                "title": f"Benchmark conversation {c_index:02d}",
                "created_at": now,
                "updated_at": now,
                "pinned": c_index == 0,
                "archived": False,
            }
        )
    db.session.execute(AIConversation.__table__.insert(), conversation_rows)
    db.session.commit()
    conversations = (
        AIConversation.query.filter_by(user_id=user_id)
        .order_by(AIConversation.id.asc())
        .all()
    )
    message_rows = []
    for conv in conversations:
        for m_index in range(messages_per):
            role = "user" if m_index % 2 == 0 else "assistant"
            content = (
                f"benchmark message {m_index} food spending query for conversation {conv.id}"
            )
            message_rows.append(
                {
                    "user_id": user_id,
                    "conversation_id": conv.id,
                    "role": role,
                    "content": content,
                    "created_at": now,
                }
            )
    # One extra-long conversation with 220 messages.
    long_conv = AIConversation(
        user_id=user_id,
        title="Very long benchmark chat",
        created_at=now,
        updated_at=now,
        pinned=False,
        archived=False,
    )
    db.session.add(long_conv)
    db.session.flush()
    long_conversation_id = long_conv.id
    for m_index in range(220):
        role = "user" if m_index % 2 == 0 else "assistant"
        message_rows.append(
            {
                "user_id": user_id,
                "conversation_id": long_conv.id,
                "role": role,
                "content": f"long history message {m_index} budget review",
                "created_at": now,
            }
        )
    for offset in range(0, len(message_rows), 1000):
        db.session.execute(
            AIMessage.__table__.insert(), message_rows[offset : offset + 1000]
        )
    db.session.commit()


def datetime_now():
    from datetime import datetime

    return datetime.utcnow()


query_counter = {"count": 0}


def count_query(*_args, **_kwargs):
    query_counter["count"] += 1


def timed_call(label, fn, results):
    start = time.perf_counter()
    response = fn()
    elapsed_ms = (time.perf_counter() - start) * 1000.0
    status = getattr(response, "status_code", 200)
    results.append({"label": label, "status": status, "ms": round(elapsed_ms, 2)})
    return response, elapsed_ms


def sse_summary(text):
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        name = "message"
        data_lines = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            try:
                events.append((name, json.loads("\n".join(data_lines))))
            except ValueError:
                pass
    return events


def login(email, password="Password123"):
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )


def logout():
    return client.post("/logout", follow_redirects=True)


def main():
    with app.app_context():
        db.create_all()
        datasets = [
            ("u1000@example.com", "Bench One Thousand", 1000, "OneK"),
            ("u5000@example.com", "Bench Five Thousand", 5000, "FiveK"),
            ("u10000@example.com", "Bench Ten Thousand", 10000, "TenK"),
            ("uother@example.com", "Bench Other", 1200, "Other"),
        ]
        user_ids = {}
        for email, name, count, label in datasets:
            user_id = create_user(name, email)
            user_ids[email] = user_id
            seed_dataset(user_id, count, label)
            print(f"Seeded {count} expenses for {email}")

        long_user_id = user_ids["u10000@example.com"]
        seed_long_chat_history(long_user_id)
        conversation_total = AIConversation.query.filter_by(
            user_id=long_user_id
        ).count()
        message_total = AIMessage.query.filter_by(user_id=long_user_id).count()
        print(
            f"Seeded {conversation_total} conversations and {message_total} messages"
        )

    # Query counting listener for dashboard.
    with app.app_context():
        engine = db.engine
    event.listen(engine, "before_cursor_execute", count_query)
    report = {}
    all_results = []
    for email, _, count, _label in [
        ("u1000@example.com", "", 1000, ""),
        ("u5000@example.com", "", 5000, ""),
        ("u10000@example.com", "", 10000, ""),
    ]:
        logout()
        login(email)
        results = []

        query_counter["count"] = 0
        resp, dash_ms = timed_call(
            "dashboard", lambda: client.get("/dashboard"), results
        )
        dashboard_queries = query_counter["count"]

        timed_call(
            "dashboard_warm", lambda: client.get("/dashboard"), results
        )
        timed_call("expenses_list", lambda: client.get("/expenses"), results)
        timed_call(
            "insights_overview",
            lambda: client.get(
                "/astra/insights/api/overview?preset=last_6_months&refresh=1"
            ),
            results,
        )
        timed_call(
            "astra_status", lambda: client.get("/astra/api/status"), results
        )
        timed_call(
            "quick_commands", lambda: client.get("/astra/api/commands"), results
        )

        # Deterministic financial query through the real SSE chat endpoint.
        query_resp, query_ms = timed_call(
            "financial_query_sse",
            lambda: client.post(
                "/astra/api/chat",
                json={
                    "content": "How much did I spend this month?",
                    "language": "en",
                },
            ),
            results,
        )
        query_events = sse_summary(query_resp.get_data(as_text=True))

        # Preview-only write request must not persist an expense.
        with app.app_context():
            expense_count_before = Expense.query.filter_by(
                user_id=user_ids[email]
            ).count()
        preview_resp, preview_ms = timed_call(
            "preview_sse",
            lambda: client.post(
                "/astra/api/chat",
                json={
                    "content": "Add an expense: 250 Food lunch",
                    "language": "en",
                },
            ),
            results,
        )
        preview_events = sse_summary(preview_resp.get_data(as_text=True))
        with app.app_context():
            expense_count_after = Expense.query.filter_by(
                user_id=user_ids[email]
            ).count()

        # Long chat history list + search.
        if email == "u10000@example.com":
            conv_resp, conv_ms = timed_call(
                "conversation_list_long_history",
                lambda: client.get("/astra/api/conversations?limit=100"),
                results,
            )
            conv_json = conv_resp.get_json()
            timed_call(
                "conversation_search",
                lambda: client.get(
                    "/astra/api/conversations?q=budget&archived=false"
                ),
                results,
            )
            long_conv_resp, long_conv_ms = timed_call(
                "long_conversation_load_220_messages",
                lambda: client.get(
                    f"/astra/api/conversations/{long_conversation_id}"
                ),
                results,
            )
            report["long_history"] = {
                "conversation_count": len(conv_json.get("conversations", [])),
                "conversation_list_ms": round(conv_ms, 2),
                "long_conversation_messages": len(
                    long_conv_resp.get_json()["conversation"].get("messages", [])
                ),
                "long_conversation_load_ms": round(long_conv_ms, 2),
            }

        values = {item["label"]: item["ms"] for item in results}
        report[str(count)] = {
            "dashboard_ms": round(dash_ms, 2),
            "dashboard_queries": dashboard_queries,
            "dashboard_status": resp.status_code,
            "financial_query_ms": round(query_ms, 2),
            "financial_query_events": [name for name, _ in query_events],
            "preview_ms": round(preview_ms, 2),
            "preview_events": [name for name, _ in preview_events],
            "preview_did_not_write": expense_count_before == expense_count_after,
            "results": results,
        }
        all_results.extend(
            [{"dataset": count, **item} for item in results]
        )
        logout()

    event.remove(engine, "before_cursor_execute", count_query)

    report["targets"] = {
        "financial_queries_under_500ms": all(
            item["ms"] < 500
            for item in all_results
            if item["label"] in {"financial_query_sse", "preview_sse"}
        ),
        "dashboard_under_1000ms": all(
            item["ms"] < 1000
            for item in all_results
            if item["label"].startswith("dashboard")
        ),
    }
    report["expenses_db_unchanged"] = real_db_hash_before == (
        hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
    )

    print(json.dumps(report, indent=2, ensure_ascii=False))
    output_path = pathlib.Path("/tmp/opencode/phase10e_benchmark_results.json")
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, indent=2))
    if not report["expenses_db_unchanged"]:
        raise SystemExit("ERROR: expenses.db changed")
    if not all(report["targets"].values()):
        raise SystemExit("ERROR: one or more performance targets were missed")


if __name__ == "__main__":
    main()
