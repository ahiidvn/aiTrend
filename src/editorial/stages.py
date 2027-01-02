"""Stage execution helpers: render prompt -> route to a provider -> parse/validate output."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, TypeVar

from pydantic import BaseModel

from src.ai_providers.base import AIRequest, AIResponse
from src.ai_providers.jsonparse import extract_json, json_template, parse_model
from src.ai_providers.router import ProviderRouter
from src.core.errors import AIInvalidOutput, AIProviderError, NoProviderAvailable
from src.editorial.prompts import PromptLibrary, RenderedPrompt
from src.utils.log import get_logger

log = get_logger(__name__)
T = TypeVar("T", bound=BaseModel)
_KEY_CHARS = re.compile(r"[^a-z0-9]+")


def _norm_key(key: Any) -> str:
    return _KEY_CHARS.sub("_", str(key).lower()).strip("_")


def topic_vetoed(analysis: Any) -> bool:
    """Same rule as the pipeline's Topic Analyst veto (not worth writing / nothing new /
    analysis_potential < 5): the strategist output is irrelevant then."""
    if analysis is None:
        return False
    try:
        potential = float(getattr(analysis, "analysis_potential", 10))
    except (TypeError, ValueError):
        potential = 10.0
    return not getattr(analysis, "worth_writing", True) or not getattr(analysis, "is_new_today", True) \
        or potential < 5


def combined_sections(data: Any, stages: list[str]) -> dict[str, Any]:
    """Locate each stage's object in a combined reply (tolerates key case/spacing, "stage_2_researcher"
    style prefixes and a single wrapper object). Non-object replies are invalid."""
    if isinstance(data, list) and len(data) == 1 and isinstance(data[0], dict):
        data = data[0]
    if not isinstance(data, dict):
        raise AIInvalidOutput("Phản hồi gộp phải là MỘT đối tượng JSON có khóa cho từng giai đoạn: "
                              + ", ".join(stages))
    normalized = {_norm_key(k): v for k, v in data.items()}
    if not any(stage in normalized for stage in stages) and len(normalized) == 1:
        inner = next(iter(normalized.values()))
        if isinstance(inner, dict):
            normalized = {_norm_key(k): v for k, v in inner.items()}
    sections: dict[str, Any] = {}
    for stage in stages:
        value = normalized.get(stage)
        if value is None:
            value = next((v for k, v in normalized.items() if k.endswith(stage)), None)
        if isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict):
            value = value[0]
        sections[stage] = value
    return sections


def validate_combined(data: Any, stages: list[str], models: dict[str, type[BaseModel]]) -> dict[str, BaseModel | None]:
    """Every stage key must be present with a non-empty object — a missing/renamed stage must not
    silently become default values (e.g. a CriticalReview that "passes"). Exception: when the Topic
    Analyst vetoes the topic, a missing/empty ``editorial_strategist`` is accepted and returned as None."""
    sections = combined_sections(data, stages)
    out: dict[str, BaseModel | None] = {}
    missing: list[str] = []
    for stage in stages:
        value = sections.get(stage)
        empty = not isinstance(value, dict) or not value
        if empty and stage == "editorial_strategist" and topic_vetoed(out.get("topic_analyst")):
            out[stage] = None
            continue
        if empty:
            missing.append(stage)
            continue
        out[stage] = models[stage].model_validate(value)  # ValidationError (ValueError) -> sửa JSON
    if missing:
        raise AIInvalidOutput("Phản hồi gộp thiếu hoặc sai khóa giai đoạn: " + ", ".join(missing))
    return out


@dataclass
class StageRecord:
    stage: str
    provider: str | None = None
    model: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    latency_ms: int = 0
    repaired: bool = False
    status: str = "ok"
    error: str | None = None


@dataclass
class StageLog:
    records: list[StageRecord] = field(default_factory=list)

    def add(self, record: StageRecord) -> None:
        self.records.append(record)

    def providers(self) -> list[str]:
        return list(dict.fromkeys(r.provider for r in self.records if r.provider))

    def models(self) -> list[str]:
        return list(dict.fromkeys(r.model for r in self.records if r.model))

    def requests(self) -> int:
        return len([r for r in self.records if r.provider])


class StageRunner:
    def __init__(self, router: ProviderRouter, prompts: PromptLibrary, log_: StageLog | None = None):
        self.router = router
        self.prompts = prompts
        self.log = log_ or StageLog()

    def _send(self, stage: str, prompt: RenderedPrompt, *, json_mode: bool,
              max_output_tokens: int | None = None) -> AIResponse:
        request = AIRequest(
            system=prompt.system, user=prompt.user,
            max_output_tokens=int(max_output_tokens or prompt.meta.get("max_output_tokens", 4000)),
            temperature=prompt.meta.get("temperature"), json_mode=json_mode, stage=stage,
        )
        try:
            response = self.router.generate(request)
        except NoProviderAvailable as exc:
            self.log.add(StageRecord(stage=stage, status="no_provider", error=str(exc)[:300]))
            raise
        except AIProviderError as exc:  # lỗi riêng của request (bị chặn, cắt cụt, 400, lỗi tạm thời kéo dài)
            self.log.add(StageRecord(stage=stage, status=type(exc).__name__, error=str(exc)[:300]))
            raise
        self.log.add(StageRecord(stage=stage, provider=response.provider, model=response.model,
                                 input_tokens=response.input_tokens, output_tokens=response.output_tokens,
                                 latency_ms=response.latency_ms))
        return response

    def _repair(self, stage: str, raw: str, error: str, schema: str) -> AIResponse:
        """One bounded repair round-trip when a model returns malformed JSON."""
        prompt = RenderedPrompt(
            system=(self.prompts.shared_rules + "\n\nBạn là công cụ sửa JSON. Chỉ trả về MỘT đối tượng JSON hợp lệ "
                    "theo đúng schema, giữ nguyên nội dung ngữ nghĩa, không thêm lời giải thích."),
            user=(f"Lỗi phát hiện: {error}\n\nMẫu JSON bắt buộc (giữ đúng tên khóa và kiểu dữ liệu):\n{schema}\n\n"
                  f"Nội dung cần sửa (giữ nguyên ý):\n{raw[:24000]}"),
            meta={"max_output_tokens": max(2000, min(12000, len(raw) // 2 + 1000)), "temperature": 0.0},
        )
        response = self._send(f"{stage}:json_repair", prompt, json_mode=True)
        self.log.records[-1].repaired = True
        return response

    def run_json(self, stage: str, model: type[T], context: dict[str, Any]) -> T:
        schema = json_template(model)
        prompt = self.prompts.render(stage, {**context, "schema": schema})
        return self.run_prompt_json(stage, model, prompt, schema=schema)

    def run_prompt_json(self, stage: str, model: type[T], prompt: RenderedPrompt, *, schema: str | None = None) -> T:
        """A prebuilt prompt (focused helper requests such as the meta-description length fix) -> validated model,
        with the same single JSON-repair round-trip as ``run_json``."""
        schema = schema or json_template(model)
        response = self._send(stage, prompt, json_mode=True)
        try:
            return parse_model(response.text, model)
        except AIInvalidOutput as exc:
            log.warning("%s trả về JSON không hợp lệ (%s) -> yêu cầu sửa 1 lần", stage, exc)
            repaired = self._repair(stage, response.text, str(exc), schema)
            return parse_model(repaired.text, model)

    def run_combined(self, stages: list[str], models: dict[str, type[BaseModel]], context: dict[str, Any],
                     *, user_stage: str, schema: str, extra_user: str = "") -> dict[str, BaseModel | None]:
        """Several stages in one request. Each stage key must be present (see ``validate_combined``);
        otherwise one bounded JSON repair round-trip, then ``AIInvalidOutput``. When the Topic Analyst
        vetoes the topic, ``result["editorial_strategist"]`` may be None."""
        prompt = self.prompts.render_combined(stages, context, combined_schema=schema, user_stage=user_stage,
                                              extra_user=extra_user)
        label = "+".join(stages)
        response = self._send(label, prompt, json_mode=True)
        try:
            return validate_combined(extract_json(response.text), stages, models)
        except (AIInvalidOutput, ValueError) as exc:
            log.warning("Phản hồi gộp %s không hợp lệ (%s) -> yêu cầu sửa 1 lần", label, exc)
            repaired = self._repair(label, response.text, str(exc)[:500], schema)
            try:
                return validate_combined(extract_json(repaired.text), stages, models)
            except AIInvalidOutput:
                raise
            except ValueError as err:
                raise AIInvalidOutput(f"Phản hồi gộp sai schema: {err}") from err

    def run_markdown(self, stage: str, context: dict[str, Any], *, max_output_tokens: int | None = None) -> AIResponse:
        prompt = self.prompts.render(stage, context)
        return self._send(stage, prompt, json_mode=False, max_output_tokens=max_output_tokens)
