"""Related-source discovery helpers (free, official/public APIs; optional web search)."""

from __future__ import annotations

import contextlib
import re
from dataclasses import dataclass
from datetime import timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import parse_qs, quote, urlsplit

from src.utils.http import HttpClient
from src.utils.log import get_logger
from src.utils.text import collapse_ws, html_to_text
from src.utils.timeutil import utcnow

log = get_logger(__name__)


@dataclass
class SearchHit:
    url: str
    title: str
    via: str
    score: float = 0.0
    snippet: str = ""
    extra: dict | None = None


def hn_search(http: HttpClient, query: str, *, days: int = 21, limit: int = 5) -> list[SearchHit]:
    """Hacker News stories matching the query (Algolia API), ranked by points."""
    if not query.strip():
        return []
    since = int((utcnow() - timedelta(days=days)).timestamp())
    result = http.get(
        "https://hn.algolia.com/api/v1/search",
        params={"query": query, "tags": "story", "numericFilters": f"created_at_i>{since}", "hitsPerPage": 20},
        cache_ttl_minutes=60,
    )
    if not result.ok:
        return []
    hits = []
    for hit in result.json().get("hits", []):
        if not hit.get("url") or not hit.get("title"):
            continue
        hits.append(SearchHit(url=hit["url"], title=hit["title"], via="hn_search",
                              score=float(hit.get("points") or 0),
                              extra={"points": hit.get("points"), "comments": hit.get("num_comments")}))
    return sorted(hits, key=lambda h: -h.score)[:limit]


def github_repo_search(http: HttpClient, query: str, *, token: str | None = None, limit: int = 3) -> list[SearchHit]:
    if not query.strip():
        return []
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    # Thứ tự "best match" (mặc định của GitHub) thay vì sort=stars: sắp theo sao luôn đẩy các "awesome list"
    # khổng lồ (README chứa mọi từ khóa) lên đầu. Engine còn lọc liên quan theo thực thể trước khi dùng.
    result = http.get(
        "https://api.github.com/search/repositories",
        params={"q": f"{query} in:name,description,readme", "per_page": 10},
        headers=headers, cache_ttl_minutes=120,
    )
    if not result.ok:
        return []
    hits = []
    for repo in result.json().get("items", []):
        if repo.get("archived") or (repo.get("stargazers_count") or 0) < 50:
            continue
        hits.append(SearchHit(
            url=repo["html_url"], title=f"{repo['full_name']}: {repo.get('description') or ''}".strip(": "),
            via="github_search", score=float(repo.get("stargazers_count") or 0),
            extra={"full_name": repo["full_name"],
                   "license": (repo.get("license") or {}).get("spdx_id"),
                   "stars": repo.get("stargazers_count")},
        ))
    return hits[:limit]


def github_readme(http: HttpClient, full_name: str, *, token: str | None = None) -> str | None:
    headers = {"Accept": "application/vnd.github.raw", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    result = http.get(f"https://api.github.com/repos/{full_name}/readme", headers=headers,
                      cache_ttl_minutes=24 * 60)
    return result.text if result.ok else None


def github_file(http: HttpClient, full_name: str, path: str, *, ref: str | None = None,
                token: str | None = None) -> str | None:
    """Raw content of one repository file through the contents API (github.com disallows /raw/ for crawlers)."""
    headers = {"Accept": "application/vnd.github.raw", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    params = {"ref": ref} if ref and ref.upper() != "HEAD" else None
    result = http.get(f"https://api.github.com/repos/{full_name}/contents/{quote(path)}", headers=headers,
                      params=params, cache_ttl_minutes=24 * 60)
    return result.text if result.ok else None


# Liên kết trong README: mọi đích "](…)" (kể cả liên kết bọc badge) và href HTML; ảnh/badge/neo bị bỏ.
_MD_TARGET = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^\"']*[\"'])?\s*\)")
_HREF = re.compile(r"<a\s[^>]*?href=[\"']([^\"'#][^\"']*)[\"']", re.I)
_IMAGE_TARGET = re.compile(r"\.(?:png|jpe?g|gif|svg|webp|ico|mp4|webm|mov)(?:[?#].*)?$", re.I)
_BADGE_HOSTS = ("img.shields.io", "shields.io", "badgen.net", "badge.fury.io", "api.star-history.com",
                "star-history.com", "codecov.io", "coveralls.io", "user-images.githubusercontent.com",
                "camo.githubusercontent.com", "app.codacy.com", "deepwiki.com")


def readme_links(markdown: str | None, full_name: str, *, limit: int = 40) -> list[str]:
    """Absolute outbound links of a GitHub README (Markdown/HTML). Relative repository paths become
    ``https://github.com/<repo>/blob/HEAD/<path>``; images, badges and in-page anchors are skipped."""
    out: dict[str, None] = {}
    text = markdown or ""
    for target in [m.group(1) for m in _MD_TARGET.finditer(text)] + [m.group(1) for m in _HREF.finditer(text)]:
        target = target.strip()
        if not target or target.startswith(("#", "mailto:", "javascript:", "data:")) or _IMAGE_TARGET.search(target):
            continue
        if target.startswith(("http://", "https://")):
            host = urlsplit(target).hostname or ""
            if any(host == b or host.endswith("." + b) for b in _BADGE_HOSTS):
                continue
            url = target
        else:
            path = target.split("#", 1)[0].removeprefix("./").lstrip("/")
            if not path or path.startswith("../") or "://" in path:
                continue
            url = f"https://github.com/{full_name}/blob/HEAD/{path}"
        out.setdefault(url, None)
        if len(out) >= limit:
            break
    return list(out)


def hn_discussion(http: HttpClient, discussion_url: str, *, max_comments: int = 14,
                  max_words: int = 2200) -> tuple[str, int]:
    """(text, number of comments) of a Hacker News thread via the Algolia items API: the most substantive
    top-level comments (and their first replies), each prefixed with its author, in thread order."""
    item_id = (parse_qs(urlsplit(discussion_url).query).get("id") or [""])[0]
    if not item_id.isdigit():
        return "", 0
    result = http.get(f"https://hn.algolia.com/api/v1/items/{item_id}", cache_ttl_minutes=60)
    if not result.ok:
        return "", 0
    try:
        data = result.json() or {}
    except ValueError:
        return "", 0
    comments: list[tuple[int, str, str]] = []  # (thứ tự, tác giả, nội dung)
    for order, child in enumerate(data.get("children") or []):
        for depth, node in enumerate([child, *((child.get("children") or [])[:1])]):
            text = collapse_ws(html_to_text(node.get("text") or ""))
            if node.get("type") == "comment" and len(text.split()) >= 15:
                comments.append((order * 2 + depth, node.get("author") or "ẩn danh", text))
    # Giữ các bình luận có nội dung nhất, rồi trả lại đúng thứ tự trong luồng.
    chosen = sorted(sorted(comments, key=lambda c: -len(c[2]))[:max_comments], key=lambda c: c[0])
    parts: list[str] = []
    words = 0
    for _, author, text in chosen:
        piece = " ".join(text.split()[:260])
        words += len(piece.split())
        if words > max_words and parts:
            break
        parts.append(f"[Bình luận của {author}] {piece}")
    return "\n\n".join(parts), len(parts)


def github_repo_license(http: HttpClient, full_name: str, *, token: str | None = None) -> str | None:
    """SPDX id of the repository licence ("NOASSERTION"/missing -> None)."""
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    result = http.get(f"https://api.github.com/repos/{full_name}", headers=headers, cache_ttl_minutes=24 * 60)
    if not result.ok:
        return None
    try:
        spdx = ((result.json() or {}).get("license") or {}).get("spdx_id")
    except ValueError:
        return None
    return spdx if spdx and spdx != "NOASSERTION" else None


def wikipedia_summary(http: HttpClient, title: str, *, lang: str = "en") -> SearchHit | None:
    """Wikipedia REST summary. robots.txt is enforced by HttpClient (currently disallowed)."""
    url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{quote(title.replace(' ', '_'))}"
    result = http.get(url, cache_ttl_minutes=24 * 60)
    if not result.ok:
        return None
    data = result.json()
    page = (data.get("content_urls") or {}).get("desktop", {}).get("page")
    if not page:
        return None
    return SearchHit(url=page, title=data.get("title", title), via="wikipedia", snippet=data.get("extract", ""))


def brave_search(http: HttpClient, query: str, api_key: str, *, limit: int = 5) -> list[SearchHit]:
    result = http.request_json(
        "GET",
        f"https://api.search.brave.com/res/v1/web/search?q={quote(query)}&count={limit}",
        headers={"Accept": "application/json", "X-Subscription-Token": api_key},
    )
    if not result.ok:
        log.info("Brave Search lỗi: %s", result.describe())
        return []
    return [SearchHit(url=r["url"], title=r.get("title", ""), via="web_search", snippet=r.get("description", ""))
            for r in ((result.json().get("web") or {}).get("results") or [])[:limit] if r.get("url")]


def searxng_search(http: HttpClient, query: str, base_url: str, *, limit: int = 5) -> list[SearchHit]:
    result = http.get(f"{base_url.rstrip('/')}/search", params={"q": query, "format": "json"},
                      check_robots=False, cache_ttl_minutes=60)
    if not result.ok:
        return []
    return [SearchHit(url=r["url"], title=r.get("title", ""), via="web_search", snippet=r.get("content", ""))
            for r in (result.json().get("results") or [])[:limit] if r.get("url")]


# Trang tổng hợp/đăng lại (bản sao của bài báo khác, thường chặn đọc toàn văn): không phải nguồn độc lập.
_AGGREGATOR_HOSTS = ("msn.com", "yahoo.com", "aol.com", "news.google.com", "bing.com", "flipboard.com",
                     "newsbreak.com", "ground.news", "inkl.com", "baomoi.com")
_RSS_ITEM = re.compile(r"<item>(.*?)</item>", re.S)


def _rss_field(item: str, tag: str) -> str:
    match = re.search(rf"<{tag}>(.*?)</{tag}>", item, re.S)
    if not match:
        return ""
    value = re.sub(r"^<!\[CDATA\[|\]\]>$", "", match.group(1).strip())
    return collapse_ws(html_to_text(value))


def news_search(http: HttpClient, query: str, *, vietnamese: bool = False, limit: int = 8) -> list[SearchHit]:
    """Other publishers' coverage of the same story (Bing News RSS — free, no key, robots-compliant).

    A topic that only one outlet covered in the collected feeds could never reach the two independent full-text
    sources needed to write (E2E 01/12/2026: 5/7 slots "insufficient_research"); most news is reported by several
    outlets. Item links are Bing redirects whose ``url`` parameter holds the publisher URL; aggregator copies
    (MSN, Yahoo…) are skipped."""
    if not query.strip():
        return []
    params = {"q": query, "format": "rss"}
    if vietnamese:
        params.update({"setlang": "vi", "cc": "VN"})
    result = http.get("https://www.bing.com/news/search", params=params, cache_ttl_minutes=60)
    if not result.ok:
        log.info("Tìm tin cùng sự kiện (Bing News) lỗi: %s", result.describe())
        return []
    hits: list[SearchHit] = []
    seen: set[str] = set()
    for item in _RSS_ITEM.findall(result.text):
        link = html_to_text(_rss_field(item, "link")).strip()
        target = (parse_qs(urlsplit(link).query).get("url") or [link])[0]
        host = (urlsplit(target).hostname or "").lower()
        if not target.startswith(("http://", "https://")) or not host \
                or any(host == a or host.endswith("." + a) for a in _AGGREGATOR_HOSTS) or target in seen:
            continue
        seen.add(target)
        published = None
        stamp = _rss_field(item, "pubDate")
        if stamp:
            with contextlib.suppress(TypeError, ValueError, IndexError):
                published = parsedate_to_datetime(stamp).isoformat()
        hits.append(SearchHit(url=target, title=_rss_field(item, "title"), via="news_search",
                              snippet=_rss_field(item, "description")[:300], extra={"published": published}))
        if len(hits) >= limit:
            break
    return hits
