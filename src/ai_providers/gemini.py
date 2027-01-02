"""Google Gemini API adapter (official REST endpoint ``generateContent``)."""

from __future__ import annotations

import re
import time
from typing import Any

import httpx

from src.ai_providers.base import AIProvider, AIRequest, AIResponse, ModelInfo, model_matches, strip_reasoning
from src.core.errors import (
    AIAuthError,
    AIBadRequest,
    AIContentBlocked,
    AIOutputTruncated,
    AIQuotaExceeded,
    AITransientError,
)

BLOCKED_FINISH = {"SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "LANGUAGE", "IMAGE_SAFETY",
                  "IMAGE_PROHIBITED_CONTENT"}
# Gemini 3 trở đi: thinkingLevel thay cho thinkingBudget. Alias "-latest" và model đặt tên (gemini-helium) là đời mới.
GEN3_MODELS = [r"re:^gemini-(?:[3-9]|\d{2,})(?:\.\d+)?-", r"re:^gemini-helium", r"re:-latest$"]
_RETRY_IN_MESSAGE = re.compile(r"retry in\s+(?:(\d+)m)?\s*([\d.]+)\s*s", re.I)


def _retry_delay(details: list[dict], message: str = "") -> float | None:
    for detail in details or []:
        delay = detail.get("retryDelay")
        if isinstance(delay, str) and delay.endswith("s"):
            try:
                return float(delay[:-1])
            except ValueError:
                return None
    match = _RETRY_IN_MESSAGE.search(message or "")  # "Please retry in 14.6s."
    if match:
        return float(match.group(1) or 0) * 60 + float(match.group(2))
    return None


def _is_daily(details: list[dict], message: str = "") -> bool:
    has_violations = False
    for detail in details or []:
        for violation in detail.get("violations", []) or []:
            has_violations = True
            quota_id = f"{violation.get('quotaId', '')} {violation.get('quotaMetric', '')}".lower()
            if "perday" in quota_id or "per_day" in quota_id or "daily" in quota_id:
                return True
    if has_violations:
        return False
    lowered = (message or "").lower()
    return any(marker in lowered for marker in ("per day", "perday", "per_day", "daily limit"))


def _quota_hint(details: list[dict]) -> str:
    """Quota id and value from a 429 QuotaFailure, e.g. ``GenerateRequestsPerDayPerProjectPerModel-FreeTier=20
    (gemini-x-flash)`` — the limit Google actually applied, logged so the owner can copy it into ``model_limits``
    of config/providers.yaml."""
    hints = []
    for detail in details or []:
        for violation in detail.get("violations", []) or []:
            quota_id = str(violation.get("quotaId") or violation.get("quotaMetric") or "").strip()
            if not quota_id:
                continue
            value = violation.get("quotaValue")
            model = (violation.get("quotaDimensions") or {}).get("model")
            hints.append(quota_id + (f"={value}" if value not in (None, "") else "") + (f" ({model})" if model else ""))
    return "; ".join(dict.fromkeys(hints))[:160]


class GeminiProvider(AIProvider):
    def _headers(self) -> dict[str, str]:
        return {"x-goog-api-key": self.api_key or "", "Content-Type": "application/json"}

    def _client(self) -> httpx.Client:
        return httpx.Client(timeout=httpx.Timeout(self.cfg.timeout_seconds, connect=15), transport=self.transport)

    def list_models(self) -> list[ModelInfo]:
        models: list[ModelInfo] = []
        page_token = None
        with self._client() as client:
            for _ in range(10):
                params: dict[str, Any] = {"pageSize": 200}
                if page_token:
                    params["pageToken"] = page_token
                response = client.get(f"{self.base_url}/models", headers=self._headers(), params=params)
                if response.status_code != 200:
                    self._raise(response)
                data = response.json()
                for model in data.get("models", []):
                    if "generateContent" not in (model.get("supportedGenerationMethods") or []):
                        continue
                    models.append(ModelInfo(
                        id=str(model.get("name", "")).removeprefix("models/"),
                        context_window=model.get("inputTokenLimit"),
                        max_output_tokens=model.get("outputTokenLimit"),
                        free=None,
                    ))
                page_token = data.get("nextPageToken")
                if not page_token:
                    break
        return models

    def _raise(self, response: httpx.Response) -> None:
        status = response.status_code
        try:
            error = response.json().get("error", {})
        except ValueError:
            error = {}
        message = str(error.get("message") or response.text[:300])
        details = error.get("details") or []
        if status == 429 or error.get("status") == "RESOURCE_EXHAUSTED":
            hint = _quota_hint(details)
            raise AIQuotaExceeded(f"Gemini quota/rate limit{f' [{hint}]' if hint else ''}: {message[:200]}",
                                  provider=self.id, status=status,
                                  retry_after=_retry_delay(details, message), daily=_is_daily(details, message))
        if status in (401, 403) or "api key not valid" in message.lower():
            raise AIAuthError(f"Gemini auth: {message[:200]}", provider=self.id, status=status)
        if status >= 500:
            raise AITransientError(f"Gemini {status}: {message[:200]}", provider=self.id, status=status)
        raise AIBadRequest(f"Gemini {status}: {message[:200]}", provider=self.id, status=status)

    def _thinking_config(self, model: str) -> dict[str, Any] | None:
        """Gemini 3+: ``thinkingLevel`` (low|medium|high); Gemini 2.x: ``thinkingBudget`` (tokens)."""
        options = self.options
        level = options.get("thinking_level")
        budget = options.get("thinking_budget")
        if level and model_matches(model, GEN3_MODELS):
            return {"thinkingLevel": str(level)}
        if budget is not None and not model_matches(model, GEN3_MODELS):
            return {"thinkingBudget": int(budget)}
        return None

    def generate(self, request: AIRequest, model: str) -> AIResponse:
        # Model Gemini có "thinking" tính token suy luận vào maxOutputTokens -> chừa thêm khoảng dư
        # (output_headroom) để phần trả lời không bị cắt cụt (MAX_TOKENS); lần thử lại sau MAX_TOKENS
        # nhân đôi ngân sách (budget_scale) trong giới hạn outputTokenLimit của model.
        generation: dict[str, Any] = {"maxOutputTokens": self.output_budget(request, model)}
        temperature = self.temperature_for(request, model)
        if temperature is not None:
            generation["temperature"] = temperature
        if request.json_mode and self.cfg.supports_json_mode:
            generation["responseMimeType"] = "application/json"
        thinking = self._thinking_config(model)
        if thinking:
            generation["thinkingConfig"] = thinking
        body = {
            "systemInstruction": {"parts": [{"text": request.system}]},
            "contents": [{"role": "user", "parts": [{"text": request.user}]}],
            "generationConfig": generation,
        }
        started = time.monotonic()
        try:
            with self._client() as client:
                response = client.post(f"{self.base_url}/models/{model}:generateContent",
                                       headers=self._headers(), json=body)
        except httpx.HTTPError as exc:
            raise AITransientError(f"Gemini network error: {type(exc).__name__}", provider=self.id) from exc
        latency = int((time.monotonic() - started) * 1000)
        if response.status_code != 200:
            self._raise(response)
        data = response.json()
        feedback = data.get("promptFeedback") or {}
        if feedback.get("blockReason"):
            raise AIContentBlocked(f"Gemini chặn prompt: {feedback['blockReason']}", provider=self.id)
        candidates = data.get("candidates") or []
        if not candidates:
            raise AITransientError("Gemini không trả về candidate", provider=self.id)
        candidate = candidates[0]
        parts = (candidate.get("content") or {}).get("parts") or []
        text = strip_reasoning("".join(p.get("text", "") for p in parts if not p.get("thought")))
        finish = str(candidate.get("finishReason") or "FINISH_REASON_UNSPECIFIED").upper()
        usage = data.get("usageMetadata") or {}
        resp = AIResponse(
            text=text, provider=self.id, model=model,
            input_tokens=int(usage.get("promptTokenCount") or 0),
            output_tokens=int((usage.get("candidatesTokenCount") or 0) + (usage.get("thoughtsTokenCount") or 0)),
            latency_ms=latency, finish_reason=finish.lower(), raw_usage=usage,
        )
        if finish in BLOCKED_FINISH:
            # RECITATION: đầu ra quá giống nội dung có sẵn -> coi như lỗi bản quyền tiềm ẩn
            raise AIContentBlocked(f"Gemini dừng do {finish}", provider=self.id)
        if finish == "MAX_TOKENS":
            error = AIOutputTruncated("Gemini đạt giới hạn maxOutputTokens", provider=self.id)
            error.partial = resp  # type: ignore[attr-defined]
            raise error
        if finish != "STOP":
            # OTHER / FINISH_REASON_UNSPECIFIED / MALFORMED_FUNCTION_CALL...: câu trả lời có thể dở dang
            # -> không bao giờ coi là thành công (router thử lại như lỗi tạm thời).
            raise AITransientError(f"Gemini kết thúc bất thường ({finish}) — không dùng nội dung dở dang",
                                   provider=self.id)
        if not text.strip():
            raise AITransientError("Gemini trả về nội dung rỗng", provider=self.id)
        return resp
