"""Objective anti-rewrite signals (Python, no AI).

The writer marks factual sentences with internal [S#] codes (and leaves its own analysis
unmarked), so the structure of a draft reveals whether it is an independent piece or a
retelling of the sources:

* ``analysis_ratio``  — share of prose SENTENCES without source codes (explanation, analysis,
  application). Measured per sentence: a 5-sentence paragraph with one cited fact is mostly
  analysis, not "a cited paragraph". A news rewrite cites almost every sentence.
  (``paragraph_analysis_ratio`` keeps the older paragraph-level figure for information.)
* ``dominant_share``  — share of all citations pointing to the single most-used source.
  A rewrite/translation of one article leans on one source throughout. ``dominant_is_official``
  tells the gate when that source is the primary/official one (release notes, docs, repo) —
  relying on it is good research practice, not a sign of rewriting by itself.
* ``news_style_opening`` — the first paragraph reads like a wire story ("Vừa qua, X công bố…")
  instead of opening with the problem and why it matters to the reader.
* ``topic_terms`` / ``topic_relevance`` — is the article about the researched topic at all? Terms are the
  proper names/acronyms of the dossier (they keep their Latin spelling in a Vietnamese article, unlike
  English keywords) ranked by how many sources mention them; relevance = share of them the article uses.
  An article whose strategist ignored the dossier (e.g. Blogger speed tips for an EU-law topic) scores ~0.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field

from src.core.models import ResearchDossier
from src.utils.text import FENCE_ANY, INLINE_CODE, markdown_to_plain, nfc, normalize_for_match, split_sentences
from src.validation.copyright import anchor_sequence

OFFICIAL_SOURCE_TYPES = frozenset({"original", "official_docs", "release_notes", "repository"})

_CITE = re.compile(r"\[(S\d+)\]")
_FENCED = FENCE_ANY
_MD_LINK = re.compile(r"(?<!!)\[([^\]]+)\]\([^)\s]+\)")
_LIST_ITEM = re.compile(r"^\s*(?:>\s*)*(?:[-*+]|\d+[.)])\s+")
_CITE_AFTER_PUNCT = re.compile(r"([.!?…])((?:[ \t]*\[S\d+\])+)")
_NEWS_OPENING = re.compile(
    r"^\s*(vừa qua|mới đây|gần đây|hôm qua|hôm nay|sáng nay|tối qua|chiều nay|ngày \d{1,2}[/-]\d{1,2}|"
    r"theo (thông tin|công bố|báo cáo|nguồn tin)|(công ty|hãng|tập đoàn) [\w\s]{1,40} (vừa|đã) (công bố|ra mắt|"
    r"giới thiệu|phát hành))",
    re.I,
)


@dataclass
class OriginalityReport:
    paragraphs: int = 0
    cited_paragraphs: int = 0
    paragraph_analysis_ratio: float = 1.0
    sentences: int = 0
    cited_sentences: int = 0
    analysis_ratio: float = 1.0  # theo câu
    citations_total: int = 0
    dominant_source: str | None = None
    dominant_share: float = 0.0
    dominant_is_official: bool = False
    news_style_opening: bool = False
    notes: list[str] = field(default_factory=list)


def official_source_ids(dossier: ResearchDossier) -> set[str]:
    """IDs of primary/official sources (original announcement, docs, release notes, repository)."""
    return {s.sid for s in dossier.sources if s.source_type in OFFICIAL_SOURCE_TYPES}


def _sentences(paragraph: str) -> list[str]:
    """Sentences of one prose block, keeping [S#] codes attached to the sentence they close."""
    units: list[str] = []
    current: list[str] = []
    for line in paragraph.split("\n"):
        if _LIST_ITEM.match(line):  # mỗi mục danh sách là một đơn vị
            if current:
                units.append(" ".join(current))
                current = []
            units.append(_LIST_ITEM.sub("", line))
        else:
            current.append(line.lstrip("> ").strip())
    if current:
        units.append(" ".join(current))
    sentences: list[str] = []
    for unit in units:
        unit = _MD_LINK.sub(r"\1", unit)
        unit = re.sub(r"(\*\*|__|\*)", "", unit)
        unit = _CITE_AFTER_PUNCT.sub(lambda m: m.group(2) + m.group(1), unit)  # "…40%. [S1]" -> "…40% [S1]."
        sentences.extend(s for s in split_sentences(unit) if re.search(r"\w", _CITE.sub("", s)))
    return sentences


def analyze_originality(markdown_with_codes: str, *, official_sources: Iterable[str] = ()) -> OriginalityReport:
    report = OriginalityReport()
    official = set(official_sources)
    body = INLINE_CODE.sub(" CODE ", _FENCED.sub(" ", nfc(markdown_with_codes)))
    paragraphs = []
    for block in re.split(r"\n\s*\n", body):
        text = block.strip()
        if not text or text.startswith(("#", "|", "```")) or len(text.split()) < 12:
            continue
        paragraphs.append(text)
    report.paragraphs = len(paragraphs)
    citations: Counter[str] = Counter()
    for paragraph in paragraphs:
        ids = _CITE.findall(paragraph)
        if ids:
            report.cited_paragraphs += 1
            citations.update(ids)
        for sentence in _sentences(paragraph):
            report.sentences += 1
            report.cited_sentences += int(bool(_CITE.search(sentence)))
    if report.paragraphs:
        report.paragraph_analysis_ratio = round(1 - report.cited_paragraphs / report.paragraphs, 3)
    if report.sentences:
        report.analysis_ratio = round(1 - report.cited_sentences / report.sentences, 3)
    report.citations_total = sum(citations.values())
    if citations:
        source, count = citations.most_common(1)[0]
        report.dominant_source = source
        report.dominant_share = round(count / report.citations_total, 3)
        report.dominant_is_official = source in official
    if paragraphs and _NEWS_OPENING.search(_CITE.sub("", paragraphs[0])):
        report.news_style_opening = True
    return report


# --------------------------------------------------------------------------- topic relevance
TOPIC_MIN_TERMS = 4
TOPIC_FAIL_BELOW = 0.2  # bắt buộc: gần như không dùng tên riêng/thuật ngữ nào của chủ đề
TOPIC_WARN_BELOW = 0.4
_WEAK_TERMS = frozenset("""http https www com faq faqs pdf html news blog update new the and why what how
january february march april may june july august september october november december monday tuesday wednesday
thursday friday saturday sunday""".split())
# Danh từ chung tiếng Anh thường viết hoa trong nguồn ("Member States", "European Commission") nhưng LUÔN được
# dịch khi viết bài tiếng Việt ("các quốc gia thành viên", "Ủy ban châu Âu") — không phải tên riêng ổn định giữa
# hai ngôn ngữ, nên không dùng để đo độ bám chủ đề (tránh chặn oan bài tiếng Việt viết từ nguồn tiếng Anh).
_TRANSLATED_TERMS = frozenset("""member members state states european europe union commission commissioner council
parliament government governments ministry minister department agency agencies authority authorities court courts
act law laws directive directives regulation regulations regulator regulators rule rules report reports national
international federal company companies service services provider providers user users customer customers people
world global market markets security privacy policy policies standard standards program programme project
industry public private country countries city office president ceo chief officer director spokesperson""".split())


@dataclass
class TopicRelevance:
    coverage: float = 1.0
    matched: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    @property
    def measurable(self) -> bool:
        return len(self.matched) + len(self.missing) >= TOPIC_MIN_TERMS

    @property
    def off_topic(self) -> bool:
        return self.measurable and self.coverage < TOPIC_FAIL_BELOW

    @property
    def weak(self) -> bool:
        return self.measurable and self.coverage < TOPIC_WARN_BELOW


def topic_terms(dossier: ResearchDossier, *, title: str = "", entities: Iterable[str] = (),
                limit: int = 10) -> list[str]:
    """Distinctive terms of the researched topic: cluster entities + the proper names/acronyms that most
    sources of the dossier mention (document frequency first, then total frequency). Numbers and generic
    tokens are skipped. Pass to ``GateInput.topic_terms``."""
    texts = [title, dossier.main_event, dossier.what_is_new_today, *[f.statement for f in dossier.verified_facts]]
    texts.extend(f"{s.title}. {s.text or s.excerpt or ''}" for s in dossier.sources if s.verified)
    doc_freq: Counter[str] = Counter()
    order: dict[str, int] = {}
    for text in texts:
        anchors = [a for a in anchor_sequence(text or "") if not a.replace(".", "").isdigit()
                   and a not in _WEAK_TERMS and a not in _TRANSLATED_TERMS and len(a) >= 2]
        doc_freq.update(set(anchors))
        for anchor in anchors:
            order.setdefault(anchor, len(order))
    terms = [normalize_for_match(e) for e in entities if normalize_for_match(e)]
    ranked = sorted(doc_freq, key=lambda a: (-doc_freq[a], order[a]))
    terms.extend(ranked)
    return list(dict.fromkeys(t for t in terms if t))[:limit]


def topic_relevance(article_markdown: str, terms: Iterable[str]) -> TopicRelevance:
    """Share of the topic terms used by the article (accent/case-insensitive, whole words)."""
    haystack = f" {normalize_for_match(markdown_to_plain(article_markdown or ''))} "
    report = TopicRelevance()
    for term in dict.fromkeys(normalize_for_match(t) for t in terms if t):
        if not term:
            continue
        present = f" {term} " in haystack or all(f" {part} " in haystack for part in term.split())
        (report.matched if present else report.missing).append(term)
    total = len(report.matched) + len(report.missing)
    report.coverage = round(len(report.matched) / total, 3) if total else 1.0
    return report
