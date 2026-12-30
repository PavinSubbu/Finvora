"""Provider factory for ASTRA.

Provider selection is explicit. Failures from Ollama fall back to deterministic
offline rules, never to cloud AI. Cloud AI is disabled by default and requires
configuration plus explicit opt-in before any data could leave the machine.
"""

from typing import Any, Dict, Optional

from app.ai.base_provider import AIProvider
from app.ai.cloud_provider import CloudProvider
from app.ai.config import AIConfig, load_ai_config
from app.ai.ollama_provider import OllamaProvider
from app.ai.rules_provider import RulesProvider

SUPPORTED_PROVIDERS = ("ollama", "cloud", "rules")


def create_provider(config: Optional[AIConfig] = None) -> AIProvider:
    """Create the configured provider without making network requests."""

    cfg = config or load_ai_config()
    if not cfg.enabled:
        return RulesProvider()
    if cfg.provider == "ollama":
        return OllamaProvider(
            base_url=cfg.ollama_base_url,
            model=cfg.model,
            timeout_seconds=cfg.timeout_seconds,
            max_context=cfg.max_context,
            temperature=cfg.temperature,
            max_concurrency=cfg.max_concurrency,
            max_output_tokens=cfg.max_output_tokens,
            think=cfg.think,
            keep_alive=cfg.keep_alive,
            num_threads=cfg.num_threads,
        )
    if cfg.provider == "cloud":
        return CloudProvider(
            enabled=cfg.cloud_enabled,
            api_key=cfg.cloud_api_key,
            model=cfg.cloud_model,
            base_url=cfg.cloud_base_url,
            opt_in=cfg.cloud_opt_in,
            timeout_seconds=cfg.timeout_seconds,
            max_context=cfg.max_context,
            temperature=cfg.temperature,
        )
    return RulesProvider()


def create_rules_provider() -> RulesProvider:
    return RulesProvider()


def get_fallback_provider(config: Optional[AIConfig] = None) -> RulesProvider:
    """Return deterministic rules fallback; never returns cloud automatically."""

    return RulesProvider()


def create_provider_from_env() -> AIProvider:
    return create_provider(load_ai_config())


def get_cloud_health(config: Optional[AIConfig] = None) -> Dict[str, Any]:
    """Health/status for cloud availability without making requests when disabled."""

    cfg = config or load_ai_config()
    cloud = CloudProvider(
        enabled=cfg.cloud_enabled,
        api_key=cfg.cloud_api_key,
        model=cfg.cloud_model,
        base_url=cfg.cloud_base_url,
        opt_in=cfg.cloud_opt_in,
        timeout_seconds=cfg.timeout_seconds,
        max_context=cfg.max_context,
        temperature=cfg.temperature,
    )
    return cloud.check_health()


def get_provider_status(
    config: Optional[AIConfig] = None,
    provider: Optional[AIProvider] = None,
    health: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Return safe UI status labels and health without exposing secrets."""

    cfg = config or load_ai_config()
    active = provider or create_provider(cfg)
    if isinstance(health, dict):
        pass
    elif isinstance(active, RulesProvider):
        health = active.check_health()
    else:
        health = active.check_health()
    cloud_health = get_cloud_health(cfg)
    status: Dict[str, Any] = {
        "provider": active.name,
        "requested_provider": cfg.provider if cfg.enabled else "rules",
        "health": health,
        "label": health.get("label", "Local AI Offline"),
        "offline_fallback_available": True,
        "offline_fallback_label": "Rule-based Mode",
        "cloud": cloud_health,
        "cloud_label": cloud_health.get("label", "Cloud AI Disabled"),
        "config": cfg.config_summary,
    }
    if health.get("ok"):
        status["ok"] = True
    else:
        status["ok"] = False
        status["fallback_active"] = True
    return status
