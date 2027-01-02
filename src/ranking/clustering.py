"""Group items covering the same story into Topic Clusters.

Signals (any one links two items, subject to a time window):
  * identical canonical URL key;
  * fuzzy title similarity (RapidFuzz token_set_ratio on normalised titles);
  * TF-IDF cosine similarity (char n-grams, accent-insensitive — works across vi/en
    for shared names) above threshold;
  * >= N shared strong entities (product/version names) with moderate cosine;
  * the same *event* in any language: a shared event concept + shared product version / two
    shared named entities / the same specific subject (``src.deduplication.concepts``), within
    ``EVENT_LINK_HOURS`` — e.g. "Samsung sắp ra mắt robot hình người…" (Tinh tế) and "Samsung
    nhập cuộc đua robot hình người…" (Tuổi Trẻ), or an English and a Vietnamese report of one event.
Veto: titles naming different versions/months/leading products are never linked (except by
identical URL), and two groups are not joined when any of their members conflict.
Union-find with a cluster size cap prevents runaway chaining. The cluster's representative
(title) is never a listicle/promo/landing-page item when a proper report is in the cluster.
"""

from __future__ import annotations

from collections import Counter

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src.core.config import ClusteringSettings
from src.core.models import CollectedItem, TopicCluster
from src.deduplication.concepts import event_keys, lead_entity, same_event
from src.deduplication.fingerprint import (
    event_fingerprint,
    extract_entities,
    markers_conflict,
    release_markers,
    title_similarity,
)
from src.ranking.quality import content_flags
from src.utils.text import normalize_for_match, normalize_title, short_hash, top_terms
from src.utils.urls import registrable_domain, url_key

MAX_CLUSTER_SIZE = 15
EVENT_LINK_HOURS = 48


class _UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))
        self.size = [1] * n

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int, cap: int) -> bool:
        ra, rb = self.find(a), self.find(b)
        if ra == rb or self.size[ra] + self.size[rb] > cap:
            return False
        if self.size[ra] < self.size[rb]:
            ra, rb = rb, ra
        self.parent[rb] = ra
        self.size[ra] += self.size[rb]
        return True


def _item_text(item: CollectedItem) -> str:
    return f"{item.title}. {(item.summary or '')[:400]}"


def _hours_apart(a: CollectedItem, b: CollectedItem) -> float:
    if not a.published_at or not b.published_at:
        return 0.0
    return abs((a.published_at - b.published_at).total_seconds()) / 3600


class TopicClusterer:
    def __init__(self, settings: ClusteringSettings):
        self.settings = settings

    def group(self, items: list[CollectedItem]) -> list[list[CollectedItem]]:
        n = len(items)
        if n == 0:
            return []
        if n == 1:
            return [items]
        texts = [normalize_for_match(_item_text(i)) for i in items]
        vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=1, sublinear_tf=True)
        matrix = vectorizer.fit_transform(texts)
        sims = cosine_similarity(matrix)
        titles = [normalize_title(i.title) for i in items]
        keys = [url_key(i.canonical_url) for i in items]
        entities = [set(extract_entities(_item_text(i))) for i in items]
        markers = [release_markers(i.title) for i in items]
        ev_keys = [event_keys(i.title, (i.summary or "")[:400]) for i in items]
        leads = [lead_entity(i.title) for i in items]
        uf = _UnionFind(n)
        s = self.settings
        pairs: list[tuple[float, int, int]] = []
        for i in range(n):
            for j in range(i + 1, n):
                if keys[i] == keys[j]:
                    pairs.append((2.0, i, j))
                    continue
                # Một nguồn không đăng hai bài khác URL cho cùng một sự kiện (repo GitHub,
                # tin HN...) -> không gộp các mục khác URL của cùng nguồn.
                if items[i].source_id == items[j].source_id:
                    continue
                if _hours_apart(items[i], items[j]) > s.max_hours_apart:
                    continue
                # Khác phiên bản / khác tháng / khác sản phẩm chủ thể -> khác sự kiện dù câu chữ giống nhau
                if markers_conflict(markers[i], markers[j]):
                    continue
                cos = float(sims[i, j])
                title_sim = title_similarity(titles[i], titles[j])
                shared = len(entities[i] & entities[j])
                strong = any(any(ch.isdigit() for ch in e) or " " in e for e in entities[i] & entities[j])
                if title_sim >= s.title_fuzzy_threshold and min(len(titles[i]), len(titles[j])) > 15:
                    pairs.append((1.5 + title_sim / 1000, i, j))
                elif cos >= s.cosine_threshold:
                    pairs.append((1.0 + cos, i, j))
                elif shared >= s.min_shared_entities and strong and cos >= 0.18:
                    pairs.append((0.5 + cos, i, j))
                elif _hours_apart(items[i], items[j]) <= EVENT_LINK_HOURS:
                    event = same_event(ev_keys[i], ev_keys[j], lead_a=leads[i], lead_b=leads[j])
                    if event is not None:
                        pairs.append((0.4 + 0.05 * len(event.concepts | event.versions), i, j))
        # Nối các cặp mạnh nhất trước để giảm hiện tượng "chuỗi" kéo các chủ đề khác vào nhau; không nối
        # hai nhóm nếu có thành viên mâu thuẫn (A~C, B~C nhưng A là "GPT-6", B là "Gemini 4").
        members: dict[int, list[int]] = {idx: [idx] for idx in range(n)}
        for weight, i, j in sorted(pairs, reverse=True):
            ri, rj = uf.find(i), uf.find(j)
            if ri == rj:
                continue
            if weight < 2.0 and any(markers_conflict(markers[a], markers[b])
                                    for a in members[ri] for b in members[rj]):
                continue
            if uf.union(i, j, MAX_CLUSTER_SIZE):
                root = uf.find(i)
                members[root] = members.pop(ri) + members.pop(rj)
        groups: dict[int, list[CollectedItem]] = {}
        for idx, item in enumerate(items):
            groups.setdefault(uf.find(idx), []).append(item)
        return list(groups.values())

    def build_clusters(self, items: list[CollectedItem]) -> list[TopicCluster]:
        clusters: list[TopicCluster] = []
        for group in self.group(items):
            primary = max(
                group,
                key=lambda i: (
                    not content_flags(i),  # bài listicle/quảng cáo/landing page không làm đại diện cụm
                    i.source_trust,
                    i.engagement.has_any(),
                    len(i.summary or ""),
                    -(i.published_at.timestamp() if i.published_at else 0),
                ),
            )
            texts = [_item_text(i) for i in group]
            entity_counts: Counter[str] = Counter()
            for text in texts:
                entity_counts.update(extract_entities(text))
            # Thứ tự xác định (đếm giảm dần, rồi thứ tự xuất hiện): fingerprint/cluster_id ổn định giữa các tiến trình
            order = {e: n for n, e in enumerate(entity_counts)}
            entities = sorted(entity_counts, key=lambda e: (-entity_counts[e], order[e]))[:12]
            dates = [i.published_at for i in group if i.published_at]
            category_scores: Counter[str] = Counter()
            scored: Counter[str] = Counter()  # số mục có điểm cho từng danh mục
            for item in group:
                category_scores.update(item.category_scores)
                scored.update(k for k, v in item.category_scores.items() if v > 0)
            category = None
            if category_scores:
                category = max(category_scores.items(), key=lambda kv: kv[1])[0]
            fingerprint = event_fingerprint(entities, " ".join(texts), min(dates) if dates else None)
            keywords = top_terms(texts, 12)
            clusters.append(
                TopicCluster(
                    cluster_id=short_hash(fingerprint + "|" + "|".join(sorted(url_key(i.canonical_url)
                                                                             for i in group)), 16),
                    title=primary.title,
                    items=sorted(group, key=lambda i: -(i.source_trust)),
                    primary_item_id=primary.id,
                    category=category,
                    # Trung bình trên các mục CÓ điểm danh mục đó: trước đây chia cho cả cụm nên mỗi báo đưa tin
                    # thêm (xếp vào danh mục khác) lại kéo mức liên quan xuống (robot Samsung 0,90 -> 0,74).
                    category_scores={k: round(v / max(1, scored[k]), 3) for k, v in category_scores.items()},
                    keywords=keywords,
                    entities=entities,
                    event_fingerprint=fingerprint,
                    topic_signature=sorted(set(keywords[:8]) | set(entities[:6])),
                    domains=sorted({registrable_domain(i.canonical_url) for i in group}),
                    earliest_published=min(dates) if dates else None,
                    latest_published=max(dates) if dates else None,
                )
            )
        return clusters
