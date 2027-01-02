"""Keyword-weighted category classifier driven by config/categories.yaml.

Matching is case-insensitive but *accent-aware* (see ``src.ranking.textmatch``): a
Vietnamese keyword only matches the same written word, and English keywords never match
Vietnamese words that differ only by diacritics ("seo" ≠ "sẹo", "go" ≠ "gỡ").

Evidence rule (``classify``): one generic word is not a topic. In categories.yaml every
keyword group with weight >= ``ANCHOR_MIN_WEIGHT`` holds *anchor* terms (specific to the
category: "seo", "chatgpt", "css", "vụ kiện"…); lower-weight groups hold *context* terms
("google", "why", "vì sao", "câu chuyện", "ứng dụng"…) that only add weight. An item is
assigned a category only when it has an anchor AND
  * >= 2 distinct matched terms with at least one in the title, or
  * a strong source hint (an authoritative source — trust >= ``STRONG_HINT_MIN_TRUST`` — whose
    primary/first category is this one, or that covers <= 2 categories) plus a title hit (or 2
    distinct terms).
Before: "Why I can't sell you a €1 email inbox" -> tech-perspectives via "why";
"Banned from Google?" -> tech-stories via "google"; a film promo -> tech-stories via
"câu chuyện" in the summary; a DEV short story -> programming via its "programming" tag.
``score_text`` still returns the raw weighted scores (used by tests and relevance).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from src.core.config import CategoriesFile, CategoryConfig
from src.core.models import CollectedItem
from src.ranking.textmatch import MatchText, Term, compile_term
from src.utils.text import is_vietnamese

ANCHOR_MIN_WEIGHT = 2.5
STRONG_HINT_MIN_TRUST = 0.85
STRONG_HINT_MAX_CATEGORIES = 2


@dataclass
class _CompiledCategory:
    config: CategoryConfig
    terms: list[tuple[Term, float]]
    negative: list[Term]


@dataclass
class CategoryEvidence:
    """Matched terms of one category: (term, weight, where) with where in title|tag|summary."""

    category: str
    score: float = 0.0
    hits: list[tuple[str, float, str]] = field(default_factory=list)
    negative: str | None = None

    @property
    def distinct(self) -> int:
        return len({term for term, _, _ in self.hits})

    @property
    def anchors(self) -> list[str]:
        return sorted({term for term, weight, _ in self.hits if weight >= ANCHOR_MIN_WEIGHT})

    @property
    def title_hits(self) -> list[str]:
        return sorted({term for term, _, where in self.hits if where == "title"})

    def eligible(self, strong_hint: bool) -> bool:
        if self.negative or not self.anchors:
            return False
        if self.distinct >= 2 and self.title_hits:
            return True
        return strong_hint and bool(self.title_hits or self.distinct >= 2)

    def describe(self) -> str:
        return ", ".join(f"{term}@{where}" for term, _, where in self.hits) or "không khớp từ khóa"


def _drop_contained(hits: list[tuple[str, float, str]]) -> list[tuple[str, float, str]]:
    """Exact duplicate hits (same term) are counted once; a phrase and its words ("chatbot AI" ->
    "chatbot", "ai") stay separate hits — the anchor requirement already blocks generic words."""
    seen: set[tuple[str, str]] = set()
    keep = []
    for term, weight, where in hits:
        if (term, where) in seen:
            continue
        seen.add((term, where))
        keep.append((term, weight, where))
    return keep


class CategoryClassifier:
    def __init__(self, categories: CategoriesFile):
        self.matching = categories.matching
        self.compiled: list[_CompiledCategory] = []
        for cat in categories.categories:
            terms = []
            for group in cat.keywords:
                for term in group.terms:
                    compiled = compile_term(term)
                    if compiled:
                        terms.append((compiled, group.weight))
            negative = [t for t in (compile_term(x) for x in cat.negative) if t]
            self.compiled.append(_CompiledCategory(cat, terms, negative))

    def evidence(self, title: str, summary: str = "", tags: list[str] | None = None,
                 source_hints: list[str] | None = None) -> dict[str, CategoryEvidence]:
        vietnamese = is_vietnamese(f"{title} {summary}")
        title_m = MatchText(title, vietnamese=vietnamese)
        summary_m = MatchText(summary, vietnamese=vietnamese)
        tags_m = MatchText(" ; ".join(tags or []), vietnamese=vietnamese)
        out: dict[str, CategoryEvidence] = {}
        for comp in self.compiled:
            ev = CategoryEvidence(comp.config.id)
            negative = next((t.text for t in comp.negative if title_m.has(t)), None)
            if negative:
                ev.negative = negative
                out[comp.config.id] = ev
                continue
            score = 0.0
            hits = []
            for term, weight in comp.terms:
                if title_m.has(term):
                    score += weight * self.matching.title_weight
                    hits.append((term.text, weight, "title"))
                elif tags_m.has(term):
                    score += weight * self.matching.tag_weight
                    hits.append((term.text, weight, "tag"))
                elif summary_m.has(term):
                    score += weight * self.matching.summary_weight
                    hits.append((term.text, weight, "summary"))
            if score > 0 and source_hints and comp.config.id in source_hints:
                score += self.matching.source_hint_bonus
            if score > 0:
                ev.score = round(score * comp.config.priority, 3)
                ev.hits = _drop_contained(hits)
                out[comp.config.id] = ev
        return out

    def score_text(self, title: str, summary: str = "", tags: list[str] | None = None,
                   source_hints: list[str] | None = None) -> dict[str, float]:
        return {cid: ev.score for cid, ev in self.evidence(title, summary, tags, source_hints).items()
                if ev.score > 0}

    @staticmethod
    def strong_hint(category: str, source_hints: list[str] | None, source_trust: float) -> bool:
        """An authoritative source specialised in the category: trust >= STRONG_HINT_MIN_TRUST and the
        category is the source's primary one (first listed) or the source covers <= 2 categories."""
        hints = source_hints or []
        if category not in hints or source_trust < STRONG_HINT_MIN_TRUST:
            return False
        return hints[0] == category or len(hints) <= STRONG_HINT_MAX_CATEGORIES

    def classify(self, item: CollectedItem, source_hints: list[str] | None = None) -> CollectedItem:
        evidence = self.evidence(item.title, item.summary or "", item.tags, source_hints)
        scores = {
            cid: ev.score for cid, ev in evidence.items()
            if ev.score >= self.matching.min_score
            and ev.eligible(self.strong_hint(cid, source_hints, item.source_trust))
        }
        item.category_scores = scores
        item.categories = [cid for cid, _ in sorted(scores.items(), key=lambda kv: -kv[1])]
        return item

    def explain(self, item: CollectedItem, source_hints: list[str] | None = None) -> dict[str, str]:
        """Human-readable evidence per category (calibration and reports)."""
        out = {}
        for cid, ev in self.evidence(item.title, item.summary or "", item.tags, source_hints).items():
            strong = self.strong_hint(cid, source_hints, item.source_trust)
            verdict = "OK" if ev.score >= self.matching.min_score and ev.eligible(strong) else "loại"
            why = f"phủ định '{ev.negative}'" if ev.negative else ev.describe()
            out[cid] = f"{verdict} ({ev.score:g}; neo={len(ev.anchors)}, khác nhau={ev.distinct}, "
            out[cid] += f"tiêu đề={len(ev.title_hits)}{', nguồn chuyên' if strong else ''}): {why}"
        return out

    def relevance(self, score: float) -> float:
        """Map a raw category score to [0, 1]."""
        if score <= 0:
            return 0.0
        return min(1.0, score / self.matching.max_score_for_relevance)
