"""Fingerprints: entities, event type, SimHash and event fingerprint."""

from __future__ import annotations

import hashlib
import html
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime

from rapidfuzz import fuzz

from src.utils.text import nfc, normalize_for_match, strip_accents, tokenize

KNOWN_ENTITIES = {
    "openai", "chatgpt", "gpt", "sora", "codex", "gemini", "google", "deepmind", "bard", "anthropic",
    "claude", "microsoft", "copilot", "github", "meta", "llama", "nvidia", "apple", "amazon", "aws",
    "mistral", "deepseek", "qwen", "alibaba", "xai", "grok", "hugging face", "huggingface", "perplexity",
    "cursor", "windsurf", "ollama", "blogger", "blogspot", "chrome", "chromium", "firefox", "safari",
    "android", "ios", "windows", "macos", "linux", "python", "javascript", "typescript", "react",
    "next.js", "node.js", "vue", "svelte", "angular", "tailwind", "css", "html", "wordpress", "figma",
    "search console", "core update", "samsung", "tesla", "spacex", "intel", "amd", "qualcomm", "tsmc",
    "netflix", "youtube", "tiktok", "bytedance", "baidu", "tencent", "xiaomi", "vingroup", "viettel",
    "fpt", "vng", "zalo", "midjourney", "stable diffusion", "runway", "veo", "notebooklm", "kimi",
}
_GENERIC_CAPS = {
    "the", "a", "an", "how", "why", "what", "when", "where", "who", "this", "that", "these", "new",
    "my", "our", "your", "it", "in", "on", "for", "with", "and", "is", "are", "to", "of", "at", "by",
    "from", "as", "show", "ask", "tell", "hn", "i", "we", "you", "they", "he", "she", "can", "will",
    "ai", "api", "ceo", "us", "uk", "eu", "ui", "ux", "pc", "tv", "faq", "llm", "llms", "cho", "của",
    "và", "khi", "tại", "vì", "những", "các", "một", "người", "năm", "ngày", "tháng", "sau", "trước",
    "hỏi", "bản", "trên", "với", "là", "có", "không", "đã", "sẽ", "đang",
    "january", "february", "march", "april", "may", "june", "july", "august", "september",
    "october", "november", "december", "jan", "feb", "mar", "apr", "jun", "jul", "aug", "sep",
    "sept", "oct", "nov", "dec", "top", "over", "under", "about", "than", "nam", "thang", "ngay",
    "gio", "phut", "lan", "chapter", "part", "day", "week", "year", "q", "h", "x",
}
_GENERIC = {normalize_for_match(w) for w in _GENERIC_CAPS}
_VERSIONED = re.compile(r"\b([A-Za-z][A-Za-z.+#]*)[\s-]?v?(\d+(?:\.\d+){0,3}[a-z]?)\b")
_CAPS_SEQ = re.compile(r"\b([A-ZĐ][\w.+#-]*(?:\s+[A-ZĐ][\w.+#-]*){0,3})")
_CAMEL = re.compile(r"\b[a-z]+[A-Z][A-Za-z]+\b")

EVENT_TYPES: dict[str, tuple[str, ...]] = {
    "launch": ("launch", "launches", "unveil", "introduc", "announc", "ra mat", "gioi thieu", "cong bo",
               "debut", "now available", "chinh thuc"),
    "release": ("release", "phat hanh", "version", "phien ban", "v1", "v2", "v3", "changelog",
                "update", "cap nhat", "ban moi"),
    "security": ("vulnerab", "lo hong", "breach", "cve-", "exploit", "malware", "ransomware",
                 "ro ri", "tan cong", "hack"),
    "acquisition": ("acquire", "acquisition", "thau tom", "mua lai", "merger", "sap nhap"),
    "funding": ("raises", "funding", "goi von", "valuation", "dinh gia", "series a", "series b"),
    "lawsuit": ("lawsuit", "sues", "kien", "court", "toa an", "antitrust", "chong doc quyen"),
    "research": ("paper", "study", "research", "nghien cuu", "benchmark", "arxiv"),
    "policy": ("regulation", "policy", "law", "quy dinh", "chinh sach", "luat", "ban hanh"),
    "tutorial": ("how to", "huong dan", "cach ", "tutorial", "guide", "step by step", "tips", "meo"),
    "opinion": ("why ", "vi sao", "tai sao", "opinion", "goc nhin", "perspective", "should"),
}


def extract_entities(text: str, *, limit: int = 12) -> list[str]:
    """Heuristic named entities: known lexicon, versioned products, capitalised phrases.

    Deterministic: ties are broken by first position in the text, then alphabetically (the
    lexicon is a ``set`` whose iteration order changes with PYTHONHASHSEED between processes,
    which used to change event fingerprints and cluster ids from one run to the next).
    """
    if not text:
        return []
    found: Counter[str] = Counter()
    norm = normalize_for_match(text)
    padded = f" {norm} "
    for entity in sorted(KNOWN_ENTITIES):
        key = normalize_for_match(entity)
        if f" {key} " in padded or (len(key) > 4 and key in norm):
            found[key] += 2
    for name, version in _VERSIONED.findall(text):
        base = normalize_for_match(name)
        if base and base not in _GENERIC and len(base) > 1 and not base.isdigit():
            found[f"{base} {version.lower()}"] += 2
    for match in _CAPS_SEQ.findall(text):
        words = [w for w in match.split() if normalize_for_match(w) not in _GENERIC]
        if not words:
            continue
        phrase = normalize_for_match(" ".join(words))
        if len(phrase) >= 3 and not phrase.isdigit():
            found[phrase] += 1
    for match in _CAMEL.findall(text):
        found[normalize_for_match(match)] += 1

    def position(entity: str) -> int:
        index = padded.find(f" {entity.split()[0]}")
        return index if index >= 0 else len(padded)

    ranked = sorted((e for e in found if e), key=lambda e: (-found[e], position(e), e))
    return ranked[:limit]


def detect_event_type(text: str) -> str:
    norm = f" {strip_accents(normalize_for_match(text))} "
    best, best_hits = "general", 0
    for event, cues in EVENT_TYPES.items():
        hits = sum(1 for cue in cues if cue in norm)
        if hits > best_hits:
            best, best_hits = event, hits
    return best


def _hash64(token: str) -> int:
    return int.from_bytes(hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest(), "big")


def simhash64(text: str, *, shingle: int = 2) -> int:
    """64-bit SimHash over word shingles (accent-insensitive)."""
    tokens = tokenize(text, drop_stopwords=True)
    if not tokens:
        return 0
    features = Counter(
        " ".join(tokens[i : i + shingle]) for i in range(max(1, len(tokens) - shingle + 1))
    )
    vector = [0] * 64
    for feature, weight in features.items():
        h = _hash64(feature)
        for bit in range(64):
            vector[bit] += weight if (h >> bit) & 1 else -weight
    value = 0
    for bit in range(64):
        if vector[bit] > 0:
            value |= 1 << bit
    return value


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def simhash_hex(value: int) -> str:
    return f"{value:016x}"


def event_fingerprint(entities: list[str], text: str, when: datetime | None) -> str:
    """Stable id for "the same event": main entities + event type + ISO week."""
    core = sorted(entities[:4])
    event = detect_event_type(text)
    week = f"{when.isocalendar().year}-W{when.isocalendar().week:02d}" if when else "undated"
    raw = "|".join(core) + f"#{event}#{week}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


def jaccard(a: set[str] | list[str], b: set[str] | list[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def overlap_coefficient(a: set[str] | list[str], b: set[str] | list[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / min(len(sa), len(sb))


# Phiên bản gắn với tên sản phẩm: "Python 3.15.1", "GPT-6", "Node.js v25.2.0", "Chrome 141". Đọc được cả
# tiêu đề gốc lẫn tiêu đề đã chuẩn hóa trong lịch sử ("python 3 15 1": chuỗi số liền nhau = một phiên bản).
_VERSION_TOKEN = re.compile(r"(?<![\w.])([a-z][a-z+#]*)[ -]?v?(\d+(?:[. ]\d+){0,3})(?!\w)(?!\.\d)")


def version_tags(title: str) -> set[str]:
    """Version numbers attached to a name in a title, e.g. {"3.15.1"} or {"6"} (years after
    generic words such as month names are ignored)."""
    text = re.sub(r"[^a-z0-9.+# -]+", " ", strip_accents(nfc(html.unescape(title or ""))).lower())
    tags: set[str] = set()
    for name, version in _VERSION_TOKEN.findall(text):
        if name in _GENERIC:
            continue
        tags.add(".".join(re.split(r"[. ]", version)))
    return tags


def _versions_compatible(a: str, b: str) -> bool:
    pa, pb = a.split("."), b.split(".")
    n = min(len(pa), len(pb))
    return pa[:n] == pb[:n]  # "6" ~ "6.2" (không đủ thông tin); "3.15.1" khác "3.14.3"


_MONTH_NUMBERS = {
    "january": 1, "jan": 1, "february": 2, "feb": 2, "march": 3, "mar": 3, "april": 4, "apr": 4, "may": 5,
    "june": 6, "jun": 6, "july": 7, "jul": 7, "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10, "november": 11, "nov": 11, "december": 12, "dec": 12,
}
# Tháng chỉ được tính khi đi kèm số (ngày/năm) để không nhầm "may"/"march" là động từ.
_MONTH_MENTION = re.compile(r"\b(" + "|".join(sorted(_MONTH_NUMBERS, key=len, reverse=True)) + r")\.?\s+\d")
_VI_MONTH = re.compile(r"\bthang\s+(\d{1,2})\b")


def month_tags(title: str) -> set[int]:
    """Months a title is about ("December 2026 core update", "tháng 11") — a dated event marker."""
    text = strip_accents(nfc(html.unescape(title or ""))).lower()
    months = {_MONTH_NUMBERS[m] for m in _MONTH_MENTION.findall(text)}
    months |= {int(m) for m in _VI_MONTH.findall(text) if 1 <= int(m) <= 12}
    return months


@dataclass(frozen=True)
class TitleMarkers:
    """What makes two similar-looking titles provably different events."""

    versions: frozenset[str]
    months: frozenset[int]
    lead_product: str | None
    products: frozenset[str]


def _title_products(title: str) -> tuple[str | None, frozenset[str]]:
    """Known product/company names in a title and the one mentioned first (the subject)."""
    padded = f" {normalize_for_match(title)} "
    hits = []
    for entity in sorted(KNOWN_ENTITIES):
        key = normalize_for_match(entity)
        index = padded.find(f" {key} ")
        if index >= 0:
            hits.append((index, -len(key), key))
    hits.sort()
    return (hits[0][2] if hits else None), frozenset(key for _, _, key in hits)


def release_markers(title: str) -> TitleMarkers:
    """Precompute once per title when comparing many pairs."""
    lead, products = _title_products(title)
    return TitleMarkers(frozenset(version_tags(title)), frozenset(month_tags(title)), lead, products)


def markers_conflict(a: TitleMarkers, b: TitleMarkers, *, products: bool = True) -> bool:
    """``products=False`` checks only versions/months (used against content memory, where an
    article's own Vietnamese title may lead with a different name than the source headline)."""
    shared_release = False
    if a.versions and b.versions:
        if not any(_versions_compatible(x, y) for x in a.versions for y in b.versions):
            return True  # "Python 3.15.0" vs "Python 3.14.0", "GPT-6" vs "Gemini 4"
        shared_release = True  # cùng "GPT-6": khác chủ thể ("Microsoft thêm GPT-6…") vẫn có thể cùng sự kiện
    if a.months and b.months and not (a.months & b.months):
        return True  # "December 2026 core update" vs "November 2026 spam update"
    # Cùng khuôn tiêu đề nhưng khác chủ thể và không nhắc tới nhau:
    # "Claude … is now available in GitHub Copilot" vs "Gemini … is now available in GitHub Copilot"
    return bool(products and not shared_release and a.lead_product and b.lead_product
                and a.lead_product not in b.products and b.lead_product not in a.products)


def versions_conflict(title_a: str, title_b: str) -> bool:
    """True when two titles are provably about different events: different versions of a
    release, different months of a dated event, or different leading products that the other
    title never mentions."""
    return markers_conflict(release_markers(title_a), release_markers(title_b))


def _number_groups(tokens: list[str]) -> set[str]:
    """Consecutive numeric tokens of a normalised title form one version ("3 15 1" -> "3.15.1")."""
    groups: set[str] = set()
    run: list[str] = []
    for token in [*tokens, ""]:
        if token.isdigit():
            run.append(token)
            continue
        if run:
            groups.add(".".join(run))
            run = []
        if token and any(ch.isdigit() for ch in token):
            groups.add(token)
    return groups


def title_similarity(a: str, b: str) -> float:
    """Normalised-title similarity (0-100) that resists subset inflation.

    ``token_set_ratio`` returns 100 whenever one title's tokens are a subset of the other
    ("OpenAI" vs "OpenAI launches X"), so it is only trusted for long, comparable titles.
    """
    ta, tb = a.split(), b.split()
    if not ta or not tb:
        return 0.0
    score = float(fuzz.token_sort_ratio(a, b))
    shorter, longer = sorted((len(ta), len(tb)))
    if shorter >= 5 and shorter / longer >= 0.6:
        score = max(score, float(fuzz.token_set_ratio(a, b)))
    # "React 19.3 released…" vs "Vue 4 released…": khác phiên bản/sản phẩm có số -> khác sự kiện.
    # Tiêu đề chuẩn hóa tách "3.15.1" thành "3 15 1": gom lại trước khi so để "3" chung không che lấp.
    numbers_a, numbers_b = _number_groups(ta), _number_groups(tb)
    if numbers_a and numbers_b and not (numbers_a & numbers_b):
        score *= 0.75
    return score
