"""Copyright safeguards: verbatim n-gram overlap AND cross-language translation alignment.

* ``verbatim_overlap`` — share of the article's word n-grams found verbatim in each source + the longest
  copied run (catches copy-paste from Vietnamese sources).
* translation alignment (computed in the same call, fields ``translation_*``) — a near-translation of an
  English source shares no n-grams with it, but it keeps the source's *anchors* (proper names, acronyms,
  numbers, versions) in the source's ORDER. For each source we align the first-occurrence sequence of
  anchors (longest common subsequence) and measure:

  - ``coverage``        = aligned anchors / anchors of the source (how much of the source is retold);
  - ``local_precision`` = aligned anchors / article anchors inside the aligned span (whether that part of the
    article adds anything of its own — a translated section introduces almost no new names or numbers).

  An independent analysis cites the same facts but in its own order and surrounded by its own examples, so
  coverage stays low or the aligned anchors are spread across the whole article (low local precision).
  Calibrated in ``tests/test_qa_editorial_gate.py`` (good article vs. near-translation of the same source).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.utils.text import markdown_to_plain, nfc, ngrams, normalize_for_match, split_sentences

# Ngưỡng dấu hiệu "bản dịch/viết lại theo trình tự nguồn" (hiệu chỉnh bằng bộ bài mẫu đối kháng).
TRANSLATION_MIN_SOURCE_ANCHORS = 12
TRANSLATION_STRONG = (0.6, 0.75, 12)  # coverage, local precision, số mốc khớp tối thiểu -> bắt buộc
TRANSLATION_WEAK = (0.5, 0.65, 10)  # -> khuyến nghị (bài tốt trong bộ mẫu: tối đa 0,57 / 0,6 / 9)

_NUMBER = re.compile(r"(?<![\w.,])(\d{1,3}(?:[.,]\d{3})+(?![\d])|\d+(?:[.,]\d+)?)(?![\w])")
_TOKEN = re.compile(r"\w[\w.+#]*")
_CITE = re.compile(r"\[(?:S|L)\d+\]")
_EN_COMMON = frozenset("""a an and are as at be but by for from has have he her his i if in into is it its of on or our
she so than that the their them then there these they this those to was we were what when which while who will with
you your""".split())


@dataclass
class OverlapReport:
    max_ratio: float = 0.0
    max_ratio_source: str | None = None
    longest_run_words: int = 0
    longest_run_source: str | None = None
    longest_run_snippet: str = ""
    per_source: dict[str, float] = field(default_factory=dict)
    # ---- dịch/viết lại theo trình tự nguồn (khác ngôn ngữ vẫn phát hiện được)
    translation_source: str | None = None
    translation_coverage: float = 0.0
    translation_local_precision: float = 0.0
    translation_matched: int = 0
    translation_per_source: dict[str, tuple[float, float, int]] = field(default_factory=dict)

    @property
    def translation_strong(self) -> bool:
        cov, prec, matched = TRANSLATION_STRONG
        return self.translation_coverage >= cov and self.translation_local_precision >= prec \
            and self.translation_matched >= matched

    @property
    def translation_weak(self) -> bool:
        cov, prec, matched = TRANSLATION_WEAK
        return self.translation_coverage >= cov and self.translation_local_precision >= prec \
            and self.translation_matched >= matched

    def translation_note(self) -> str:
        return (f"{self.translation_source}: {self.translation_matched} tên riêng/số liệu xuất hiện theo đúng trình "
                f"tự của nguồn (bao phủ {self.translation_coverage:.0%} mốc của nguồn, "
                f"{self.translation_local_precision:.0%} mốc trong đoạn tương ứng của bài đến từ nguồn này)")


def _tokens(text: str) -> list[str]:
    return normalize_for_match(text).split()


# --------------------------------------------------------------------------- anchors
def _norm_number(raw: str) -> str:
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw):
        return re.sub(r"[.,]", "", raw)
    return raw.replace(",", ".")


def anchor_sequence(text: str) -> list[str]:
    """Distinct anchors (numbers, acronyms, names) in first-occurrence order.

    A capitalised word is an anchor only when it is not sentence-initial (so English "The"/"Reaction" and
    Vietnamese "Theo"/"Trong" at the start of a sentence do not count); tokens with inner capitals
    ("JavaScript", "iOS", "CSS") and numbers count anywhere. Only ASCII tokens are anchors — names keep their
    Latin spelling across languages, Vietnamese words do not."""
    seen: dict[str, None] = {}
    for sentence in split_sentences(nfc(text)):
        sentence = _CITE.sub(" ", sentence)
        sentence = _NUMBER.sub(lambda m: " N" + _norm_number(m.group(1)) + " ", sentence)
        tokens = list(_TOKEN.finditer(sentence))
        for index, match in enumerate(tokens):
            token = match.group(0).rstrip(".")
            if not token or not token.isascii():
                continue
            if token.startswith("N") and token[1:2].isdigit():
                key = token[1:]
            elif len(token) >= 2 and (any(ch.isupper() for ch in token[1:]) or (
                    token[:1].isupper() and index > 0 and token.lower() not in _EN_COMMON)):
                key = token.lower()
            else:
                continue
            seen.setdefault(key, None)
    return list(seen)


def _lcs_indices(article: list[str], source: list[str]) -> list[int]:
    """Indices in ``article`` of one longest common subsequence with ``source``."""
    n, m = len(article), len(source)
    table = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        row, below = table[i], table[i + 1]
        for j in range(m - 1, -1, -1):
            row[j] = below[j + 1] + 1 if article[i] == source[j] else max(below[j], row[j + 1])
    indices: list[int] = []
    i = j = 0
    while i < n and j < m:
        if article[i] == source[j]:
            indices.append(i)
            i += 1
            j += 1
        elif table[i + 1][j] >= table[i][j + 1]:
            i += 1
        else:
            j += 1
    return indices


def translation_alignment(article_plain: str, source_text: str) -> tuple[float, float, int]:
    """(coverage, local_precision, matched) of the article's anchors against one source (see module doc)."""
    source_seq = anchor_sequence(source_text)
    if len(source_seq) < TRANSLATION_MIN_SOURCE_ANCHORS:
        return 0.0, 0.0, 0
    article_seq = anchor_sequence(article_plain)
    aligned = _lcs_indices(article_seq, source_seq)
    if not aligned:
        return 0.0, 0.0, 0
    span = aligned[-1] - aligned[0] + 1
    return round(len(aligned) / len(source_seq), 3), round(len(aligned) / span, 3), len(aligned)


# --------------------------------------------------------------------------- main entry
def verbatim_overlap(article_markdown: str, sources: list[tuple[str, str]], *, n: int = 8) -> OverlapReport:
    """Share of the article's word n-grams found verbatim in each source + longest copied run, plus the
    cross-language translation alignment of every source (``translation_*`` fields)."""
    report = OverlapReport()
    article_plain = markdown_to_plain(article_markdown, keep_headings=False)
    article_tokens = _tokens(article_plain)
    for sid, text in sources:
        coverage, precision, matched = translation_alignment(article_plain, text or "")
        if matched:
            report.translation_per_source[sid] = (coverage, precision, matched)
            if (coverage * precision, matched) > (report.translation_coverage * report.translation_local_precision,
                                                  report.translation_matched):
                report.translation_source = sid
                report.translation_coverage, report.translation_local_precision = coverage, precision
                report.translation_matched = matched
    if len(article_tokens) < n:
        return report
    article_grams = [tuple(article_tokens[i : i + n]) for i in range(len(article_tokens) - n + 1)]
    for sid, text in sources:
        source_tokens = _tokens(text or "")
        if len(source_tokens) < n:
            continue
        source_grams = ngrams(source_tokens, n)
        hits = [gram in source_grams for gram in article_grams]
        ratio = sum(hits) / len(article_grams)
        report.per_source[sid] = round(ratio, 4)
        if ratio > report.max_ratio:
            report.max_ratio, report.max_ratio_source = round(ratio, 4), sid
        run = best = 0
        best_end = 0
        for index, hit in enumerate(hits):
            run = run + 1 if hit else 0
            if run > best:
                best, best_end = run, index
        if best:
            words = best + n - 1
            if words > report.longest_run_words:
                start = best_end - best + 1
                report.longest_run_words = words
                report.longest_run_source = sid
                report.longest_run_snippet = " ".join(article_tokens[start : start + min(words, 40)])
    return report
