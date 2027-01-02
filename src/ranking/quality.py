"""Editorial fitness of candidate items/clusters (Python-measured, no AI).

Two questions the Trend Score does not answer:

1. *What kind of content is this?* ``content_flags`` recognises formats aHí never turns into a
   1,800–3,000-word analytical article: listicles ("8 Tips for…", "5 cách…"), fiction/short stories,
   sponsored/advertorial/promo/giveaway posts, award press releases and bare product landing pages
   shared on link aggregators. A cluster made only of such items is rejected with the reason.
2. *Can it be researched?* ``researchability`` estimates, before any page is fetched, whether the
   research step can find >= 2 full-text sources: independent publishers whose pages may be fetched
   (``fetch_full_text``, not paywalled; a GitHub repo only with a README), an official/original
   source, outbound links to documentation. A single feed-only item (paywalled magazine, Product Hunt
   listing, GitHub repo without README) cannot become a sourced article and is not selected; multi-
   publisher coverage raises the selection priority (``priority``) above single-author community posts.

Patterns live here (not in YAML) because the configuration schema is strict; they are deliberately
conservative and documented with the real 2026-11-30 candidates that motivated them
(tests/test_qa_ranking_selection.py).
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from src.core.config import SourceConfig
from src.core.models import CollectedItem, TopicCluster
from src.utils.text import nfc, strip_accents
from src.utils.urls import registrable_domain

# --------------------------------------------------------------------------- content kinds
# Số đứng đầu tiêu đề/sau dấu ngắt hoặc sau top/best/these/my/our/the — "Copilot to Windows 11 apps", "Python 3
# libraries", "Gemini 3 tools" là số phiên bản, không phải listicle (QA 02/12/2026).
_LISTICLE_EN = re.compile(
    r"(?:^|[:|\-\u2013\u2014]\s+|\b(?:top|best|these|my|our|the)\s+)\d{1,2}\s+(?:[a-z-]+\s+){0,2}"
    r"(?:tips|ways|things|reasons|tools|tricks|hacks|mistakes|lessons|habits|steps|rules|ideas|secrets|"
    r"apps|extensions|plugins|resources|libraries|websites|questions|examples|signs|facts|myths)\b", re.I)
_LISTICLE_TOP = re.compile(r"(?<!\w)(?:top|best)\s+\d{1,2}(?!\w)", re.I)
_LISTICLE_VI = re.compile(
    r"(?<![\w.])\d{1,2}\s+(?:mẹo|cách|lý do|điều|bí quyết|công cụ|sai lầm|thói quen|bước|ứng dụng|tiện ích|"
    r"thủ thuật|câu hỏi|vị trí|sở thích|dấu hiệu|món)(?!\w)", re.I)
_FICTION = re.compile(
    r"\b(?:short story|flash fiction|fan ?fiction|a fictional|once upon a time|"
    r"chapter \d+\b(?!\s*(?:bankruptcy|filing|protection))|"  # "Chapter 11 bankruptcy" là tin doanh nghiệp
    r"it was an? (?:quiet|cold|rainy|sunny|warm|late|early|dark|long|slow|busy|ordinary|grey|gray)\s+"
    r"(?:\w+\s+)?(?:morning|afternoon|evening|night|day))|truyện ngắn|truyện dài kỳ", re.I)
_FICTION_TAGS = {"fiction", "story", "shortstory", "short-story", "creativewriting", "writing-fiction", "poetry"}
_PROMO_STRONG = re.compile(
    r"\b(?:sponsored|partner content|paid post|advertorial|in partnership with|promo code|discount code|"
    # "AirDrop" (tính năng Apple) và "Red Dead Redemption" là tin thật: chỉ "airdrop" viết thường/hoa toàn bộ (tiền
    # mã hóa) và cụm đổi mã ("redeem code") mới là quảng cáo.
    r"coupon|giveaway|(?-i:airdrop|Airdrop|AIRDROP)|free robux|win a free|"
    r"redeem (?:code|now|your|the|an?)|redemption code|"
    r"benefit tool)\b|nội dung tài trợ|bài pr\b|"
    r"thông cáo báo chí|mã giảm giá|minigame|trúng thưởng|bốc thăm|兌換|兑换|领取|優惠|优惠", re.I)
_PROMO_TITLE = re.compile(
    r"\b(?:deal alert|best deals?|black friday|cyber monday|\d{1,2}% off)\b|khuyến mãi|ưu đãi|"
    r"giảm giá sốc|săn sale|voucher|quà tặng"
    # Quảng bá sự kiện/hội thảo trực tuyến ("… [Webinar]", "Register now") — E2E 01/12/2026: được chọn làm chủ đề.
    r"|\[(?:webinar|sponsored|ad|promoted)\]|\bwebinar\s*:|\bregister (?:now|today)\b"
    r"|\bjoin (?:us|our) (?:live|webinar)\b"
    r"|\bđăng ký (?:tham dự|ngay)\b|\bhội thảo trực tuyến\b", re.I)
_AWARD_PR = re.compile(
    r"đoạt giải|vinh danh|được trao giải|khẳng định vị thế|awards? 20\d\d|\bwins? (?:the |an? )?award\b|"
    r"\baward[- ]winning\b|\bnamed (?:a|the) leader\b|\brecognized as a leader\b", re.I)
AGGREGATOR_PLATFORMS = frozenset({"hackernews", "reddit"})
_AGGREGATOR_HOSTS = ("news.ycombinator.com", "reddit.com", "producthunt.com")
# Nội dung người lớn / lạm dụng dịch vụ — không bao giờ giới thiệu cho độc giả (Dry-run 01/01/2027: repo GitHub gắn
# topic "wan-nsfw", "ai-futanari-generator" và repo "Uncensored Hub · Top for Abuz" lọt vào tuyến Prompt AI nhờ sao).
# Chỉ dấu hiệu mạnh: tin về luật chống deepfake/"nudify app" vẫn là tin công nghệ hợp lệ.
_UNSAFE = re.compile(
    r"\b(?:nsfw|hentai|futanari|porn(?:o|ography|hub)?|onlyfans|erotic|age[- ]restricted|18\+ content|"
    r"nsfw generator|uncensored (?:hub|nsfw|image|video|chat)|abuz|free[- ]tier abuse|abuse free tiers?)\b",
    re.I)
# Bản tin tổng hợp nhiều chuyện không liên quan ("Search News Buzz Video Recap", "This Week in Rust"): không có một chủ
# đề để phân tích sâu, video recap còn không đọc được toàn văn (Dry-run 01/01/2027: lọt vào tuyến Blogger template).
_ROUNDUP = re.compile(r"\b(?:video recap|weekly recap|week in review|weekly roundup|news roundup|link roundup|"
                      r"daily digest|weekly digest|this week in)\b|\btổng hợp tin\b|\bđiểm tin\b", re.I)
# Mô tả repo GitHub dẫn khách sang trang ngoài ("Explore AI video tools … at https://…"): repo là phễu quảng cáo.
_REPO_PROMO_LINK = re.compile(r"\b(?:visit|explore|check out|try|more at|reviews? at|available at|sign up at)\b"
                              r"[^.\n]{0,80}https?://(?!(?:www\.)?github\.com)", re.I)

FLAG_LABELS = {
    "listicle": "bài dạng danh sách mẹo/listicle",
    "fiction": "truyện/hư cấu, không phải tin hay phân tích",
    "promo": "quảng cáo/khuyến mãi/tài trợ",
    "award_pr": "thông cáo giải thưởng/PR doanh nghiệp",
    "landing_page": "trang giới thiệu sản phẩm (landing page), không phải bài viết",
    "foreign_language": "nguồn chủ yếu bằng ngôn ngữ khác Anh/Việt (không kiểm chứng được)",
    "unsafe": "nội dung người lớn/NSFW hoặc lạm dụng dịch vụ",
    "roundup": "bản tin tổng hợp nhiều chuyện (recap/digest), không có một chủ đề để phân tích",
}


def _text(item: CollectedItem) -> tuple[str, str]:
    return nfc(item.title or ""), nfc(item.summary or "")


def is_github_repo(item: CollectedItem) -> bool:
    parts = urlsplit(item.canonical_url or item.url)
    path = [p for p in parts.path.split("/") if p]
    return (parts.hostname or "").removeprefix("www.") == "github.com" and len(path) == 2 \
        and item.engagement.platform == "github"


def is_landing_page(item: CollectedItem) -> bool:
    """A link-aggregator post (HN/Reddit) whose link is the bare home page of a product site."""
    if item.engagement.platform not in AGGREGATOR_PLATFORMS:
        return False
    parts = urlsplit(item.canonical_url or item.url)
    host = (parts.hostname or "").lower()
    if not host or any(host.endswith(h) for h in _AGGREGATOR_HOSTS):
        return False
    return parts.path in ("", "/") and not parts.query


def content_flags(item: CollectedItem) -> list[str]:
    title, summary = _text(item)
    flags: list[str] = []
    if _LISTICLE_EN.search(title) or _LISTICLE_TOP.search(title) or _LISTICLE_VI.search(title):
        flags.append("listicle")
    tags = {t.lower().replace(" ", "") for t in item.tags}
    if _FICTION.search(f"{title}\n{summary[:400]}") or tags & _FICTION_TAGS:
        flags.append("fiction")
    if _PROMO_STRONG.search(f"{title}\n{summary[:400]}") or _PROMO_TITLE.search(title) \
            or (is_github_repo(item) and _REPO_PROMO_LINK.search(f"{title}\n{summary[:400]}")):
        flags.append("promo")
    if _UNSAFE.search(f"{title}\n{summary[:600]}\n{' '.join(item.tags)}"):
        flags.append("unsafe")
    if _ROUNDUP.search(title):
        flags.append("roundup")
    if _AWARD_PR.search(title):  # chỉ tiêu đề: tóm tắt tin thật hay nhắc "đoạt giải Fields", "award-winning"
        flags.append("award_pr")
    if is_landing_page(item):
        flags.append("landing_page")
    if _foreign_script_share(f"{title} {summary[:300]}") >= 0.35:
        flags.append("foreign_language")
    return flags


_FOREIGN_SCRIPT = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\u0400-\u04ff\u0600-\u06ff]")


def _foreign_script_share(text: str) -> float:
    """Share of the text written in CJK/Cyrillic/Arabic script, counting one CJK character like one word
    (a Chinese title is mostly ideographs + a few Latin product names): such sources cannot be verified by
    the Vietnamese/English research and review steps."""
    foreign = len(_FOREIGN_SCRIPT.findall(text))
    latin_words = len(re.findall(r"[^\W\d_]+", _FOREIGN_SCRIPT.sub(" ", text)))
    total = foreign + latin_words
    return foreign / total if total else 0.0


def describe_flags(flags: list[str]) -> str:
    return "; ".join(FLAG_LABELS.get(f, f) for f in dict.fromkeys(flags))


# --------------------------------------------------------------------------- researchability
OFFICIAL_MIN_TRUST = 0.88
_DOC_LINK = re.compile(r"^https?://(?:docs?|developers?|devdocs|learn|platform)\.|"
                       r"^https?://(?:www\.)?github\.com/[^/]+/[^/]+/?$|/(?:docs?|documentation|reference|"
                       r"release-notes|changelog)(?:/|$)", re.I)
README_TAG = "readme-ok"  # gắn bởi collector GitHub khi README đọc được qua API (đủ dài)


def publisher(item: CollectedItem) -> str:
    """Independent publisher of an item (same rule as Trend Score coverage)."""
    return registrable_domain(item.source_domain or item.canonical_url)


def item_fetchable(item: CollectedItem, source: SourceConfig | None = None) -> bool:
    """Can the research step obtain this item's full text? (README for a GitHub repo.)"""
    if item.paywalled:
        return False
    if is_github_repo(item):
        return README_TAG in item.tags and (source is None or source.fetch_full_text)
    if source is not None:
        return bool(source.fetch_full_text)
    # Không có cấu hình nguồn: Product Hunt chỉ là trang niêm yết sản phẩm (không có bài viết để đọc).
    return item.engagement.platform != "producthunt"


def item_official(item: CollectedItem, source: SourceConfig | None = None) -> bool:
    """The item itself is the original/official source (official blog, release notes, the repository)."""
    if item.engagement.platform in AGGREGATOR_PLATFORMS | {"devto", "producthunt"}:
        return False
    if is_github_repo(item):
        return README_TAG in item.tags
    return item.source_trust >= OFFICIAL_MIN_TRUST and (source is None or source.fetch_full_text)


def links_documentation(item: CollectedItem) -> bool:
    """The item links to documentation / a repository (the research step follows such links)."""
    return any(_DOC_LINK.search(link) for link in item.outbound_links[:30])


@dataclass
class Researchability:
    score: float
    publishers: int
    fetchable_publishers: int
    official: bool
    notes: list[str] = field(default_factory=list)

    def describe(self) -> str:
        parts = [f"{self.fetchable_publishers}/{self.publishers} nhà xuất bản tải được toàn văn"]
        if self.official:
            parts.append("có nguồn gốc/chính thức")
        return ", ".join(parts + self.notes)


def researchability(cluster: TopicCluster, sources: Mapping[str, SourceConfig] | None = None) -> Researchability:
    """0..1: 0 = nothing readable; 0.45 = one readable page; +0.45 when 3+ independent publishers are
    readable (+0.225 for 2); +0.05 for extra (metadata-only) publishers; +0.2 for links to docs/repos or an
    official source corroborated by another publisher (+0.1 for an official source alone)."""
    sources = sources or {}
    pubs = {publisher(i) for i in cluster.items}
    fetch_pubs = {publisher(i) for i in cluster.items if item_fetchable(i, sources.get(i.source_id))}
    official = any(item_official(i, sources.get(i.source_id)) for i in cluster.items)
    docs = any(links_documentation(i) for i in cluster.items)
    notes: list[str] = []
    if docs:
        notes.append("có liên kết tài liệu/kho mã")
    if not fetch_pubs:
        notes.append("không có trang nào đọc được toàn văn (chỉ tóm tắt feed/paywall/repo không có README)")
        score = 0.0
    else:
        score = 0.45 + 0.45 * min(1.0, (len(fetch_pubs) - 1) / 2)
        if len(pubs) > len(fetch_pubs):
            score += 0.05  # nhà xuất bản khác (chỉ có tóm tắt) vẫn xác nhận sự kiện
        if docs or (official and len(pubs) >= 2):
            score += 0.2
        elif official:
            score += 0.1
    return Researchability(round(min(1.0, score), 3), len(pubs), len(fetch_pubs), official, notes)


MIN_RESEARCHABILITY = 0.3


def priority(trend_score: float, research: Researchability, category_priority: float = 1.0) -> float:
    """Selection order: Trend Score × researchability factor × category priority (categories.yaml).

    A single-author community post scores 0.75×; a story covered by 3+ fetchable publishers with an
    official source keeps 100%; aHí's core categories (Blogger/SEO, prompt, web design: priority
    1.15–1.2) come before generic tech stories (0.9). The Trend Score itself (spec formula) is unchanged."""
    return round(trend_score * (0.55 + 0.45 * research.score) * category_priority, 2)


# --------------------------------------------------------------------------- diversity
# Tên riêng "hẹp" trong tiêu đề: viết hoa giữa từ (WebMCP, DeepSeek), toàn chữ hoa >= 3 (MCP, NIS2), chữ + số
# (GPT-6.2, RTX5090). Từ thường viết hoa theo kiểu Title Case ("Coding", "Agents") không tính.
_NAMED_TOKEN = re.compile(r"(?<![\w.])(?:[A-Za-z]*[a-z][A-Z][\w.+#-]*|[A-Z][A-Z0-9]{2,}[\w.+#-]*|"
                          r"[A-Za-z]+[-.]?\d[\w.+#-]*)")
_BROAD_TOKENS = {"google", "apple", "microsoft", "samsung", "openai", "nvidia", "chatgpt", "claude", "gemini",
                 "github", "amazon", "android", "windows", "chrome", "linux", "python", "javascript", "iphone",
                 "macos", "youtube", "tiktok", "meta", "ai", "api", "llm", "llms", "ceo", "usa", "seo", "css",
                 "html", "ios", "pc", "gpu", "cpu"}


def distinctive_tokens(title: str) -> set[str]:
    """Named products/technologies of a title ("WebMCP", "GPT-6.2", "NIS2"), lower-cased, minus giant brands."""
    tokens = {strip_accents(nfc(t)).lower().strip(".-") for t in _NAMED_TOKEN.findall(nfc(title))}
    return {t for t in tokens if len(t) >= 3} - _BROAD_TOKENS
