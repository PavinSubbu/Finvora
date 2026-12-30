"""Bounded local-provider health probing and recovery metadata.

Never reports a provider online unless the latest probe succeeded. Retries are
small and bounded so the health endpoint stays responsive during outages.
"""

import threading
import time
from typing import Any, Callable, Dict, Tuple

_STATE_LOCK = threading.Lock()
_STATE: Dict[Tuple[Any, ...], Dict[str, Any]] = {}


def _state_key(config=None):
    return (
        getattr(config, "ollama_base_url", ""),
        getattr(config, "model", ""),
        getattr(config, "provider", ""),
        bool(getattr(config, "enabled", True)),
    )


def probe_with_backoff(
    loader: Callable[[], Dict[str, Any]],
    retries: int = 1,
    backoff_ms: int = 250,
) -> Tuple[Dict[str, Any], int]:
    """Run a health loader with a bounded number of retries on failure.

    Returns (health_dict, attempts_used). Sleeps at most retries*backoff_ms.
    """

    attempts_allowed = 1 + max(0, min(int(retries or 0), 5))
    delay = max(0, min(int(backoff_ms or 0), 2000)) / 1000.0
    last: Dict[str, Any] = {
        "ok": False,
        "label": "Connection Unavailable",
        "reason": "Local AI health check failed.",
    }
    attempts = 0
    for index in range(attempts_allowed):
        attempts = index + 1
        try:
            result = loader()
            if isinstance(result, dict):
                last = result
                if result.get("ok"):
                    return result, attempts
            else:
                last = dict(last, ok=False)
        except Exception:
            last = dict(last, ok=False, reason="Local AI health check failed.")
        if index + 1 < attempts_allowed and delay > 0:
            time.sleep(delay)
    return last, attempts


def record_recovery_state(config, health: Dict[str, Any], attempts: int) -> Dict[str, Any]:
    """Update and return safe recovery metadata for the status payload."""

    key = _state_key(config)
    now = time.time()
    ttl = max(1, int(getattr(config, "status_cache_seconds", 15) or 15))
    retries = max(0, int(getattr(config, "health_retries", 1) or 0))
    with _STATE_LOCK:
        state = _STATE.setdefault(
            key,
            {
                "consecutive_failures": 0,
                "last_ok_at": None,
                "last_failure_at": None,
            },
        )
        ok = bool(health.get("ok"))
        if ok:
            state["consecutive_failures"] = 0
            state["last_ok_at"] = now
        else:
            state["consecutive_failures"] = int(state.get("consecutive_failures", 0)) + 1
            state["last_failure_at"] = now
        snapshot = dict(state)
    snapshot.update(
        {
            "attempts": max(1, int(attempts or 1)),
            "max_retries": retries,
            "automatic_recovery": True,
            "retry_after_seconds": ttl,
            "will_retry": not bool(health.get("ok")),
            "last_checked_at": now,
            "online": bool(health.get("ok")),
        }
    )
    return snapshot


def reset_recovery_state(config=None):
    """Clear cached recovery counters (used by explicit refresh/tests)."""

    with _STATE_LOCK:
        if config is None:
            _STATE.clear()
        else:
            _STATE.pop(_state_key(config), None)
