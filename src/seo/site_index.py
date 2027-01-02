"""Index of articles that really exist on ahi.id.vn (Blogger feed, sitemap fallback).

Used for duplicate detection against the live site and for internal-link suggestions:
only URLs present in this index can ever be suggested — never invented ones.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src.collectors.listing import parse_sitemap
from src.core.config import SiteIndexSettings
from src.core.models import InternalLink
from src.utils.fileio import atomic_write_json, read_json
from src.utils.http import HttpClient
from src.utils.log import get_logger
from src.utils.text import collapse_ws, html_to_text, normalize_for_match, truncate_on_word
from src.utils.timeutil import isoformat, parse_iso, utcnow
from src.utils.urls import canonicalize_url

log = get_logger(__name__)


@dataclass
class SitePost:
    url: str
    title: str
    published: str | None = None
    labels: list[str] = field(default_factory=list)
    summary: str = ""

    def text(self) -> str:
        return f"{self.title}. {' '.join(self.labels)}. {self.summary}"


def _slug_title(url: str) -> str:
    path = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    return path.removesuffix(".html").replace("-", " ").strip()


class SiteIndex:
    def __init__(self, settings: SiteIndexSettings, history_dir: Path):
        self.settings = settings
        self.path = Path(history_dir) / "site-index.json"
        self.posts: list[SitePost] = []
        self.fetched_at: str | None = None
        self.source: str | None = None

    # ------------------------------------------------------------------ persistence
    def load(self) -> SiteIndex:
        data = read_json(self.path, default={}) or {}
        self.posts = [SitePost(**p) for p in data.get("posts", []) if p.get("url") and p.get("title")]
        self.fetched_at = data.get("fetched_at")
        self.source = data.get("source")
        return self

    def save(self) -> None:
        atomic_write_json(self.path, {
            "fetched_at": self.fetched_at,
            "source": self.source,
            "count": len(self.posts),
            "posts": [p.__dict__ for p in self.posts],
        })

    def is_stale(self) -> bool:
        fetched = parse_iso(self.fetched_at)
        if not fetched:
            return True
        return (utcnow() - fetched).total_seconds() > self.settings.refresh_hours * 3600

    # ------------------------------------------------------------------ refresh
    def refresh(self, http: HttpClient, *, force: bool = False) -> SiteIndex:
        self.load()
        if not force and not self.is_stale() and self.posts:
            return self
        posts = self._from_feed(http)
        source = "blogger_feed"
        if not posts:
            posts = self._from_sitemap(http)
            source = "sitemap"
        if posts:
            self.posts = posts
            self.fetched_at = isoformat(utcnow())
            self.source = source
            self.save()
            log.info("Site index: %d bài từ %s", len(posts), source)
        else:
            log.warning("Không làm mới được site index; dùng bản lưu trước (%d bài)", len(self.posts))
        return self

    def _from_feed(self, http: HttpClient) -> list[SitePost]:
        posts: list[SitePost] = []
        start = 1
        page_size = 150
        while len(posts) < self.settings.max_posts:
            sep = "&" if "?" in self.settings.feed_url else "?"
            url = f"{self.settings.feed_url}{sep}max-results={page_size}&start-index={start}"
            result = http.get(url, cache_ttl_minutes=60)
            if not result.ok:
                break
            try:
                feed = result.json().get("feed", {})
            except ValueError:
                break
            entries = feed.get("entry") or []
            for entry in entries:
                link = next((lk.get("href") for lk in entry.get("link", [])
                             if lk.get("rel") == "alternate"), None)
                title = (entry.get("title") or {}).get("$t", "")
                if not link or not title:
                    continue
                summary = (entry.get("summary") or {}).get("$t") or html_to_text(
                    (entry.get("content") or {}).get("$t", ""))
                posts.append(SitePost(
                    url=canonicalize_url(link),
                    title=collapse_ws(title),
                    published=(entry.get("published") or {}).get("$t"),
                    labels=[c.get("term") for c in entry.get("category", []) if c.get("term")],
                    summary=truncate_on_word(summary, 500),
                ))
            if len(entries) < page_size:
                break
            start += page_size
        return posts

    def _from_sitemap(self, http: HttpClient) -> list[SitePost]:
        result = http.get(self.settings.sitemap_url, cache_ttl_minutes=60)
        if not result.ok:
            return []
        urls, children = parse_sitemap(result.content)
        for child in children[:10]:
            sub = http.get(child, cache_ttl_minutes=60)
            if sub.ok:
                urls.extend(parse_sitemap(sub.content)[0])
        return [SitePost(url=canonicalize_url(u), title=_slug_title(u), published=m)
                for u, m in urls if u.endswith(".html")]

    # ------------------------------------------------------------------ queries
    def urls(self) -> set[str]:
        return {p.url for p in self.posts}

    def suggest_links(self, text: str, *, exclude_urls: set[str] | None = None) -> list[InternalLink]:
        """Most similar existing posts (TF-IDF cosine). Never returns unknown URLs."""
        candidates = [p for p in self.posts if p.url not in (exclude_urls or set())]
        if not candidates or not text.strip():
            return []
        docs = [normalize_for_match(p.text()) for p in candidates]
        vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)
        try:
            matrix = vectorizer.fit_transform([*docs, normalize_for_match(text)])
        except ValueError:
            return []
        sims = cosine_similarity(matrix[-1], matrix[:-1]).ravel()
        ranked = sorted(zip(candidates, sims, strict=True), key=lambda pair: -pair[1])
        links: list[InternalLink] = []
        for post, sim in ranked:
            if sim < self.settings.internal_link_min_similarity:
                break
            links.append(InternalLink(lid=f"L{len(links) + 1}", url=post.url, title=post.title,
                                      similarity=round(float(sim), 4)))
            if len(links) >= self.settings.max_internal_links:
                break
        return links
