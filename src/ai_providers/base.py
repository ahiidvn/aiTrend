"""Provider adapter interface shared by every AI backend.

Business modules only ever talk to ``ProviderRouter.generate(AIRequest)``; swapping or
adding a provider never requires changes outside ``src/ai_providers``.
"""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from src.core.config import ProviderConfig


@dataclass
class AIRequest:
    system: str
    user: str
    max_output_tokens: int = 4096
    temperature: float | None = None
    json_mode: bool = False
    stage: str = ""
    # >1 khi router thử lại sau MAX_TOKENS/length: nhân ngân sách đầu ra gửi tới provider (có trần theo model).
    budget_scale: float = 1.0


# --------------------------------------------------------------------------- reasoning text
_LEADING_THINK = re.compile(r"\A\s*<(think|thinking|reasoning)>(.*?)</\1>\s*", re.S | re.I)
_LEADING_UNCLOSED = re.compile(r"\A\s*<(think|thinking|reasoning)>", re.I)
_ORPHAN_CLOSE = re.compile(r"</(think|thinking|reasoning)>", re.I)


def strip_reasoning(text: str) -> str:
    """Remove model "thinking" emitted inline (``<think>…</think>``) before the real answer.

    Only *leading* blocks are removed so articles that legitimately show such tags inside
    code examples are untouched. A leading block that never closes means the answer was
    never produced (everything is reasoning) -> empty string. A lone closing tag near the
    start (template put the opening tag in the prompt) drops everything before it.
    """
    if not text:
        return ""
    original = text
    while True:
        stripped = _LEADING_THINK.sub("", text, count=1)
        if stripped == text:
            break
        text = stripped
    if _LEADING_UNCLOSED.match(text):
        return ""
    close = _ORPHAN_CLOSE.search(text)
    if close:
        before = text[: close.start()]
        if "```" not in before and not re.search(r"<(think|thinking|reasoning)>", before, re.I):
            text = text[close.end():]
    return text.strip() if text != original else original


def model_matches(model: str, patterns: list[str] | tuple[str, ...] | None) -> bool:
    """Same syntax as ``model_preferences``: literal id or ``re:<regex>``."""
    for pattern in patterns or []:
        pattern = str(pattern)
        if pattern.startswith("re:"):
            if re.search(pattern[3:], model):
                return True
        elif pattern == model:
            return True
    return False


@dataclass
class AIResponse:
    text: str
    provider: str
    model: str
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    finish_reason: str = "stop"
    estimated_cost_usd: float = 0.0
    raw_usage: dict[str, Any] = field(default_factory=dict)


@dataclass
class ModelInfo:
    id: str
    context_window: int | None = None
    max_output_tokens: int | None = None
    free: bool | None = None  # None = không xác định được qua API
    text_output: bool = True
    extra: dict[str, Any] = field(default_factory=dict)


def version_key(model_id: str) -> tuple:
    """Natural sort key: 'gemini-3-flash' > 'gemini-2.5-flash'."""
    numbers = re.findall(r"\d+(?:\.\d+)*", model_id)
    parts: list[int] = []
    for number in numbers[:3]:
        parts.extend(int(x) for x in number.split("."))
    return (tuple(parts), model_id)


def choose_model(available: list[str], preferences: list[str], *, key: Any = version_key) -> str | None:
    """First preference that matches; a ``re:`` preference matching several models picks the best by ``key``
    (default: highest version — a provider may rank by capability instead, see ``AIProvider.rank_key``)."""
    for pref in preferences:
        if pref.startswith("re:"):
            pattern = re.compile(pref[3:])
            matches = [m for m in available if pattern.search(m)]
            if matches:
                return max(matches, key=key)
        elif pref in available:
            return pref
    return None


class AIProvider(ABC):
    """One configured provider (credentials + endpoint + model policy)."""

    def __init__(self, cfg: ProviderConfig, *, api_key: str | None, base_url: str, env: dict[str, str],
                 transport: Any = None):
        self.cfg = cfg
        self.id = cfg.id
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.env = env
        self.transport = transport  # httpx transport (kiểm thử) — None = mạng thật
        self._models: list[ModelInfo] | None = None
        self._model: str | None = None
        self.discovery_error: str | None = None

    # ------------------------------------------------------------------ models
    @abstractmethod
    def list_models(self) -> list[ModelInfo]:
        """Models available to this account (may raise AIProviderError)."""

    def models(self) -> list[ModelInfo]:
        if self._models is None:
            try:
                self._models = self.list_models()
            except Exception as exc:  # discovery is best-effort
                self.discovery_error = f"{type(exc).__name__}: {exc}"[:300]
                self._models = []
        return self._models

    def rank_key(self, model_id: str) -> tuple:
        """Order among models matched by one ``re:`` preference (higher = preferred). Default: newest version."""
        return version_key(model_id)

    def resolve_model(self) -> str:
        if self._model:
            return self._model
        override = self.env.get(self.cfg.model_env or "", "").strip() if self.cfg.model_env else ""
        if override:
            self._model = override
            return override
        if self.cfg.model and self.cfg.model != "auto":
            self._model = self.cfg.model
            return self._model
        available = [m.id for m in self.models() if m.text_output] if self.cfg.discover_models else []
        chosen = choose_model(available, self.cfg.model_preferences, key=self.rank_key) if available else None
        if not chosen:
            literal = next((p for p in self.cfg.model_preferences if not p.startswith("re:")), None)
            if literal is None:
                raise ValueError(f"{self.id}: không tìm được model phù hợp ({self.discovery_error or 'no match'})")
            chosen = literal
        self._model = chosen
        return chosen

    def alternative_model(self, exclude: set[str]) -> str | None:
        """Next preferred model not in ``exclude`` (quota đã hết theo model). Only for ``model: auto``
        without an environment override — a pinned model has no alternative."""
        override = self.env.get(self.cfg.model_env or "", "").strip() if self.cfg.model_env else ""
        if override or (self.cfg.model and self.cfg.model != "auto"):
            return None
        listed = [m.id for m in self.models() if m.text_output] if self.cfg.discover_models else []
        available = [m for m in listed if m not in exclude]
        chosen = choose_model(available, self.cfg.model_preferences, key=self.rank_key) if available else None
        if chosen is None and not listed:
            # Không có danh sách model (discovery lỗi/tắt): chỉ còn tên model cố định trong model_preferences.
            # Có danh sách mà mọi model phù hợp đã bị loại -> không đoán tên model không tồn tại.
            chosen = next((p for p in self.cfg.model_preferences if not p.startswith("re:") and p not in exclude),
                          None)
        return chosen

    def model_info(self, model: str) -> ModelInfo | None:
        return next((m for m in self.models() if m.id == model), None) if self.cfg.discover_models else None

    @property
    def options(self) -> dict[str, Any]:
        return self.cfg.options or {}

    def output_headroom(self, model: str | None = None) -> int:
        """Extra output tokens for reasoning (``options.output_headroom``); when
        ``options.headroom_models`` is set, only those models get it."""
        patterns = self.options.get("headroom_models")
        if patterns and model is not None and not model_matches(model, patterns):
            return 0
        return int(self.options.get("output_headroom", 0) or 0)

    def limits_for(self, model: str) -> tuple[int, int]:
        """(context_window, max_output_tokens): the strictest of config, limits and discovery.

        The output value is what a *request* may ask for: when the provider enforces a hard
        per-request output cap (``limits.max_output_tokens``) the reasoning headroom added on
        top by the adapter must fit inside that cap too.
        """
        info = self.model_info(model)
        context_values = [self.cfg.context_window, self.cfg.limits.max_input_tokens,
                          info.context_window if info else None]
        output_values = [self.cfg.max_output_tokens, self.cfg.limits.max_output_tokens,
                         info.max_output_tokens if info else None]
        output = min(v for v in output_values if v)
        hard = self.cfg.limits.max_output_tokens
        headroom = self.output_headroom(model)
        if hard and headroom:
            output = min(output, max(256, hard - headroom))
        return (min(v for v in context_values if v), output)

    def output_budget(self, request: AIRequest, model: str) -> int:
        """Tokens actually requested from the API: request + reasoning headroom, scaled on a
        truncation retry, never above the model's (or the provider's hard) output limit."""
        headroom = self.output_headroom(model)
        scale = max(1.0, float(request.budget_scale or 1.0))
        budget = int((request.max_output_tokens + headroom) * scale)
        info = self.model_info(model)
        caps = [c for c in (info.max_output_tokens if info else None, self.cfg.limits.max_output_tokens) if c]
        if scale > 1 and not caps:
            # Không biết giới hạn thật của model: không vượt mức cấu hình (+ khoảng dư suy luận).
            caps.append(max(self.cfg.max_output_tokens, request.max_output_tokens) + headroom)
        return max(1, min([budget, *caps]))

    def temperature_for(self, request: AIRequest, model: str) -> float | None:
        """Temperature to send, or None to omit the parameter entirely.

        Omitted when the provider is configured with ``temperature: null`` (models that reject
        it), when ``options.omit_temperature`` is true, or when the model matches
        ``options.omit_temperature_models`` (e.g. reasoning models / Gemini 3+ where the
        parameter is deprecated). Otherwise the stage temperature wins over the provider default.
        """
        if self.cfg.temperature is None or self.options.get("omit_temperature"):
            return None
        if model_matches(model, self.options.get("omit_temperature_models")):
            return None
        return request.temperature if request.temperature is not None else self.cfg.temperature

    # ------------------------------------------------------------------ generation
    @abstractmethod
    def generate(self, request: AIRequest, model: str) -> AIResponse:
        """Single attempt; raises AIProviderError subclasses on failure."""

    def close(self) -> None:  # pragma: no cover - optional
        return None
