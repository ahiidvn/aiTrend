"""Vietnamese-aware SEO slugs: lowercase, no diacritics, đ -> d, hyphens, unique."""

from __future__ import annotations

import re

from src.utils.text import nfc, strip_accents

SLUG_PATTERN = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
DEFAULT_SLUG = "bai-viet"
_FILLER = {
    "va", "cua", "cac", "nhung", "la", "mot", "cho", "voi", "duoc", "the", "a", "an", "of", "to",
    "in", "for", "and", "on", "khi", "nay", "do", "thi", "ma", "se", "da", "dang", "rang",
}
# Tên công nghệ mất nghĩa khi bỏ ký tự đặc biệt ("C++" -> "c", "C#" -> "c"): đổi sang dạng chữ trước.
_TECH_NAMES = [(re.compile(pattern, re.I), replacement) for pattern, replacement in (
    (r"(?<![\w+])c\+\+(?![\w+])", " cpp "),
    (r"(?<![\w#])c#(?![\w#])", " csharp "),
    (r"(?<![\w#])f#(?![\w#])", " fsharp "),
    (r"(?<![\w.])\.net(?!\w)", " dotnet "),
    (r"(?<!\w)node\.js(?!\w)", " nodejs "),
)]


def slugify(text: str, *, max_words: int = 10, max_length: int = 80) -> str:
    """'Đánh giá Gemini 3: Điều gì thay đổi?' -> 'danh-gia-gemini-3-dieu-gi-thay-doi'."""
    value = nfc(text or "")
    for pattern, replacement in _TECH_NAMES:
        value = pattern.sub(replacement, value)
    # Ð/ð (U+00D0/U+00F0, gõ nhầm từ bộ gõ cũ) không tách dấu được bằng NFD -> đổi như Đ/đ.
    value = value.replace("Đ", "D").replace("đ", "d").replace("Ð", "D").replace("ð", "d")
    value = strip_accents(value).lower()
    value = re.sub(r"[^a-z0-9]+", "-", value).strip("-")
    words = [w for w in value.split("-") if w]
    if len(words) > max_words:
        trimmed = [w for w in words if w not in _FILLER]
        words = (trimmed if len(trimmed) >= 3 else words)[:max_words]
    slug = "-".join(words)
    if len(slug) > max_length:
        slug = slug[:max_length].rsplit("-", 1)[0]
    return slug.strip("-")


def is_valid_slug(slug: str | None, *, max_length: int = 80) -> bool:
    return bool(slug) and len(slug) <= max_length and bool(SLUG_PATTERN.fullmatch(slug))


def unique_slug(slug: str, existing: set[str], *, max_length: int = 80) -> str:
    """Append -2, -3... until the slug does not collide with an existing one (case-insensitive), keeping the
    result within ``max_length`` (the base is shortened at a hyphen) and never returning an empty slug."""
    base = (slug or "").strip("-").lower() or DEFAULT_SLUG
    taken = {s.lower() for s in existing}
    if base not in taken and len(base) <= max_length:
        return base
    index = 1 if base not in taken else 2
    while True:
        suffix = f"-{index}" if index > 1 else ""
        stem = base
        if len(stem) + len(suffix) > max_length:
            stem = stem[: max_length - len(suffix)].rsplit("-", 1)[0].strip("-") or stem[: max_length - len(suffix)]
        candidate = f"{stem}{suffix}"
        if candidate not in taken:
            return candidate
        index += 1


def slug_from_url(url: str) -> str:
    tail = url.rstrip("/").rsplit("/", 1)[-1]
    return tail.removesuffix(".html").lower()


def choose_slug(suggested: str | None, title: str, *, keywords: list[str] | tuple[str, ...] = (),
                max_words: int = 8) -> str:
    """Slug for the article: the SEO Editor's suggestion only when every word of it comes from the title or the
    keywords (after Vietnamese normalisation) — a model-typed slug can carry typos that become a permanent URL
    (E2E 30/11/2026: "goi-loi-…" for "Gỡ lỗi …"). Otherwise the slug is derived from the title."""
    from_title = slugify(title, max_words=max_words)
    head = re.split(r"\s*[:|–—]\s+|\s+-\s+", title or "", maxsplit=1)[0]
    if head != title and len(slugify(head, max_words=40).split("-")) >= 3:
        # "Tối ưu hạn mức GPT-6.2: Chiến lược…" -> phần trước dấu ":" là cụm chính; tránh slug bị cắt giữa cụm
        # ("toi-uu-han-muc-gpt-6-2-chien").
        from_title = slugify(head, max_words=max_words)
    allowed = {w for text in (title, *keywords) for w in slugify(text, max_words=40, max_length=400).split("-") if w}
    candidate = slugify(suggested or "", max_words=max_words)
    if candidate and set(candidate.split("-")) <= allowed:
        return candidate
    return from_title or candidate
