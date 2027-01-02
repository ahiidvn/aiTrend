"""Sitemap, JSON-LD listing and HTML listing collectors (lower-priority methods).

Sitemaps rarely carry trustworthy publication dates (e.g. anthropic.com stamps every
URL with the rebuild time), so the sitemap collector tracks a baseline of known URLs,
treats unseen URLs as new and reads the real publication date from each new page's
JSON-LD / meta tags — never from <lastmod> unless ``trust_lastmod`` is set.

Baseline (data/state/sitemap-baseline/<source>.json, v2): ``{url_key: {"first_seen", "fetched"}}``.
A URL only becomes "known" once its page was actually fetched (or failed permanently);
URLs beyond ``max_new_pages`` or hit by a transient error stay pending for later runs, and
URLs first seen within the run window are re-read on re-runs (served from the HTTP cache),
so re-running a workflow never loses items. URLs listed in a sitemap are untrusted input:
they are fetched with the SSRF guard and only when they belong to the source's own site.
"""

from __future__ import annotations

import re
from datetime import timedelta
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from lxml import etree

from src.collectors.base import BaseCollector
from src.core.errors import CollectorError
from src.core.models import CollectedItem
from src.extractors.article import extract_article
from src.extractors.jsonld import extract_page_metadata
from src.utils.fileio import atomic_write_json, read_json
from src.utils.http import FetchResult
from src.utils.timeutil import isoformat, parse_iso
from src.utils.urls import canonicalize_url, is_http_url, registrable_domain, url_key

_SM_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
BASELINE_VERSION = 2
PENDING_RETRY_DAYS = 3  # URL mới nhưng tải trang lỗi tạm thời: thử lại tối đa trong 3 ngày


def parse_sitemap(content: bytes) -> tuple[list[tuple[str, str | None]], list[str]]:
    """Return ([(loc, lastmod)], [child sitemap URLs])."""
    parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=True)
    root = etree.fromstring(content, parser=parser)
    if root is None:
        return [], []
    urls, children = [], []
    tag = etree.QName(root).localname
    if tag == "sitemapindex":
        for node in root.iter(f"{_SM_NS}sitemap", "sitemap"):
            loc = (node.findtext(f"{_SM_NS}loc") or node.findtext("loc") or "").strip()
            if loc:
                children.append(loc)
    else:
        for node in root.iter(f"{_SM_NS}url", "url"):
            loc = (node.findtext(f"{_SM_NS}loc") or node.findtext("loc") or "").strip()
            lastmod = (node.findtext(f"{_SM_NS}lastmod") or node.findtext("lastmod") or "").strip() or None
            if loc:
                urls.append((loc, lastmod))
    return urls, children


def _permanent_failure(page: FetchResult) -> bool:
    """Blocked (robots/SSRF/paywall/too large) or a definitive 4xx: do not retry the page."""
    return bool(page.blocked) or (400 <= page.status < 500 and page.status not in (408, 425, 429))


class SitemapCollector(BaseCollector):
    def _baseline_path(self):
        return self.ctx.state_dir / "sitemap-baseline" / f"{self.source.id}.json"

    def _site_domains(self) -> set[str]:
        domains = {registrable_domain(self.source.domain)}
        host = urlsplit(self.source.url).hostname
        if host:
            domains.add(registrable_domain(host))
        return domains

    def _same_site(self, url: str, domains: set[str]) -> bool:
        return is_http_url(url) and registrable_domain(url) in domains

    def _load_baseline(self) -> tuple[dict[str, dict], bool]:
        """Return ({url_key: entry}, first_run). Accepts the legacy list format (all known)."""
        data = read_json(self._baseline_path(), default=None)
        urls = data.get("urls") if isinstance(data, dict) else None
        if isinstance(urls, list):
            return {str(k): {"first_seen": None, "fetched": True} for k in urls}, not urls
        if isinstance(urls, dict):
            return {str(k): v for k, v in urls.items() if isinstance(v, dict)}, not urls
        return {}, True

    def collect(self) -> list[CollectedItem]:
        result = self.fetch(self.source.url, cache_ttl_minutes=55)
        if not result.ok:
            raise CollectorError(result.describe())
        domains = self._site_domains()
        urls, children = parse_sitemap(result.content)
        children = [c for c in children if self._same_site(c, domains)]
        patterns = [re.compile(p) for p in self.options.get("include_patterns", [])]
        if patterns and len(children) > 5:
            # Lọc trước rồi mới cắt 5: sitemap con khớp mẫu ở vị trí thứ 6 trở đi trước đây không bao giờ được đọc.
            children = [c for c in children if any(p.search(c) for p in patterns)] or children
        for child in children[:5]:
            sub = self.fetch(child, cache_ttl_minutes=55, untrusted=True)
            if sub.ok:
                urls.extend(parse_sitemap(sub.content)[0])
        # URL trong sitemap là dữ liệu không tin cậy: chỉ nhận URL thuộc chính website của nguồn
        urls = [(u, m) for u, m in urls if self._same_site(u, domains)]
        if patterns:
            urls = [(u, m) for u, m in urls if any(p.search(u) for p in patterns)]
        # Bỏ trang danh mục (ví dụ /news) — chỉ giữ URL bài viết
        urls = [(u, m) for u, m in urls if not re.search(r"/(news|blog)/?$", u)]
        if not urls:
            return []

        now = self.ctx.now
        baseline, first_run = self._load_baseline()
        max_pages = int(self.options.get("max_new_pages", 6))
        trust_lastmod = bool(self.options.get("trust_lastmod", False))
        window = timedelta(hours=self.ctx.config.settings.run.window_hours)

        current: dict[str, tuple[str, str | None]] = {}
        for url, lastmod in urls:
            current.setdefault(url_key(url), (url, lastmod))
        if first_run:
            # Lần đầu: mọi URL đều "mới" -> chỉ đọc max_pages URL có lastmod mới nhất, phần còn lại coi là đã biết.
            ordered = sorted(current, key=lambda k: current[k][1] or "", reverse=True)
            fresh = set(ordered[:max_pages])
            for key in current:
                baseline[key] = {"first_seen": isoformat(now) if key in fresh else None, "fetched": key not in fresh}
        else:
            for key in current:
                baseline.setdefault(key, {"first_seen": isoformat(now), "fetched": False})

        def first_seen(key: str):
            return parse_iso(baseline[key].get("first_seen"))

        def seen_within_window(key: str) -> bool:
            seen = first_seen(key)
            return seen is not None and now - seen <= window

        pending = [k for k in current if not baseline[k].get("fetched")]
        pending.sort(key=lambda k: (current[k][1] or "", baseline[k].get("first_seen") or ""), reverse=True)
        # Chạy lại workflow: URL mới thấy trong cửa sổ vẫn được đọc lại (trang đã nằm trong HTTP cache)
        recent = [k for k in current if baseline[k].get("fetched") and seen_within_window(k)]
        candidates = pending[:max_pages] + recent[:max_pages]

        items: list[CollectedItem] = []
        for key in candidates:
            url, lastmod = current[key]
            entry = baseline[key]
            page = self.fetch(url, cache_ttl_minutes=24 * 60, untrusted=True)
            if not page.ok:
                seen = first_seen(key)
                if _permanent_failure(page) or (seen is not None and now - seen > timedelta(days=PENDING_RETRY_DAYS)):
                    entry.update(fetched=True, error=page.describe()[:120])
                continue  # lỗi tạm thời: giữ trạng thái chờ, thử lại ở lần chạy sau
            entry["fetched"] = True
            entry.pop("error", None)
            extracted = extract_article(page.content, url, final_url=page.final_url or url)
            # Giữ chuỗi ngày gốc để build_item parse theo múi giờ của nguồn và ghi đúng độ tin cậy
            # (date_only/exact...) thay vì tuần tự hóa lại thành một mốc "chính xác".
            published_raw = extracted.published.raw if extracted.published else None
            item = self.build_item(
                title=extracted.title,
                url=url,
                canonical=extracted.canonical_url,
                published=published_raw,
                published_fallback=lastmod if trust_lastmod else None,
                updated=extracted.modified.raw if extracted.modified else None,
                author=extracted.author,
                summary_text=extracted.description or extracted.text[:600],
                tags=extracted.keywords,
                paywalled=extracted.paywalled,
                extraction_method="sitemap+jsonld",
            )
            if item:
                item.code_snippets = extracted.code_snippets
                item.outbound_links = extracted.outbound_links
                items.append(item)

        if not self.ctx.dry_run:
            atomic_write_json(self._baseline_path(), {
                "source_id": self.source.id, "version": BASELINE_VERSION, "updated_at": isoformat(now),
                "urls": dict(sorted(baseline.items())),
            })
        return items


class JsonLdListingCollector(BaseCollector):
    """Listing page exposing an ItemList / Article objects in JSON-LD."""

    def collect(self) -> list[CollectedItem]:
        result = self.fetch(self.source.url, cache_ttl_minutes=55)
        if not result.ok:
            raise CollectorError(result.describe())
        meta = extract_page_metadata(result.content, self.source.url)
        items: list[CollectedItem] = []
        for entry in meta.item_list[: self.max_items]:
            url = urljoin(self.source.url, entry["url"])
            item = self.build_item(
                title=entry.get("name"),
                url=url,
                published=entry.get("datePublished"),
                extraction_method="jsonld",
            )
            if item:
                items.append(item)
        return items


class HtmlListingCollector(BaseCollector):
    """Last-resort HTML extraction using CSS selectors from ``options`` (robots.txt enforced)."""

    def collect(self) -> list[CollectedItem]:
        item_selector = self.options.get("item_selector")
        if not item_selector:
            raise CollectorError("html_listing cần options.item_selector")
        result = self.fetch(self.source.url, cache_ttl_minutes=55)
        if not result.ok:
            raise CollectorError(result.describe())
        soup = BeautifulSoup(result.content, "lxml")
        link_sel = self.options.get("link_selector", "a")
        title_sel = self.options.get("title_selector")
        date_sel = self.options.get("date_selector")
        items: list[CollectedItem] = []
        for node in soup.select(item_selector)[: self.max_items]:
            link = node.select_one(link_sel)
            if not link or not link.get("href"):
                continue
            title_node = node.select_one(title_sel) if title_sel else link
            date_node = node.select_one(date_sel) if date_sel else None
            date_value = None
            if date_node is not None:
                date_value = date_node.get("datetime") or date_node.get_text(" ", strip=True)
            item = self.build_item(
                title=title_node.get_text(" ", strip=True) if title_node else None,
                url=canonicalize_url(link["href"], base=result.final_url or self.source.url),
                published=date_value,
                extraction_method="html",
            )
            if item:
                items.append(item)
        return items
