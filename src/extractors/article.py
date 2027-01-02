"""Main-content extraction for article pages (trafilatura + structured metadata)."""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass, field
from html import unescape as html_unescape

from bs4 import BeautifulSoup

from src.core.models import CodeSnippet
from src.extractors.code import code_extraction, extract_links
from src.extractors.jsonld import extract_page_metadata
from src.extractors.license import detect_code_license, host_code_license, normalize_license
from src.utils.text import collapse_ws, count_words, nfc
from src.utils.timeutil import DateParseResult, parse_datetime
from src.utils.urls import canonicalize_url, hostname, registrable_domain

_PAYWALL_TEXT = re.compile(
    r"(subscribe to (continue|read)|to continue reading|subscribers only|sign in to read|"
    r"đăng ký (để )?đọc tiếp|dành cho thành viên|create a free account to continue)",
    re.I,
)
# Phần thừa quanh bài mà trafilatura đôi khi giữ lại: dòng quảng bá/kêu gọi theo dõi, chân trang arXivLabs,
# "Nguồn: 1, 2, 3" (chỉ số không có tên nguồn), và các mục "Tin mới nhất/Bài liên quan" ở nửa sau trang.
_BOILERPLATE_LINE = re.compile(
    r"^\s*(?:arXivLabs\b.*"
    r"|(?:follow|theo dõi)\s+(?:me|us|mình|chúng tôi|tác giả)\b.{0,200}"
    r"|(?:subscribe|sign up)\s+(?:to|for)\s+(?:my|our|the)\s+(?:newsletter|channel|blog)\b.{0,200}"
    r"|(?:thanks|thank you)\s+for\s+reading\b.{0,200}"
    r"|if you (?:liked|enjoyed|found) (?:this|it)\b.{0,200}"
    r"|(?:share|chia sẻ)(?:\s+(?:this|bài viết|on))?\s*:?\s*(?:facebook|twitter|x|linkedin|email|zalo|[,|/ ])*"
    r"|nguồn\s*:\s*[\d\s,;.–-]+)\s*$",
    re.I,
)
_TAIL_SECTION = re.compile(
    r"^\s*(?:latest news|related (?:articles|posts|news|stories|content)|read (?:more|next)|more from\b.{0,40}|"
    r"you may also like|recommended(?: for you)?|tin (?:liên quan|mới nhất|khác|cùng chuyên mục)|"
    r"bài viết (?:liên quan|khác|cùng chuyên mục)|xem thêm|đọc thêm|có thể bạn quan tâm)\s*:?\s*$",
    re.I,
)


def strip_boilerplate(text: str) -> str:
    """Drop promotional/footer lines and "latest/related news" tails (only in the second half of the page)."""
    lines = text.split("\n")
    total, position = len(text), 0
    for index, line in enumerate(lines):
        if position > total * 0.5 and _TAIL_SECTION.match(line):
            lines = lines[:index]
            break
        position += len(line) + 1
    return "\n".join(line for line in lines if not _BOILERPLATE_LINE.match(line)).strip()


def clean_title(title: str | None) -> str | None:
    """Page/feed titles sometimes carry (double-)escaped HTML entities ("didn&amp;#8217;t")."""
    if not title:
        return None
    text = title
    for _ in range(3):
        unescaped = html_unescape(text)
        if unescaped == text:
            break
        text = unescaped
    return nfc(collapse_ws(text)) or None


@dataclass
class ExtractedArticle:
    url: str
    final_url: str
    title: str | None = None
    text: str = ""
    description: str | None = None
    author: str | None = None
    published: DateParseResult | None = None
    modified: DateParseResult | None = None
    canonical_url: str | None = None
    language: str | None = None
    site_name: str | None = None
    license: str | None = None
    paywalled: bool = False
    code_snippets: list[CodeSnippet] = field(default_factory=list)
    code_snippets_dropped: int = 0  # số mẫu vượt giới hạn mỗi trang (không lưu)
    code_license: str | None = None  # giấy phép riêng của mã trên trang (nếu xác định được)
    outbound_links: list[str] = field(default_factory=list)
    # Bài tổng hợp/dịch: "Link bài gốc" và tên nguồn được ghi trong hộp nguồn của trang (ngoài phần nội dung)
    original_links: list[str] = field(default_factory=list)
    credited_names: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)

    @property
    def word_count(self) -> int:
        return count_words(self.text)


_SOURCE_BOX = re.compile(r"(?:^|[-_])(?:link-source|source-link|original-link|link-goc|bai-goc|nguon-bai|"
                         r"news-source|article-source|post-source|source-name|source-url|sourcelink)(?:$|[-_])", re.I)
_ORIGINAL_ANCHOR = re.compile(r"^\s*(?:link bài gốc|bài gốc|xem bài gốc|nguồn bài viết|original (?:article|story|"
                              r"post)|read the original|source)\s*:?\s*$", re.I)
_CREDIT_TEXT = re.compile(r"^\s*(?:theo|nguồn|via|source)\s*:?\s+\S", re.I)


def declared_originals(html: str, final_url: str) -> tuple[list[str], list[str]]:
    """(original-article URLs, credit lines) declared in a page's source box — e.g. GenK's
    ``<a class="link-source-name">Theo <span>Thanh Niên Việt</span></a>`` + "Link bài gốc" ``data-link`` —
    which live outside the main text that trafilatura keeps."""
    soup = BeautifulSoup(html, "lxml")
    own = registrable_domain(final_url)
    urls: dict[str, None] = {}
    names: dict[str, None] = {}

    def add_url(value: object) -> None:
        if isinstance(value, str) and value.startswith(("http://", "https://")) and registrable_domain(value) != own:
            urls.setdefault(canonicalize_url(value), None)

    for node in soup.find_all(True):
        classes = node.get("class") or []
        boxed = any(_SOURCE_BOX.search(cls) for cls in classes) or (node.get("id") or "").lower().startswith(
            "urlsource")
        if boxed:
            for attr in ("data-link", "data-url", "data-href", "title", "href"):
                add_url(node.get(attr))
            text = collapse_ws(node.get_text(" ", strip=True))
            if _CREDIT_TEXT.match(text) and len(text) <= 80:
                names.setdefault(text, None)
        elif node.name == "a" and _ORIGINAL_ANCHOR.match(node.get_text(" ", strip=True) or ""):
            add_url(node.get("href"))
    return list(urls)[:3], list(names)[:3]


def _prioritised_links(region: str, final_url: str, max_links: int) -> list[str]:
    """Outbound links of the main content, external sites first.

    The cap is applied *after* putting links to other sites first: news pages carry many
    same-site links (tags, related stories) before the original source cited at the end,
    and capping first used to drop exactly that source.
    """
    links = extract_links(region, final_url, limit=max(4 * max_links, 100))
    own = registrable_domain(final_url)
    external = [u for u in links if registrable_domain(u) != own]
    internal = [u for u in links if registrable_domain(u) == own]
    return (external + internal)[:max_links]


_REGION_SELECTORS = ("article, main, [role=main], .post-body, .entry-content, .article-content, .article-body, "
                     "[itemprop=articleBody], .markdown-body, .devsite-article-body, .theme-doc-markdown")


def _region_score(node) -> int:
    return sum(len(tag.get_text()) for tag in node.find_all(["p", "pre", "li", "h2", "h3", "td", "blockquote"]))


def _main_region_html(html: str) -> str:
    """Main content region: the smallest article/main-like container holding most of the content.

    Taking the *first* ``<article>`` picked related-post cards on some sites (CSS-Tricks puts an
    ``article.in-article-card`` before the post) and lost the post's code samples and links."""
    soup = BeautifulSoup(html, "lxml")
    candidates = [(node, _region_score(node)) for node in soup.select(_REGION_SELECTORS)]
    node = None
    if candidates:
        best = max(score for _, score in candidates)
        if best > 0:
            fitting = [(n, s) for n, s in candidates if s >= 0.8 * best]
            node = min(fitting, key=lambda pair: len(str(pair[0])))[0]
    node = node or soup.body
    if node is None:
        return html
    for bad in node.select("nav, header, footer, aside, form, script, style"):
        bad.decompose()
    return str(node)


def extract_article(
    html: str | bytes,
    url: str,
    *,
    final_url: str | None = None,
    default_tz: str | None = None,
    max_links: int = 25,
) -> ExtractedArticle:
    if isinstance(html, bytes):
        html = html.decode("utf-8", errors="replace")
    final_url = final_url or url
    meta = extract_page_metadata(html, final_url)
    result = ExtractedArticle(url=url, final_url=final_url)

    text = ""
    try:
        import trafilatura

        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            doc = trafilatura.bare_extraction(
                html,
                url=final_url,
                with_metadata=True,
                include_comments=False,
                include_tables=True,
                favor_precision=True,
            )
        if doc is not None:
            text = getattr(doc, "text", "") or ""
            result.title = getattr(doc, "title", None)
            result.language = getattr(doc, "language", None)
            if not meta.author and getattr(doc, "author", None):
                meta.author = doc.author
            if not meta.published and getattr(doc, "date", None):
                meta.published = doc.date
    except Exception:  # trafilatura failures must not break research
        text = ""
    if not text:
        soup = BeautifulSoup(_main_region_html(html), "lxml")
        text = "\n".join(collapse_ws(p.get_text(" ")) for p in soup.find_all(["p", "li", "h2", "h3"]))

    result.text = strip_boilerplate(nfc(text).strip())
    result.title = clean_title(meta.title or result.title)
    result.description = meta.description
    result.author = meta.author
    result.published = parse_datetime(meta.published, default_tz=default_tz) if meta.published else None
    result.modified = parse_datetime(meta.modified, default_tz=default_tz) if meta.modified else None
    result.canonical_url = canonicalize_url(meta.canonical_url or final_url, base=final_url)
    result.language = meta.language or result.language
    result.site_name = meta.site_name or registrable_domain(final_url)
    result.license = normalize_license(meta.license)
    result.keywords = meta.keywords[:20]
    region = _main_region_html(html)
    result.code_snippets, result.code_snippets_dropped = code_extraction(region, final_url, page_title=result.title)
    if result.code_snippets:
        # Giấy phép riêng cho MÃ: tuyên bố trên trang (chân trang devsite, tài liệu Python...) rồi chính sách
        # đã ghi nhận của tên miền. Không áp cho mẫu đã tự khai SPDX trong mã.
        code_license, basis = detect_code_license(html)
        if code_license is None:
            code_license, basis = host_code_license(hostname(final_url))
        result.code_license = code_license
        for snippet in result.code_snippets:
            if code_license and not snippet.license:
                snippet.license, snippet.license_basis = code_license, basis
    result.outbound_links = _prioritised_links(region, final_url, max_links)
    result.original_links, result.credited_names = declared_originals(html, final_url)
    paywall_hint = bool(_PAYWALL_TEXT.search(result.text[-1500:])) and result.word_count < 400
    result.paywalled = meta.accessible_for_free is False or paywall_hint
    return result
