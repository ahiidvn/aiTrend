"""output/index.json — rebuilt from disk on every run so it is always consistent.

Contains only editorial data (no API keys, tokens, internal paths or raw errors with
secrets). Paths are relative to the output directory so the dashboard works both from
GitHub Pages and from a local copy.
"""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any

from src.core.config import AppConfig
from src.utils.fileio import atomic_write_json, read_json
from src.utils.log import redact
from src.utils.timeutil import isoformat, utcnow

DATE_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SCHEMA_VERSION = 1


def _rel(path: Path, base: Path) -> str:
    return path.relative_to(base).as_posix()


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _dicts(value: Any) -> list[dict[str, Any]]:
    """Entries of a JSON list that are objects — one hand-edited/corrupt file must not break the whole index."""
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _article_entry(folder: Path, base: Path) -> dict[str, Any] | None:
    meta = read_json(folder / "metadata.json")
    if not isinstance(meta, dict) or not meta.get("id"):
        return None
    quality = _dict(read_json(folder / "quality-report.json", default={}))
    research = _dict(read_json(folder / "research.json", default={}))
    sources = [
        {"id": s.get("sid"), "title": s.get("title"), "url": s.get("canonical_url"),
         "publisher": s.get("publisher"), "type": s.get("source_type"), "verified": s.get("verified")}
        for s in _dicts(research.get("sources")) if s.get("verified")
    ]
    files = {name: _rel(folder / name, base) for name in
             ("article.md", "article.html", "metadata.json", "research.json", "quality-report.json")
             if (folder / name).exists()}
    extra = [_rel(p, base) for sub in ("code", "prompts") if (folder / sub).is_dir()
             for p in sorted((folder / sub).iterdir())]
    return {
        "id": meta["id"],
        "date": folder.parent.name,
        "slug": meta.get("slug"),
        "title": meta.get("title"),
        "meta_description": meta.get("meta_description"),
        "meta_description_length": meta.get("meta_description_length"),
        "excerpt": meta.get("excerpt"),
        "category": meta.get("category"),
        "category_name": meta.get("category_name"),
        "track": meta.get("track"),
        "track_name": meta.get("track_name"),
        "tags": meta.get("tags", []),
        "status": meta.get("status"),
        "trend_score": meta.get("trend_score"),
        "quality_score": meta.get("quality_score"),
        "confidence_score": meta.get("confidence_score"),
        "word_count": meta.get("word_count"),
        "created_at": meta.get("created_at"),
        "ai_provider": meta.get("ai_provider"),
        "ai_model": meta.get("ai_model"),
        "source_count": meta.get("source_count"),
        "view_count": meta.get("view_count"),
        "popularity_method": meta.get("popularity_method"),
        "primary_keyword": meta.get("primary_keyword"),
        "featured_image_prompt": meta.get("featured_image_prompt"),
        "featured_image_alt": meta.get("featured_image_alt"),
        "suggested_internal_links": meta.get("suggested_internal_links", []),
        "files": files,
        "extra_files": extra,
        "sources": sources,
        "quality": {
            "total": quality.get("total_score"),
            "threshold": quality.get("threshold"),
            "passed": quality.get("passed"),
            "status": quality.get("status"),
            "revision_count": quality.get("revision_count"),
            "criteria": quality.get("criteria", {}),
            "checks": [{"name": c.get("name"), "passed": c.get("passed"), "mandatory": c.get("mandatory"),
                        "details": redact(str(c.get("details", "")))[:400]} for c in _dicts(quality.get("checks"))],
            "failure_reasons": [redact(str(r))[:300] for r in quality.get("failure_reasons", [])],
            "manual_review_items": [redact(str(r))[:300] for r in quality.get("manual_review_items", [])],
        },
    }


def _research_entry(folder: Path, base: Path) -> dict[str, Any] | None:
    data = read_json(folder / "research.json")
    if not isinstance(data, dict):
        return None
    topic = _dict(data.get("topic"))
    outcome = _dict(data.get("outcome"))
    return {
        "date": folder.parent.name,
        "slug": folder.name,
        "title": topic.get("title") or data.get("main_event"),
        "category": topic.get("category"),
        "track": topic.get("track"),
        "trend_score": _dict(topic.get("trend")).get("trend_score"),
        "status": outcome.get("status", "researched"),
        "reason": redact(str(outcome.get("reason", "")))[:300],
        "sources": len([s for s in _dicts(data.get("sources")) if s.get("verified")]),
        "file": _rel(folder / "research.json", base),
    }


def build_index(config: AppConfig) -> dict[str, Any]:
    output = config.path("output_dir")
    articles_dir = config.path("articles_dir")
    research_dir = config.path("research_dir")
    reports_dir = config.path("reports_dir")
    articles: list[dict[str, Any]] = []
    if articles_dir.exists():
        for day in sorted((d for d in articles_dir.iterdir() if d.is_dir() and DATE_DIR.match(d.name)), reverse=True):
            for folder in sorted(day.iterdir()):
                if folder.is_dir():
                    entry = _article_entry(folder, output)
                    if entry:
                        articles.append(entry)
    articles.sort(key=lambda a: a.get("created_at") or "", reverse=True)
    research: list[dict[str, Any]] = []
    if research_dir.exists():
        for day in sorted((d for d in research_dir.iterdir() if d.is_dir() and DATE_DIR.match(d.name)), reverse=True):
            for folder in sorted(day.iterdir()):
                if folder.is_dir():
                    entry = _research_entry(folder, output)
                    if entry:
                        research.append(entry)
    runs: list[dict[str, Any]] = []
    if reports_dir.exists():
        for report in sorted(reports_dir.rglob("run-*.json"), reverse=True):
            data = read_json(report)
            if isinstance(data, dict):
                runs.append({
                    "run_id": data.get("run_id"), "trigger": data.get("trigger"),
                    "started_at": data.get("started_at"), "finished_at": data.get("finished_at"),
                    "status": data.get("status"), "candidates": data.get("candidates"),
                    "window": data.get("candidates_window"), "phases_ms": data.get("phases_ms", {}),
                    "clusters": data.get("clusters"), "articles": len(data.get("articles", [])),
                    "researched": len(data.get("researched_topics", [])), "ai_status": data.get("ai_status"),
                    "schedule": data.get("schedule", {}), "options": data.get("options", {}),
                    "providers": [{"provider": u.get("provider"), "model": u.get("model"),
                                   "requests": u.get("requests"), "input_tokens": u.get("input_tokens"),
                                   "output_tokens": u.get("output_tokens"),
                                   "estimated_cost_usd": u.get("estimated_cost_usd")}
                                  for u in data.get("provider_usage", [])],
                    "report": _rel(report, output),
                })
    runs.sort(key=lambda r: r.get("started_at") or "", reverse=True)
    return assemble_index(config, articles, research, runs)


def assemble_index(config: AppConfig, articles: list[dict[str, Any]], research: list[dict[str, Any]],
                   runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Index document from already-collected entries (empty lists = fresh installation)."""
    status_counts = Counter(a.get("status") for a in articles)
    provider_counts = Counter(a.get("ai_provider") for a in articles if a.get("ai_provider"))
    scores = [a["quality_score"] for a in articles if isinstance(a.get("quality_score"), int | float)]
    project = config.settings.project
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": isoformat(utcnow()),
        "site": {"name": project.name, "website": project.website, "author": project.author,
                 "slogan": project.slogan},
        "timezone": project.timezone,
        "retention_days": config.settings.retention.keep_days,
        "dates": sorted({a["date"] for a in articles} | {r["date"] for r in research}, reverse=True),
        "stats": {
            "articles_total": len(articles),
            "by_status": dict(status_counts),
            "by_category": dict(Counter(a.get("category") for a in articles)),
            "rejected": status_counts.get("rejected", 0),
            "topics_researched": len(articles) + len(research),
            "providers_used": dict(provider_counts),
            "avg_quality": round(sum(scores) / len(scores), 1) if scores else None,
            "quality_threshold": config.settings.editorial.quality_threshold,
        },
        "last_run": runs[0] if runs else None,
        "runs": runs[:30],
        "articles": articles,
        "research": research,
    }


def write_index(config: AppConfig) -> dict[str, Any]:
    index = build_index(config)
    atomic_write_json(config.path("index_file"), index)
    return index
