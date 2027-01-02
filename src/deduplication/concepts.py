"""Language-independent event keys: named entities, product versions and event concepts.

Vietnamese outlets often re-report English coverage a day later (and vice versa), so two
items about one event share almost no words: "OpenAI merges ChatGPT usage limits for GPT-6.2"
vs "Gộp chung hạn mức …, OpenAI thừa nhận người dùng ChatGPT … sẽ sớm chạm trần". What they do
share is language-free: the named entities (OpenAI, ChatGPT), the product/version (GPT-6.2)
and the *kind* of event (usage quota). This module extracts those keys with a small curated
bilingual concept lexicon (no embeddings, no network) so clustering and duplicate detection
can link such pairs while unrelated news about the same company (OpenAI hiring vs OpenAI
quotas) stays apart because the event concepts differ.

All matching is done on accent-folded, lower-case text (history records only keep the
normalised title), with word boundaries; Vietnamese cues are multi-word phrases so that
accent folding cannot create collisions ("kiện" alone would match "sự kiện").
"""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import datetime

from src.deduplication.fingerprint import _GENERIC, KNOWN_ENTITIES
from src.utils.text import nfc, normalize_for_match, strip_accents

# Khái niệm sự kiện: cụm từ Anh/Việt (không dấu) -> mã khái niệm. Chỉ dùng khái niệm đủ CỤ THỂ để phân
# biệt sự kiện (hạn mức, sa thải, robot hình người…), không dùng từ chung như "ra mắt", "cập nhật".
CONCEPTS: dict[str, tuple[str, ...]] = {
    "usage_quota": ("usage limit", "usage limits", "rate limit", "rate limits", "usage cap", "usage caps",
                    "message limit", "message limits", "quota", "quotas", "hit caps", "hit the cap",
                    "han muc", "han ngach", "cham tran", "gioi han su dung", "luot dung"),
    "humanoid_robot": ("humanoid", "humanoid robot", "humanoid robots", "robot hinh nguoi"),
    "screen_crack": ("cracked screen", "screen crack", "screen cracks", "cracked display", "display crack",
                     "display cracks", "crease crack", "nut man hinh", "man hinh nut", "man hinh bi nut",
                     "vet nut", "bi nut"),
    "foldable": ("foldable", "folding phone", "dien thoai gap", "man hinh gap", "thiet bi gap", "may gap"),
    "layoffs": ("layoff", "layoffs", "job cuts", "cut jobs", "cuts jobs", "laid off", "lay off", "sa thai",
                "cat giam nhan su", "cat giam lao dong", "cat giam viec lam"),
    "acquisition": ("acquire", "acquires", "acquired", "acquisition", "buyout", "thau tom", "mua lai",
                    "sap nhap"),
    "lawsuit": ("lawsuit", "lawsuits", "sues", "sued", "countersue", "countersues", "countersued",
                "vu kien", "khoi kien", "kien tung", "bi kien", "phan kien", "don kien"),
    "trade_secret": ("trade secret", "trade secrets", "bi mat kinh doanh", "an cap bi mat"),
    "data_breach": ("data breach", "breach", "credentials exposed", "exposed database", "data leak",
                    "ro ri du lieu", "lo lot du lieu", "lo du lieu"),
    "vulnerability": ("vulnerability", "vulnerabilities", "zero-day", "zero day", "exploit", "exploited",
                      "lo hong", "loi bao mat"),
    "outage": ("outage", "outages", "downtime", "gian doan dich vu", "su co dien rong"),
    "price_rise": ("price hike", "price increase", "raises prices", "raise prices", "more expensive",
                   "cost more", "tang gia"),
    "supply_cut": ("supply cut", "cuts supply", "cut supply", "supply cuts", "shortage", "nguon cung",
                   "thieu hut"),
    "hiring": ("hiring", "recruiting", "recruitment", "tuyen dung"),
    "hearing": ("testify", "testifies", "testimony", "congressional hearing", "senate hearing",
                "dieu tran", "ra dieu tran"),
    "shutdown": ("shutting down", "shuts down", "shut down", "discontinue", "discontinued", "sunset",
                 "dong cua", "khai tu", "ngung hoat dong"),
    "data_center": ("data center", "data centers", "datacenter", "datacenters", "data centre",
                    "trung tam du lieu"),
    "e2e_encryption": ("end-to-end encrypted", "end to end encrypted", "end-to-end encryption",
                       "homomorphic encryption", "ma hoa dau cuoi", "ma hoa dong hinh"),
    "search_update": ("core update", "spam update", "cap nhat thuat toan", "thuat toan loi"),
    "ai_search": ("ai overviews", "ai overview", "ai mode", "ai search", "tim kiem ai", "che do ai"),
    "robotaxi": ("robotaxi", "robotaxis", "self-driving", "driverless", "xe tu lai"),
    "fine": ("fined", "fines", "penalty", "muc phat", "phat tien"),
    "antitrust": ("antitrust", "monopoly", "chong doc quyen"),
    "export_control": ("export control", "export controls", "export ban", "kiem soat xuat khau",
                       "cam xuat khau"),
    "child_safety": ("minors", "underage", "child safety", "tre vi thanh nien", "tre em"),
    "account_ban": ("account suspended", "suspended my", "banned from", "account ban", "bi khoa tai khoan",
                    "khoa tai khoan"),
}

_CONCEPT_PATTERNS: dict[str, re.Pattern[str]] = {
    concept: re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(c) for c in sorted(cues, key=len, reverse=True))
                        + r")(?![a-z0-9])")
    for concept, cues in CONCEPTS.items()
}
# Thực thể "rất chung" (chủ thể của rất nhiều tin): không đủ một mình để coi hai tin là một sự kiện.
BROAD_ENTITIES = frozenset({"google", "microsoft", "apple", "meta", "amazon", "samsung", "ai", "windows",
                            "android", "ios", "github", "chrome", "css", "html", "python", "javascript",
                            "blogger"})  # blogger: nền tảng của chính ahi.id.vn, bài nào cũng nhắc
# Khái niệm là CHỦ ĐỀ KÉO DÀI chứ không phải một sự kiện: Google có tin về AI Overviews/AI Mode gần như mỗi ngày.
# Cùng chủ thể rất chung + chỉ chung một chủ đề như vậy chưa phải cùng sự kiện (E2E 01/12/2026: bài "Google 10-Q:
# CPC tăng 4%" bị chặn vì trùng bài "Google AI Mode: cú nhấp thì không" trên ahi.id.vn).
THEME_CONCEPTS = frozenset({"ai_search", "data_center", "child_safety", "hiring"})
_KNOWN = sorted({normalize_for_match(e) for e in KNOWN_ENTITIES}, key=len, reverse=True)
_PRODUCT_VERSION = re.compile(r"(?<![\w.])([a-z][a-z+#]*)[ -]?v?(\d+(?:[. ]\d+){0,3})(?![\w])")
_YEARISH = re.compile(r"^(19|20)\d\d$")


def fold(text: str | None) -> str:
    """Accent-free, lower-case, punctuation-light text used for every key."""
    text = strip_accents(nfc(html.unescape(text or ""))).lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9.+#-]+", " ", text)).strip()


def concepts_in(text: str | None) -> frozenset[str]:
    folded = fold(text)
    return frozenset(c for c, pattern in _CONCEPT_PATTERNS.items() if pattern.search(folded))


def entities_in(text: str | None) -> frozenset[str]:
    padded = f" {normalize_for_match(text or '')} "
    return frozenset(e for e in _KNOWN if f" {e} " in padded)


def lead_entity(title: str | None) -> str | None:
    """The known entity mentioned first in a title (the story's subject), e.g. "samsung"."""
    padded = f" {normalize_for_match(title or '')} "
    hits = [(padded.find(f" {e} "), -len(e), e) for e in _KNOWN if f" {e} " in padded]
    return min(hits)[2] if hits else None


def product_versions(text: str | None) -> frozenset[str]:
    """"GPT-6.2" / "gpt 6 2" -> "gpt 6.2"; "Chrome 141" -> "chrome 141". Years after generic words are
    ignored ("năm 2026"), plain years after a name are kept only for events ("ces 2027")."""
    found = set()
    for name, version in _PRODUCT_VERSION.findall(fold(text).replace("-", " ")):
        if name in _GENERIC or len(name) < 2:
            continue
        version = ".".join(re.split(r"[. ]", version))
        if _YEARISH.match(version) and name not in {"ces", "wwdc", "io", "build", "computex", "mwc"}:
            continue
        found.add(f"{name} {version}")
    return frozenset(found)


@dataclass(frozen=True)
class EventKeys:
    entities: frozenset[str]
    versions: frozenset[str]
    concepts: frozenset[str]

    def specific_entities(self) -> frozenset[str]:
        return self.entities - BROAD_ENTITIES

    def all(self) -> frozenset[str]:
        return self.entities | self.versions | {f"#{c}" for c in self.concepts}


def event_keys(*texts: str | None) -> EventKeys:
    joined = " . ".join(t for t in texts if t)
    return EventKeys(entities_in(joined), product_versions(joined), concepts_in(joined))


@dataclass(frozen=True)
class EventMatch:
    entities: frozenset[str]
    versions: frozenset[str]
    concepts: frozenset[str]

    def describe(self) -> str:
        parts = []
        if self.entities:
            parts.append("thực thể " + ", ".join(sorted(self.entities)))
        if self.versions:
            parts.append("phiên bản " + ", ".join(sorted(self.versions)))
        if self.concepts:
            parts.append("sự kiện " + ", ".join(sorted(self.concepts)))
        return "; ".join(parts)


def same_event(a: EventKeys, b: EventKeys, *, lead_a: str | None = None, lead_b: str | None = None
               ) -> EventMatch | None:
    """Language-free "same event" test: a shared event concept plus either a shared product version,
    two shared named entities, or the same specific subject. Different product versions of the same
    name ("gpt 6.2" vs "gpt 6.3") are never the same event."""
    concepts = a.concepts & b.concepts
    if not concepts:
        return None
    if _versions_conflict(a.versions, b.versions):
        return None
    versions = a.versions & b.versions
    entities = a.entities & b.entities
    same_subject = bool(lead_a and lead_b and lead_a == lead_b and lead_a in entities)
    specific = entities - BROAD_ENTITIES
    if not versions and not specific and not (concepts - THEME_CONCEPTS):
        return None  # chỉ chung thực thể rất chung + chủ đề kéo dài ("Google" + AI search): chưa phải một sự kiện
    if versions or len(entities) >= 2 or specific or same_subject:
        return EventMatch(entities, versions, concepts)
    return None


def _versions_conflict(a: frozenset[str], b: frozenset[str]) -> bool:
    names_a = {v.split(" ", 1)[0]: v.split(" ", 1)[1] for v in a}
    for v in b:
        name, number = v.split(" ", 1)
        other = names_a.get(name)
        if other is not None:
            pa, pb = other.split("."), number.split(".")
            n = min(len(pa), len(pb))
            if pa[:n] != pb[:n]:
                return True
    return False


def novelty(new: EventKeys, old: EventKeys) -> frozenset[str]:
    """Language-free keys the new item adds over the old one (new entity, version or event concept)."""
    return new.all() - old.all()


def within_days(a: datetime | None, b: datetime | None, days: float) -> bool:
    if a is None or b is None:
        return True
    return abs((a - b).total_seconds()) <= days * 86400
