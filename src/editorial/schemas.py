"""Structured outputs specific to editorial stages (others live in src.core.models)."""

from __future__ import annotations

import json
from typing import ClassVar

from src.ai_providers.jsonparse import json_template
from src.core.models import (
    AIQualityReview,
    Conflict,
    CriticalReview,
    EditorialStrategy,
    Fact,
    Model,
    SEOPackage,
    TopicAnalysis,
)


class ResearchSynthesis(Model):
    _drop_placeholders: ClassVar[bool] = True  # bỏ mục "Không có"/"N/A" khỏi các danh sách
    main_event: str = ""
    what_is_new_today: str = ""
    background: str = ""
    verified_facts: list[Fact] = []
    notable_changes: list[str] = []
    consensus_views: list[str] = []
    opposing_views: list[str] = []
    reader_value: str = ""
    limitations_risks: list[str] = []
    open_questions: list[str] = []
    angles: list[str] = []
    unsupported_claims: list[str] = []
    predictions: list[str] = []
    conflicts: list[Conflict] = []
    warnings: list[str] = []


class MetaCandidates(Model):
    """Output of the focused meta-description length fix (one small request, no article in context)."""

    meta_description_candidates: list[str] = []


STAGE_MODELS: dict[str, type[Model]] = {
    "topic_analyst": TopicAnalysis,
    "researcher": ResearchSynthesis,
    "editorial_strategist": EditorialStrategy,
    "critical_reviewer": CriticalReview,
    "seo_editor": SEOPackage,
    "quality_reviewer": AIQualityReview,
}


def combined_schema(stages: list[str]) -> str:
    """Example-shaped template for an economy-mode combined response {stage: <stage output>}."""
    skeleton = {stage: json.loads(json_template(STAGE_MODELS[stage])) for stage in stages}
    return json.dumps(skeleton, ensure_ascii=False, indent=1)
