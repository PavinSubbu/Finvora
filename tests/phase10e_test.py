"""Phase 10E tests: ASTRA optimization, memory, multilingual, voice, security.

All tests are deterministic and use an isolated temporary SQLite database.
No cloud AI, production database, .env values or expenses.db are touched.

Run from repository root:
    .venv/bin/python tests/phase10e_test.py
"""

import atexit
import hashlib
import io
import json
import os
import pathlib
import re
import shutil
import sys
import tempfile
import time
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

ROOT = pathlib.Path(__file__).resolve().parents[1]
TMP = pathlib.Path(tempfile.mkdtemp(prefix="cloud-expense-phase10e-"))
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
DB_PATH = TMP / "phase10e-test.db"
REAL_DB = ROOT / "expenses.db"
real_db_hash_before = (
    hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None
)

os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"
os.environ["SECRET_KEY"] = "phase10e-test-secret-key-" + "e" * 20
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
    "RENDER_SERVICE_ID",
    "RENDER_EXTERNAL_URL",
    "APP_USERNAME",
    "APP_PASSWORD",
    "AI_MODEL",
    "OLLAMA_BASE_URL",
    "AI_CLOUD_API_KEY",
    "AI_CLOUD_BASE_URL",
    "AI_CLOUD_MODEL",
    "ASTRA_SYSTEM_PROMPT",
    "AI_THINK",
    "AI_KEEP_ALIVE",
    "AI_NUM_THREADS",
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
import app.routes.astra as astra_routes  # noqa: E402
from flask_login import login_user  # noqa: E402
from flask_migrate import downgrade, upgrade  # noqa: E402
from sqlalchemy import inspect  # noqa: E402

from app.ai.config import AIConfig  # noqa: E402
from app.ai.financial_context import (  # noqa: E402
    answer_for_intent,
    cash_flow_data,
    expense_summary,
    format_inr,
    income_summary,
)
from app.ai.forecast_service import _project_reminder_dates  # noqa: E402
from app.ai.intent_router import (  # noqa: E402
    GET_EXPENSE_SUMMARY,
    GET_INCOME_SUMMARY,
    classify_intent,
)
from app.ai.language_parser import (  # noqa: E402
    date_range_for_preset,
    detect_date_preset,
)
from app.ai.quick_commands import QUICK_COMMANDS, resolve_quick_command  # noqa: E402
from app.ai.recovery import (  # noqa: E402
    probe_with_backoff,
    record_recovery_state,
    reset_recovery_state,
)
from app.ai.transaction_parser import parse_transactions  # noqa: E402
import app.ai.voice as voice_module  # noqa: E402
from app.ai.voice import (  # noqa: E402
    MAX_AUDIO_BYTES,
    synthesize_text,
    transcribe_audio,
    voice_status,
)
from app.utils.database import db  # noqa: E402
from app.models import (  # noqa: E402
    AIConversation,
    AIMessage,
    AIUserMemory,
    AIUserPreference,
    Budget,
    Expense,
    Income,
    RateLimit,
    User,
    utcnow,
)
from app.services.planning import iter_recurring_dates  # noqa: E402

app = app_module.app
app.config.update(TESTING=True)
app.config["WTF_CSRF_ENABLED"] = False
app.config["MAIL_BACKEND"] = "test"
app.config["MAIL_OUTBOX"] = []
client = app.test_client()

passed = 0


def check(condition, message):
    global passed
    if not condition:
        print(f"FAIL - {message}")
        raise SystemExit(1)
    passed += 1
    print(f"PASS - {message}")


def create_user(name, email, password="Password123"):
    with app.app_context():
        existing = User.query.filter_by(email=email).first()
        if existing is not None:
            return existing.id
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


def login(email, password="Password123"):
    return client.post(
        "/login",
        data={"email": email, "password": password},
        follow_redirects=True,
    )


def logout():
    return client.post("/logout", follow_redirects=True)


def reset_rate_limits():
    with app.app_context():
        RateLimit.query.filter(
            RateLimit.scope.in_(("astra_chat", "astra_action"))
        ).delete(synchronize_session=False)
        db.session.commit()


def parse_sse(text):
    events = []
    for block in text.replace("\r\n", "\n").split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_lines = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if not data_lines:
            continue
        try:
            events.append((event_name, json.loads("\n".join(data_lines))))
        except ValueError:
            continue
    return events


def chat(content, conversation_id=None, language="en", **extra):
    payload = {"content": content, "language": language, **extra}
    if conversation_id is not None:
        payload["conversation_id"] = conversation_id
    response = client.post("/astra/api/chat", json=payload)
    events = parse_sse(response.get_data(as_text=True))
    return response, events


def event_data(events, name):
    for event_name, data in events:
        if event_name == name:
            return data
    return None


def token_text(events):
    return "".join(
        data.get("text", "") for name, data in events if name == "token"
    )


class FakeOllama:
    name = "ollama"

    def __init__(self, online=True):
        self.online = online

    def check_health(self):
        if self.online:
            return {
                "provider": "ollama",
                "model": "fake-phase10e",
                "ok": True,
                "server_reachable": True,
                "model_available": True,
                "status_code": "local_online",
                "label": "Local AI Online",
            }
        return {
            "provider": "ollama",
            "model": "fake-phase10e",
            "ok": False,
            "server_reachable": False,
            "model_available": False,
            "status_code": "local_offline",
            "label": "Local AI Offline",
        }


def main():
    print("== Phase 10E migration verification ==")
    with app.app_context():
        upgrade(directory=str(ROOT / "migrations"))
        inspector = inspect(db.engine)
        tables = set(inspector.get_table_names())
        check("ai_user_memories" in tables, "migration creates ai_user_memories table")
        conversation_columns = {
            col["name"] for col in inspector.get_columns("ai_conversations")
        }
        check(
            {"pinned", "archived"}.issubset(conversation_columns),
            "migration adds conversation pinned/archived columns",
        )
        preference_columns = {
            col["name"] for col in inspector.get_columns("ai_user_preferences")
        }
        check(
            {"concise_responses", "memory_enabled", "display_currency"}.issubset(
                preference_columns
            ),
            "migration adds preference columns",
        )
        index_names = {
            index["name"] for index in inspector.get_indexes("ai_conversations")
        }
        check(
            "ix_ai_conversations_user_archived_pinned" in index_names,
            "migration adds conversation archive/pin index",
        )
        memory_indexes = {
            index["name"] for index in inspector.get_indexes("ai_user_memories")
        }
        check(
            "ix_ai_user_memories_user_updated" in memory_indexes,
            "migration adds memory lookup index",
        )
        downgrade(directory=str(ROOT / "migrations"), revision="0006_phase10d_intelligence")
        inspector = inspect(db.engine)
        check(
            "ai_user_memories" not in set(inspector.get_table_names()),
            "downgrade removes ai_user_memories table",
        )
        remaining_pref = {
            col["name"] for col in inspector.get_columns("ai_user_preferences")
        }
        check(
            not {"concise_responses", "memory_enabled", "display_currency"}.intersection(
                remaining_pref
            ),
            "downgrade removes Phase 10E preference columns",
        )
        remaining_conv = {
            col["name"] for col in inspector.get_columns("ai_conversations")
        }
        check(
            not {"pinned", "archived"}.intersection(remaining_conv),
            "downgrade removes Phase 10E conversation columns",
        )
        upgrade(directory=str(ROOT / "migrations"))
        inspector = inspect(db.engine)
        check(
            "ai_user_memories" in set(inspector.get_table_names()),
            "re-upgrade restores ai_user_memories table",
        )
        check(
            "pinned"
            in {col["name"] for col in inspector.get_columns("ai_conversations")},
            "re-upgrade restores conversation columns",
        )

    alice_id = create_user("Alice Phase10E", "alice10e@example.com")
    bob_id = create_user("Bob Phase10E", "bob10e@example.com")

    print("== Authentication, security headers and anonymous access ==")
    anonymous_paths = [
        ("GET", "/astra"),
        ("GET", "/astra/api/status"),
        ("POST", "/astra/api/status/refresh"),
        ("GET", "/astra/api/commands"),
        ("POST", "/astra/api/commands/resolve"),
        ("GET", "/astra/api/conversations"),
        ("POST", "/astra/api/conversations"),
        ("GET", "/astra/api/conversations/1/export"),
        ("PATCH", "/astra/api/conversations/1"),
        ("DELETE", "/astra/api/conversations/1"),
        ("DELETE", "/astra/api/conversations/1/messages/1"),
        ("GET", "/astra/api/preferences"),
        ("PATCH", "/astra/api/preferences"),
        ("DELETE", "/astra/api/preferences"),
        ("GET", "/astra/api/memory"),
        ("POST", "/astra/api/memory"),
        ("DELETE", "/astra/api/memory/1"),
        ("DELETE", "/astra/api/memory"),
        ("GET", "/astra/api/voice/status"),
        ("POST", "/astra/api/voice/transcribe"),
        ("POST", "/astra/api/voice/synthesize"),
        ("POST", "/astra/api/chat"),
    ]
    for method, path in anonymous_paths:
        response = client.open(path, method=method)
        check(
            response.status_code in {301, 302}
            and "/login" in response.headers.get("Location", ""),
            f"anonymous {method} {path} redirects to login",
        )

    check(login("alice10e@example.com").status_code == 200, "Alice signs in")
    reset_rate_limits()
    page_response = client.get("/astra")
    page_html = page_response.get_data(as_text=True)
    check(page_response.status_code == 200, "/astra renders for Alice")
    check(
        page_response.headers.get("Permissions-Policy")
        == "camera=(), microphone=(self), geolocation=()",
        "Permissions-Policy allows same-origin microphone only",
    )
    check(page_response.headers.get("X-Frame-Options") == "SAMEORIGIN", "X-Frame-Options header set")
    check(page_response.headers.get("X-Content-Type-Options") == "nosniff", "nosniff header set")
    check(page_response.headers.get("Cache-Control") == "no-store", "ASTRA HTML not cached")
    for marker in (
        'id="astraMemoryBtn"',
        'id="astraHistoryPanel"',
        'id="astraSearchInput"',
        'id="astraVoiceBtn"',
        'id="astraCommandMenu"',
        "status_label",
    ):
        check(marker in page_html, f"Phase 10E UI marker renders: {marker}")
    astra_js = (ROOT / "app" / "static" / "js" / "astra.js").read_text(encoding="utf-8")
    astra_css = (ROOT / "app" / "static" / "css" / "astra.css").read_text(encoding="utf-8")
    check(
        "AbortController" in astra_js and "scrollHeight" in astra_js,
        "ASTRA client has streaming cancel and scroll-to-bottom support",
    )
    check(
        "innerHTML" not in astra_js and "insertAdjacentHTML" not in astra_js,
        "ASTRA client avoids raw HTML injection",
    )
    check(
        "MiniSearch" not in astra_js and 'id="astraSearchInput"' in page_html,
        "history search UI is present",
    )
    check(
        "prefers-reduced-motion" in astra_css and ".astra-voice-bar" in astra_css,
        "reduced-motion and voice animation CSS exist",
    )

    print("== Quick commands ==")
    commands_response = client.get("/astra/api/commands")
    commands_json = commands_response.get_json()
    names = [item["command"] for item in commands_json["commands"]]
    expected_commands = [
        "/expense",
        "/income",
        "/budget",
        "/savings",
        "/debt",
        "/emi",
        "/forecast",
        "/health",
        "/insights",
        "/report",
        "/history",
        "/help",
    ]
    check(commands_response.status_code == 200, "commands API succeeds")
    check(names == expected_commands, "all 12 required quick commands returned")
    check(
        len(QUICK_COMMANDS) == 12
        and all(item["usage"] and item["description"] for item in commands_json["commands"]),
        "quick command metadata is complete",
    )
    expense_cmd = next(item for item in commands_json["commands"] if item["command"] == "/expense")
    check(
        expense_cmd["requires_confirmation"] is True and expense_cmd["category"] == "write",
        "expense quick command requires confirmation",
    )
    resolved = client.post(
        "/astra/api/commands/resolve", json={"text": "/expense 250 Food lunch"}
    ).get_json()["result"]
    check(
        resolved["recognized"] is True
        and resolved["requires_confirmation"] is True
        and "250 Food lunch" in resolved["prompt"],
        "expense command expands into preview prompt",
    )
    help_resolved = resolve_quick_command("/help", "ta")
    check(
        help_resolved["handled"] is True
        and "உறுதிப்படுத்தல்" in help_resolved["reply"],
        "help command localized in Tamil",
    )
    unknown_resolved = resolve_quick_command("/sudo rm -rf", "en")
    check(
        unknown_resolved["recognized"] is False and unknown_resolved["handled"] is True,
        "unknown slash command handled safely without execution",
    )
    history_resolved = resolve_quick_command("/history 7", "en")
    check(
        history_resolved["prompt"] == "Show my last 7 transactions",
        "history command count is bounded and parsed",
    )
    insights_resolved = resolve_quick_command("/insights later", "en")
    check(
        insights_resolved["handled"] is True
        and insights_resolved["link"] == "/astra/insights",
        "insights command always navigates safely even with extra args",
    )
    check(
        client.post("/astra/api/commands/resolve", json={}).status_code == 400,
        "command resolve validates payload",
    )
    check(
        client.post(
            "/astra/api/commands/resolve", json={"text": "x" * 601}
        ).status_code == 400,
        "command resolve rejects overlong input",
    )

    print("== Smart memory, preferences and explicit memory commands ==")
    memory_resp = client.post(
        "/astra/api/memory",
        json={
            "key": "diet_pref",
            "value": "prefers vegetarian meals",
            "kind": "preference",
        },
    )
    check(memory_resp.status_code == 201, "explicit memory saved")
    memory_id = memory_resp.get_json()["memory"]["id"]
    listing = client.get("/astra/api/memory").get_json()
    check(
        listing["ok"] is True
        and any(item["key"] == "diet_pref" for item in listing["memories"]),
        "memory list returns saved item",
    )
    check(
        client.post(
            "/astra/api/memory",
            json={"key": "diet_pref", "value": "prefers vegan meals"},
        ).status_code
        == 201,
        "memory update by key succeeds",
    )
    with app.app_context():
        check(
            AIUserMemory.query.filter_by(user_id=alice_id, memory_key="diet_pref").count() == 1,
            "memory update does not duplicate key",
        )
    for sensitive_value in (
        "my password is hunter2",
        "card number 4111 1111 1111 1111",
        "OTP is 123456",
        "aadhaar 1234 5678 9012",
    ):
        bad = client.post(
            "/astra/api/memory", json={"key": "unsafe_note", "value": sensitive_value}
        )
        check(bad.status_code == 400, f"sensitive memory rejected: {sensitive_value[:18]}")
    check(
        client.post(
            "/astra/api/memory", json={"key": "password", "value": "normal text"}
        ).status_code
        == 400,
        "sensitive memory key rejected",
    )
    check(
        client.post(
            "/astra/api/memory", json={"key": "bad key!", "value": "ok"}
        ).status_code
        == 400,
        "invalid memory key rejected",
    )
    check(
        client.post(
            "/astra/api/memory", json={"key": "long_note", "value": "x" * 501}
        ).status_code
        == 400,
        "overlong memory value rejected",
    )

    # Memory commands in chat are deterministic and never store secrets.
    with app.app_context():
        expenses_before = Expense.query.filter_by(user_id=alice_id).count()
    response, events = chat("Remember that I like short answers")
    done = event_data(events, "done")
    check(response.status_code == 200 and done and done.get("deterministic") is True, "remember command handled deterministically")
    check("Saved that to your Finvora AI memory" in token_text(events), "remember command confirms save")
    response, events = chat("Remember my password is hunter2")
    check("won't store passwords" in token_text(events), "chat memory rejects sensitive content")
    response, events = chat("Please call me Alice E")
    check("Alice E" in token_text(events), "display name preference command works")
    response, events = chat("Be concise")
    check("concise" in token_text(events).lower(), "concise preference command works")
    response, events = chat("Respond in Tamil")
    check("Tamil" in token_text(events), "language preference command works")
    prefs = client.get("/astra/api/preferences").get_json()["preferences"]
    check(
        prefs["display_name"] == "Alice E"
        and prefs["concise_responses"] is True
        and prefs["language"] == "ta",
        "chat preference commands persist",
    )
    with app.app_context():
        check(
            Expense.query.filter_by(user_id=alice_id).count() == expenses_before,
            "memory commands never create financial records",
        )

    pref_patch = client.patch(
        "/astra/api/preferences",
        json={
            "language": "en",
            "display_name": "Alice E",
            "history_retention_days": 60,
            "concise_responses": True,
            "memory_enabled": True,
            "display_currency": "USD",
        },
    )
    check(pref_patch.status_code == 200, "preferences PATCH succeeds")
    saved_prefs = pref_patch.get_json()["preferences"]
    check(
        saved_prefs["display_currency"] == "USD"
        and saved_prefs["concise_responses"] is True
        and saved_prefs["history_retention_days"] == 60,
        "Phase 10E preference fields persist",
    )
    invalid_pref = client.patch(
        "/astra/api/preferences", json={"display_currency": "XYZ"}
    )
    check(
        invalid_pref.status_code == 400
        and "display_currency" in invalid_pref.get_json().get("fields", {}),
        "invalid display currency rejected",
    )
    check(
        client.patch(
            "/astra/api/preferences", json={"memory_enabled": "yes"}
        ).status_code
        == 400,
        "non-boolean memory_enabled rejected",
    )

    disabled_resp = client.patch(
        "/astra/api/preferences", json={"memory_enabled": False}
    )
    check(disabled_resp.status_code == 200, "memory can be disabled")
    blocked_memory = client.post(
        "/astra/api/memory", json={"key": "blocked_note", "value": "should not save"}
    )
    check(blocked_memory.status_code == 409, "saving memory while disabled is blocked")
    response, events = chat("Remember that my favourite color is blue")
    check("Memory is turned off" in token_text(events), "remember command respects disabled memory")
    client.patch("/astra/api/preferences", json={"memory_enabled": True})

    response, events = chat("Forget everything")
    check("Cleared" in token_text(events), "clear memory command works")
    check(
        client.get("/astra/api/memory").get_json()["memories"] == [],
        "memory list empty after clear command",
    )
    # Recreate a memory then test reset preferences including memories.
    client.post(
        "/astra/api/memory",
        json={"key": "reset_note", "value": "will be reset", "kind": "note"},
    )
    reset_resp = client.delete("/astra/api/preferences?include_memories=true")
    reset_json = reset_resp.get_json()
    check(
        reset_resp.status_code == 200
        and reset_json["deleted_memories"] >= 1
        and reset_json["preferences"]["display_currency"] == "INR"
        and reset_json["preferences"]["display_name"] == ""
        and reset_json["preferences"]["language"] == "auto",
        "preferences reset restores defaults and clears memories on request",
    )

    # Cross-user isolation for memory and preferences.
    memory_alice = client.post(
        "/astra/api/memory",
        json={"key": "alice_private", "value": "private note"},
    ).get_json()["memory"]
    logout()
    check(login("bob10e@example.com").status_code == 200, "Bob signs in")
    reset_rate_limits()
    check(client.get("/astra/api/memory").get_json()["memories"] == [], "Bob cannot see Alice memories")
    check(
        client.delete(f"/astra/api/memory/{memory_alice['id']}").status_code == 404,
        "Bob cannot delete Alice memory",
    )
    bob_prefs = client.get("/astra/api/preferences").get_json()["preferences"]
    check(
        bob_prefs["display_name"] == "" and bob_prefs["language"] == "auto",
        "Bob preferences independent from Alice",
    )
    response, events = chat("Remember that I like tea")
    check(response.status_code == 200, "Bob can save his own memory")
    with app.app_context():
        check(
            AIUserMemory.query.filter_by(user_id=alice_id).count() == 1
            and AIUserMemory.query.filter_by(user_id=bob_id).count() == 1,
            "memories stored per user",
        )
    logout()
    check(login("alice10e@example.com").status_code == 200, "Alice signs back in")
    reset_rate_limits()

    print("== Conversations: search, pin, archive, export and message delete ==")
    response, events = chat("/help")
    check(response.status_code == 200, "/help chat stream returns 200")
    done = event_data(events, "done")
    check(
        done and done.get("deterministic") is True and done.get("saved") is True,
        "/help answer deterministic and saved",
    )
    check("/expense" in token_text(events), "/help lists quick commands")
    help_conversation_id = done["conversation_id"]
    with app.app_context():
        conv = db.session.get(AIConversation, help_conversation_id)
        check(conv is not None and conv.user_id == alice_id, "chat conversation owned by Alice")

    response, events = chat("/expense 250 Food lunch")
    done = event_data(events, "done")
    card = event_data(events, "card")
    check(response.status_code == 200 and done and done.get("deterministic") is True, "expense quick command handled deterministically")
    check(card is not None, "expense quick command emits preview card")
    preview_data = card["card"].get("preview") if isinstance(card["card"], dict) else None
    check(
        isinstance(preview_data, dict) and preview_data.get("items"),
        "expense quick command returns structured preview",
    )
    with app.app_context():
        check(
            Expense.query.filter_by(user_id=alice_id).count() == 0,
            "expense quick command never writes before confirmation",
        )
    expense_conversation_id = done["conversation_id"]

    rename_resp = client.patch(
        f"/astra/api/conversations/{help_conversation_id}",
        json={"title": "Trip planning", "pinned": True, "archived": False},
    )
    check(
        rename_resp.status_code == 200
        and rename_resp.get_json()["conversation"]["title"] == "Trip planning"
        and rename_resp.get_json()["conversation"]["pinned"] is True,
        "conversation rename and pin work",
    )
    check(
        client.patch(
            f"/astra/api/conversations/{help_conversation_id}",
            json={"archived": True},
        ).status_code
        == 200,
        "conversation archive works",
    )
    active_list = client.get("/astra/api/conversations?archived=false").get_json()["conversations"]
    archived_list = client.get("/astra/api/conversations?archived=true").get_json()["conversations"]
    check(
        all(item["id"] != help_conversation_id for item in active_list)
        and any(item["id"] == help_conversation_id for item in archived_list),
        "archived filter separates conversations",
    )
    search_list = client.get("/astra/api/conversations?q=Trip").get_json()["conversations"]
    check(
        any(item["id"] == help_conversation_id for item in search_list),
        "conversation search matches title",
    )
    msg_search = client.get("/astra/api/conversations?q=/expense").get_json()["conversations"]
    check(
        any(item["id"] == help_conversation_id for item in msg_search),
        "conversation search matches message content",
    )
    check(
        client.patch(
            f"/astra/api/conversations/{help_conversation_id}",
            json={"pinned": "yes"},
        ).status_code
        == 400,
        "non-boolean pin rejected",
    )
    detail = client.get(f"/astra/api/conversations/{help_conversation_id}").get_json()["conversation"]
    check(len(detail["messages"]) >= 2, "conversation detail includes messages")
    delete_message_id = detail["messages"][-1]["id"]
    del_msg = client.delete(
        f"/astra/api/conversations/{help_conversation_id}/messages/{delete_message_id}"
    )
    check(del_msg.status_code == 200, "individual message delete works")
    after_detail = client.get(f"/astra/api/conversations/{help_conversation_id}").get_json()["conversation"]
    check(
        all(item["id"] != delete_message_id for item in after_detail["messages"]),
        "deleted message removed from conversation",
    )
    export_json = client.get(f"/astra/api/conversations/{help_conversation_id}/export?format=json")
    exported = export_json.get_json()
    check(
        export_json.status_code == 200
        and export_json.mimetype == "application/json"
        and "attachment" in export_json.headers.get("Content-Disposition", "")
        and export_json.headers.get("Cache-Control") == "no-store"
        and exported["title"] == "Trip planning"
        and isinstance(exported["messages"], list),
        "conversation JSON export works",
    )
    export_md = client.get(f"/astra/api/conversations/{help_conversation_id}/export?format=md")
    check(
        export_md.status_code == 200
        and export_md.mimetype.startswith("text/markdown")
        and "# Trip planning" in export_md.get_data(as_text=True)
        and "## You" in export_md.get_data(as_text=True),
        "conversation Markdown export works",
    )
    check(
        client.get(f"/astra/api/conversations/{help_conversation_id}/export?format=xml").status_code
        == 400,
        "invalid export format rejected",
    )

    # Bob cannot read or mutate Alice's conversations.
    logout()
    check(login("bob10e@example.com").status_code == 200, "Bob signs in for ownership checks")
    reset_rate_limits()
    bob_list = client.get("/astra/api/conversations").get_json()["conversations"]
    check(
        all(item["id"] != help_conversation_id for item in bob_list),
        "Bob conversation list excludes Alice rows",
    )
    for method, path in (
        ("GET", f"/astra/api/conversations/{help_conversation_id}"),
        ("PATCH", f"/astra/api/conversations/{help_conversation_id}"),
        ("DELETE", f"/astra/api/conversations/{help_conversation_id}"),
        ("GET", f"/astra/api/conversations/{help_conversation_id}/export"),
        ("DELETE", f"/astra/api/conversations/{help_conversation_id}/messages/{delete_message_id}"),
    ):
        response = client.open(path, method=method, json={"title": "Stolen"})
        check(response.status_code == 404, f"Bob blocked from {method} Alice conversation")
    logout()
    check(login("alice10e@example.com").status_code == 200, "Alice signs back in")
    reset_rate_limits()
    delete_conv = client.delete(f"/astra/api/conversations/{help_conversation_id}")
    check(delete_conv.status_code == 200, "conversation delete works")
    check(
        client.get(f"/astra/api/conversations/{help_conversation_id}").status_code == 404,
        "deleted conversation no longer available",
    )
    clear_convs = client.delete("/astra/api/conversations")
    check(clear_convs.status_code == 200 and clear_convs.get_json()["ok"] is True, "clear all conversations works")
    check(
        client.get("/astra/api/conversations").get_json()["conversations"] == [],
        "conversation list empty after clear",
    )

    print("== Status labels, recovery and voice graceful behavior ==")
    status_resp = client.get("/astra/api/status")
    status_json = status_resp.get_json()
    rules_status = status_json["status"]
    check(status_resp.status_code == 200 and status_json["ok"] is True, "status endpoint succeeds")
    check(rules_status["provider"] == "rules", "rules provider selected when AI disabled")
    check(rules_status["status_label"] == "Offline Rules Active", "offline rules status label exposed")
    check(rules_status["label"] == "Rule-based Mode", "legacy label preserved for compatibility")
    check(rules_status["local_online"] is False, "rules mode never claims local AI online")
    check(
        set(rules_status["labels"]) == {
            "online",
            "offline_rules",
            "generating",
            "voice_listening",
            "connection_unavailable",
        }
        and rules_status["labels"]["online"] == "Ollama Online"
        and rules_status["labels"]["generating"] == "AI Generating"
        and rules_status["labels"]["voice_listening"] == "Voice Listening"
        and rules_status["labels"]["connection_unavailable"] == "Connection Unavailable",
        "all required status labels exposed",
    )
    check(
        rules_status["recovery"]["online"] is False or rules_status["provider"] != "ollama",
        "recovery online reflects Ollama reachability",
    )

    fake_online_config = AIConfig(
        enabled=True,
        provider="ollama",
        model="fake-phase10e",
        ollama_base_url="http://127.0.0.1:1",
        status_cache_seconds=30,
        health_retries=0,
        health_backoff_ms=0,
    )
    with patch.object(
        astra_routes, "load_ai_config", return_value=fake_online_config
    ), patch.object(astra_routes, "create_provider", return_value=FakeOllama(True)):
        online_status = client.get("/astra/api/status").get_json()["status"]
    check(
        online_status["status_label"] == "Ollama Online"
        and online_status["local_online"] is True
        and online_status["ok"] is True,
        "successful Ollama health probe shows Ollama Online",
    )
    fake_offline_config = AIConfig(
        enabled=True,
        provider="ollama",
        model="fake-phase10e-offline",
        ollama_base_url="http://127.0.0.1:2",
        status_cache_seconds=30,
        health_retries=0,
        health_backoff_ms=0,
    )
    with patch.object(
        astra_routes, "load_ai_config", return_value=fake_offline_config
    ), patch.object(astra_routes, "create_provider", return_value=FakeOllama(False)):
        offline_status = client.get("/astra/api/status").get_json()["status"]
    check(
        offline_status["status_label"] == "Connection Unavailable"
        and offline_status["local_online"] is False
        and offline_status["ok"] is False,
        "failed Ollama health probe never reports online",
    )
    refresh_resp = client.post("/astra/api/status/refresh")
    check(
        refresh_resp.status_code == 200 and refresh_resp.get_json()["ok"] is True,
        "status refresh endpoint succeeds",
    )

    attempts_seen = []

    def flaky_loader():
        attempts_seen.append(1)
        return {"ok": len(attempts_seen) >= 2, "label": "Local AI Online"}

    probe_result, probe_attempts = probe_with_backoff(flaky_loader, retries=2, backoff_ms=1)
    check(
        probe_result["ok"] is True and probe_attempts == 2,
        "bounded health retry recovers after transient failure",
    )

    def failing_loader():
        return {"ok": False, "label": "Connection Unavailable"}

    failure_result, failure_attempts = probe_with_backoff(failing_loader, retries=1, backoff_ms=1)
    check(
        failure_result["ok"] is False and failure_attempts == 2,
        "health retry attempts are bounded",
    )
    reset_recovery_state(fake_offline_config)
    fail_state = record_recovery_state(fake_offline_config, failure_result, failure_attempts)
    check(
        fail_state["online"] is False
        and fail_state["will_retry"] is True
        and fail_state["consecutive_failures"] == 1,
        "recovery metadata records failure and retry schedule",
    )
    ok_result, ok_attempts = probe_with_backoff(lambda: {"ok": True}, retries=1, backoff_ms=1)
    ok_state = record_recovery_state(fake_offline_config, ok_result, ok_attempts)
    check(
        ok_state["online"] is True and ok_state["consecutive_failures"] == 0,
        "recovery metadata resets failures after recovery",
    )

    voice_status_resp = client.get("/astra/api/voice/status")
    voice_payload = voice_status_resp.get_json()["voice"]
    check(
        voice_status_resp.status_code == 200
        and voice_payload["local_only"] is True
        and voice_payload["cloud_transcription"] is False
        and voice_payload["auto_download"] is False,
        "voice status is local-only with no automatic downloads",
    )
    check(
        voice_payload["max_audio_bytes"] == MAX_AUDIO_BYTES == 900 * 1024,
        "voice audio limit stays below global 1 MB request limit",
    )
    check(
        transcribe_audio(b"", "a.wav")["code"] == "invalid_audio",
        "empty audio rejected",
    )
    check(
        transcribe_audio(b"hello", "notes.txt")["code"] == "unsupported_format",
        "unsupported audio format rejected",
    )
    check(
        transcribe_audio(b"x" * (MAX_AUDIO_BYTES + 1), "big.wav")["code"]
        == "audio_too_large",
        "oversized audio rejected by helper",
    )
    check(
        synthesize_text("", "en")["code"] == "invalid_text",
        "empty TTS text rejected",
    )
    with patch.dict(
        os.environ, {"ASTRA_WHISPER_MODEL": str(TMP / "missing-model.bin")}
    ), patch.object(
        voice_module, "detect_stt_engine", return_value="faster-whisper"
    ), patch.object(voice_module, "detect_tts_engine", return_value=""):
        missing_model = transcribe_audio(b"RIFF....WAVE", "sample.wav")
        patched_status = voice_status()
    check(
        missing_model["code"] == "stt_model_missing"
        and patched_status["stt_available"] is True
        and patched_status["stt_ready"] is False
        and patched_status["auto_download"] is False,
        "installed STT without local model never downloads automatically",
    )
    with patch.dict(os.environ, {"ASTRA_WHISPER_MODEL": "https://example.com/model.bin"}):
        check(
            voice_module._local_path("ASTRA_WHISPER_MODEL") == "",
            "voice model URLs are rejected",
        )
    with patch.object(
        voice_module, "detect_tts_engine", return_value="piper"
    ), patch.object(voice_module, "_find_binary", return_value="/bin/true"), patch.dict(
        os.environ, {"ASTRA_PIPER_MODEL": str(TMP / "missing-voice.onnx")}
    ):
        tts_missing = synthesize_text("Hello", "en")
        tts_status = voice_status()
    check(
        tts_missing["code"] == "tts_not_configured"
        and tts_status["tts_ready"] is False,
        "Piper without local model degrades gracefully without download",
    )
    missing_upload = client.post("/astra/api/voice/transcribe", data={})
    check(missing_upload.status_code == 400, "voice transcribe requires audio upload")
    bad_format = client.post(
        "/astra/api/voice/transcribe",
        data={"audio": (io.BytesIO(b"not audio"), "notes.txt")},
        content_type="multipart/form-data",
    )
    check(bad_format.status_code == 400, "voice transcribe rejects unsupported format")
    oversized_upload = client.post(
        "/astra/api/voice/transcribe",
        data={
            "audio": (
                io.BytesIO(b"\x00" * (MAX_AUDIO_BYTES + 1024)),
                "large.wav",
            )
        },
        content_type="multipart/form-data",
    )
    check(oversized_upload.status_code == 413, "voice transcribe rejects over 900 KB with 413")
    if not voice_payload["stt_available"]:
        no_stt = client.post(
            "/astra/api/voice/transcribe",
            data={"audio": (io.BytesIO(b"RIFF"), "sample.wav")},
            content_type="multipart/form-data",
        )
        check(no_stt.status_code == 503, "missing local STT degrades gracefully with 503")
    if not voice_payload["tts_available"]:
        no_tts = client.post(
            "/astra/api/voice/synthesize", json={"text": "Hello", "language": "en"}
        )
        check(no_tts.status_code == 503, "missing local TTS degrades gracefully with 503")
    check(
        client.post("/astra/api/voice/synthesize", json={}).status_code == 400,
        "voice synthesize validates text",
    )

    print("== CSRF and rate limiting on Phase 10E write endpoints ==")
    app.config["WTF_CSRF_ENABLED"] = True
    try:
        csrf_page = client.get("/astra").get_data(as_text=True)
        token_match = re.search(
            r'<meta name="csrf-token" content="([^"]+)"', csrf_page
        )
        csrf_token = token_match.group(1) if token_match else ""
        check(bool(csrf_token), "ASTRA page exposes CSRF meta token")
        no_csrf = client.post(
            "/astra/api/memory",
            json={"key": "csrf_note", "value": "should be blocked"},
        )
        check(
            no_csrf.status_code == 400
            and no_csrf.get_json().get("code") == "csrf_failed",
            "memory write without CSRF token rejected",
        )
        with_csrf = client.post(
            "/astra/api/memory",
            json={"key": "csrf_note", "value": "allowed with token"},
            headers={"X-CSRFToken": csrf_token},
        )
        check(with_csrf.status_code == 201, "memory write with CSRF token succeeds")
    finally:
        app.config["WTF_CSRF_ENABLED"] = False

    reset_rate_limits()
    now = utcnow()
    with app.app_context():
        db.session.add(
            RateLimit(
                scope="astra_action",
                key=str(alice_id),
                attempts=60,
                window_started_at=now,
                updated_at=now,
            )
        )
        db.session.commit()
    limited_memory = client.post(
        "/astra/api/memory", json={"key": "limited", "value": "blocked"}
    )
    check(
        limited_memory.status_code == 429
        and limited_memory.headers.get("Retry-After") is not None,
        "action rate limit returns 429 with Retry-After",
    )
    reset_rate_limits()
    with app.app_context():
        db.session.add(
            RateLimit(
                scope="astra_chat",
                key=str(alice_id),
                attempts=30,
                window_started_at=now,
                updated_at=now,
            )
        )
        db.session.commit()
    limited_chat = client.post(
        "/astra/api/chat", json={"content": "Hello ASTRA", "language": "en"}
    )
    check(
        limited_chat.status_code == 429
        and limited_chat.headers.get("Retry-After") is not None,
        "chat rate limit returns 429 with Retry-After",
    )
    reset_rate_limits()

    print("== Financial and multilingual regression audit ==")
    today = date.today()
    month_start = date(today.year, today.month, 1)
    next_year = today.year + (1 if today.month == 12 else 0)
    next_month = 1 if today.month == 12 else today.month + 1
    next_month_start = date(next_year, next_month, 1)
    previous_month_end = month_start - timedelta(days=1)
    previous_month_day = previous_month_end.replace(day=5)
    last_week_start, last_week_end = date_range_for_preset("last_week", today=today)
    last_week_day = last_week_start + timedelta(days=1)
    two_months_ago_start = date(today.year, today.month, 1) - timedelta(days=55)
    with app.app_context():
        db.session.add_all(
            [
                Expense(
                    user_id=alice_id,
                    title="Phase10E Today Lunch",
                    amount=Decimal("250.00"),
                    category="Food",
                    date=today,
                    payment_method="UPI",
                ),
                Expense(
                    user_id=alice_id,
                    title="Phase10E Last Week Bus",
                    amount=Decimal("100.00"),
                    category="Travel",
                    date=last_week_day,
                    payment_method="Cash",
                ),
                Expense(
                    user_id=alice_id,
                    title="Phase10E Previous Month Bill",
                    amount=Decimal("300.00"),
                    category="Bills",
                    date=previous_month_day,
                    payment_method="UPI",
                ),
                Expense(
                    user_id=alice_id,
                    title="Phase10E Older Food",
                    amount=Decimal("500.00"),
                    category="Food",
                    date=two_months_ago_start,
                    payment_method="Card",
                ),
                Expense(
                    user_id=alice_id,
                    title="Phase10E Next Month Future",
                    amount=Decimal("9999.00"),
                    category="Shopping",
                    date=next_month_start,
                    payment_method="Card",
                ),
                Income(
                    user_id=alice_id,
                    title="Phase10E Last Month Salary",
                    amount=Decimal("50000.00"),
                    category="Salary",
                    income_date=previous_month_day,
                    income_status="received",
                ),
                Budget(
                    user_id=alice_id,
                    category="",
                    amount=Decimal("1000.00"),
                    year=today.year,
                    month=today.month,
                ),
            ]
        )
        db.session.commit()

    # Trailing question marks used to break relative-period detection.
    check(detect_date_preset("last week?") == "last_week", "date preset ignores trailing punctuation")
    check(
        detect_date_preset("how much did I spend last 3 months?") == "last_3_months",
        "last 3 months detected in question form",
    )
    check(
        detect_date_preset("how much did I spend last 6 months?") == "last_6_months",
        "last 6 months detected in question form",
    )
    expense_last_week = classify_intent(
        "How much did I spend last week?", language="en", today=today
    )
    check(
        expense_last_week.intent == GET_EXPENSE_SUMMARY
        and expense_last_week.details.get("date_preset") == "last_week",
        "expense summary preserves relative period for questions",
    )
    expense_last_3 = classify_intent(
        "How much did I spend last 3 months?", language="en", today=today
    )
    check(
        expense_last_3.intent == GET_EXPENSE_SUMMARY
        and expense_last_3.details.get("date_preset") == "last_3_months",
        "last 3 months expense query routed correctly",
    )
    income_last_month = classify_intent(
        "How much did I earn last month?", language="en", today=today
    )
    check(
        income_last_month.intent == GET_INCOME_SUMMARY
        and income_last_month.details.get("date_preset") == "previous_month",
        "income summary preserves previous-month preset",
    )
    with app.app_context():
        last_week_summary = expense_summary(
            alice_id, preset="last_week", today=today
        )
        check(
            Decimal(last_week_summary["total"]) == Decimal("100.00"),
            "last-week expense summary sums the correct period",
        )
        last_week_answer = answer_for_intent(
            GET_EXPENSE_SUMMARY,
            {"date_preset": "last_week"},
            alice_id,
            language="en",
            today=today,
        )
        check(
            "last week" in last_week_answer["answer"].lower()
            and "₹100.00" in last_week_answer["answer"],
            "last-week answer includes localized period and verified total",
        )
        income_answer = answer_for_intent(
            GET_INCOME_SUMMARY,
            {"date_preset": "previous_month"},
            alice_id,
            language="en",
            today=today,
        )
        check(
            "last month" in income_answer["answer"].lower()
            and "₹50,000.00" in income_answer["answer"],
            "previous-month income answer uses verified period and amount",
        )
        cash_last_week = cash_flow_data(alice_id, today=today, preset="last_week")
        check(
            cash_last_week["preset"] == "last_week"
            and Decimal(cash_last_week["expenses"]) == Decimal("100.00")
            and Decimal(cash_last_week["received_income"]) == Decimal("0.00"),
            "cash flow respects selected period preset",
        )
        current_month = expense_summary(alice_id, preset="current_month", today=today)
        expected_current_month = Decimal("250.00") + (
            Decimal("100.00")
            if (last_week_day.year, last_week_day.month) == (today.year, today.month)
            else Decimal("0.00")
        )
        check(
            Decimal(current_month["total"]) == expected_current_month,
            "current-month summary matches exact in-month rows and excludes next/previous-month expenses",
        )
        check(format_inr(Decimal("1234567.5")) == "₹12,34,567.50", "Indian currency grouping and rounding correct")

    # Parser false positive: a quantity after the amount must not create a second item.
    parsed = parse_transactions("I spent 100 on 3 items", today=today)
    check(
        len(parsed["items"]) == 1
        and Decimal(parsed["items"][0]["amount"]) == Decimal("100.00"),
        "unit quantity after amount does not create extra line item",
    )
    parsed_count = parse_transactions("I paid 150 for 3 plates", today=today)
    check(
        len(parsed_count["items"]) == 1
        and Decimal(parsed_count["items"][0]["amount"]) == Decimal("150.00"),
        "unit count after amount does not create extra amount item",
    )

    # Recurring schedules preserve the original day-of-month anchor.
    dates = list(
        iter_recurring_dates(
            date(2026, 1, 31), "monthly", through_date=date(2026, 4, 30)
        )
    )
    check(
        dates
        == [
            date(2026, 1, 31),
            date(2026, 2, 28),
            date(2026, 3, 31),
            date(2026, 4, 30),
        ],
        "monthly recurrence keeps Jan 31 month-end anchor",
    )

    class ReminderStub:
        due_date = date(2026, 1, 31)
        is_recurring = True
        frequency = "monthly"
        recurrence_end_date = None

    projected = _project_reminder_dates(
        ReminderStub(), date(2026, 2, 1), date(2026, 4, 30)
    )
    check(
        projected == [date(2026, 2, 28), date(2026, 3, 31), date(2026, 4, 30)],
        "forecast reminder projection preserves month-end anchor",
    )

    # Dashboard current-month aggregate must not include next month's records.
    with app.test_request_context("/dashboard"):
        alice = db.session.get(User, alice_id)
        login_user(alice)
        (
            summary,
            monthly_trend,
            _recent,
            _overall_budget,
            previous_month,
            charts,
        ) = core_module.build_dashboard_data()
    check(
        abs(summary["this_month"] - float(expected_current_month)) < 0.001,
        "dashboard this-month total excludes next-month expenses",
    )
    check(
        abs(charts["daily"]["totals"][-1] - 250.0) < 0.001
        if charts["daily"]["totals"]
        else False,
        "dashboard daily chart excludes next-month expenses",
    )
    check(
        abs(monthly_trend["totals"][-1] - float(expected_current_month)) < 0.001,
        "dashboard monthly trend current bucket excludes next-month expenses",
    )
    check(
        abs(previous_month["current_total"] - expected_current_month) < Decimal("0.01"),
        "dashboard previous-month comparison uses bounded current month",
    )

    # Tamil/Tanglish deterministic responses and follow-up context still work.
    response, events = chat("How much did I spend last week?", language="en")
    check(
        response.status_code == 200
        and "₹100.00" in token_text(events)
        and "last week" in token_text(events).lower(),
        "chat endpoint returns period-correct last-week expense answer",
    )
    expected_cm_inr = f"₹{expected_current_month:.2f}"
    response, events = chat("Indha maasam total selavu evlo?", language="tanglish")
    check(
        response.status_code == 200
        and "₹9999.00" not in token_text(events)
        and expected_cm_inr in token_text(events),
        "Tanglish current-month expense query returns verified total",
    )
    response, events = chat("இந்த மாதம் மொத்த செலவு எவ்வளவு?", language="ta")
    check(
        response.status_code == 200 and expected_cm_inr in token_text(events),
        "Tamil current-month expense query returns verified total",
    )

    print("== Performance targets (isolated SQLite test client) ==")
    reset_rate_limits()
    for _ in range(3):
        client.post(
            "/astra/api/chat", json={"content": "/help", "language": "en"}
        )
    dashboard_start = time.perf_counter()
    dashboard_resp = client.get("/dashboard")
    dashboard_ms = (time.perf_counter() - dashboard_start) * 1000.0
    check(dashboard_resp.status_code == 200, "dashboard page responds")
    check(dashboard_ms < 1000.0, "dashboard backend under 1s")
    query_start = time.perf_counter()
    query_resp = client.post(
        "/astra/api/chat",
        json={"content": "How much did I spend this month?", "language": "en"},
    )
    query_resp.get_data(as_text=True)
    query_resp.close()
    query_ms = (time.perf_counter() - query_start) * 1000.0
    check(query_resp.status_code == 200, "financial chat query responds")
    check(query_ms < 500.0, "financial query under 500ms")
    preview_start = time.perf_counter()
    preview_resp = client.post(
        "/astra/api/chat",
        json={"content": "/expense 199 Food snacks", "language": "en"},
    )
    preview_resp.get_data(as_text=True)
    preview_resp.close()
    preview_ms = (time.perf_counter() - preview_start) * 1000.0
    check(preview_resp.status_code == 200, "preview chat query responds")
    check(preview_ms < 500.0, "expense preview under 500ms")
    print(
        f"PERF - dashboard={dashboard_ms:.1f}ms financial_query={query_ms:.1f}ms "
        f"preview={preview_ms:.1f}ms"
    )

    print("== Workspace and migration-script safety checks ==")
    start_script = (ROOT / "scripts/start_local.sh").read_text(encoding="utf-8")
    stop_script = (ROOT / "scripts/stop_local.sh").read_text(encoding="utf-8")
    status_script = (ROOT / "scripts/local_status.sh").read_text(encoding="utf-8")
    for needle in (
        "APP_ENV",
        "production",
        "RENDER",
        "expenses.db",
        "sqlite:///",
        "flask",
        "db upgrade",
        "AI_CLOUD_ENABLED=\"false\"",
        "is_project_process",
        "PID_FILE",
    ):
        check(needle in start_script, f"start_local.sh guards/setup contain {needle}")
    check(
        "is_project_process" in stop_script and "kill" in stop_script,
        "stop_local.sh only stops this project's process",
    )
    check(
        "healthz" in status_script and "Ollama" in status_script,
        "local_status.sh reports app health and Ollama status",
    )
    check(os.access(ROOT / "scripts/start_local.sh", os.X_OK), "start_local.sh is executable")
    check(os.access(ROOT / "scripts/stop_local.sh", os.X_OK), "stop_local.sh is executable")

    check(
        real_db_hash_before
        == (hashlib.sha256(REAL_DB.read_bytes()).hexdigest() if REAL_DB.exists() else None),
        "real expenses.db was not modified",
    )
    print(f"\nSUMMARY - {passed} passed, 0 failed, 0 skipped")


if __name__ == "__main__":
    main()
