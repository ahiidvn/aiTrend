"""Structured data (JSON-LD) and HTML meta tag extraction."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup

ARTICLE_TYPES = {
    "article", "newsarticle", "blogposting", "techarticle", "reportagenewsarticle",
    "analysisnewsarticle", "scholarlyarticle", "socialmediaposting", "webpage", "posting",
}


@dataclass
class PageMetadata:
    title: str | None = None
    description: str | None = None
    canonical_url: str | None = None
    published: str | None = None
    modified: str | None = None
    author: str | None = None
    site_name: str | None = None
    language: str | None = None
    license: str | None = None
    accessible_for_free: bool | None = None
    keywords: list[str] = field(default_factory=list)
    item_list: list[dict[str, Any]] = field(default_factory=list)
    article_types: list[str] = field(default_factory=list)


def _as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _name(value: Any) -> str | None:
    if isinstance(value, str):
        return value.strip() or None
    if isinstance(value, dict):
        return _name(value.get("name"))
    if isinstance(value, list):
        names = [n for n in (_name(v) for v in value) if n]
        return ", ".join(dict.fromkeys(names)) or None
    return None


def _types(node: dict) -> set[str]:
    return {str(t).lower() for t in _as_list(node.get("@type"))}


def iter_jsonld(soup: BeautifulSoup) -> list[dict]:
    """All JSON-LD objects (flattening @graph). Malformed blocks are skipped."""
    nodes: list[dict] = []
    for script in soup.find_all("script", attrs={"type": re.compile(r"ld\+json", re.I)}):
        raw = script.string or script.get_text() or ""
        raw = raw.strip().removeprefix("<!--").removesuffix("-->").strip()
        if not raw:
            continue
        try:
            data = json.loads(raw, strict=False)
        except json.JSONDecodeError:
            continue
        stack = _as_list(data)
        while stack:
            node = stack.pop(0)
            if not isinstance(node, dict):
                continue
            nodes.append(node)
            stack.extend(n for n in _as_list(node.get("@graph")) if isinstance(n, dict))
    return nodes


def _meta(soup: BeautifulSoup, *names: str) -> str | None:
    for name in names:
        tag = soup.find("meta", attrs={"property": name}) or soup.find("meta", attrs={"name": name})
        if tag and tag.get("content"):
            return str(tag["content"]).strip()
    return None


def extract_page_metadata(html: str | bytes, base_url: str | None = None) -> PageMetadata:
    soup = BeautifulSoup(html, "lxml")
    meta = PageMetadata()

    for node in iter_jsonld(soup):
        types = _types(node)
        if types & ARTICLE_TYPES:
            meta.article_types.extend(sorted(types & ARTICLE_TYPES))
            meta.title = meta.title or _name(node.get("headline")) or _name(node.get("name"))
            meta.description = meta.description or _name(node.get("description"))
            meta.published = meta.published or node.get("datePublished") or node.get("dateCreated")
            meta.modified = meta.modified or node.get("dateModified")
            meta.author = meta.author or _name(node.get("author")) or _name(node.get("creator"))
            meta.site_name = meta.site_name or _name(node.get("publisher"))
            if meta.license is None and node.get("license"):
                meta.license = _name(node.get("license")) or str(node.get("license"))
            if "isAccessibleForFree" in node:
                value = node.get("isAccessibleForFree")
                meta.accessible_for_free = str(value).lower() not in ("false", "0", "no")
            keywords = node.get("keywords")
            if isinstance(keywords, str):
                meta.keywords.extend(k.strip() for k in keywords.split(",") if k.strip())
            elif isinstance(keywords, list):
                meta.keywords.extend(str(k).strip() for k in keywords if str(k).strip())
            main = node.get("mainEntityOfPage")
            url = node.get("url") or (main.get("@id") if isinstance(main, dict) else main)
            if isinstance(url, str) and not meta.canonical_url:
                meta.canonical_url = url
        if "itemlist" in types:
            for element in _as_list(node.get("itemListElement")):
                if isinstance(element, dict):
                    item = element.get("item") if isinstance(element.get("item"), dict) else element
                    url = item.get("url") or item.get("@id") or element.get("url")
                    if url:
                        meta.item_list.append(
                            {
                                "url": url,
                                "name": _name(item.get("name")) or _name(item.get("headline")),
                                "position": element.get("position"),
                                "datePublished": item.get("datePublished"),
                            }
                        )

    meta.title = meta.title or _meta(soup, "og:title", "twitter:title") or (
        soup.title.get_text(strip=True) if soup.title else None
    )
    meta.description = meta.description or _meta(soup, "og:description", "description", "twitter:description")
    meta.published = meta.published or _meta(
        soup, "article:published_time", "og:published_time", "pubdate", "publishdate",
        "date", "dc.date", "DC.date.issued", "sailthru.date", "parsely-pub-date",
    )
    meta.modified = meta.modified or _meta(soup, "article:modified_time", "og:updated_time")
    meta.author = meta.author or _meta(soup, "author", "article:author", "parsely-author", "dc.creator")
    meta.site_name = meta.site_name or _meta(soup, "og:site_name", "application-name")
    if not meta.canonical_url:
        link = soup.find("link", rel=lambda v: v and "canonical" in v)
        if link and link.get("href"):
            meta.canonical_url = link["href"]
    if not meta.license:
        link = soup.find(["link", "a"], rel=lambda v: v and "license" in v)
        if link and link.get("href"):
            meta.license = link["href"]
    if meta.accessible_for_free is None:
        tier = (_meta(soup, "article:content_tier") or "").lower()
        if tier in ("locked", "metered"):
            meta.accessible_for_free = False
    html_tag = soup.find("html")
    if html_tag and html_tag.get("lang"):
        meta.language = str(html_tag["lang"]).split("-")[0].lower()
    if base_url and meta.canonical_url and meta.canonical_url.startswith("/"):
        from urllib.parse import urljoin

        meta.canonical_url = urljoin(base_url, meta.canonical_url)
    return meta
