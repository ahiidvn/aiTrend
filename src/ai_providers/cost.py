"""Free-only guard checked before any request is sent.

The project only talks to the Gemini API free tier. ``providers.yaml`` can only declare
``cost_model: free_tier`` (enforced by the config schema); this guard is a second line of defence
so a provider that is not free tier is never called. The README insists on API keys from a Google
Cloud project WITHOUT billing: that is what keeps the free tier free.
"""

from __future__ import annotations

from src.ai_providers.base import AIProvider
from src.core.errors import CostPolicyViolation

FREE_COST_MODELS = {"free_tier"}


class CostGuard:
    def policy_block(self, provider: AIProvider) -> str | None:
        """Static policy check (no network): reason why the provider may not be used at all."""
        if provider.cfg.cost_model not in FREE_COST_MODELS:
            return f"chỉ dùng free tier (cost_model={provider.cfg.cost_model})"
        return None

    def check(self, provider: AIProvider, model: str, est_input: int, max_output: int) -> float:
        """Estimated cost (always 0 on the free tier) or ``CostPolicyViolation``."""
        reason = self.policy_block(provider)
        if reason:
            raise CostPolicyViolation(f"{provider.id}: {reason}", provider=provider.id)
        return 0.0

    def actual_cost(self, provider: AIProvider, model: str, input_tokens: int, output_tokens: int) -> float:
        return 0.0
