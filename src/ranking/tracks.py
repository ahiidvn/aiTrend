"""Editorial tracks (config/tracks.yaml): slot plan per run + per-track topic selection.

A run still writes at most MAX_ARTICLES_CAP (6) articles. ``plan_slots`` splits them between tracks: reserved slots
first ("Tin mới trong ngày": 2), then rotating tracks ordered by how few articles they already have today (ties: fewest
articles on the previous days still stored, then config order), each capped by its ``max_per_run`` and the articles
left for its ``max_per_day``.

``select_for_tracks`` runs the unchanged ``select_topics`` once per track on that track's own clusters
(its date window, categories, freshness half-life, Trend Score threshold, minimum publishers):
  phase 1 — primary topics of every planned track (registered in the duplicate detector, so no other track
            can pick the same story);
  phase 2 — reserve topics of every track (used when a primary topic fails the editorial vetoes, or — with
            ``allocation.fallback`` — to fill the slot of a track that had nothing good enough).
Standards are never lowered to fill a slot: every topic passes the same gates as before.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from src.collectors.window import in_window
from src.core.config import (
    MAX_ARTICLES_CAP,
    CategoriesFile,
    FreshnessConfig,
    RankingConfig,
    SourceConfig,
    TrackConfig,
    TracksFile,
)
from src.core.models import CollectedItem, TopicCluster, TrendingQuery
from src.deduplication.detector import DuplicateDetector, narrow_terms
from src.ranking.clustering import TopicClusterer
from src.ranking.scoring import TrendScorer, publisher_key
from src.ranking.selector import SelectionResult, select_topics
from src.utils.fileio import read_json
from src.utils.urls import url_key


# --------------------------------------------------------------------------- slot plan
@dataclass
class TrackPlan:
    quotas: dict[str, int]  # số suất (bài chính) của từng tuyến trong lần chạy
    order: list[str]  # thứ tự ưu tiên: tuyến có suất cố định -> tuyến xoay vòng -> tuyến còn lại (chỉ dự phòng)
    written_today: dict[str, int]
    remaining_today: dict[str, int]  # số bài tối đa còn được viết hôm nay (max_per_day - đã viết)
    names: dict[str, str] = field(default_factory=dict)
    forced: str | None = None
    fallback: bool = True
    written_recent: dict[str, int] = field(default_factory=dict)  # bài của các ngày trước (dùng để xoay vòng)

    def as_dict(self) -> dict[str, Any]:
        return {"quotas": self.quotas, "order": self.order, "written_today": self.written_today,
                "remaining_today": self.remaining_today, "names": self.names, "forced": self.forced,
                "fallback": self.fallback, "written_recent": self.written_recent}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any] | None) -> TrackPlan | None:
        if not isinstance(data, Mapping) or not data.get("order"):
            return None
        return cls(quotas={k: int(v) for k, v in (data.get("quotas") or {}).items()},
                   order=[str(t) for t in data.get("order") or []],
                   written_today={k: int(v) for k, v in (data.get("written_today") or {}).items()},
                   remaining_today={k: int(v) for k, v in (data.get("remaining_today") or {}).items()},
                   names={k: str(v) for k, v in (data.get("names") or {}).items()},
                   forced=data.get("forced"), fallback=bool(data.get("fallback", True)),
                   written_recent={k: int(v) for k, v in (data.get("written_recent") or {}).items()})


def count_written(articles_dir: Path, day: date, default_track: str) -> dict[str, int]:
    """Articles stored for ``day`` per track (articles from before tracks existed count as the default track)."""
    counts: dict[str, int] = {}
    day_dir = articles_dir / day.isoformat()
    if not day_dir.is_dir():
        return counts
    for folder in day_dir.iterdir():
        meta = read_json(folder / "metadata.json") if folder.is_dir() else None
        if not isinstance(meta, dict):
            continue
        track = meta.get("track") or default_track
        counts[track] = counts.get(track, 0) + 1
    return counts


def count_written_today(articles_dir: Path, target_date: date, default_track: str) -> dict[str, int]:
    return count_written(articles_dir, target_date, default_track)


def count_written_recent(articles_dir: Path, target_date: date, default_track: str, days: int) -> dict[str, int]:
    """Articles of the ``days`` days before ``target_date`` still stored (retention window) per track — with one
    scheduled run a day, this is what makes the rotating slots move on to the other tracks the next day."""
    counts: dict[str, int] = {}
    for back in range(1, max(0, days) + 1):
        for track, n in count_written(articles_dir, target_date - timedelta(days=back), default_track).items():
            counts[track] = counts.get(track, 0) + n
    return counts


def plan_slots(tracks: TracksFile, total: int, written_today: Mapping[str, int] | None = None, *,
               forced: str | None = None, written_recent: Mapping[str, int] | None = None) -> TrackPlan:
    enabled = tracks.enabled_tracks()
    written = {t.id: int((written_today or {}).get(t.id, 0)) for t in enabled}
    recent = {t.id: int((written_recent or {}).get(t.id, 0)) for t in enabled}
    remaining = {t.id: max(0, t.max_per_day - written[t.id]) for t in enabled}
    names = {t.id: t.name_vi for t in enabled}
    total = max(0, min(MAX_ARTICLES_CAP, total))
    if forced:
        # Chạy riêng một tuyến (--track): mọi suất cho tuyến đó, không nhường cho tuyến khác.
        return TrackPlan(quotas={forced: total}, order=[forced], written_today=written, remaining_today=remaining,
                         names=names, forced=forced, fallback=False, written_recent=recent)
    index = {t.id: i for i, t in enumerate(enabled)}
    caps = {t.id: min(t.max_per_run, remaining[t.id]) for t in enabled}
    quotas = {t.id: 0 for t in enabled}
    slots = total
    reserved = [t for t in enabled if tracks.allocation.reserved.get(t.id, 0) > 0]
    for track in reserved:
        give = min(tracks.allocation.reserved[track.id], caps[track.id], slots)
        quotas[track.id] += give
        slots -= give
    rotating = [t for t in enabled if t not in reserved]
    if tracks.allocation.rotate:
        # Tuyến có ít bài nhất hôm nay được ưu tiên; hòa: ít bài nhất trong các ngày trước còn lưu (lịch chạy
        # 1 lần/ngày -> hôm sau chuyển sang tuyến khác), rồi theo thứ tự cấu hình.
        rotating.sort(key=lambda t: (written[t.id], recent[t.id], index[t.id]))
    progress = True
    while slots > 0 and progress:
        progress = False
        for track in rotating:
            if slots > 0 and quotas[track.id] < caps[track.id]:
                quotas[track.id] += 1
                slots -= 1
                progress = True
    for track in reserved:  # còn suất (mọi tuyến xoay vòng đã đủ hạn mức): trả lại tuyến có suất cố định
        extra = min(caps[track.id] - quotas[track.id], slots)
        if extra > 0:
            quotas[track.id] += extra
            slots -= extra
    planned = [t.id for t in reserved if quotas[t.id]] + [t.id for t in rotating if quotas[t.id]]
    order = planned + [t.id for t in reserved + rotating if t.id not in planned]
    return TrackPlan(quotas={k: v for k, v in quotas.items() if v}, order=order, written_today=written,
                     remaining_today=remaining, names=names, fallback=tracks.allocation.fallback,
                     written_recent=recent)


# --------------------------------------------------------------------------- per-track clusters
def window_items(items: Iterable[CollectedItem], end: datetime, hours: int) -> list[CollectedItem]:
    """Items inside the track window; undated items (only admitted at collection for observed trending lists)
    stay eligible."""
    start = end - timedelta(hours=hours)
    return [i for i in items if in_window(i, start, end) is not False]


def track_ranking(ranking: RankingConfig, track: TrackConfig) -> RankingConfig:
    updates: dict[str, Any] = {}
    if track.freshness_half_life_hours:
        updates["freshness"] = FreshnessConfig(**{**ranking.freshness.model_dump(),
                                                  "half_life_hours": track.freshness_half_life_hours})
    selection: dict[str, Any] = {"reserve_size": track.reserve_size}
    if track.min_trend_score is not None:
        selection["min_trend_score"] = track.min_trend_score
    updates["selection"] = ranking.selection.model_copy(update=selection)
    return ranking.model_copy(update=updates)


def build_track_clusters(
    tracks: list[TrackConfig], items: list[CollectedItem], trends: list[TrendingQuery], trends_available: bool, *,
    clusterer: TopicClusterer, ranking: RankingConfig, categories: CategoriesFile, tz_name: str,
    target_date: date, end: datetime,
) -> tuple[dict[str, list[TopicCluster]], int]:
    """Scored clusters per track (each track its own copy, tagged with ``cluster.track``) + number of distinct
    clusters built."""
    by_window: dict[int, tuple[list[CollectedItem], list[TopicCluster]]] = {}
    result: dict[str, list[TopicCluster]] = {}
    for track in tracks:
        if track.window_hours not in by_window:
            subset = window_items(items, end, track.window_hours)
            by_window[track.window_hours] = (subset, clusterer.build_clusters(subset))
        subset, base = by_window[track.window_hours]
        scorer = TrendScorer(track_ranking(ranking, track), categories, tz_name=tz_name, target_date=target_date,
                             now=end)
        scorer.prepare(subset)
        clusters = copy.deepcopy(base)
        for cluster in clusters:
            cluster.track = track.id
            cluster.trend = scorer.score(cluster, trends, trends_available)
        result[track.id] = clusters
    distinct = len({c.cluster_id for clusters in by_window.values() for c in clusters[1]})
    return result, distinct


# --------------------------------------------------------------------------- selection
@dataclass
class TrackSelection:
    selected: list[TopicCluster] = field(default_factory=list)
    reserve: list[TopicCluster] = field(default_factory=list)
    rejected: list[TopicCluster] = field(default_factory=list)
    per_track: dict[str, dict[str, int]] = field(default_factory=dict)


def _publishers(cluster: TopicCluster) -> int:
    return len({publisher_key(i) for i in cluster.items})


def select_for_tracks(
    plan: TrackPlan, tracks: TracksFile, clusters: Mapping[str, list[TopicCluster]], detector: DuplicateDetector, *,
    ranking: RankingConfig, category: str | None = None, sources: Mapping[str, SourceConfig] | None = None,
    categories: CategoriesFile | None = None,
) -> TrackSelection:
    out = TrackSelection()
    taken_urls: set[str] = set()
    chosen: list[TopicCluster] = []
    category_count: dict[str, int] = {}
    seen_rejected: set[tuple[str, str]] = set()
    # Chạy riêng một tuyến (--track): mọi suất thuộc tuyến đó -> không giới hạn số chủ đề mỗi danh mục (Blogger chỉ có
    # 1-2 danh mục, giữ trần 2 thì không bao giờ đủ 6 bài).
    max_per_category = ranking.selection.max_per_category
    if plan.forced:
        max_per_category = max(max_per_category, sum(plan.quotas.values()))

    def _reject(cluster: TopicCluster, reason: str) -> None:
        cluster.status = "rejected"
        cluster.rejection_reason = reason
        key = (cluster.track or "", cluster.cluster_id)
        if key not in seen_rejected:
            seen_rejected.add(key)
            out.rejected.append(cluster)

    def pool(track: TrackConfig, primary: bool) -> list[TopicCluster]:
        eligible: list[TopicCluster] = []
        for cluster in copy.deepcopy(clusters.get(track.id, [])):
            urls = {url_key(u) for u in cluster.source_urls()}
            if not track.matches_category(cluster.category):
                continue  # danh mục ngoài tuyến: không ghi vào báo cáo loại (tuyến khác sẽ xét)
            if urls & taken_urls:
                continue  # cùng tin với chủ đề đã chọn cho tuyến khác
            overlap = next((o for o in chosen if narrow_terms(cluster.title) & narrow_terms(o.title)), None)
            if overlap is not None:
                _reject(cluster, f"[{track.id}] cùng chủ đề hẹp với chủ đề đã chọn {overlap.title[:80]!r}")
                continue
            if _publishers(cluster) < track.min_publishers:
                _reject(cluster, f"[{track.id}] chỉ {_publishers(cluster)} nhà xuất bản độc lập (< "
                                 f"{track.min_publishers}) — chưa phải chủ đề được bàn luận rộng")
                continue
            if primary and cluster.category and category_count.get(cluster.category, 0) >= max_per_category:
                continue
            eligible.append(cluster)
        return eligible

    def take(result: SelectionResult, track: TrackConfig) -> None:
        stats = out.per_track.setdefault(track.id, {"selected": 0, "reserve": 0})
        for cluster in result.selected:
            out.selected.append(cluster)
            stats["selected"] += 1
            category_count[cluster.category or ""] = category_count.get(cluster.category or "", 0) + 1
        for cluster in result.reserve:
            cluster.status = "candidate"
            out.reserve.append(cluster)
            stats["reserve"] += 1
        for cluster in result.selected + result.reserve:
            chosen.append(cluster)
            taken_urls.update(url_key(u) for u in cluster.source_urls())
        for cluster in result.rejected:
            reason = cluster.rejection_reason or ""
            _reject(cluster, reason if reason.startswith("[") else f"[{track.id}] {reason}")

    active = [t for t in (tracks.get(tid) for tid in plan.order) if t is not None]
    for track in active:  # phase 1: chủ đề chính
        quota = plan.quotas.get(track.id, 0)
        if quota <= 0:
            continue
        cfg = track_ranking(ranking, track).selection.model_copy(update={"max_per_category": max_per_category})
        result = select_topics(pool(track, True), cfg, detector, max_topics=quota, category=category,
                               reserve_size=0, sources=sources, categories=categories)
        result.rejected = []  # tuyến có suất luôn qua phase 2 — lý do loại được ghi một lần ở đó
        take(result, track)
    for track in active:  # phase 2: chủ đề dự phòng
        if plan.forced is None and not plan.fallback and plan.quotas.get(track.id, 0) <= 0:
            continue
        cfg = track_ranking(ranking, track).selection.model_copy(update={"max_per_category": max_per_category})
        result = select_topics(pool(track, False), cfg, detector, max_topics=0, category=category,
                               reserve_size=track.reserve_size, sources=sources, categories=categories)
        result.rejected = [c for c in result.rejected if c.rejection_reason != "đã đủ số chủ đề cho lần chạy"]
        take(result, track)
    return out
