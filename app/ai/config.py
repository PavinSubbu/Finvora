"""Environment-backed configuration for ASTRA providers.

Defaults are local-only. No network call is made when reading configuration and
cloud AI is disabled unless explicitly enabled with credentials and opt-in.
"""

import os
from dataclasses import dataclass


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int, minimum: int = 1, maximum: int = 100000) -> int:
    try:
        value = int(os.environ.get(name, str(default)).strip())
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))


def _env_float(name: str, default: float, minimum: float = 0.0, maximum: float = 2.0) -> float:
    try:
        value = float(os.environ.get(name, str(default)).strip())
    except (TypeError, ValueError):
        return default
    return max(minimum, min(maximum, value))


@dataclass(frozen=True)
class AIConfig:
    enabled: bool = True
    provider: str = "ollama"
    model: str = "qwen3:4b"
    ollama_base_url: str = "http://127.0.0.1:11434"
    timeout_seconds: int = 120
    max_context: int = 4096
    temperature: float = 0.2
    max_concurrency: int = 1
    max_output_tokens: int = 768
    # Phase 10C speed defaults: disable hidden thinking for interactive chat,
    # keep the local model loaded between requests, and optionally set CPU threads.
    think: bool = False
    keep_alive: str = "15m"
    num_threads: int = 0
    status_cache_seconds: int = 15
    health_retries: int = 1
    health_backoff_ms: int = 250
    cloud_enabled: bool = False
    cloud_fallback: bool = False
    cloud_api_key: str = ""
    cloud_model: str = ""
    cloud_base_url: str = ""
    cloud_opt_in: bool = False

    @property
    def config_summary(self) -> dict:
        """Safe summary; never includes credentials or cloud key values."""

        return {
            "enabled": self.enabled,
            "provider": self.provider,
            "model": self.model,
            "timeout_seconds": self.timeout_seconds,
            "max_context": self.max_context,
            "temperature": self.temperature,
            "max_concurrency": self.max_concurrency,
            "max_output_tokens": self.max_output_tokens,
            "think": self.think,
            "keep_alive": self.keep_alive,
            "num_threads": self.num_threads,
            "status_cache_seconds": self.status_cache_seconds,
            "health_retries": self.health_retries,
            "health_backoff_ms": self.health_backoff_ms,
            "cloud_enabled": self.cloud_enabled,
            "cloud_fallback": self.cloud_fallback,
            "cloud_configured": bool(
                self.cloud_api_key and self.cloud_model and self.cloud_base_url
            ),
            "cloud_opt_in": self.cloud_opt_in,
        }


def load_ai_config() -> AIConfig:
    provider = (os.environ.get("AI_PROVIDER", "ollama") or "ollama").strip().lower()
    if provider not in {"ollama", "cloud", "rules"}:
        provider = "rules"
    return AIConfig(
        enabled=_env_bool("AI_ENABLED", True),
        provider=provider,
        model=(os.environ.get("AI_MODEL", "qwen3:4b") or "qwen3:4b").strip(),
        ollama_base_url=(
            os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
            or "http://127.0.0.1:11434"
        ).strip(),
        timeout_seconds=_env_int("AI_TIMEOUT_SECONDS", 120, minimum=1, maximum=600),
        max_context=_env_int("AI_MAX_CONTEXT", 4096, minimum=512, maximum=131072),
        temperature=_env_float("AI_TEMPERATURE", 0.2, minimum=0.0, maximum=2.0),
        max_concurrency=_env_int("AI_MAX_CONCURRENCY", 1, minimum=1, maximum=4),
        max_output_tokens=_env_int("AI_MAX_OUTPUT_TOKENS", 768, minimum=32, maximum=8192),
        think=_env_bool("AI_THINK", False),
        keep_alive=(os.environ.get("AI_KEEP_ALIVE", "15m") or "15m").strip()[:20],
        num_threads=_env_int("AI_NUM_THREADS", 0, minimum=0, maximum=64),
        status_cache_seconds=_env_int("AI_STATUS_CACHE_SECONDS", 15, minimum=0, maximum=300),
        health_retries=_env_int("AI_HEALTH_RETRIES", 1, minimum=0, maximum=5),
        health_backoff_ms=_env_int("AI_HEALTH_BACKOFF_MS", 250, minimum=0, maximum=2000),
        cloud_enabled=_env_bool("AI_CLOUD_ENABLED", False),
        cloud_fallback=_env_bool("AI_CLOUD_FALLBACK", False),
        cloud_api_key=(os.environ.get("AI_CLOUD_API_KEY", "") or "").strip(),
        cloud_model=(os.environ.get("AI_CLOUD_MODEL", "") or "").strip(),
        cloud_base_url=(os.environ.get("AI_CLOUD_BASE_URL", "") or "").strip(),
        cloud_opt_in=_env_bool("AI_CLOUD_OPT_IN", False),
    )
