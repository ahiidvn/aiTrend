"""Meta description validation: 140-149 characters after Unicode NFC, measured by Python.

Length = NFC code points after whitespace runs (incl. NBSP) collapse to one space — exactly the text stored in
metadata.json. Invisible/format characters (zero-width space/joiner, BOM, soft hyphen, bidi controls) and
control characters are rejected rather than silently counted: they inflate the measured length without being
visible. Emoji and clickbait wording are rejected as well (people-first, no sensationalism).
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from src.utils.text import contains_html, missing_vietnamese_diacritics, nfc, normalize_for_match

_END_OK = re.compile(r"[.!?…»”\")]$")
# Emoji: khối biểu tượng chính (gồm cờ quốc gia) + biểu tượng lẻ hay gặp (⭐ ⏰ ⬆ ⌛).
EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B05-\u2B07\u2B1B\u2B1C\u2B50\u2B55"
                   "\u231A\u231B\u23E9-\u23F3\u23F8-\u23FA\u3030\u303D\u3297\u3299]")
# Từ ngữ giật tít (dùng chung cho tiêu đề và meta description).
CLICKBAIT = re.compile(
    r"(?<!\w)(?:(?<!cú )sốc|choáng|choáng váng|không thể tin nổi|không tin nổi|bí mật mà|sự thật kinh hoàng|"
    r"sự thật động trời|động trời|chấn động|gây bão|kinh hoàng|giết chết|cực sốc|hết hồn|rụng rời|khủng khiếp|"
    r"điên rồ|không ai ngờ|phũ phàng|tin nóng|cảnh báo khẩn|khẩn cấp|mất trắng|"
    r"chắc chắn (?:lên|đạt) top|top 1 google|100% (?:hiệu quả|thành công)|kiếm tiền tỷ|"
    r"you won'?t believe|shocking|must see)(?!\w)",
    re.I,
)
SHOUTY_PUNCT = re.compile(r"\?!|!\?|!!")
# Prompt SEO cấm mở meta bằng các cụm này (E2E 01/12/2026 vẫn ra "Tìm hiểu chi tiết…") — nay Python đo.
_GENERIC_META_OPENING = re.compile(r"^(?:tìm hiểu|khám phá|bài viết (?:này|dưới đây)|cùng (?:tìm hiểu|khám phá)|"
                                   r"hãy cùng|trong bài viết)(?!\w)", re.I)
# Sáo ngữ/cường điệu persona cấm — meta là đoạn người đọc thấy đầu tiên trên Google (E2E 01/12/2026: "Giải pháp toàn
# diện … giải quyết triệt để").
_META_CLICHE = re.compile(r"(?<!\w)(?:giải pháp toàn diện|toàn diện nhất|tất tần tật|mọi điều bạn cần biết|vô cùng|"
                          r"triệt để|hàng đầu|tốt nhất|đỉnh cao|thay đổi cuộc chơi|kỷ nguyên mới|cực kỳ)(?!\w)", re.I)
KEYWORD_LONG_TOKENS = 5  # từ khóa dài hơn: chấp nhận khi >= 70% âm tiết có mặt (không thể chèn nguyên cụm tự nhiên)


def invisible_chars(text: str) -> list[str]:
    """Format/control characters that are invisible or reorder text (U+200B, U+FEFF, U+00AD, U+202E…)."""
    found = []
    for ch in text or "":
        category = unicodedata.category(ch)
        if (category == "Cf" or (category == "Cc" and ch not in "\t\n\r")) and ch not in found:
            found.append(ch)
    return [f"U+{ord(ch):04X}" for ch in found]


@dataclass
class MetaCheck:
    text: str
    length: int
    valid: bool
    has_keyword: bool
    problems: list[str] = field(default_factory=list)


def measure(text: str | None) -> int:
    """Length as counted for the meta description rule (NFC code points, incl. spaces)."""
    return len(nfc(text or "").strip())


def keyword_present(text: str, keyword: str | None) -> bool:
    if not keyword:
        return True
    hay = f" {normalize_for_match(text)} "
    key = normalize_for_match(keyword)
    if not key:
        return True
    if f" {key} " in hay:
        return True
    tokens = [t for t in key.split() if len(t) > 1]
    if not tokens:
        return False
    present = sum(1 for t in tokens if f" {t} " in hay)
    if len(tokens) > KEYWORD_LONG_TOKENS:
        return present / len(tokens) >= 0.7
    return present == len(tokens)


def check_meta_description(text: str | None, *, min_len: int = 140, max_len: int = 149,
                           primary_keyword: str | None = None, require_keyword: bool = True) -> MetaCheck:
    value = re.sub(r"\s+", " ", nfc(text or "")).strip()
    length = len(value)
    problems: list[str] = []
    if not value:
        problems.append("meta description rỗng")
    if contains_html(value):
        problems.append("chứa HTML hoặc HTML entity")
    hidden = invisible_chars(value)
    if hidden:
        problems.append("chứa ký tự vô hình/điều khiển (" + ", ".join(hidden[:4]) + ") làm sai số ký tự đo được")
    if EMOJI.search(value):
        problems.append("chứa emoji")
    if CLICKBAIT.search(value) or SHOUTY_PUNCT.search(value):
        problems.append("có từ ngữ/dấu câu giật tít")
    if missing_vietnamese_diacritics(value):
        problems.append("tiếng Việt bị mất dấu")
    if _GENERIC_META_OPENING.match(value):
        problems.append("mở bằng cụm sáo rỗng (Tìm hiểu/Khám phá/Bài viết này…) thay vì điều người đọc nhận được")
    cliche = _META_CLICHE.search(value)
    if cliche:
        problems.append(f"có sáo ngữ/cường điệu ('{cliche.group(0)}')")
    if length < min_len:
        problems.append(f"quá ngắn: {length} ký tự (< {min_len})")
    if length > max_len:
        problems.append(f"quá dài: {length} ký tự (> {max_len})")
    if value.endswith(("...", "…", " ", ",", ";", ":", "-")):
        problems.append("có dấu hiệu bị cắt cụt")
    elif value and not _END_OK.search(value):
        problems.append("không kết thúc bằng câu hoàn chỉnh")
    has_kw = keyword_present(value, primary_keyword)
    if require_keyword and not has_kw:
        problems.append("không chứa từ khóa chính")
    return MetaCheck(text=value, length=length, valid=not problems, has_keyword=has_kw, problems=problems)


def select_meta_description(candidates: list[str], *, min_len: int = 140, max_len: int = 149,
                            primary_keyword: str | None = None) -> tuple[MetaCheck | None, list[MetaCheck]]:
    """Pick the first fully valid candidate (Python-measured); never truncates text to fit."""
    checks = [check_meta_description(c, min_len=min_len, max_len=max_len, primary_keyword=primary_keyword)
              for c in candidates if isinstance(c, str)]
    valid = [c for c in checks if c.valid]
    if valid:
        # Ưu tiên độ dài nằm giữa khoảng (an toàn với hiển thị) khi có nhiều lựa chọn hợp lệ.
        middle = (min_len + max_len) / 2
        return min(valid, key=lambda c: abs(c.length - middle)), checks
    return None, checks
