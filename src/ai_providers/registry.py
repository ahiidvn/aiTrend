"""Build provider adapters from providers.yaml + environment variables."""

from __future__ import annotations

from dataclasses import dataclass

from src.ai_providers.base import AIProvider
from src.ai_providers.gemini import GeminiProvider
from src.core.config import AppConfig, ProviderConfig

PROTOCOLS: dict[str, type[AIProvider]] = {
    "gemini": GeminiProvider,
}


@dataclass
class ProviderStatus:
    id: str
    name: str
    priority: int
    cost_model: str
    configured: bool
    reason: str | None = None


def _api_key(cfg: ProviderConfig, config: AppConfig) -> str | None:
    for name in [cfg.api_key_env, *cfg.api_key_env_fallbacks]:
        value = config.secret(name)
        if value:
            return value
    return None


def build_providers(config: AppConfig) -> tuple[list[AIProvider], list[ProviderStatus]]:
    """Instantiate every enabled provider that has the credentials/endpoint it needs."""
    providers: list[AIProvider] = []
    statuses: list[ProviderStatus] = []
    for cfg in sorted(config.providers.providers, key=lambda p: p.priority):
        status = ProviderStatus(cfg.id, cfg.name, cfg.priority, cfg.cost_model, configured=False)
        statuses.append(status)
        if not cfg.enabled:
            status.reason = "tắt trong providers.yaml"
            continue
        base_url = config.secret(cfg.base_url_env) if cfg.base_url_env else cfg.base_url
        if not base_url:
            status.reason = f"chưa đặt {cfg.base_url_env}"
            continue
        api_key = _api_key(cfg, config)
        if cfg.api_key_env and not api_key:
            names = " / ".join([cfg.api_key_env, *cfg.api_key_env_fallbacks])
            status.reason = f"chưa có API key ({names})"
            continue
        cls = PROTOCOLS[cfg.protocol]
        providers.append(cls(cfg, api_key=api_key, base_url=base_url, env=dict(config.env)))
        status.configured = True
    return providers, statuses
