"""Accent-aware keyword matching for Vietnamese + English text.

Matching used to strip Vietnamese diacritics, so different words collided with English
keywords: "gỡ"/"gõ" -> "go" (Programming), "sẹo" (scar) -> "seo" (Blogger), "sự kiện" /
"phụ kiện" -> "kien" (lawsuit), "màu" (colour) -> "mau" (template). Here text and terms are
case-folded and punctuation-normalised but keep their diacritics, so a keyword only matches
the same written word. ASCII terms that are also ordinary Vietnamese words written without
diacritics (``AMBIGUOUS_VI_ASCII``: "ai" = "who") only match the upper-case acronym ("AI")
when the text is Vietnamese.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from src.utils.text import collapse_ws, is_vietnamese, nfc

AMBIGUOUS_VI_ASCII = frozenset({"ai"})
_PUNCT = re.compile(r"[^\w+#./-]+")
_EDGE = re.compile(r"(?<!\w)[./-]+|[./-]+(?!\w)")


def fold(text: str | None) -> str:
    """NFC, lower-case, punctuation-normalised — diacritics are kept."""
    text = _PUNCT.sub(" ", nfc(text).lower())
    return collapse_ws(_EDGE.sub(" ", text))


@dataclass(frozen=True)
class Term:
    text: str
    pattern: re.Pattern[str]
    acronym: re.Pattern[str] | None = None


def compile_term(term: str) -> Term | None:
    norm = fold(term)
    if not norm:
        return None
    pattern = re.compile(r"(?<!\w)" + re.escape(norm) + r"(?!\w)")
    acronym = None
    if norm in AMBIGUOUS_VI_ASCII:
        acronym = re.compile(r"(?<!\w)" + re.escape(norm.upper()) + r"(?!\w)")
    return Term(norm, pattern, acronym)


class MatchText:
    """A text prepared once and matched against many terms."""

    __slots__ = ("folded", "original", "vietnamese")

    def __init__(self, text: str | None, *, vietnamese: bool | None = None):
        self.original = nfc(text)
        self.folded = fold(text)
        self.vietnamese = is_vietnamese(self.original) if vietnamese is None else vietnamese

    def has(self, term: Term) -> bool:
        if term.acronym is not None and self.vietnamese:
            return bool(term.acronym.search(self.original))
        return bool(term.pattern.search(self.folded))


def tokens(text: str | None) -> list[str]:
    """Accent-preserving word tokens (used for phrase/overlap matching of trend queries)."""
    return [t for t in fold(text).split() if t.strip("./-")]
