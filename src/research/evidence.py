"""Evidence levels of Source Registry entries (shared by research, prompts and the pipeline).

* full text  — the page/API was actually fetched and yielded >= 60 words: real evidence.
* metadata-only — ``verified`` but only feed metadata / an RSS excerpt (paywall, robots.txt,
  feed-only source). Still citable for headline-level facts, but it does NOT count towards
  ``min_sources_to_write`` and can never by itself make a fact "verified".
* independent — what the "how many sources" rules must count: one per publisher (registrable
  domain; per account on platforms such as github.com / dev.to / medium.com — the same account on two
  platforms counted once), the same URL arriving from two feeds counted once, syndicated copies of the
  same text counted once.

Uses existing ResearchSource fields only (``verified``, ``retrieval``, ``word_count``,
``source_type``, ``domain``, ``canonical_url``, ``content_hash``, in-memory ``text``) — no schema change.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from functools import lru_cache
from typing import Any
from urllib.parse import urlsplit

from src.utils.urls import registrable_domain, url_key

FULL_TEXT_MIN_WORDS = 60
OFFICIAL_TYPES = frozenset({"original", "official_docs", "release_notes", "repository"})
# Nền tảng nhiều tác giả: nhà xuất bản độc lập = tài khoản (đoạn đường dẫn đầu tiên), không phải cả tên miền
PLATFORM_DOMAINS = frozenset({"github.com", "gitlab.com", "dev.to", "medium.com", "hashnode.com", "substack.com",
                              "huggingface.co", "youtube.com", "x.com", "twitter.com", "linkedin.com",
                              "facebook.com", "reddit.com"})
SYNDICATION_OVERLAP = 0.6  # tỉ lệ cụm 8 từ trùng (trên bài ngắn hơn) để coi là bản đăng lại cùng một bài
# Nền tảng mà đoạn đường dẫn đầu tiên là tài khoản tác giả / blog cá nhân dạng <tài khoản>.<nền tảng>.
_HANDLE_PLATFORMS = frozenset({"github.com", "gitlab.com", "dev.to", "medium.com", "hashnode.com", "huggingface.co",
                               "x.com", "twitter.com"})
_HANDLE_HOSTS = ("github.io", "gitlab.io", "substack.com", "medium.com", "hashnode.dev", "wordpress.com",
                 "blogspot.com", "bearblog.dev", "bsky.social")
_NOT_A_HANDLE = frozenset({"blog", "orgs", "topics", "features", "marketplace", "datasets", "spaces", "papers",
                           "models", "docs", "about", "explore", "search", "tag", "tags", "home", "status", "www"})


def is_full_text(src: Any) -> bool:
    return bool(src.verified) and src.retrieval == "fetched" and int(src.word_count or 0) >= FULL_TEXT_MIN_WORDS


def is_metadata_only(src: Any) -> bool:
    return bool(src.verified) and not is_full_text(src)


def _sources(dossier_or_sources: Any) -> list:
    return list(getattr(dossier_or_sources, "sources", dossier_or_sources) or [])


def full_text_sources(dossier: Any) -> list:
    """Full-text sources, one per URL (the same article delivered by two feeds is one source)."""
    seen: set[str] = set()
    out = []
    for src in _sources(dossier):
        if not is_full_text(src):
            continue
        key = url_key(src.canonical_url or src.url)
        if key in seen:
            continue
        seen.add(key)
        out.append(src)
    return out


def publisher_key(src: Any) -> str:
    url = src.canonical_url or src.url or ""
    domain = registrable_domain(url) or (src.domain or "").lower()
    if domain in PLATFORM_DOMAINS:
        first = urlsplit(url).path.strip("/").split("/")[0].lower()
        if first:
            return f"{domain}/{first.lstrip('@')}"
    return domain or (src.publisher or "").strip().lower()


@lru_cache(maxsize=512)
def _shingles(text: str, size: int = 8) -> frozenset[tuple[str, ...]]:
    words = re.findall(r"\w+", (text or "").lower())
    return frozenset(tuple(words[i:i + size]) for i in range(max(0, len(words) - size + 1)))


def syndicated(a: Any, b: Any) -> bool:
    """Same text published by two outlets (wire copy, cross-post): identical hash or mostly identical 8-grams."""
    if a.content_hash and a.content_hash == b.content_hash:
        return True
    left, right = _shingles(getattr(a, "text", "") or ""), _shingles(getattr(b, "text", "") or "")
    if len(left) < 20 or len(right) < 20:
        return False
    return len(left & right) / min(len(left), len(right)) >= SYNDICATION_OVERLAP


def owner_handle(src: Any) -> str | None:
    """Author account behind a platform page ("github.com/<handle>/repo", "dev.to/<handle>/post",
    "<handle>.substack.com") — None for ordinary publisher domains."""
    url = src.canonical_url or src.url or ""
    domain = registrable_domain(url) or (src.domain or "").lower()
    handle = ""
    if domain in _HANDLE_PLATFORMS:
        handle = urlsplit(url).path.strip("/").split("/")[0].lower().lstrip("@")
    else:
        for suffix in _HANDLE_HOSTS:
            if domain.endswith("." + suffix):
                handle = domain[: -len(suffix) - 1].rsplit(".", 1)[-1]
                break
    return handle if len(handle) >= 4 and handle not in _NOT_A_HANDLE else None


def organization_key(src: Any) -> str | None:
    """Owner of a source: the platform account (``owner_handle``) or, for an ordinary site, the name part of its
    registrable domain ("nvidia.com" -> "nvidia"), so an organisation's own site, GitHub org and Hugging Face org count
    as ONE owner (E2E 01/12/2026: nvidia.com + github.com/NVIDIA + huggingface.co/nvidia = "3 independent sources")."""
    handle = owner_handle(src)
    if handle:
        return handle
    domain = registrable_domain(src.canonical_url or src.url or "") or (src.domain or "").lower()
    if not domain or domain in PLATFORM_DOMAINS:
        return None
    label = domain.split(".")[0]
    return label if len(label) >= 4 and label not in _NOT_A_HANDLE else None


def independent_sources(dossier: Any) -> list:
    """Full-text sources counted for ``min_sources_to_write`` / research confidence / the gate: one per
    independent publisher, syndicated copies of the same story counted once (first = best ranked kept).
    The same owner across platforms and its own site is one source: E2E 01/12/2026 — a "github.com/<author>" repo and
    the author's own "dev.to/<author>" launch post counted as two independent sources, so a self-promotional tool
    announcement passed the two-source rule and its self-reported numbers became "real evaluations"."""
    chosen: list = []
    for src in full_text_sources(dossier):
        key = publisher_key(src)
        owner = organization_key(src)
        if any(publisher_key(other) == key or (owner and organization_key(other) == owner) or syndicated(src, other)
               for other in chosen):
            continue
        chosen.append(src)
    return chosen


def independent_source_count(dossier: Any) -> int:
    """Number of independent full-text sources — the value for ``GateInput.verified_sources``."""
    return len(independent_sources(dossier))


def fact_status(source_ids: Iterable[str], registry: dict[str, Any], claimed: str) -> tuple[list[str], str]:
    """Re-check a fact's citations: (kept ids, status).

    Kept ids = cited ids that exist and are ``verified`` (metadata-only sources stay citable).
    "verified" requires full-text evidence from >= 2 INDEPENDENT publishers (syndicated copies and two
    pages of one outlet count once), or one full-text official source; otherwise a claimed "verified"
    becomes "single_source" (or "unverified" without any id).
    """
    ids = [sid for sid in dict.fromkeys(source_ids) if sid in registry and registry[sid].verified]
    if not ids:
        return [], "unverified" if claimed in ("verified", "single_source") else claimed
    if claimed != "verified":
        return ids, claimed
    # Bình luận cộng đồng (luồng thảo luận HN) là ý kiến, không bao giờ là bằng chứng xác nhận một dữ kiện.
    full = [registry[sid] for sid in ids if is_full_text(registry[sid]) and not is_discussion(registry[sid])]
    official = any(src.source_type in OFFICIAL_TYPES for src in full)
    if len(independent_sources(full)) >= 2 or official:
        return ids, "verified"
    return ids, "single_source"


def is_discussion(src: Any) -> bool:
    """Community comment thread (``via == "discussion"``): opinions only."""
    return getattr(src, "via", "") == "discussion"
