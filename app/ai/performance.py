"""Phase 10C performance helpers for ASTRA.

Small, dependency-free utilities: a TTL cache for non-sensitive provider
health, an in-memory ring buffer of anonymous timing events, and timing
context managers. Nothing here stores message content or financial values.
"""

import threading
import time
from collections import deque
from contextlib import contextmanager

_HEALTH_CACHE = {}
_HEALTH_LOCK = threading.Lock()
_EVENTS_LOCK = threading.Lock()
_EVENTS = deque(maxlen=200)

DEFAULT_STATUS_TTL_SECONDS = 15.0


def clear_health_cache():
    with _HEALTH_LOCK:
        _HEALTH_CACHE.clear()


def get_cached_health(key, loader, ttl_seconds=DEFAULT_STATUS_TTL_SECONDS):
    """Return cached health for `key`, refreshing after `ttl_seconds`.

    Only safe provider status dictionaries are cached. Callers should use a
    key made from non-secret configuration (provider/model/base_url).
    """

    now = time.monotonic()
    ttl = max(0.0, float(ttl_seconds or 0.0))
    with _HEALTH_LOCK:
        entry = _HEALTH_CACHE.get(key)
        if entry is not None and ttl > 0 and now - entry[0] < ttl:
            return dict(entry[1])
    value = loader()
    if not isinstance(value, dict):
        value = {}
    with _HEALTH_LOCK:
        _HEALTH_CACHE[key] = (time.monotonic(), dict(value))
    return dict(value)


def invalidate_health_cache(key=None):
    with _HEALTH_LOCK:
        if key is None:
            _HEALTH_CACHE.clear()
        else:
            _HEALTH_CACHE.pop(key, None)


def health_cache_key(config):
    return (
        "ollama",
        str(getattr(config, "ollama_base_url", "")),
        str(getattr(config, "model", "")),
        str(getattr(config, "health_timeout_seconds", "")),
    )


def record_event(event):
    """Store a safe timing/metrics event (no financial or chat content)."""

    if not isinstance(event, dict):
        return
    allowed = {
        "engine",
        "intent",
        "level",
        "duration_ms",
        "provider_calls",
        "route",
        "status",
        "streaming",
        "ttft_ms",
        "total_ms",
        "tokens",
        "language",
    }
    safe = {}
    for key in allowed:
        if key in event:
            value = event[key]
            if isinstance(value, (int, float, bool)) or value is None:
                safe[key] = value
            elif isinstance(value, str):
                safe[key] = value[:80]
    safe["timestamp"] = time.time()
    with _EVENTS_LOCK:
        _EVENTS.append(safe)


def get_recent_events(limit=50):
    try:
        limit = max(1, min(int(limit), 200))
    except (TypeError, ValueError):
        limit = 50
    with _EVENTS_LOCK:
        return list(_EVENTS)[-limit:]


def clear_events():
    with _EVENTS_LOCK:
        _EVENTS.clear()


@contextmanager
def timed_event(**base):
    """Record duration_ms on exit. The yielded dict may be updated safely."""

    event = dict(base)
    started = time.perf_counter()
    try:
        yield event
    finally:
        event["duration_ms"] = round(
            (time.perf_counter() - started) * 1000.0, 3
        )
        record_event(event)


def elapsed_ms(started):
    return round((time.perf_counter() - started) * 1000.0, 3)
