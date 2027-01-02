"""article.md — complete Markdown article with YAML front matter."""

from __future__ import annotations

import re

import yaml

from src.core.models import GeneratedArticle
from src.utils.text import FENCE_ANY
from src.utils.timeutil import isoformat


def front_matter(article: GeneratedArticle) -> dict:
    meta = article.metadata
    return {
        "title": meta.title,
        "slug": meta.slug,
        "description": meta.meta_description,
        "author": meta.author,
        "website": meta.website,
        "date": isoformat(meta.created_at),
        "updated": isoformat(meta.updated_at),
        "category": meta.category,
        "labels": meta.tags,
        "primary_keyword": meta.primary_keyword,
        "status": meta.status,
        "quality_score": meta.quality_score,
        "id": meta.id,
    }


def build_markdown_document(article: GeneratedArticle) -> str:
    header = yaml.safe_dump(front_matter(article), allow_unicode=True, sort_keys=False, width=1000).strip()
    status_note = ""
    if article.metadata.status != "draft":
        status_note = (f"<!-- status-note -->\n> [!WARNING]\n> Trạng thái: **{article.metadata.status}** — bài viết "
                       f"cần chủ website kiểm duyệt trước khi xuất bản. Xem quality-report.json.\n"
                       f"<!-- /status-note -->\n\n")
    body = neutralize_raw_html(article.markdown.strip())
    return f"---\n{header}\n---\n\n# {article.metadata.title}\n\n{status_note}{body}\n"


# HTML thô nguy hiểm do AI viết ngoài khối code: article.html đã được nh3 lọc, nhưng article.md cũng được
# dán/đọc trực tiếp (GitHub, trình soạn thảo) nên phải lọc ở đây. Code trong khối rào giữ nguyên từng byte.
_DANGEROUS_BLOCK = re.compile(r"<(script|style|iframe|object|embed|form|template)\b[^>]*>.*?</\1\s*>", re.I | re.S)
_DANGEROUS_TAG = re.compile(r"</?(?:script|style|iframe|object|embed|form|template|input|button|meta|link|base)"
                            r"\b[^>]*>", re.I)
_EVENT_ATTR = re.compile(r"""\s+on[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)""", re.I)
_JS_URL = re.compile(r"""(href|src)\s*=\s*(["']?)\s*javascript:[^"'\s>]*\2""", re.I)


def neutralize_raw_html(markdown: str) -> str:
    out: list[str] = []
    last = 0
    for match in FENCE_ANY.finditer(markdown):
        out.append(_clean_prose_html(markdown[last:match.start()]))
        out.append(match.group(0))
        last = match.end()
    out.append(_clean_prose_html(markdown[last:]))
    return "".join(out)


def _clean_prose_html(text: str) -> str:
    text = _DANGEROUS_BLOCK.sub("", text)
    text = _DANGEROUS_TAG.sub("", text)
    attr = re.compile(r"(<[a-z][^>]*?)" + _EVENT_ATTR.pattern, re.I)
    previous = None
    while previous != text:  # một thẻ có thể mang nhiều thuộc tính on…= liên tiếp
        previous, text = text, attr.sub(r"\1", text)
    return _JS_URL.sub(r'\1="#"', text)


_STATUS_NOTE = re.compile(r"<!--\s*status-note\s*-->.*?<!--\s*/status-note\s*-->\s*", re.S | re.I)


def article_body_from_document(document: str) -> str:
    """Inverse of :func:`build_markdown_document` for re-validation: drop the YAML front matter, the
    ``# Title`` line (Blogger shows the title as H1 itself) and the review-status note."""
    text = document.replace("\r\n", "\n")
    if text.startswith("---\n"):
        end = text.find("\n---\n", 4)
        if end != -1:
            text = text[end + len("\n---\n"):]
    text = text.lstrip("\n")
    if text.startswith("# "):
        text = text.split("\n", 1)[1] if "\n" in text else ""
    return _STATUS_NOTE.sub("", text.lstrip("\n"), count=1)
