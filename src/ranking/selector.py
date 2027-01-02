"""Topic selection: quality thresholds, diversity, duplicate/processed filtering, <= MAX_ARTICLES_CAP (6) topics.

Order of consideration is the *selection priority* (``quality.priority``): the Trend Score
weighted by researchability and by the category priority of categories.yaml, so a story
covered by several fetchable publishers or with an official source outranks a single-author
community post with a high in-platform percentile, and aHí's core categories come first.
A cluster is rejected (with the reason in the run report) when every item is a listicle /
fiction / promo / award PR / product landing page / non-EN-VI source, when nothing in it can be
read in full (the research step could never reach the 2 full-text sources needed to write), or
when it repeats the narrow subject of a topic already chosen in this run (two WebMCP posts).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from src.core.config import MAX_ARTICLES_CAP, CategoriesFile, SelectionConfig, SourceConfig
from src.core.models import TopicCluster
from src.deduplication.detector import DuplicateDetector, narrow_terms
from src.ranking.quality import (
    MIN_RESEARCHABILITY,
    content_flags,
    describe_flags,
    priority,
    researchability,
)
from src.research.sanitize import is_high_risk


@dataclass
class SelectionResult:
    selected: list[TopicCluster] = field(default_factory=list)
    reserve: list[TopicCluster] = field(default_factory=list)  # dự phòng nếu Topic Analyst loại chủ đề
    rejected: list[TopicCluster] = field(default_factory=list)


def _note(cluster: TopicCluster, text: str) -> None:
    notes = cluster.trend.notes
    if text not in notes:
        notes.append(text)


def editorial_rejection(cluster: TopicCluster, sources: Mapping[str, SourceConfig] | None = None,
                        category_priority: float = 1.0) -> tuple[str | None, float]:
    """(rejection reason or None, selection priority) — content kind + researchability."""
    flags_per_item = [content_flags(i) for i in cluster.items]
    if cluster.items and all(flags_per_item):
        kinds = describe_flags([f for flags in flags_per_item for f in flags])
        return f"không phù hợp bài phân tích: {kinds}", 0.0
    research = researchability(cluster, sources)
    prio = priority(cluster.trend.trend_score, research, category_priority)
    factor = 0.55 + 0.45 * research.score
    _note(cluster, f"Ưu tiên chọn {prio:g} = Trend {cluster.trend.trend_score:g} × {factor:.2f} "
                   f"× hệ số danh mục {category_priority:g} (khả năng nghiên cứu {research.score:g}: "
                   f"{research.describe()}).")
    if research.score < MIN_RESEARCHABILITY:
        return f"không đủ chất liệu nghiên cứu ({research.describe()})", prio
    return None, prio


def _narrow_overlap(cluster: TopicCluster, chosen: list[TopicCluster]) -> str | None:
    """Same narrow subject as a topic already chosen in this run. Every chosen topic counts, however many
    clusters mention the name (the former "appears in > 3 clusters = broad" rule let 4 WebMCP posts through
    together); giant brands are excluded by ``distinctive_tokens`` and "WebMCP-enabled" matches "WebMCP"."""
    tokens = narrow_terms(cluster.title)
    for other in chosen:
        shared = tokens & narrow_terms(other.title)
        if shared:
            return f"cùng chủ đề hẹp với chủ đề đã chọn {other.title[:80]!r} ({', '.join(sorted(shared))})"
    return None


def select_topics(
    clusters: list[TopicCluster],
    cfg: SelectionConfig,
    detector: DuplicateDetector,
    *,
    max_topics: int,
    category: str | None = None,
    reserve_size: int = 2,
    sources: Mapping[str, SourceConfig] | None = None,
    categories: CategoriesFile | None = None,
) -> SelectionResult:
    """Pick at most ``max_topics`` (<= MAX_ARTICLES_CAP) clusters; never pad with weak topics.

    ``sources`` (id -> SourceConfig) lets researchability use each source's ``fetch_full_text``; without
    it, items are assumed fetchable unless paywalled / Product Hunt / GitHub repo without README.
    ``categories`` applies each category's ``priority`` to the selection order (1.0 when omitted).
    """
    limit = max(0, min(max_topics, cfg.max_topics, MAX_ARTICLES_CAP))
    result = SelectionResult()
    per_category: dict[str, int] = {}
    # Dự phòng có trần riêng mỗi danh mục: tính chung với chủ đề chính từng loại bỏ các chủ đề tốt ("đã đủ 2 chủ đề
    # ai-news (tính cả dự phòng)" ở E2E #5–#7). Số bài VIẾT RA mỗi danh mục vẫn <= max_per_category vì vòng viết bài
    # bỏ qua chủ đề dự phòng của danh mục đã đủ bài (pipeline._generate_loop).
    reserve_per_category: dict[str, int] = {}
    cat_priority = {c.id: c.priority for c in categories.categories} if categories else {}
    assessed = {c.cluster_id: editorial_rejection(c, sources, cat_priority.get(c.category or "", 1.0))
                for c in clusters}
    ranked = sorted(clusters, key=lambda c: (assessed[c.cluster_id][1], c.trend.trend_score), reverse=True)
    for index, cluster in enumerate(ranked):
        reason = None
        editorial_reason = assessed[cluster.cluster_id][0]
        if editorial_reason and assessed[cluster.cluster_id][1] == 0.0:
            reason = editorial_reason  # listicle/quảng cáo/landing page...: ghi rõ lý do thật trong báo cáo
        elif index >= cfg.candidate_pool and len(result.selected) + len(result.reserve) >= limit + reserve_size:
            reason = "ngoài nhóm ứng viên tốt nhất"
        elif not cluster.category:
            reason = "không thuộc danh mục nội dung nào"
        elif category and cluster.category != category:
            reason = f"không thuộc danh mục yêu cầu ({category})"
        elif cluster.trend.trend_score < cfg.min_trend_score:
            reason = f"Trend Score {cluster.trend.trend_score:.1f} < {cfg.min_trend_score}"
        elif cluster.trend.data_completeness < cfg.min_data_completeness:
            reason = f"dữ liệu chưa đủ ({cluster.trend.data_completeness:.2f} < {cfg.min_data_completeness})"
        elif (cluster.trend.signals.topic_relevance or 0) < cfg.min_topic_relevance:
            reason = "mức liên quan chủ đề thấp"
        elif cluster.items and all(is_high_risk(i.injection_flags) for i in cluster.items):
            # Chỉ loại khi MỌI nguồn bị đánh giá rủi ro cao (ra lệnh cho mô hình ngoài trích dẫn/code);
            # cờ yếu (bài viết *về* prompt injection, ví dụ trong code) không làm mất chủ đề.
            reason = "mọi nguồn trong cluster đều có dấu hiệu prompt injection rủi ro cao"
        elif editorial_reason:
            reason = editorial_reason
        elif per_category.get(cluster.category, 0) >= cfg.max_per_category \
                and reserve_per_category.get(cluster.category, 0) >= cfg.max_per_category:
            reason = f"đã đủ {cfg.max_per_category} chủ đề danh mục {cluster.category} (tính cả dự phòng)"
        else:
            reason = _narrow_overlap(cluster, result.selected + result.reserve)
        if reason is None:
            verdict = detector.check_cluster(cluster)
            cluster.dedup = verdict
            if verdict.verdict == "duplicate":
                reason = (f"trùng lặp với {verdict.matched_scope}: {verdict.matched_title!r} "
                          f"({'; '.join(verdict.reasons[:3])})")
            elif verdict.verdict == "related" and verdict.narrow_repeat:
                # "related" vốn không ảnh hưởng việc chọn; riêng chủ đề hẹp lặp lại trong vài ngày thì chỉ viết khi là
                # bài cập nhật thật (detector đã xét phiên bản/khái niệm mới -> "update").
                reason = (f"cùng chủ đề hẹp với bài đã viết gần đây {verdict.matched_title!r} "
                          f"({'; '.join(verdict.reasons[:2])}) — chưa có diễn biến mới để viết bài cập nhật")
        if reason:
            cluster.status = "rejected"
            cluster.rejection_reason = reason
            result.rejected.append(cluster)
            continue
        if len(result.selected) < limit and per_category.get(cluster.category, 0) < cfg.max_per_category:
            cluster.status = "selected"
            result.selected.append(cluster)
            per_category[cluster.category] = per_category.get(cluster.category, 0) + 1
            detector.register_cluster(cluster)
        elif len(result.reserve) < reserve_size \
                and reserve_per_category.get(cluster.category, 0) < cfg.max_per_category:
            result.reserve.append(cluster)
            reserve_per_category[cluster.category] = reserve_per_category.get(cluster.category, 0) + 1
            detector.register_cluster(cluster)
        else:
            cluster.status = "rejected"
            cluster.rejection_reason = (
                f"đã đủ {cfg.max_per_category} chủ đề dự phòng danh mục {cluster.category}"
                if len(result.reserve) < reserve_size else "đã đủ số chủ đề cho lần chạy")
            result.rejected.append(cluster)
    return result
