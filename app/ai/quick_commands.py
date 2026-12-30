"""Phase 10E slash command definitions for ASTRA.

Quick commands are deterministic convenience wrappers over existing services.
Write commands never mutate data directly: they expand to a normal chat
prompt so the existing transaction preview and explicit confirmation flow is
always required.
"""

from dataclasses import dataclass, asdict
from typing import Dict, List, Optional

MAX_COMMAND_INPUT = 500


@dataclass(frozen=True)
class QuickCommand:
    command: str
    label: str
    description: str
    usage: str
    category: str
    requires_confirmation: bool = False
    prompt_template: str = ""
    link: str = ""
    reply_en: str = ""
    reply_ta: str = ""
    reply_tanglish: str = ""


QUICK_COMMANDS: tuple[QuickCommand, ...] = (
    QuickCommand(
        command="/expense",
        label="Add expense",
        description="Prepare an expense entry for preview and confirmation.",
        usage="/expense 250 Food lunch",
        category="write",
        requires_confirmation=True,
        prompt_template="Add an expense: {args}",
    ),
    QuickCommand(
        command="/income",
        label="Add income",
        description="Prepare an income entry for preview and confirmation.",
        usage="/income 45000 Salary monthly salary",
        category="write",
        requires_confirmation=True,
        prompt_template="Add income: {args}",
    ),
    QuickCommand(
        command="/budget",
        label="Budget status",
        description="Check this month's budget usage and remaining amounts.",
        usage="/budget [category]",
        category="read",
        prompt_template="Check my budget {args}",
    ),
    QuickCommand(
        command="/savings",
        label="Savings status",
        description="Show savings goals, contributions and emergency fund status.",
        usage="/savings",
        category="read",
        prompt_template="Show my savings status {args}",
    ),
    QuickCommand(
        command="/debt",
        label="Debt status",
        description="Show outstanding debts and repayment progress.",
        usage="/debt",
        category="read",
        prompt_template="Show my outstanding debts {args}",
    ),
    QuickCommand(
        command="/emi",
        label="Upcoming EMI",
        description="Show upcoming EMI dates and amounts.",
        usage="/emi",
        category="read",
        prompt_template="Show upcoming EMI {args}",
    ),
    QuickCommand(
        command="/forecast",
        label="Spending forecast",
        description="Forecast next month's spending from your history.",
        usage="/forecast",
        category="read",
        prompt_template="Forecast my next month spending {args}",
    ),
    QuickCommand(
        command="/health",
        label="Financial health",
        description="Calculate your deterministic financial health score.",
        usage="/health",
        category="read",
        prompt_template="Check my financial health {args}",
    ),
    QuickCommand(
        command="/insights",
        label="Open insights",
        description="Open the Finvora Insights dashboard.",
        usage="/insights",
        category="navigation",
        link="/astra/insights",
        reply_en="Open the Finvora Insights dashboard to view trends, alerts and summaries.",
        reply_ta="போக்குகள், எச்சரிக்கைகள் மற்றும் சுருக்கங்களைப் பார்க்க Finvora Insights டாஷ்போர்டைத் திறக்கவும்.",
        reply_tanglish="Trends, alerts and summaries paakka Finvora Insights dashboard open pannunga.",
    ),
    QuickCommand(
        command="/report",
        label="Monthly report",
        description="Generate a monthly financial summary report.",
        usage="/report [this month|last month]",
        category="read",
        prompt_template="Show monthly summary {args}",
        link="/reports",
    ),
    QuickCommand(
        command="/history",
        label="Recent transactions",
        description="List your most recent transactions.",
        usage="/history [count]",
        category="read",
        prompt_template="Show my last {count} transactions",
    ),
    QuickCommand(
        command="/help",
        label="Command help",
        description="List available slash commands and usage.",
        usage="/help",
        category="help",
        reply_en="Use /expense, /income, /budget, /savings, /debt, /emi, /forecast, /health, /insights, /report, /history or /help. Write commands always ask for preview and confirmation.",
        reply_ta="/expense, /income, /budget, /savings, /debt, /emi, /forecast, /health, /insights, /report, /history அல்லது /help பயன்படுத்தவும். எழுதும் கட்டளைகள் எப்போதும் முன்னோட்டம் மற்றும் உறுதிப்படுத்தல் கேட்கும்.",
        reply_tanglish="/expense, /income, /budget, /savings, /debt, /emi, /forecast, /health, /insights, /report, /history illa /help use pannunga. Write commands always preview and confirmation kekkum.",
    ),
)

COMMANDS_BY_NAME: Dict[str, QuickCommand] = {
    item.command: item for item in QUICK_COMMANDS
}


def commands_payload() -> List[dict]:
    return [asdict(item) for item in QUICK_COMMANDS]


def _localized_reply(command: QuickCommand, language: str) -> str:
    key = language if language in {"en", "ta", "tanglish"} else "en"
    return getattr(command, f"reply_{key}") or command.reply_en


def resolve_quick_command(
    text: str, language: str = "en"
) -> Optional[Dict[str, object]]:
    """Resolve a slash command string without touching the database.

    Returns None when the text is not a recognized slash command (or contains
    unexpected unsafe control characters). Unknown slash commands return a
    handled help hint so the model is never sent raw shell-like commands.
    """

    if not isinstance(text, str):
        return None
    stripped = text.strip()
    if not stripped.startswith("/"):
        return None
    if any(ord(ch) < 32 and ch not in "\t\n\r" for ch in stripped):
        return None
    parts = stripped.split(None, 1)
    raw_name = parts[0].lower()
    if len(raw_name) > 32 or not all(
        ch.isalnum() or ch in "/_-" for ch in raw_name
    ):
        return {
            "command": raw_name[:32],
            "recognized": False,
            "handled": True,
            "reply": _localized_reply(COMMANDS_BY_NAME["/help"], language),
            "suggestions": commands_payload(),
        }
    args = (parts[1].strip() if len(parts) > 1 else "")[:MAX_COMMAND_INPUT]
    command = COMMANDS_BY_NAME.get(raw_name)
    if command is None:
        return {
            "command": raw_name,
            "recognized": False,
            "handled": True,
            "reply": _localized_reply(COMMANDS_BY_NAME["/help"], language),
            "suggestions": commands_payload(),
        }
    payload: Dict[str, object] = {
        "command": command.command,
        "recognized": True,
        "requires_confirmation": command.requires_confirmation,
        "category": command.category,
        "link": command.link,
    }
    if command.command == "/help":
        payload.update(
            {
                "handled": True,
                "reply": _localized_reply(command, language),
                "suggestions": commands_payload(),
            }
        )
        return payload
    if command.command == "/history":
        count = 10
        if args:
            token = args.split()[0]
            if token.isdigit():
                count = max(1, min(int(token), 50))
            else:
                count = 10
        payload.update(
            {
                "handled": False,
                "prompt": command.prompt_template.format(count=count),
            }
        )
        return payload
    if command.command == "/insights":
        payload.update(
            {
                "handled": True,
                "reply": _localized_reply(command, language),
            }
        )
        return payload
    prompt_args = (" " + args) if args else ""
    payload.update(
        {
            "handled": False,
            "prompt": command.prompt_template.format(args=prompt_args).strip(),
        }
    )
    return payload
