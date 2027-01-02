"""Text normalisation and the project's single, documented word-count rule.

QUY TẮC ĐẾM TỪ (áp dụng thống nhất trong toàn dự án — xem README):
    1. Chuẩn hóa Unicode NFC.
    2. Loại bỏ: YAML front matter, khối code (``` / ~~~), chú thích HTML, thẻ HTML,
       ảnh Markdown, URL trong liên kết (giữ anchor text), mã trích dẫn [S1], [1],
       ký hiệu callout [!NOTE], mục "Nguồn tham khảo" và đoạn ghi nhận vai trò AI.
    3. Tách theo khoảng trắng; một "từ" là token có ít nhất một chữ cái hoặc chữ số.
       Với tiếng Việt, mỗi âm tiết cách nhau bởi khoảng trắng được tính là một từ
       (giống cách đếm của trình soạn thảo văn bản).
"""

from __future__ import annotations

import hashlib
import html
import re
import unicodedata
from collections import Counter
from collections.abc import Iterable

_WS = re.compile(r"\s+")
_FRONT_MATTER = re.compile(r"\A---\s*\n.*?\n---\s*\n", re.S)
# Khối code rào ở mọi vị trí: cấp cao nhất, thụt lề trong mục danh sách, trong blockquote/callout ("> ```").
FENCE_ANY = re.compile(
    r"^(?P<indent>[ \t]*)(?P<quote>(?:>[ \t]?)*)(?P<fence>`{3,}|~{3,})[ \t]*(?P<info>[^\n`]*)\n(?P<code>.*?)"
    r"^[ \t]*(?:>[ \t]?)*(?P=fence)[ \t]*$",
    re.S | re.M,
)
_FENCED_CODE = FENCE_ANY
_HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
_HTML_TAG = re.compile(r"<[^>]+>")
_MD_IMAGE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_MD_LINK = re.compile(r"\[([^\]]+)\]\((?:[^()\s]+|\([^)]*\))*(?:\s+\"[^\"]*\")?\)")
_CITATION = re.compile(r"\[(?:S\d+|L\d+|\d+)(?:\s*[,;]\s*(?:S\d+|\d+))*\]")
_CALLOUT_MARK = re.compile(r"\[!(?:NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]", re.I)
_MARKED_BLOCK = re.compile(
    r"<!--\s*(references|ai-disclosure|status-note)\s*-->.*?<!--\s*/\1\s*-->", re.S | re.I
)
# Mục nguồn do AI tự viết: "## Nguồn tham khảo…", "### **Tài liệu tham khảo**", "## Nguồn:" (không khớp
# "## Nguồn gốc của vấn đề" — "Nguồn" đứng một mình phải là toàn bộ heading).
_REFERENCES_HEADING = re.compile(
    r"^(#{2,4})\s*(?:\*\*|__)?\s*(?:(?:nguồn tham khảo|tài liệu tham khảo|references|sources)\b.*"
    r"|nguồn(?: dẫn| trích dẫn)?\s*:?\s*(?:\*\*|__)?\s*:?\s*)$",
    re.I | re.M,
)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])[\"”’)\]]*\s+(?=[\"“‘(\[]?[A-ZÀ-Ỹ0-9Đ])")
# Inline code `...` / ``...`` (một dòng). Được che trước mọi phép biến đổi văn xuôi để không sửa nội dung code.
INLINE_CODE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
_MASK_OPEN = "\ue000"
_MASK_BASE = 0xE100
_MASK_TOKEN = re.compile("\ue000([\ue100-\uf8ff])")
_PERCENT_WORDS = r"%|phần trăm\b|percent\b|per cent\b|pct\b"

VI_CHARS = set(
    "àáạảãâầấậẩẫăằắặẳẵèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹđ"
)

STOPWORDS_EN = frozenset(
    """a an and are as at be been but by can could did do does for from had has have how i if in into is it
    its it's just may might more most new no not of on or our out over said says so than that the their them
    then there these they this those to up us was we were what when which while who why will with would you
    your about after all also any because before being between both each few get got here like make many much
    now only other own same should some such through under very via vs way well yet""".split()
)
STOPWORDS_VI = frozenset(
    """và của là có cho các những được trong với một này đã không người khi đến từ theo như để về thì vào ra
    nhưng cũng sẽ đang lại nên còn rất nhiều hơn bị do tại trên dưới nếu mà vì sau trước đó nào gì ai bao năm
    ngày tháng giờ hay hoặc chỉ cả mới vẫn đều thêm phải làm biết thể việc điều kia ấy nhau mình chúng tôi bạn
    họ nó ông bà anh chị cùng giữa qua lên xuống ngoài bằng""".split()
)
STOPWORDS = STOPWORDS_EN | STOPWORDS_VI | frozenset(
    {"cua", "va", "la", "co", "cho", "cac", "nhung", "duoc", "trong", "voi", "mot", "nay",
     "http", "https", "www", "com", "html", "amp", "nbsp"}
)
_URLISH = re.compile(r"https?://\S+|www\.\S+|&#x?[0-9a-f]+;?", re.I)


def nfc(text: str | None) -> str:
    return unicodedata.normalize("NFC", text or "")


def collapse_ws(text: str) -> str:
    return _WS.sub(" ", text).strip()


def strip_accents(text: str) -> str:
    """Remove Vietnamese diacritics (đ -> d) while keeping base letters."""
    text = (text or "").replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")


def normalize_for_match(text: str | None) -> str:
    """Lowercase, accent-free, punctuation-free form used for keyword matching."""
    text = strip_accents(nfc(text).lower())
    text = re.sub(r"[^\w+#./-]+", " ", text)
    text = re.sub(r"(?<!\w)[./-]+|[./-]+(?!\w)", " ", text)
    return collapse_ws(text)


def normalize_title(text: str | None) -> str:
    """Normalised title for duplicate detection (accent/punctuation/case-insensitive)."""
    text = strip_accents(nfc(html.unescape(text or "")).lower())
    text = re.sub(r"[^\w]+", " ", text)
    return collapse_ws(text)


def tokenize(text: str | None, *, drop_stopwords: bool = True, min_len: int = 2) -> list[str]:
    """Accent-free tokens. Stopwords are checked on the *accented* word first ("không", "người"
    are dropped; "bán"/"tải" are not confused with "bạn"/"tại"), then the accents are removed."""
    words = nfc(_URLISH.sub(" ", html.unescape(text or ""))).lower()
    words = re.sub(r"[^\w+#./-]+", " ", words)
    words = re.sub(r"(?<!\w)[./-]+|[./-]+(?!\w)", " ", words)
    out = []
    for word in words.split():
        word = word.strip("./-")
        tok = strip_accents(word)
        if len(tok) < min_len or tok.startswith("#"):
            continue
        # Từ không dấu chỉ so với danh sách không dấu (vd. "cua", "va" trong văn bản gõ không dấu)
        if drop_stopwords and (word in STOPWORDS or (word == tok and tok in STOPWORDS)):
            continue
        out.append(tok)
    return out


def top_terms(texts: Iterable[str], n: int = 12) -> list[str]:
    """Most frequent informative unigrams + bigrams across texts (topic signature)."""
    counter: Counter[str] = Counter()
    for text in texts:
        toks = tokenize(text)
        counter.update(t for t in toks if not t.isdigit())
        counter.update(f"{a} {b}" for a, b in zip(toks, toks[1:], strict=False))
    ranked = [t for t, c in counter.most_common(n * 3) if c >= 1]
    picked: list[str] = []
    for term in ranked:
        if " " in term and counter[term] < 2:
            continue
        if any(term in p.split() for p in picked if " " in p):
            continue
        picked.append(term)
        if len(picked) >= n:
            break
    return picked


def is_vietnamese(text: str | None, threshold: float = 0.02) -> bool:
    letters = [ch for ch in (text or "").lower() if ch.isalpha()]
    if not letters:
        return False
    return sum(1 for ch in letters if ch in VI_CHARS) / len(letters) >= threshold


# Âm tiết tiếng Việt viết KHÔNG dấu nhưng khi viết đúng luôn có dấu, và không trùng từ tiếng Anh thông dụng —
# dùng để nhận ra tiêu đề/mô tả bị mất dấu (E2E 01/12/2026: "Hieu suat AI trong Search Console: Hieu lam ve…").
_UNACCENTED_VI = frozenset("""
hieu suat nguoi dung cach viet nhung cua voi duoc phan tich huong khong thuc giai chien luoc trien khai
dinh thiet lieu nguon khao tuong thong truong nhieu nhat nhanh chung dieu nghiep doanh gioi tren duoi truoc
nhu loi ich rui lam ve va trong mot cac nay khi
""".split())


def missing_vietnamese_diacritics(text: str | None) -> bool:
    """Vietnamese text written without diacritics: no accented letter at all while >= 2 tokens are Vietnamese
    syllables that always carry a mark when spelled correctly."""
    tokens = re.findall(r"[^\W\d_]+", nfc(text or "").lower())
    if not tokens or any(ch in VI_CHARS for token in tokens for ch in token):
        return False
    return sum(1 for token in tokens if token in _UNACCENTED_VI) >= 2


def html_to_text(fragment: str | None) -> str:
    """Strip tags and unescape entities (lightweight, for feed summaries)."""
    if not fragment:
        return ""
    text = _HTML_COMMENT.sub(" ", fragment)
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
    text = re.sub(r"<br\s*/?>|</p>|</li>|</h\d>", "\n", text, flags=re.I)
    text = _HTML_TAG.sub(" ", text)
    text = html.unescape(text)
    lines = [collapse_ws(line) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)


def contains_html(text: str | None) -> bool:
    return bool(text) and bool(re.search(r"<[a-zA-Z/!][^>]*>|&[a-zA-Z]+;|&#\d+;", text))


def remove_references_section(markdown: str) -> str:
    match = _REFERENCES_HEADING.search(markdown)
    if not match:
        return markdown
    level = len(match.group(1))
    rest = markdown[match.end():]
    nxt = re.search(rf"^#{{1,{level}}}\s", rest, re.M)
    return markdown[: match.start()] + (rest[nxt.start():] if nxt else "")


def markdown_to_plain(markdown: str | None, *, keep_headings: bool = True) -> str:
    """Markdown body -> plain text following the project's word-count rule."""
    text = nfc(markdown)
    text = _FRONT_MATTER.sub("", text)
    text = _MARKED_BLOCK.sub(" ", text)
    text = _FENCED_CODE.sub(" ", text)
    text = remove_references_section(text)
    text = _HTML_COMMENT.sub(" ", text)
    text = _HTML_TAG.sub(" ", text)
    text = _MD_IMAGE.sub(" ", text)
    text = _MD_LINK.sub(r"\1", text)
    text = _CITATION.sub("", text)
    text = _CALLOUT_MARK.sub("", text)
    text = html.unescape(text)
    lines = []
    for line in text.splitlines():
        stripped = line.strip()
        if re.match(r"^#\s", stripped):
            continue  # H1 = tiêu đề bài (metadata), không tính vào nội dung chính
        if not keep_headings and stripped.startswith("#"):
            continue
        stripped = re.sub(r"^(#{1,6}|>+|[-*+]|\d+[.)])\s+", "", stripped)
        stripped = re.sub(r"(\*\*|__|\*|_|`)", "", stripped)
        stripped = stripped.replace("|", " ")
        if re.fullmatch(r"[-:\s]*", stripped):
            stripped = ""
        lines.append(stripped)
    return "\n".join(lines).strip()


def count_words(text: str | None) -> int:
    """Whitespace-delimited tokens containing at least one letter or digit."""
    return sum(1 for tok in nfc(text).split() if any(ch.isalnum() for ch in tok))


def count_markdown_words(markdown: str | None) -> int:
    """Main-content word count of a Markdown article (the official project rule)."""
    return count_words(markdown_to_plain(markdown))


def split_sentences(text: str) -> list[str]:
    text = collapse_ws(text)
    if not text:
        return []
    return [s.strip() for s in _SENTENCE_SPLIT.split(text) if s.strip()]


def split_paragraphs(markdown: str) -> list[str]:
    """Paragraph blocks of a Markdown body (excluding code fences)."""
    body = _FENCED_CODE.sub("\n\n", nfc(markdown))
    return [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]


def truncate_on_word(text: str | None, limit: int, ellipsis: str = "…") -> str:
    text = collapse_ws(nfc(text))
    if len(text) <= limit:
        return text
    cut = text[: max(0, limit - len(ellipsis))]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-") + ellipsis


def sha256_hex(text: str | bytes) -> str:
    data = text.encode("utf-8") if isinstance(text, str) else text
    return hashlib.sha256(data).hexdigest()


def short_hash(text: str, length: int = 12) -> str:
    return sha256_hex(text)[:length]


def ngrams(tokens: list[str], n: int) -> set[tuple[str, ...]]:
    return {tuple(tokens[i : i + n]) for i in range(max(0, len(tokens) - n + 1))}


def mask_inline_code(text: str) -> tuple[str, list[str]]:
    """Replace inline code spans with opaque private-use tokens (no spaces, digits or punctuation),
    so prose regexes (URL removal, spacing cleanup, citation stripping, number checks) never touch code."""
    spans: list[str] = []

    def repl(match: re.Match[str]) -> str:
        if len(spans) >= 0xF8FF - _MASK_BASE:
            return match.group(0)
        spans.append(match.group(0))
        return _MASK_OPEN + chr(_MASK_BASE + len(spans) - 1)

    return INLINE_CODE.sub(repl, text or ""), spans


def unmask_inline_code(text: str, spans: list[str]) -> str:
    if not spans:
        return text
    return _MASK_TOKEN.sub(lambda m: spans[ord(m.group(1)) - _MASK_BASE], text)


def strip_inline_code(text: str, replacement: str = " ") -> str:
    """Prose without inline code spans (used by checks that must ignore code)."""
    return INLINE_CODE.sub(replacement, text or "")


def extract_numbers(text: str) -> set[str]:
    """Numeric tokens (normalised) used to verify statistics against sources.

    Percent words ("40 percent", "40 phần trăm", "40 %") are normalised to "40%"."""
    found = set()
    pattern = r"(?<![\w.])(\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)(\s?(?:" + _PERCENT_WORDS + "))?"
    for match in re.finditer(pattern, text, re.I):
        raw = match.group(1)
        if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw):
            norm = re.sub(r"[.,]", "", raw)
        else:
            norm = raw.replace(",", ".")
        found.add(norm + ("%" if match.group(2) else ""))
    return found
