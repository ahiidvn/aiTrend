"""Google Trends daily trending searches (RSS) — a *signal* source for Search Demand.

Only the published "approx traffic" buckets are used (e.g. "2K+" -> 2000); nothing is
extrapolated into search volume.
"""

from __future__ import annotations

import re

from lxml import etree

from src.collectors.base import BaseCollector
from src.core.errors import CollectorError
from src.core.models import CollectedItem, TrendingQuery
from src.utils.text import collapse_ws
from src.utils.timeutil import parse_datetime

_HT_NS = "https://trends.google.com/trending/rss"


def parse_traffic(value: str | None) -> int | None:
    """'200+' -> 200, '2K+' -> 2000, '1,5M+' -> 1500000, '20,000+' -> 20000."""
    if not value:
        return None
    text = value.strip().upper().replace("+", "").replace(" ", "")
    match = re.fullmatch(r"([\d.,]+)([KMB]?)", text)
    if not match:
        return None
    number, unit = match.groups()
    if unit and re.fullmatch(r"\d+[.,]\d+", number):
        number = number.replace(",", ".")
    else:
        number = number.replace(",", "").replace(".", "")
    try:
        base = float(number)
    except ValueError:
        return None
    return int(base * {"": 1, "K": 1_000, "M": 1_000_000, "B": 1_000_000_000}[unit])


class GoogleTrendsCollector(BaseCollector):
    def collect(self) -> list[CollectedItem]:
        return []  # signal-only source

    def collect_trends(self) -> list[TrendingQuery]:
        result = self.fetch(self.source.url, cache_ttl_minutes=55)
        if not result.ok:
            raise CollectorError(result.describe())
        parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=False, recover=True)
        try:
            root = etree.fromstring(result.content, parser=parser)
        except etree.XMLSyntaxError as exc:
            raise CollectorError(f"XML không hợp lệ: {exc}") from exc
        if root is None:
            raise CollectorError("RSS rỗng")
        geo = str(self.options.get("geo", "VN"))
        trends: list[TrendingQuery] = []
        for item in root.iter("item"):
            title = collapse_ws(item.findtext("title") or "")
            if not title:
                continue
            news = [collapse_ws(n.findtext(f"{{{_HT_NS}}}news_item_title") or "")
                    for n in item.findall(f"{{{_HT_NS}}}news_item")]
            trends.append(
                TrendingQuery(
                    geo=geo,
                    query=title,
                    approx_traffic=parse_traffic(item.findtext(f"{{{_HT_NS}}}approx_traffic")),
                    published_at=parse_datetime(item.findtext("pubDate")).value,
                    news_titles=[n for n in news if n][:5],
                )
            )
        return trends
