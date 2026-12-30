"""Validation helpers shared by ASTRA providers and future action routes."""

import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any, Dict, List, Optional, Tuple

from app.ai.privacy import (
    DEFAULT_MAX_INPUT_CHARS,
    redact_sensitive_text,
    sanitize_model_output,
    sanitize_user_message,
)

MAX_MONEY = Decimal("1000000000.00")
_VALID_ROLES = {"system", "user", "assistant"}


def validate_messages(
    messages: Any,
    max_chars: int = DEFAULT_MAX_INPUT_CHARS * 4,
    max_messages: int = 40,
) -> List[Dict[str, str]]:
    """Validate chat message structures and bound total context size.

    Raises ValueError for malformed input. Earlier non-system messages are
    dropped first so the system prompt and newest turns are retained.
    """

    if not isinstance(messages, list) or not messages:
        raise ValueError("messages must be a non-empty list")
    cleaned: List[Dict[str, str]] = []
    for item in messages:
        if not isinstance(item, dict):
            raise ValueError("each message must be an object")
        role = item.get("role")
        content = item.get("content")
        if role not in _VALID_ROLES:
            raise ValueError("invalid message role")
        if not isinstance(content, str) or not content.strip():
            raise ValueError("message content must be non-empty text")
        cleaned.append({"role": role, "content": sanitize_user_message(content, max_chars=max_chars)})

    if len(cleaned) > max_messages:
        system = [m for m in cleaned if m["role"] == "system"][:1]
        rest = [m for m in cleaned if m["role"] != "system"]
        cleaned = system + rest[-(max_messages - len(system)) :]

    total = sum(len(m["content"]) for m in cleaned)
    while total > max_chars and len(cleaned) > 1:
        # Drop oldest non-system message; never drop the leading system prompt.
        index = next((i for i, m in enumerate(cleaned) if m["role"] != "system"), None)
        if index is None:
            break
        total -= len(cleaned[index]["content"])
        cleaned.pop(index)
    if total > max_chars:
        cleaned[0] = {
            "role": cleaned[0]["role"],
            "content": cleaned[0]["content"][:max_chars],
        }
    return cleaned


def validate_transaction_amount(raw: Any) -> Tuple[Optional[Decimal], Optional[str]]:
    """Parse a positive money value with at most two decimal places."""

    if raw is None or isinstance(raw, bool):
        return None, "Amount is required."
    text = str(raw).strip().replace(",", "").replace("₹", "").replace("Rs.", "").replace("Rs", "")
    if not text:
        return None, "Amount is required."
    try:
        value = Decimal(text)
    except (InvalidOperation, ValueError):
        return None, "Amount must be a valid number."
    if not value.is_finite():
        return None, "Amount must be a finite number."
    if value <= 0:
        return None, "Amount must be greater than zero."
    if value > MAX_MONEY:
        return None, "Amount is too large."
    if value.as_tuple().exponent < -2:
        return None, "Amount may have at most two decimal places."
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), None


def extract_json_payload(text: Any, max_chars: int = 100000) -> Any:
    """Extract a JSON object/array from a model response, rejecting invalid JSON."""

    if not isinstance(text, str) or not text.strip() or len(text) > max_chars:
        return None
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    try:
        return json.loads(cleaned)
    except (ValueError, TypeError):
        pass
    decoder = json.JSONDecoder()
    for index, char in enumerate(cleaned):
        if char in "{[":
            try:
                obj, _ = decoder.raw_decode(cleaned[index:])
                return obj
            except (ValueError, TypeError):
                continue
    return None


def sanitize_provider_result(text: Any, max_chars: int = 12000) -> str:
    """Validate and sanitise plain text returned by any provider."""

    return sanitize_model_output(text, max_chars=max_chars)


def redact_for_model(text: str) -> str:
    return redact_sensitive_text(text)
