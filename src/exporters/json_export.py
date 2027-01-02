"""metadata.json, research.json (sources, facts, provenance, verification) and quality-report.json."""

from __future__ import annotations

from typing import Any

from src.core.models import GeneratedArticle, ResearchDossier, TopicCluster
from src.research.code_registry import ensure_code_registry
from src.research.evidence import independent_source_count
from src.utils.fileio import dumps
from src.utils.text import sha256_hex
from src.utils.timeutil import isoformat, utcnow


def metadata_json(article: GeneratedArticle) -> str:
    return dumps(article.metadata.model_dump(mode="json")) + "\n"


def _code_sample_record(sample: Any) -> dict[str, Any]:
    """Registry entry for research.json: full code only when the licence allows reuse; otherwise metadata,
    a short excerpt and a hash (the repository must not accumulate copies of restricted code)."""
    data = sample.model_dump(mode="json")
    if not sample.reusable:
        code = data.pop("code", "") or ""
        data["code_excerpt"] = code[:200] + ("…" if len(code) > 200 else "")
        data["code_sha256"] = sha256_hex(code)
        data["code_chars"] = len(code)
    return data


def dossier_payload(dossier: ResearchDossier, cluster: TopicCluster | None = None) -> dict[str, Any]:
    sources = []
    for src in dossier.sources:
        data = src.model_dump(mode="json", exclude={"text", "code_snippets"})
        data["code_snippets"] = len(src.code_snippets)  # chi tiết từng mẫu nằm ở "code_samples" (mã C#)
        sources.append(data)
    payload: dict[str, Any] = {
        "generated_at": isoformat(utcnow()),
        "topic_id": dossier.topic_id,
        "main_event": dossier.main_event,
        "what_is_new_today": dossier.what_is_new_today,
        "background": dossier.background,
        "verified_facts": [f.model_dump(mode="json") for f in dossier.verified_facts],
        "notable_changes": dossier.notable_changes,
        "consensus_views": dossier.consensus_views,
        "opposing_views": dossier.opposing_views,
        "reader_value": dossier.reader_value,
        "limitations_risks": dossier.limitations_risks,
        "open_questions": dossier.open_questions,
        "angles": dossier.angles,
        "unsupported_claims": dossier.unsupported_claims,
        "predictions": dossier.predictions,
        "conflicts": [c.model_dump(mode="json") for c in dossier.conflicts],
        "sources": sources,
        "code_samples": [_code_sample_record(s) for s in ensure_code_registry(dossier)],
        "provenance": {
            "synthesis_by": dossier.synthesis_by,
            "deterministic_only": dossier.deterministic_only,
            "verified_sources": len(dossier.verified_sources()),
            "independent_sources": independent_source_count(dossier),
            "total_sources": len(dossier.sources),
            "policy": "Chỉ lưu đoạn trích ngắn (excerpt) của nguồn; toàn văn chỉ dùng tạm trong bộ nhớ khi nghiên cứu. "
                      "Code/prompt mẫu: lưu nguyên văn chỉ khi giấy phép cho phép tái sử dụng.",
        },
        "notes": dossier.notes,
    }
    if cluster is not None:
        payload["topic"] = {
            "cluster_id": cluster.cluster_id,
            "title": cluster.title,
            "category": cluster.category,
            "track": cluster.track,
            "keywords": cluster.keywords,
            "entities": cluster.entities,
            "event_fingerprint": cluster.event_fingerprint,
            "trend": cluster.trend.model_dump(mode="json"),
            "dedup": cluster.dedup.model_dump(mode="json") if cluster.dedup else None,
            "items": [
                {
                    "title": i.title, "url": i.canonical_url, "source": i.source_name,
                    "published_at": isoformat(i.published_at), "date_confidence": i.date_confidence,
                    "engagement": i.engagement.model_dump(mode="json", exclude_none=True),
                    "license": i.license, "injection_flags": i.injection_flags,
                }
                for i in cluster.items
            ],
        }
    return payload


def research_json(article: GeneratedArticle, cluster: TopicCluster | None = None) -> str:
    payload = dossier_payload(article.dossier, cluster)
    payload["verification_report"] = {
        "citations_checks": [c.model_dump(mode="json") for c in article.quality.checks
                             if c.name in ("facts_sourced", "no_fabricated_citations", "research_sources")],
        "code_verification": article.metadata.code_verification,
    }
    # Bài hoàn chỉnh không đánh dấu nguồn từng ý; bản đồ dưới đây giúp chủ website đối chiếu
    # từng đoạn chứa dữ kiện với nguồn tương ứng khi kiểm duyệt.
    payload["citation_map"] = article.citation_map
    if article.topic_analysis:
        payload["topic_analysis"] = article.topic_analysis.model_dump(mode="json")
    if article.strategy:
        payload["editorial_strategy"] = article.strategy.model_dump(mode="json")
    return dumps(payload) + "\n"


def quality_json(article: GeneratedArticle) -> str:
    data = article.quality.model_dump(mode="json")
    if article.seo:
        data["seo_package"] = article.seo.model_dump(mode="json")
    return dumps(data) + "\n"
