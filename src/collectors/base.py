"""Collector base class and normalisation into the unified ``CollectedItem`` schema."""

from __future__ import annotations

import html as html_lib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from src.core.config import AppConfig, SourceConfig
from src.core.models import CollectedItem, Engagement, TrendingQuery
from src.extractors.code import extract_code_snippets, extract_links
from src.research.sanitize import scan_injection
from src.utils.http import FetchResult, HttpClient
from src.utils.text import collapse_ws, html_to_text, is_vietnamese, nfc, short_hash, truncate_on_word
from src.utils.timeutil import DateParseResult, parse_datetime
from src.utils.urls import canonicalize_url, is_http_url, url_key

SUMMARY_MAX_CHARS = 600


@dataclass
class CollectorContext:
    config: AppConfig
    http: HttpClient
    now: datetime
    state_dir: Path
    dry_run: bool = False  # True: không ghi trạng thái bền vững (baseline sitemap, source health)

    def env(self, name: str) -> str | None:
        return self.config.secret(name)


_TAG = re.compile(r"<(/?)([a-zA-Z][\w-]*)([^<>]*)>")
_VOID_TAGS = frozenset({"br", "img", "wbr", "hr"})


def _strip_markup(text: str) -> str:
    """Remove real markup only. Feedparser decodes "&lt;dialog&gt;" to "<dialog>", so a title ABOUT an HTML
    element ("Getting started with the <dialog> element", "<div> vs <span>") must keep it: a tag is markup when it is
    a closing tag, has attributes, is a void tag, or its closing tag appears in the same title ("<b>…</b>")."""
    closing = {m.group(2).lower() for m in _TAG.finditer(text) if m.group(1)}

    def repl(match: re.Match[str]) -> str:
        slash, name, attrs = match.group(1), match.group(2).lower(), match.group(3)
        if slash or attrs.strip() or name in _VOID_TAGS or name in closing:
            return " "
        return match.group(0)

    return _TAG.sub(repl, text)


def clean_title(title: str | None) -> str:
    title = html_lib.unescape(nfc(title or ""))
    return collapse_ws(_strip_markup(title))


class BaseCollector(ABC):
    """One collector instance per source and run."""

    def __init__(self, source: SourceConfig, ctx: CollectorContext):
        self.source = source
        self.ctx = ctx
        self.options: dict[str, Any] = source.options or {}
        self.max_items = int(self.options.get("max_items", ctx.config.settings.run.max_items_per_source))
        self.http: HttpClient = ctx.http

    @abstractmethod
    def collect(self) -> list[CollectedItem]:
        """Return normalised items; raise ``CollectorError`` on unrecoverable failure."""

    def collect_trends(self) -> list[TrendingQuery]:  # pragma: no cover - overridden by signal collectors
        return []

    # ------------------------------------------------------------------ helpers
    def fetch(self, url: str, **kwargs: Any) -> FetchResult:
        return self.http.get(url, **kwargs)

    def parse_date(self, value: Any) -> DateParseResult:
        """Parse a source date with the source's default timezone / day-first options."""
        return parse_datetime(value, default_tz=self.options.get("default_timezone"),
                              dayfirst=bool(self.options.get("dayfirst", False)))

    def build_item(
        self,
        *,
        title: str | None,
        url: str | None,
        published: Any = None,
        updated: Any = None,
        author: str | None = None,
        summary_html: str | None = None,
        summary_text: str | None = None,
        content_html: str | None = None,
        tags: list[str] | tuple[str, ...] = (),
        engagement: Engagement | None = None,
        license: str | None = None,
        canonical: str | None = None,
        paywalled: bool | None = None,
        raw: dict[str, Any] | None = None,
        extraction_method: str | None = None,
        published_fallback: Any = None,
        discussion_url: str | None = None,
    ) -> CollectedItem | None:
        title = clean_title(title)
        if not title or not url or not is_http_url(url):
            return None
        canonical_url = canonicalize_url(canonical or url)
        tz = self.options.get("default_timezone")
        dayfirst = bool(self.options.get("dayfirst", False))
        published_res = self.parse_date(published)
        if published_res.value is None and published_fallback is not None:
            # Chuỗi gốc không đọc được -> dùng giá trị đã parse sẵn của thư viện (vd. feedparser *_parsed),
            # vẫn giữ chuỗi gốc để báo cáo ghi rõ dữ liệu nguồn.
            fallback = self.parse_date(published_fallback)
            if fallback.value is not None:
                fallback.raw = published_res.raw or fallback.raw
                published_res = fallback
        updated_res = parse_datetime(updated, default_tz=tz, dayfirst=dayfirst) if updated else None
        summary = html_to_text(summary_html) if summary_html else nfc(summary_text or "")
        summary = truncate_on_word(summary, SUMMARY_MAX_CHARS) if summary else None
        rich_html = content_html or summary_html
        language = self.source.language
        if language != "vi" and is_vietnamese(f"{title} {summary or ''}"):
            language = "vi"
        flags = scan_injection(f"{title}\n{summary or ''}")
        return CollectedItem(
            id=short_hash(url_key(canonical_url), 16),
            source_id=self.source.id,
            source_name=self.source.name,
            source_domain=self.source.domain,
            source_trust=self.source.trust_score,
            source_priority=self.source.priority,
            source_language=self.source.language,
            extraction_method=extraction_method or self.source.method,
            title=title,
            url=url,
            canonical_url=canonical_url,
            published_at=published_res.value,
            published_at_raw=published_res.raw,
            date_confidence=published_res.confidence,
            updated_at=updated_res.value if updated_res else None,
            author=collapse_ws(author)[:200] if author else None,
            summary=summary,
            tags=[collapse_ws(str(t))[:60] for t in tags if t and str(t).strip()][:20],
            language=language,
            engagement=engagement or Engagement(),
            license=license or self.source.license,
            paywalled=bool(self.source.paywall if paywalled is None else paywalled),
            code_snippets=extract_code_snippets(rich_html, url) if rich_html else [],
            outbound_links=extract_links(rich_html, url, limit=30) if rich_html else [],
            discussion_url=discussion_url if discussion_url and is_http_url(discussion_url) else None,
            injection_flags=flags,
            collected_at=self.ctx.now,
            raw=raw or {},
        )
