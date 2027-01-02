"""Trend Score (0-100) with per-platform normalisation and weight redistribution.

Rules enforced here (spec §5):
  * engagement is only compared *within* a platform (percentile of a log composite);
    upvotes are never compared with views directly;
  * verified views are preferred when published and comparable;
  * a signal missing for *every* cluster of the run (e.g. Google Trends unavailable) is
    dropped and its weight redistributed proportionally;
  * popularity missing for *some* clusters only (sources that publish no engagement data)
    is scored at a neutral prior — the median popularity of the run's measured items — so
    "no data" can never outrank measured data at or above the median (redistributing that
    weight used to score unmeasured items like the average of their other, usually high,
    signals: 23 of 43 measured clusters scored *higher* once their data was removed). The
    prior is never reported as a signal value; ``data_completeness`` (share of weight backed
    by data) is recorded and damps the score;
  * nothing is ever estimated or fabricated as data: no data -> ``None``.
"""

from __future__ import annotations

import bisect
import math
import statistics
from collections import defaultdict
from datetime import date, datetime, timedelta

from src.core.config import CategoriesFile, RankingConfig
from src.core.models import CollectedItem, SignalScores, TopicCluster, TrendBreakdown, TrendingQuery
from src.ranking.textmatch import MatchText, compile_term, fold
from src.ranking.textmatch import tokens as match_tokens
from src.utils.timeutil import DATE_ONLY, hours_since, utcnow
from src.utils.urls import registrable_domain

COMPLETENESS_DAMPING = 0.2  # trend *= (1 - d) + d * completeness


def publisher_key(item: CollectedItem) -> str:
    """Independent publisher of an item: the source's own site (an HN/Reddit thread linking to
    openai.com is coverage *by* HN/Reddit), so two feeds of one publisher count once."""
    return registrable_domain(item.source_domain or item.canonical_url)


class TrendScorer:
    def __init__(
        self,
        ranking: RankingConfig,
        categories: CategoriesFile,
        *,
        tz_name: str,
        target_date: date,
        now: datetime | None = None,
    ):
        self.cfg = ranking
        self.categories = categories.by_id()
        self.matching = categories.matching
        self.tz_name = tz_name
        self.target_date = target_date
        self.now = now or utcnow()
        self._cohorts: dict[str, list[float]] = {}
        self._popularity_prior: float | None = None
        self._practical_terms = [t for t in (compile_term(k) for k in ranking.practical_value.keywords) if t]

    # ------------------------------------------------------------------ popularity
    def _composite(self, item: CollectedItem) -> tuple[str, float] | None:
        eng = item.engagement
        if not eng.platform:
            return None
        metric = self.cfg.popularity.platforms.get(eng.platform)
        if metric is None:
            return None
        values = {
            "reactions": eng.reactions, "comments": eng.comments, "stars": eng.stars,
            "views": eng.views if eng.views_verified else None, "shares": eng.shares, "forks": eng.forks,
        }
        primary = values.get(metric.primary)
        if primary is None:
            return None
        secondary = values.get(metric.secondary) if metric.secondary else None
        value = math.log1p(max(0, primary)) + metric.secondary_weight * math.log1p(max(0, secondary or 0))
        return eng.platform, value

    def prepare(self, items: list[CollectedItem]) -> None:
        cohorts: dict[str, list[float]] = defaultdict(list)
        for item in items:
            comp = self._composite(item)
            if comp:
                cohorts[comp[0]].append(comp[1])
        self._cohorts = {k: sorted(v) for k, v in cohorts.items()}
        measured = [s for s, _ in (self.item_popularity(i) for i in items) if s is not None]
        # Mức trung tính cho chủ đề không có số liệu: trung vị độ phổ biến các mục có số liệu
        self._popularity_prior = float(statistics.median(measured)) if measured else None

    @property
    def popularity_prior(self) -> float | None:
        return self._popularity_prior

    def item_popularity(self, item: CollectedItem) -> tuple[float | None, str]:
        eng = item.engagement
        pop_cfg = self.cfg.popularity
        score: float | None = None
        method = "unavailable"
        if pop_cfg.prefer_verified_views and eng.views is not None and eng.views_verified:
            ref = pop_cfg.platforms.get("views")
            reference = ref.reference if ref else 100_000
            score = min(1.0, math.log1p(eng.views) / math.log1p(reference))
            method = "verified_views"
        else:
            comp = self._composite(item)
            if comp:
                platform, value = comp
                cohort = self._cohorts.get(platform, [])
                metric = pop_cfg.platforms[platform]
                ceiling = math.log1p(metric.reference) * (1 + metric.secondary_weight)
                absolute = min(1.0, value / ceiling) if ceiling else None
                if len(cohort) >= pop_cfg.min_cohort:
                    # Percentile trong nền tảng trộn với thang log tuyệt đối: đứng đầu một nhóm nhỏ (bài DEV 20
                    # reactions = 0,63) không được vượt bài HN 199 điểm/136 bình luận (0,52) — QA 02/12/2026.
                    percentile = bisect.bisect_right(cohort, value) / len(cohort)
                    score = percentile if absolute is None else (percentile + absolute) / 2
                    method = "engagement_percentile"
                else:
                    score = absolute
                    method = "engagement_log_scale"
        if eng.list_position and eng.list_size:
            position_score = 1.0 - (eng.list_position - 1) / max(1, eng.list_size)
            if score is None:
                score, method = position_score, "trending_position"
            else:
                w = pop_cfg.trending_position_weight
                score = (1 - w) * score + w * position_score
                method += "+trending_position"
        if score is not None and eng.platform in pop_cfg.platforms:
            score *= pop_cfg.platforms[eng.platform].weight
        return score, method

    # ------------------------------------------------------------------ other signals
    def _effective_time(self, item: CollectedItem) -> datetime | None:
        """Publication time for freshness; a date-only item is placed at the middle of the part
        of its day that has already happened (its true time is unknown within that day)."""
        published = item.published_at
        if published is None or item.date_confidence != DATE_ONLY:
            return published
        day_end = min(self.now, published + timedelta(days=1))
        return published + max(timedelta(0), day_end - published) / 2

    def freshness(self, cluster: TopicCluster) -> float | None:
        dates = [t for t in (self._effective_time(i) for i in cluster.items) if t]
        if not dates:
            return self.cfg.freshness.undated_score
        latest = max(dates)
        hours = hours_since(latest, self.now)
        # Chỉ phụ thuộc tuổi bài so với thời điểm chạy (không cộng điểm theo ngày lịch).
        return min(1.0, 0.5 ** (hours / max(1e-6, self.cfg.freshness.half_life_hours)))

    def topic_relevance(self, cluster: TopicCluster) -> float | None:
        if not cluster.category:
            return 0.0
        scores = cluster.category_scores or {}
        # Điểm của chính danh mục được chọn (danh mục phụ do một mục lẻ chấm có thể có trung bình cao hơn).
        raw = scores.get(cluster.category, max(scores.values()) if scores else 0.0)
        return min(1.0, raw / self.matching.max_score_for_relevance)

    def source_authority(self, cluster: TopicCluster) -> float:
        trusts = sorted((i.source_trust for i in cluster.items), reverse=True)
        if len(trusts) == 1:
            return trusts[0]
        return 0.7 * trusts[0] + 0.3 * trusts[1]

    def coverage(self, cluster: TopicCluster) -> float:
        """Independent publishers covering the story (HN/Reddit discussions of an article count;
        two feeds of the same publisher do not)."""
        n = len({publisher_key(i) for i in cluster.items})
        sat = max(2, self.cfg.coverage.saturation_domains)
        return min(1.0, (n - 1) / (sat - 1)) if n > 1 else 0.0

    def practical_value(self, cluster: TopicCluster) -> float:
        cfg = self.cfg.practical_value
        cat = self.categories.get(cluster.category or "")
        base = (cat.practical_weight if cat else 0.3) * cfg.base_from_category
        text = MatchText(" ".join(f"{i.title} {(i.summary or '')[:300]}" for i in cluster.items))
        hits = sum(1 for term in self._practical_terms if text.has(term))
        bonus = min(cfg.max_bonus, hits * cfg.keyword_bonus)
        if any(i.code_snippets for i in cluster.items):
            bonus = min(cfg.max_bonus, bonus + cfg.keyword_bonus)
        return min(1.0, base + bonus)

    def search_demand(self, cluster: TopicCluster, trends: list[TrendingQuery],
                      trends_available: bool) -> float | None:
        """Accent-aware: a trend query of 1-2 words must appear as a phrase in the cluster's
        titles/summaries ("hàng không" ≠ "Hãng … không"); longer queries may match by word overlap."""
        if not trends_available:
            return None
        text = " ".join([cluster.title, *cluster.entities,
                         *(f"{i.title} {(i.summary or '')[:300]}" for i in cluster.items)])
        folded = f" {fold(text)} "
        cluster_tokens = set(folded.split())
        best = 0.0
        reference = math.log10(max(10.0, self.cfg.search_demand.traffic_reference))
        for trend in trends:
            q_tokens = match_tokens(trend.query)
            if not q_tokens:
                continue
            if f" {' '.join(q_tokens)} " in folded:
                overlap = 1.0
            elif len(set(q_tokens)) >= 3:
                overlap = len(set(q_tokens) & cluster_tokens) / len(set(q_tokens))
                if overlap < self.cfg.search_demand.min_token_overlap:
                    continue
            else:
                continue
            traffic = trend.approx_traffic or 0
            value = min(1.0, math.log10(max(1, traffic)) / reference) if traffic else 0.1
            best = max(best, value * overlap)
        return round(best, 4)

    # ------------------------------------------------------------------ total
    def score(self, cluster: TopicCluster, trends: list[TrendingQuery], trends_available: bool) -> TrendBreakdown:
        popularity_values = [self.item_popularity(i) for i in cluster.items]
        scored = [(s, m) for s, m in popularity_values if s is not None]
        popularity, method = (max(scored, key=lambda sm: sm[0]) if scored else (None, "unavailable"))
        signals = SignalScores(
            popularity=popularity,
            freshness=self.freshness(cluster),
            topic_relevance=self.topic_relevance(cluster),
            source_authority=self.source_authority(cluster),
            cross_source_coverage=self.coverage(cluster),
            practical_value=self.practical_value(cluster),
            search_demand=self.search_demand(cluster, trends, trends_available),
        )
        values = signals.model_dump()
        weights = self.cfg.weights
        measured = {k: w for k, w in weights.items() if values.get(k) is not None and w > 0}
        completeness = sum(measured.values())
        notes: list[str] = []
        if completeness <= 0:
            return TrendBreakdown(signals=signals, notes=["Không có tín hiệu nào"], popularity_method=method)
        # Popularity thiếu ở chủ đề này nhưng có ở các chủ đề khác -> mức trung tính, không phân bổ lại
        imputed: dict[str, float] = {}
        if popularity is None and self._popularity_prior is not None and weights.get("popularity", 0) > 0:
            imputed["popularity"] = self._popularity_prior
            method = "neutral_prior"
        used = {**measured, **{k: weights[k] for k in imputed}}
        total = sum(used.values())
        weights_used = {k: w / total for k, w in used.items()}
        raw = sum(weights_used[k] * float(values[k] if values[k] is not None else imputed[k])
                  for k in weights_used) * 100
        missing = sorted(set(weights) - set(used))
        if missing:
            notes.append("Thiếu tín hiệu: " + ", ".join(missing) + " — trọng số được phân bổ lại.")
        if imputed:
            notes.append(f"Không có số liệu tương tác công khai; Popularity tính theo mức trung tính "
                         f"{imputed['popularity']:.2f} (trung vị các mục có số liệu trong lần chạy) — "
                         "không phải lượt xem/tương tác thật.")
        elif method == "unavailable":
            notes.append("Nguồn không công khai số liệu tương tác; không ước đoán lượt xem.")
        trend = raw * ((1 - COMPLETENESS_DAMPING) + COMPLETENESS_DAMPING * completeness)
        views = [i.engagement.views for i in cluster.items
                 if i.engagement.views is not None and i.engagement.views_verified]
        return TrendBreakdown(
            trend_score=round(trend, 2),
            signals=SignalScores(**{k: (round(v, 4) if isinstance(v, float) else v) for k, v in values.items()}),
            weights_used={k: round(v, 4) for k, v in weights_used.items()},
            data_completeness=round(completeness, 4),
            popularity_method=method,
            view_count=max(views) if views else None,
            notes=notes,
        )
