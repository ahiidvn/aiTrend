"""Title and keyword checks (people-first: advisory length, no clickbait)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.seo.meta import CLICKBAIT, EMOJI, SHOUTY_PUNCT, invisible_chars, keyword_present
from src.utils.text import contains_html, missing_vietnamese_diacritics, nfc

_CLICKBAIT = CLICKBAIT
# "Ai cũng phải…" (ai = mọi người) là giật tít; "AI cũng phải…" (trí tuệ nhân tạo) thì không -> phân biệt hoa/thường.
_EVERYONE_MUST = re.compile(r"(?<!\w)[Aa]i cũng phải(?!\w)")
_EMOJI = EMOJI
# Tiêu đề kiểu "content farm": không chặn, nhưng trừ điểm SEO và nhắc sửa (không phản ánh góc nhìn của bài).
_CLICHE_TITLE = re.compile(
    r"(?<!\w)(?:tất tần tật|toàn tập|mọi điều bạn cần biết|tất cả những gì bạn cần biết|từ a đến z|"
    r"hướng dẫn chi tiết nhất|hướng dẫn toàn diện|bí kíp|đỉnh cao|siêu dễ|cực dễ|giải mã|khám phá ngay|"
    r"không thể bỏ qua|bạn cần biết|cú sốc|bóc trần|vạch trần|kỷ nguyên mới|kỷ nguyên)(?!\w)", re.I)


def _shouting(value: str) -> list[str]:
    """Vietnamese words written in capitals ("CỰC SỐC", "GẤP") — acronyms such as CSS, SEO, NIS2 are fine."""
    return [w for w in re.findall(r"\w+", value)
            if len(w) >= 3 and w.isupper() and not w.isascii() and any(ch.isalpha() for ch in w)]


@dataclass
class TitleCheck:
    title: str
    length: int
    valid: bool
    problems: list[str] = field(default_factory=list)  # chặn
    warnings: list[str] = field(default_factory=list)  # khuyến nghị


def check_title(title: str | None, *, preferred_min: int = 45, preferred_max: int = 65,
                primary_keyword: str | None = None) -> TitleCheck:
    value = re.sub(r"\s+", " ", nfc(title or "")).strip()
    problems: list[str] = []
    warnings: list[str] = []
    if not value:
        problems.append("tiêu đề rỗng")
    if contains_html(value):
        problems.append("tiêu đề chứa HTML")
    hidden = invisible_chars(value)
    if hidden:
        problems.append("tiêu đề chứa ký tự vô hình/điều khiển (" + ", ".join(hidden[:4]) + ")")
    if _CLICKBAIT.search(value) or _EVERYONE_MUST.search(value) or SHOUTY_PUNCT.search(value) or _shouting(value):
        problems.append("tiêu đề có dấu hiệu giật tít/hứa hẹn thiếu cơ sở")
    if value and value.upper() == value and any(ch.isalpha() for ch in value):
        problems.append("tiêu đề viết hoa toàn bộ")
    if _EMOJI.search(value) or "!!" in value:
        problems.append("tiêu đề chứa emoji hoặc dấu chấm than lặp")
    if missing_vietnamese_diacritics(value):
        problems.append("tiêu đề tiếng Việt bị mất dấu")
    length = len(value)
    if value and not preferred_min <= length <= preferred_max:
        warnings.append(f"độ dài {length} ký tự ngoài khoảng khuyến nghị {preferred_min}-{preferred_max}")
    if primary_keyword and not keyword_present(value, primary_keyword):
        warnings.append("tiêu đề không chứa từ khóa chính")
    if _CLICHE_TITLE.search(value):
        warnings.append("tiêu đề dùng công thức sáo rỗng (" + _CLICHE_TITLE.search(value).group(0) + ")")
    if length > 100:
        problems.append("tiêu đề quá dài (> 100 ký tự)")
    return TitleCheck(title=value, length=length, valid=not problems, problems=problems, warnings=warnings)


def keyword_placement(markdown_body: str, primary_keyword: str | None) -> dict[str, bool]:
    """Where the primary keyword appears (informative; no density targets)."""
    if not primary_keyword:
        return {}
    paragraphs = [p for p in markdown_body.split("\n\n") if p.strip() and not p.lstrip().startswith("#")]
    headings = [line for line in markdown_body.splitlines() if line.startswith("## ")]
    return {
        "first_paragraph": bool(paragraphs) and keyword_present(paragraphs[0], primary_keyword),
        "any_h2": any(keyword_present(h, primary_keyword) for h in headings),
        "body": keyword_present(markdown_body, primary_keyword),
    }
