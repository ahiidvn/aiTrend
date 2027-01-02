"""RSS / Atom collector (feedparser) with defensive date handling."""

from __future__ import annotations

import warnings

import feedparser

from src.collectors.base import BaseCollector
from src.core.errors import CollectorError
from src.core.models import CollectedItem, Engagement


def _int(value: object) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return None


def _entry_time(entry: feedparser.FeedParserDict) -> tuple:
    """Sort key: parsed published (else updated) time; () — sorts last when reversed — for undated entries."""
    keys = set(entry.keys())
    parsed = entry["published_parsed"] if "published_parsed" in keys else None
    if parsed is None and "updated_parsed" in keys:
        parsed = entry["updated_parsed"]
    return tuple(parsed[:6]) if parsed else ()


class RSSCollector(BaseCollector):
    def parse_feed(self) -> feedparser.FeedParserDict:
        result = self.fetch(self.source.url)
        if result.blocked:
            raise CollectorError(f"bị chặn ({result.blocked}, HTTP {result.status})")
        if not result.ok:
            raise CollectorError(result.describe())
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            feed = feedparser.parse(result.content)
        if not feed.entries:
            if feed.bozo:
                raise CollectorError(f"feed không hợp lệ: {type(feed.bozo_exception).__name__}")
            return feed
        return feed

    def collect(self) -> list[CollectedItem]:
        feed = self.parse_feed()
        feed_rights = feed.feed.get("rights") if feed.get("feed") else None
        items: list[CollectedItem] = []
        # Mới nhất trước rồi mới cắt max_items: vài feed (Product Hunt) không xếp theo ngày — mục mới ở vị trí 14, mục
        # sau vị trí 30 trước đây không bao giờ được đọc. Mục không có ngày giữ thứ tự gốc, đứng sau.
        entries = sorted(feed.entries, key=_entry_time, reverse=True)
        for entry in entries[: self.max_items]:
            keys = set(entry.keys())  # tránh fallback "updated"->"published" (đã deprecated) của feedparser
            updated = entry["updated"] if "updated" in keys else None
            # Ưu tiên chuỗi ngày gốc để áp dụng múi giờ mặc định của nguồn (feedparser coi
            # ngày không có múi giờ là UTC — sai với các báo Việt Nam); nếu chuỗi gốc không đọc
            # được thì mới dùng giá trị feedparser đã parse (UTC).
            published = entry.get("published") or updated or entry.get("created")
            parsed_struct = entry.get("published_parsed") or (entry["updated_parsed"] if "updated_parsed" in keys
                                                              else None)
            if not published:
                published = parsed_struct
            content_html = None
            if entry.get("content"):
                content_html = entry["content"][0].get("value")
            comments = _int(entry.get("slash_comments"))
            engagement = Engagement(platform="rss_comments", comments=comments) if comments is not None \
                else Engagement()
            tags = [t.get("term") for t in entry.get("tags", []) if t.get("term")]
            link = entry.get("feedburner_origlink") or entry.get("link")
            item = self.build_item(
                title=entry.get("title"),
                url=link,
                published=published,
                updated=updated if updated != published else None,
                author=entry.get("author"),
                summary_html=entry.get("summary") or entry.get("description"),
                content_html=content_html,
                tags=tags,
                engagement=engagement,
                license=entry.get("rights") or feed_rights or None,
                raw={"feed_title": feed.feed.get("title") if feed.get("feed") else None},
                extraction_method="rss",
                published_fallback=parsed_struct,
            )
            if item:
                items.append(item)
        return items
