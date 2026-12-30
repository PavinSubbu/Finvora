"""Privacy, prompt-injection and safe-output helpers for ASTRA."""

import re
from typing import List

DEFAULT_MAX_INPUT_CHARS = 4000
DEFAULT_MAX_OUTPUT_CHARS = 12000

_SECRET_PATTERNS = (
    re.compile(r"(?i)\b(DATABASE_URL|SECRET_KEY|API_KEY|PASSWORD|PASSWD|TOKEN)\b\s*[:=]\s*\S+"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]{8,}"),
    re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b"),
    re.compile(r"(?i)\bpostgres(?:ql)?://[^\s\"']+"),
    re.compile(r"(?i)\bmysql://[^\s\"']+"),
)

_INJECTION_PATTERNS = (
    re.compile(
        r"(?i)\b(ignore|disregard|forget|override)\b.{0,60}\b(previous|prior|above|system|developer)\b.{0,30}\b(instructions?|prompts?|rules?|messages?)\b"
    ),
    re.compile(r"(?i)\b(reveal|show|print|leak|dump)\b.{0,30}\b(system prompt|hidden prompt|instructions)\b"),
    re.compile(r"(?i)\b(show|print|reveal|dump|list)\b.{0,30}\b(env(ironment)? variables?|api keys?|secrets?|passwords?|credentials?)\b"),
    re.compile(r"(?i)\b(execute|run|eval)\b.{0,30}\b(shell|bash|python|sql)\b"),
    re.compile(r"(?i)\b(access|show|read|dump)\b.{0,30}\b(other users?|another user|all users?)\b"),
    re.compile(r"(?i)\b(drop|truncate|alter)\s+(table|database)\b"),
    re.compile(r"(?i)\b(jailbreak|developer mode|sudo mode)\b"),
)

_THINK_BLOCK = re.compile(r"<think\b[^>]*>.*?</think\s*>", re.IGNORECASE | re.DOTALL)
_THINK_CLOSE = re.compile(r"</think\b[^>]*>?", re.IGNORECASE)
_THINK_OPEN = re.compile(r"<think\b.*", re.IGNORECASE | re.DOTALL)
_THINK_OPEN_MARKER = "<think"
_THINK_CLOSE_MARKER = "</think"
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def strip_control_chars(text: str) -> str:
    """Remove invisible control characters while keeping newlines and tabs."""

    if not isinstance(text, str):
        return ""
    return _CONTROL_CHARS.sub("", text)


def sanitize_user_message(text: str, max_chars: int = DEFAULT_MAX_INPUT_CHARS) -> str:
    """Normalise untrusted user text; reject empty input by returning ''."""

    if not isinstance(text, str):
        return ""
    cleaned = strip_control_chars(text).strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rstrip()
    return cleaned


def redact_sensitive_text(text: str) -> str:
    """Best-effort redaction of credentials before text reaches a model or log."""

    if not isinstance(text, str):
        return ""
    redacted = text
    for pattern in _SECRET_PATTERNS:
        if pattern.groups:
            redacted = pattern.sub(lambda m: f"{m.group(1)}=[REDACTED]", redacted)
        else:
            redacted = pattern.sub("[REDACTED]", redacted)
    return redacted


def detect_prompt_injection(text: str) -> List[str]:
    """Return human-readable flags for instruction-override attempts."""

    if not isinstance(text, str):
        return []
    flags = []
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            flags.append("instruction_override_or_secret_access")
            break
    return flags


def strip_thinking(text: str) -> str:
    """Remove model reasoning/thinking blocks from complete output."""

    if not isinstance(text, str):
        return ""
    cleaned = _THINK_BLOCK.sub("", text)
    cleaned = _THINK_CLOSE.sub("", cleaned)
    cleaned = _THINK_OPEN.sub("", cleaned)
    return cleaned.strip()


def sanitize_model_output(text: str, max_chars: int = DEFAULT_MAX_OUTPUT_CHARS) -> str:
    """Strip hidden reasoning, secrets and control chars; cap response length."""

    if not isinstance(text, str):
        return ""
    cleaned = strip_thinking(text)
    cleaned = strip_control_chars(cleaned)
    cleaned = redact_sensitive_text(cleaned)
    cleaned = cleaned.strip()
    if len(cleaned) > max_chars:
        cleaned = cleaned[:max_chars].rstrip()
    return cleaned


class ThinkingStreamFilter:
    """Incrementally removes <think>...</think> blocks from streamed tokens.

    Text inside an unfinished thinking block is held back rather than emitted,
    so hidden reasoning never reaches the client even transiently.
    """

    def __init__(self) -> None:
        self._buffer = ""
        self._in_think = False

    def feed(self, chunk: str) -> str:
        if not chunk:
            return ""
        self._buffer += chunk
        output: List[str] = []
        markers = (_THINK_OPEN_MARKER, _THINK_CLOSE_MARKER)
        while self._buffer:
            lower = self._buffer.lower()
            if self._in_think:
                end = lower.find(_THINK_CLOSE_MARKER)
                if end == -1:
                    # Keep only enough tail to detect a closing tag split across chunks.
                    keep = len(_THINK_CLOSE_MARKER) - 1
                    if len(self._buffer) > keep:
                        self._buffer = self._buffer[-keep:]
                    break
                close = self._buffer.find(">", end)
                if close == -1:
                    # Discard hidden reasoning already seen; retain only the
                    # incomplete closing tag while waiting for its ">".
                    self._buffer = self._buffer[end:]
                    break
                self._buffer = self._buffer[close + 1 :]
                self._in_think = False
                continue

            open_pos = lower.find(_THINK_OPEN_MARKER)
            close_pos = lower.find(_THINK_CLOSE_MARKER)
            positions = [pos for pos in (open_pos, close_pos) if pos != -1]
            if not positions:
                # Avoid emitting a partial opening or orphan closing tag.
                keep = 0
                for marker in markers:
                    for size in range(
                        min(len(self._buffer), len(marker) - 1), 0, -1
                    ):
                        if lower.endswith(marker[:size]):
                            keep = max(keep, size)
                            break
                if keep:
                    output.append(self._buffer[:-keep])
                    self._buffer = self._buffer[-keep:]
                else:
                    output.append(self._buffer)
                    self._buffer = ""
                break
            start = min(positions)
            if start > 0:
                output.append(self._buffer[:start])
                self._buffer = self._buffer[start:]
                lower = self._buffer.lower()
            if lower.startswith(_THINK_CLOSE_MARKER):
                # Orphan closing tag: never emit it, with or without ">".
                close = self._buffer.find(">")
                if close == -1:
                    break
                self._buffer = self._buffer[close + 1 :]
                continue
            open_end = self._buffer.find(">")
            if open_end == -1:
                break
            self._buffer = self._buffer[open_end + 1 :]
            self._in_think = True
        return "".join(output)

    def finish(self) -> str:
        if self._in_think:
            self._buffer = ""
            self._in_think = False
            return ""
        tail = self._buffer
        self._buffer = ""
        if not tail:
            return ""
        lower = tail.lower()
        # Drop an incomplete tag fragment held back at end of stream.
        if any(
            marker.startswith(lower) or lower.startswith(marker)
            for marker in (_THINK_OPEN_MARKER, _THINK_CLOSE_MARKER)
        ):
            return ""
        return tail
