"""Multi-layer duplicate detection against the current run, recent output, the long-term
history index and the articles already published on ahi.id.vn.

Layers: canonical URL • normalised title (fuzzy) • slug • SHA-256 content hash • SimHash
• TF-IDF cosine • optional multilingual embeddings • event fingerprint • entity overlap
• language-independent event keys (named entities + product version + event concept, see
``src.deduplication.concepts``) so an English report of an event already written about in
Vietnamese (or the reverse) is recognised without heavy embeddings.
Thresholds come from settings.yaml (calibrate with ``python -m src.main dedup calibrate``).

Not only wording is compared: topic signatures, entities and event fingerprints catch the
same *subject and angle* written differently. A cluster about a genuinely newer event on a
previously covered topic is classified as ``update`` rather than ``duplicate``.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src.core.config import DedupSettings
from src.core.models import DuplicateVerdict, TopicCluster
from src.deduplication.concepts import EventKeys, event_keys, lead_entity, novelty, same_event, within_days
from src.deduplication.fingerprint import (
    TitleMarkers,
    hamming,
    markers_conflict,
    overlap_coefficient,
    release_markers,
    title_similarity,
)
from src.deduplication.semantic import SemanticMatcher
from src.seo.site_index import SitePost
from src.seo.slug import slug_from_url, slugify
from src.storage.history import PROCESSED_STATUSES, HistoryRecord
from src.utils.text import normalize_for_match, normalize_title
from src.utils.timeutil import local_date, today_local
from src.utils.urls import url_key


@dataclass
class Reference:
    """A previously known article/topic, normalised for comparison."""

    ref_id: str
    scope: str  # current_run | recent | history | site
    title: str
    slug: str = ""
    text: str = ""
    url_keys: set[str] = field(default_factory=set)
    signature: set[str] = field(default_factory=set)
    event_fingerprint: str | None = None
    content_hash: str | None = None
    simhash: int | None = None
    created: date | None = None
    blocking: bool = True  # False: chỉ là "liên quan" (ví dụ chủ đề mới nghiên cứu)
    markers: TitleMarkers | None = field(default=None, repr=False, compare=False)
    keys: EventKeys | None = field(default=None, repr=False, compare=False)  # khóa sự kiện không phụ thuộc ngôn ngữ
    lead: str | None = field(default=None, repr=False, compare=False)

    def event_keys(self) -> EventKeys:
        if self.keys is None:
            self.keys = event_keys(self.title, self.text[:3000], " ".join(sorted(self.signature)))
            self.lead = lead_entity(self.title)
        return self.keys


@dataclass
class _Candidate:
    title: str
    slug: str
    text: str
    url_keys: set[str]
    signature: set[str]
    event_fingerprint: str | None = None
    content_hash: str | None = None
    simhash: int | None = None
    latest: datetime | None = None
    keys: EventKeys | None = None
    lead: str | None = None
    narrow: set[str] = field(default_factory=set)  # tên riêng hẹp của chủ đề ("webmcp", "nvdriver")


# Hai bản tin khác ngôn ngữ chỉ được coi là cùng sự kiện khi cách nhau không quá số ngày này.
EVENT_WINDOW_DAYS = 10
# Bản tin mới hơn bài đã viết >= update_min_days và bổ sung ít nhất số khóa mới này (thực thể/phiên bản/
# khái niệm sự kiện) thì là "bài cập nhật" thay vì "trùng".
EVENT_UPDATE_MIN_NEW_KEYS = 2


def narrow_terms(*texts: str) -> set[str]:
    """Narrow product/technology names of titles (lower-cased, accents stripped, hyphen parts split) — the
    subject shared by different articles about one niche topic ("WebMCP", "WebMCP-enabled" -> "webmcp")."""
    from src.ranking.quality import distinctive_tokens

    terms: set[str] = set()
    for text in texts:
        for token in distinctive_tokens(text or ""):
            terms.add(token)
            terms.update(part for part in token.split("-") if len(part) >= 4 and not part.isdigit())
    return {t for t in terms if not t.replace(".", "").isdigit()}


def _normalized_signature(signature: set[str] | list[str]) -> set[str]:
    """Keywords compared like cluster signatures (lower-case, no accents): history/recent articles store SEO
    keywords as written ("WebMCP", "hạn mức ChatGPT") — the entity-overlap layer never matched them."""
    return {norm for norm in (normalize_for_match(str(s)) for s in signature or []) if norm}


def _signature_words(signature: set[str]) -> set[str]:
    """Words of stored signatures/keywords normalised like cluster keywords (history mixes "WebMCP",
    "webmcp-types", "Google Search Console")."""
    words: set[str] = set()
    for entry in signature:
        norm = normalize_for_match(entry)
        words.add(norm)
        words.update(norm.replace("-", " ").split())
    return words


class DuplicateDetector:
    def __init__(self, settings: DedupSettings, *, semantic: SemanticMatcher | None = None):
        self.s = settings
        self.refs: list[Reference] = []
        self.semantic = semantic

    # ------------------------------------------------------------------ references
    def add_history(self, records: list[HistoryRecord]) -> None:
        for r in records:
            try:
                simhash = int(r.content_fingerprint, 16) if r.content_fingerprint else None
            except ValueError:
                simhash = None  # bản ghi sửa tay/hỏng: bỏ lớp SimHash, các lớp khác vẫn chặn trùng
            self.refs.append(Reference(
                ref_id=r.article_id, scope="history", title=r.normalized_title, slug=r.slug,
                text=f"{r.normalized_title} {' '.join(r.topic_signature)}",
                # Khóa đã lưu là url_key(); tính lại từ chuỗi không có scheme làm mất "/" của trang chủ
                # ("bannedfromgoogle.com/" -> "bannedfromgoogle.com") nên giữ cả dạng gốc.
                url_keys={u.lower() for u in r.canonical_source_urls} | {url_key(u) for u in r.canonical_source_urls},
                signature=_normalized_signature(r.topic_signature), event_fingerprint=r.event_fingerprint,
                content_hash=r.content_hash, simhash=simhash,
                created=date.fromisoformat(r.created_date) if r.created_date else None,
                blocking=r.status in PROCESSED_STATUSES and not self._expired_rejection(r),
            ))

    def _expired_rejection(self, record: HistoryRecord) -> bool:
        """A topic the Topic Analyst rejected (record "topic-…", status "rejected") stops blocking after
        ``rejected_expiry_days``: it becomes "related" and is judged again if the story comes back. Written articles
        (including gate-rejected drafts) never expire."""
        days = self.s.rejected_expiry_days
        if not days or record.status != "rejected" or not record.article_id.startswith("topic-") \
                or not record.created_date:
            return False
        return (today_local() - date.fromisoformat(record.created_date)).days > days

    def add_recent(self, ref: Reference) -> None:
        ref.scope = "recent"
        ref.signature = _normalized_signature(ref.signature)
        self.refs.append(ref)

    def add_site_posts(self, posts: list[SitePost]) -> None:
        for post in posts:
            try:
                created = date.fromisoformat(post.published[:10]) if post.published else None
            except ValueError:
                created = None  # lastmod/sitemap dạng "29/11/2026"
            self.refs.append(Reference(
                ref_id=post.url, scope="site", title=post.title, slug=slug_from_url(post.url),
                text=post.text(), url_keys={url_key(post.url)}, created=created,
            ))

    def register_cluster(self, cluster: TopicCluster) -> None:
        """Make a selected cluster visible to later checks in the same run."""
        self.refs.append(Reference(
            ref_id=cluster.cluster_id, scope="current_run", title=cluster.title,
            slug=slugify(cluster.title), text=self._cluster_text(cluster),
            url_keys={url_key(u) for u in cluster.source_urls()},
            signature=_normalized_signature(cluster.topic_signature), event_fingerprint=cluster.event_fingerprint,
        ))

    # ------------------------------------------------------------------ checks
    @staticmethod
    def _cluster_text(cluster: TopicCluster) -> str:
        titles = " ".join(i.title for i in cluster.items[:6])
        return f"{cluster.title} {titles} {' '.join(cluster.keywords)} {' '.join(cluster.entities)}"

    def check_cluster(self, cluster: TopicCluster) -> DuplicateVerdict:
        cand = _Candidate(
            title=cluster.title, slug=slugify(cluster.title), text=self._cluster_text(cluster),
            url_keys={url_key(u) for u in cluster.source_urls()},
            signature=_normalized_signature(cluster.topic_signature),
            event_fingerprint=cluster.event_fingerprint, latest=cluster.latest_published,
            keys=event_keys(*(i.title for i in cluster.items[:6]),
                            *((i.summary or "")[:300] for i in cluster.items[:6])),
            lead=lead_entity(cluster.title),
            narrow=narrow_terms(cluster.title, *(i.title for i in cluster.items[:6])),
        )
        return self._check(cand)

    def check_article(
        self, *, title: str, slug: str, text: str, content_hash: str, simhash: int,
        source_urls: list[str], signature: list[str], exclude_ids: set[str] | None = None,
    ) -> DuplicateVerdict:
        cand = _Candidate(
            title=title, slug=slug, text=f"{title} {text[:6000]}", url_keys={url_key(u) for u in source_urls},
            signature=_normalized_signature(signature), content_hash=content_hash, simhash=simhash,
            keys=event_keys(title, text[:2000], " ".join(signature)), lead=lead_entity(title),
        )
        return self._check(cand, exclude_ids=exclude_ids or set(), article_mode=True)

    def _cosines(self, text: str, refs: list[Reference]) -> list[float]:
        if not refs:
            return []
        docs = [normalize_for_match(r.text or r.title) for r in refs]
        query = normalize_for_match(text)
        try:
            vectorizer = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1)
            matrix = vectorizer.fit_transform([*docs, query])
        except ValueError:
            return [0.0] * len(refs)
        return [float(x) for x in cosine_similarity(matrix[-1], matrix[:-1]).ravel()]

    def _check(self, cand: _Candidate, *, exclude_ids: set[str] | None = None,
               article_mode: bool = False) -> DuplicateVerdict:
        exclude_ids = exclude_ids or set()
        refs = [r for r in self.refs if r.ref_id not in exclude_ids]
        if not refs:
            return DuplicateVerdict(verdict="new")
        cosines = self._cosines(cand.text, refs)
        semantic_scores = self.semantic.similarities(cand.text, [r.text or r.title for r in refs]) \
            if self.semantic and self.semantic.available else None
        norm_title = normalize_title(cand.title)
        cand_markers = release_markers(cand.title)
        best: tuple[float, Reference, list[str], str] | None = None
        best_layer = "lexical"
        for idx, ref in enumerate(refs):
            layer = "lexical"
            reasons: list[str] = []
            score = 0.0
            strength = "none"
            if cand.url_keys & ref.url_keys:
                reasons.append("trùng canonical URL nguồn")
                score, strength = 1.0, "duplicate"
            if cand.content_hash and ref.content_hash and cand.content_hash == ref.content_hash:
                reasons.append("trùng SHA-256 nội dung")
                score, strength = 1.0, "duplicate"
            if cand.simhash is not None and ref.simhash is not None and cand.simhash and ref.simhash:
                distance = hamming(cand.simhash, ref.simhash)
                if distance <= self.s.simhash_max_distance:
                    reasons.append(f"SimHash gần trùng (Hamming={distance})")
                    score, strength = max(score, 0.95), "duplicate"
            if cand.slug and ref.slug and cand.slug == ref.slug:
                reasons.append("trùng slug")
                score, strength = max(score, 0.95), "duplicate"
            if cand.event_fingerprint and ref.event_fingerprint and cand.event_fingerprint == ref.event_fingerprint:
                reasons.append("trùng event fingerprint")
                score, strength = max(score, 0.9), "duplicate"
            hard_match = strength == "duplicate"  # bằng chứng định danh: URL/hash/SimHash/slug/fingerprint
            if ref.markers is None:
                ref.markers = release_markers(ref.title)
            # Khác phiên bản/tháng (và khác sản phẩm chủ thể khi so với chủ đề cùng lần chạy): các lớp
            # so khớp câu chữ không đủ để kết luận trùng ("Python 3.15.0" vs bài cũ "Python 3.14.0").
            distinct = markers_conflict(cand_markers, ref.markers, products=ref.scope == "current_run")
            ref_title = normalize_title(ref.title)
            if norm_title and ref_title:
                title_sim = title_similarity(norm_title, ref_title)
                if title_sim >= self.s.title_fuzzy_threshold and min(len(norm_title), len(ref_title)) > 12:
                    reasons.append(f"tiêu đề gần trùng ({title_sim:.0f}%)")
                    score, strength = max(score, title_sim / 100), "duplicate"
            cos = cosines[idx] if cosines else 0.0
            if cos >= self.s.cosine_duplicate_threshold:
                reasons.append(f"TF-IDF cosine={cos:.2f}")
                score = max(score, cos)
                strength = "duplicate"
            elif cos >= self.s.cosine_related_threshold and strength == "none":
                reasons.append(f"liên quan (cosine={cos:.2f})")
                score, strength = max(score, cos), "related"
            if semantic_scores is not None:
                sem = semantic_scores[idx]
                if sem >= self.s.semantic.threshold:
                    reasons.append(f"tương đồng ngữ nghĩa={sem:.2f}")
                    score, strength = max(score, sem), "duplicate"
            if cand.signature and ref.signature:
                overlap = overlap_coefficient(cand.signature, ref.signature)
                if overlap >= self.s.entity_overlap_threshold and len(cand.signature & ref.signature) >= 3:
                    reasons.append(f"trùng chủ đề/thực thể ({overlap:.2f})")
                    if strength == "none":
                        strength = "related"
                    score = max(score, overlap * 0.9)
                    if overlap >= 0.8 and cos >= self.s.cosine_related_threshold:
                        strength = "duplicate"
            if distinct and strength == "duplicate" and not hard_match:
                strength = "related"
                reasons.append("khác phiên bản/thời điểm/sản phẩm — không coi là trùng")
            # Khóa sự kiện không phụ thuộc ngôn ngữ: bản tin tiếng Anh hôm nay về sự kiện đã viết bằng tiếng
            # Việt hôm qua (hoặc ngược lại) gần như không chung từ nào nhưng chung thực thể + phiên bản + loại sự kiện.
            if strength != "duplicate" and cand.keys is not None \
                    and not markers_conflict(cand_markers, ref.markers, products=False):
                match = same_event(cand.keys, ref.event_keys(), lead_a=cand.lead, lead_b=ref.lead)
                when = datetime.combine(ref.created, datetime.min.time(), cand.latest.tzinfo) \
                    if ref.created and cand.latest else None
                if match is not None and within_days(cand.latest, when, EVENT_WINDOW_DAYS):
                    reasons.append(f"cùng sự kiện (khóa không phụ thuộc ngôn ngữ: {match.describe()})")
                    score, strength, layer = max(score, 0.85), "duplicate", "event"
            # Cùng chủ đề HẸP (tên sản phẩm/công nghệ ngách) với bài đã viết vài ngày gần đây, dù khác sự kiện/câu
            # chữ: E2E 30/11–01/12/2026 tạo 3 bài WebMCP liên tiếp vì mọi lớp trên đều "new".
            if strength == "none" and not article_mode and cand.narrow and ref.blocking \
                    and ref.scope in ("history", "recent") and self._within_narrow_window(cand, ref):
                shared = cand.narrow & (_signature_words(ref.signature) | narrow_terms(ref.title)
                                        | set(normalize_for_match(ref.title).split()))
                if shared:
                    reasons.append(f"cùng chủ đề hẹp ({', '.join(sorted(shared))}) với bài đã viết "
                                   f"{ref.created.isoformat() if ref.created else 'gần đây'}")
                    score, strength, layer = max(score, 0.5), "related", "narrow"
            if not ref.blocking and strength == "duplicate":
                strength = "related"
            if strength == "none":
                continue
            rank = score + (1.0 if strength == "duplicate" else 0.0)
            if best is None or rank > best[0]:
                best = (rank, ref, reasons, strength)
                best_layer = layer
        if best is None:
            return DuplicateVerdict(verdict="new")
        _, ref, reasons, strength = best
        verdict = strength
        updatable = strength in ("duplicate", "related") and not article_mode and ref.scope in ("history", "recent")
        if best_layer == "event":
            is_update = self._is_event_update(cand, ref)
        elif best_layer == "narrow":
            is_update = self._is_narrow_update(cand, ref)
        else:
            is_update = self._is_update(cand, ref)
        if updatable and is_update:
            verdict = "update"
            reasons = [*reasons, "có sự kiện/dữ kiện mới hơn bài đã xử lý"]
        return DuplicateVerdict(
            verdict=verdict, score=round(min(1.0, best[0] - (1.0 if strength == "duplicate" else 0.0)), 4),
            matched_id=ref.ref_id, matched_title=ref.title, matched_scope=ref.scope, reasons=reasons,
            narrow_repeat=best_layer == "narrow",
        )

    def _within_narrow_window(self, cand: _Candidate, ref: Reference) -> bool:
        # Đối xứng: bài nguồn của chủ đề mới có thể được xuất bản TRƯỚC ngày aHí viết bài cũ (cùng đợt tin).
        if not ref.created:
            return False
        # Ngày theo giờ Việt Nam như created_date của lịch sử (latest là UTC; runner GitHub chạy UTC).
        anchor = local_date(cand.latest) if cand.latest else today_local()
        return abs((anchor - ref.created).days) <= self.s.narrow_repeat_days

    def _is_narrow_update(self, cand: _Candidate, ref: Reference) -> bool:
        """Same niche subject as a recent article: an "update" only with a new product version or several new
        language-free keys (entities/concepts) — a different blog post on the same niche is not news."""
        if not cand.latest or not ref.created or cand.keys is None:
            return False
        if (local_date(cand.latest) - ref.created).days < self.s.update_min_days:
            return False
        new = novelty(cand.keys, ref.event_keys())
        return bool(cand.keys.versions - ref.event_keys().versions) or len(new) > EVENT_UPDATE_MIN_NEW_KEYS

    def _is_event_update(self, cand: _Candidate, ref: Reference) -> bool:
        """Cross-language match: "update" only when the new coverage is at least ``update_min_days`` newer
        AND adds language-free keys (a new entity, product version or event concept) — comparing word
        signatures across languages would call every translation an update."""
        if not cand.latest or not ref.created or cand.keys is None:
            return False
        if (local_date(cand.latest) - ref.created).days < self.s.update_min_days:
            return False
        return len(novelty(cand.keys, ref.event_keys())) >= EVENT_UPDATE_MIN_NEW_KEYS

    def _is_update(self, cand: _Candidate, ref: Reference) -> bool:
        if not cand.latest or not ref.created:
            return False
        if cand.url_keys & ref.url_keys:
            return False  # cùng nguồn đã xử lý -> không phải cập nhật
        age_days = (local_date(cand.latest) - ref.created).days
        if age_days < self.s.update_min_days:
            return False
        if not cand.signature:
            return False
        new_terms = cand.signature - ref.signature
        if len(new_terms) / len(cand.signature) < self.s.update_min_new_terms_ratio:
            return False
        # Khác câu chữ chưa phải "sự kiện mới" (bài của báo khác về cùng sự kiện dễ đạt 45% từ mới): cần thêm ít
        # nhất một khóa không phụ thuộc ngôn ngữ mới (thực thể/phiên bản/khái niệm sự kiện) — QA 01/12/2026.
        return cand.keys is None or bool(novelty(cand.keys, ref.event_keys()))
