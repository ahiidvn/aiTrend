"""End-to-end orchestration of one editorial run.

Steps (each also callable separately so the GitHub workflow shows them as steps):
  collect  -> fetch sources, normalise, date window, classify, record schedule drift
  rank     -> cluster, score, de-duplicate against memory, select <= MAX_ARTICLES_CAP (6) topics (+ reserve)
  research -> multi-source research dossiers for the selected topics
  generate -> AI editorial pipeline, quality gate, export, history update
  finalize -> retention cleanup, index.json, dashboard, run report (always runs)
State between steps lives in data/state/runs/<run_id>/ (temporary, git-ignored).
"""

from __future__ import annotations

import time
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from src.ai_providers.base import AIProvider
from src.ai_providers.registry import build_providers
from src.ai_providers.router import ProviderRouter
from src.ai_providers.usage import UsageTracker
from src.collectors.base import CollectorContext
from src.collectors.registry import run_collection
from src.collectors.window import apply_window
from src.core.config import MAX_ARTICLES_CAP, AppConfig, TrackConfig
from src.core.errors import CollectorError, ConfigError
from src.core.models import (
    CollectedItem,
    ProviderUsage,
    ResearchDossier,
    RunReport,
    TopicCluster,
    TrendingQuery,
)
from src.deduplication.detector import DuplicateDetector, Reference
from src.deduplication.fingerprint import simhash64
from src.deduplication.semantic import SemanticMatcher
from src.editorial.pipeline import EditorialPipeline, TopicOutcome
from src.editorial.prompts import PromptLibrary
from src.exporters.dashboard import write_dashboard
from src.exporters.index import write_index
from src.exporters.json_export import dossier_payload
from src.exporters.summary import run_summary_markdown
from src.ranking.classifier import CategoryClassifier
from src.ranking.clustering import TopicClusterer
from src.ranking.scoring import TrendScorer
from src.ranking.selector import select_topics
from src.ranking.tracks import (
    TrackPlan,
    build_track_clusters,
    count_written_recent,
    count_written_today,
    plan_slots,
    select_for_tracks,
)
from src.research.engine import ResearchEngine
from src.seo.site_index import SiteIndex
from src.seo.slug import slugify
from src.storage.articles import ArticleStore
from src.storage.history import HistoryIndex, HistoryRecord
from src.storage.retention import RetentionManager
from src.storage.state import PendingTopics, RunStateStore, ScheduleTracker
from src.utils.fileio import atomic_write_json, atomic_write_text, dumps, read_json
from src.utils.http import HttpClient
from src.utils.locking import RunLock
from src.utils.log import get_logger, redact
from src.utils.text import markdown_to_plain, normalize_title, short_hash
from src.utils.timeutil import ensure_aware, get_tz, isoformat, local_day_bounds, today_local, utcnow
from src.utils.urls import domain_matches, url_key

log = get_logger(__name__)


def _redacted(value: Any) -> Any:
    """Every string of a JSON-like structure passed through ``redact`` (secrets never reach committed reports)."""
    if isinstance(value, str):
        return redact(value)
    if isinstance(value, dict):
        return {k: _redacted(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_redacted(v) for v in value]
    return value

@dataclass
class RunOptions:
    category: str | None = None
    track: str | None = None  # chạy riêng một tuyến nội dung (config/tracks.yaml)
    target_date: date | None = None
    max_articles: int | None = None
    provider: str | None = None
    dry_run: bool = False
    research_only: bool = False
    trigger: str = "local"
    schedule_cron: str | None = None
    run_attempt: int = 1  # github.run_attempt — lần chạy lại không bị tính là "chạy trễ"
    run_id: str | None = None
    stage_mode: str | None = None
    use_lock: bool = True
    extra: dict[str, Any] = field(default_factory=dict)


def new_run_id() -> str:
    return utcnow().strftime("%Y%m%dT%H%M%SZ") + "-" + short_hash(str(time.time_ns()), 4)


class EditorialRun:
    def __init__(
        self,
        config: AppConfig,
        options: RunOptions,
        *,
        http: HttpClient | None = None,
        providers: list[AIProvider] | None = None,
    ):
        self.config = config
        self.options = options
        self.s = config.settings
        self.run_id = options.run_id or new_run_id()
        self.now = utcnow()
        self.target_date = options.target_date or today_local(config.tz)
        self.state = RunStateStore(config.path("state_dir"), self.run_id)
        self.http = http or HttpClient(self.s.http, config.path("cache_dir"))
        self._providers = providers
        self.history = HistoryIndex(config.path("history_dir"))
        self.store = ArticleStore(config.path("articles_dir"), config.path("staging_dir"),
                                  config.path("state_dir"), self.history)
        max_articles = self.s.run.max_articles_per_run if options.max_articles is None else options.max_articles
        self.max_articles = max(0, min(MAX_ARTICLES_CAP, max_articles))
        if options.track is not None:
            track = config.tracks.get(options.track)
            if not config.tracks.active or track is None or not track.enabled:
                enabled = ", ".join(t.id for t in config.tracks.enabled_tracks()) or "không có (tracks.yaml đang tắt)"
                raise ConfigError(f"Tuyến nội dung '{options.track}' không tồn tại hoặc đang tắt. Tuyến hợp lệ: "
                                  f"{enabled}")
        self.clock = time.monotonic  # thay được trong kiểm thử ngân sách thời gian
        self._resumed = False
        self._report_problem: str | None = None
        self.report = self._load_report()
        if self._resumed:
            # Chế độ từng bước (GitHub Actions): mọi bước dùng chung mốc thời gian & ngày của bước đầu tiên,
            # kể cả khi các bước nằm hai bên nửa đêm. Ngày mục tiêu đã được kiểm tra ở bước đầu tiên.
            self.now = ensure_aware(self.report.started_at)
            self.target_date = date.fromisoformat(self.report.target_date)
        else:
            oldest = today_local(config.tz) - timedelta(days=self.s.retention.keep_days - 1)
            if self.target_date < oldest:
                raise ConfigError(f"Ngày mục tiêu {self.target_date.isoformat()} cũ hơn thời hạn lưu trữ "
                                  f"({self.s.retention.keep_days} ngày, từ {oldest.isoformat()}) — bài viết sẽ bị "
                                  "retention xóa ngay; chọn ngày trong thời hạn lưu trữ.")
        if self._report_problem:
            # Báo cáo của các bước trước bị hỏng: không im lặng tạo báo cáo mới như thể lần chạy bình thường.
            log.error(self._report_problem)
            self.report.errors.append(self._report_problem)

    # ------------------------------------------------------------------ report
    def _load_report(self) -> RunReport:
        data = self.state.load("report.json")
        if isinstance(data, dict):
            try:
                report = RunReport.model_validate(data)
                self._resumed = True
                return report
            except ValueError as exc:
                self._report_problem = f"report.json của lần chạy {self.run_id} không hợp lệ ({exc.__class__.__name__})"
        if self.state.path("report.json").exists() and not self._report_problem:
            self._report_problem = f"report.json của lần chạy {self.run_id} bị hỏng (không đọc được JSON)"
        if self._report_problem:
            self._report_problem += " — số liệu của các bước trước bị mất, ngày mục tiêu có thể sai lệch."
        opts = asdict(self.options)
        opts.pop("extra", None)
        opts["target_date"] = self.target_date.isoformat()
        opts["max_articles"] = self.max_articles
        return RunReport(run_id=self.run_id, trigger=self.options.trigger, started_at=self.now,
                         target_date=self.target_date.isoformat(), options=opts)

    def _save_report(self) -> None:
        self.state.save("report.json", self.report.model_dump(mode="json"))

    @contextmanager
    def phase(self, name: str):
        started = time.monotonic()
        try:
            yield
        finally:
            self.report.phases_ms[name] = self.report.phases_ms.get(name, 0) + int((time.monotonic() - started) * 1000)
            # Lưu lại sau khi dừng đồng hồ: chế độ từng bước (GitHub Actions) đọc báo cáo từ đĩa ở bước sau.
            self._save_report()

    @contextmanager
    def lock(self):
        if not self.options.use_lock:
            yield
            return
        lock = RunLock(self.config.path("state_dir") / "pipeline.lock", self.run_id,
                       stale_minutes=self.s.run.lock_stale_minutes)
        with lock:
            yield

    # ------------------------------------------------------------------ AI
    def router(self) -> ProviderRouter:
        if not hasattr(self, "_router"):
            providers = self._providers
            if providers is None:
                providers, statuses = build_providers(self.config)
                for status in statuses:
                    if not status.configured and status.reason and not status.reason.startswith("tắt"):
                        log.info("AI provider %s chưa sẵn sàng: %s", status.id, status.reason)
            self.usage = UsageTracker(self.config.path("state_dir") / "ai-usage.json", cost_timezone=self.config.tz)
            if self.usage.load_problem:
                self.report.warnings.append(self.usage.load_problem)
            self._router = ProviderRouter(self.config, providers, self.usage, preferred=self.options.provider)
        return self._router

    # ------------------------------------------------------------------ step 1: collect
    def _window_end(self) -> datetime:
        """End of the eligibility window: the run time; for a past target date (manual re-run),
        the end of that local day."""
        if self.target_date >= today_local(self.config.tz):
            return self.now
        return min(self.now, local_day_bounds(self.target_date, self.config.tz)[1])

    # ------------------------------------------------------------------ tracks
    def _tracks_active(self) -> bool:
        return self.config.tracks.active

    def _active_tracks(self) -> list[TrackConfig]:
        tracks = self.config.tracks.enabled_tracks()
        if self.options.track:
            return [t for t in tracks if t.id == self.options.track]
        return tracks

    def _collect_hours(self) -> int:
        """Collection window: the run window, widened to the longest window of the active tracks (each track
        re-filters to its own window at ranking)."""
        if not self._tracks_active():
            return self.s.run.window_hours
        longest = max((t.window_hours for t in self._active_tracks()), default=self.s.run.window_hours)
        return longest if self.options.track else max(self.s.run.window_hours, longest)

    def collect(self) -> dict[str, Any]:
        with self.phase("collect"):
            if not self.options.dry_run:
                actions = self.store.recover()
                self.report.warnings.extend(actions)
                tracker = ScheduleTracker(self.config.path("state_dir"),
                                          warn_minutes=self.s.run.schedule_delay_warning_minutes)
                self.report.schedule = tracker.record(trigger=self.options.trigger, now=self.now,
                                                      cron=self.options.schedule_cron,
                                                      attempt=self.options.run_attempt)
                if self.report.schedule.get("delayed"):
                    self.report.warnings.append(
                        f"Workflow chạy trễ {self.report.schedule.get('delay_minutes')} phút so với lịch.")
                if self.report.schedule.get("missed_slots"):
                    self.report.warnings.append(
                        "Bỏ lỡ lịch chạy: " + ", ".join(self.report.schedule["missed_slots"]))
            ctx = CollectorContext(self.config, self.http, self.now, self.config.path("state_dir"),
                                   dry_run=self.options.dry_run)
            result = run_collection(ctx, self.config.enabled_sources(), category=self.options.category)
            health = result.failure_report()
            if health["network_down"]:
                # Mất mạng không phải "không có chủ đề": phải làm lần chạy thất bại (CI đỏ), không báo skipped/xanh.
                self.report.sources = result.results
                message = (f"Mất kết nối mạng: {health['network']}/{health['attempted']} nguồn lỗi kết nối — không có "
                           "dữ liệu để chọn chủ đề.")
                self.report.errors.append(message)
                self._save_report()
                raise CollectorError(message)
            blocked = self.s.research.blocked_domains
            content = [i for i in result.items if not any(domain_matches(i.canonical_url, d) for d in blocked)]
            dropped = len(result.items) - len(content)
            window = apply_window(content, end=self._window_end(), hours=self._collect_hours(),
                                  observed_sources=result.observed_sources)
            classifier = CategoryClassifier(self.config.categories)
            hints = {s.id: s.categories for s in self.config.sources}
            candidates = []
            for item in window.items:
                classifier.classify(item, hints.get(item.source_id))
                if item.categories:
                    candidates.append(item)
            self.report.sources = result.results
            self.report.candidates = len(candidates)
            self.report.candidates_window = (
                f"{window.hours} giờ qua: {window.start.astimezone(get_tz(self.config.tz)):%d/%m %H:%M} → "
                f"{window.end.astimezone(get_tz(self.config.tz)):%d/%m %H:%M} giờ VN")
            if self._tracks_active():
                self.report.candidates_window += " (mỗi tuyến lọc lại theo cửa sổ riêng: " + ", ".join(
                    f"{t.id} {t.window_hours} giờ" for t in self._active_tracks()) + ")"
            self.report.warnings.extend(window.notes)
            if dropped:
                self.report.warnings.append(f"Bỏ {dropped} mục có URL thuộc domain không dùng làm nguồn (mạng xã hội).")
            failed = [r for r in result.results if r.status in ("failed", "blocked")]
            for res in failed:
                self.report.warnings.append(f"Nguồn {res.source_id}: {res.message}")
            self.state.save("candidates.json", {
                "items": [i.model_dump(mode="json") for i in candidates],
                "pool": [i.model_dump(mode="json") for i in window.items],
                "trends": [t.model_dump(mode="json") for t in result.trends],
                "trends_available": result.trends_available,
                "window": {"label": window.label, "start": isoformat(window.start), "end": isoformat(window.end),
                           "excluded_undated": window.excluded_undated, "excluded_old": window.excluded_old,
                           "excluded_future": window.excluded_future, "date_only": window.date_only},
            })
            self._save_report()
            log.info("Thu thập: %d nguồn OK, %d ứng viên (%s), %d mục cũ hơn cửa sổ, %d mục không có ngày hợp lệ",
                     len([r for r in result.results if r.status in ("ok", "empty")]), len(candidates),
                     self.report.candidates_window, window.excluded_old, window.excluded_undated)
            return {"candidates": len(candidates), "window": window.label}

    # ------------------------------------------------------------------ step 2: rank
    def _detector(self, site: SiteIndex) -> DuplicateDetector:
        detector = DuplicateDetector(self.s.deduplication, semantic=SemanticMatcher(self.s.deduplication.semantic))
        detector.add_history(self.history.records())
        detector.add_site_posts(site.posts)
        for ref in self._recent_references():
            detector.add_recent(ref)
        return detector

    def _recent_references(self) -> list[Reference]:
        refs: list[Reference] = []
        articles_dir = self.config.path("articles_dir")
        if not articles_dir.exists():
            return refs
        oldest = self.target_date.toordinal() - self.s.deduplication.recent_days + 1
        for day_dir in articles_dir.iterdir():
            try:
                day = date.fromisoformat(day_dir.name)
            except ValueError:
                continue
            if day.toordinal() < oldest:
                continue
            for folder in day_dir.iterdir():
                ref = self._folder_reference(folder, day)
                if ref is not None:
                    refs.append(ref)
        return refs

    @staticmethod
    def _folder_reference(folder: Path, day: date) -> Reference | None:
        meta = read_json(folder / "metadata.json")
        if not isinstance(meta, dict):
            return None
        md_path = folder / "article.md"
        try:
            text = markdown_to_plain(md_path.read_text(encoding="utf-8", errors="replace")) if md_path.exists() else ""
        except OSError:
            text = ""
        secondary = meta.get("secondary_keywords") or []
        return Reference(
            ref_id=meta.get("id") or folder.name, scope="recent", title=meta.get("title") or "",
            slug=meta.get("slug") or "", text=f"{meta.get('title') or ''} {text[:4000]}",
            url_keys={url_key(u) for u in (meta.get("source_urls") or []) if isinstance(u, str)},
            signature={str(k) for k in [meta.get("primary_keyword") or "", *secondary] if k},
            content_hash=meta.get("content_hash"), simhash=simhash64(text) if text else None,
            created=day,
        )

    def site_index(self) -> SiteIndex:
        if not hasattr(self, "_site"):
            site = SiteIndex(self.s.site_index, self.config.path("history_dir"))
            self._site = site.refresh(self.http) if not self.options.dry_run else site.load()
        return self._site

    def rank(self) -> dict[str, Any]:
        with self.phase("rank"):
            data = self.state.load("candidates.json") or {}
            items = [CollectedItem.model_validate(i) for i in data.get("items", [])]
            trends = [TrendingQuery.model_validate(t) for t in data.get("trends", [])]
            if self._tracks_active():
                return self._rank_tracks(items, trends, bool(data.get("trends_available")))
            clusters = TopicClusterer(self.s.deduplication.clustering).build_clusters(items)
            # Độ mới tính tới cuối cửa sổ dữ liệu (= thời điểm chạy; chạy lại ngày cũ: cuối ngày đó).
            scorer = TrendScorer(self.config.ranking, self.config.categories, tz_name=self.config.tz,
                                 target_date=self.target_date, now=self._window_end())
            scorer.prepare(items)
            for cluster in clusters:
                cluster.trend = scorer.score(cluster, trends, bool(data.get("trends_available")))
            site = self.site_index()
            detector = self._detector(site)
            selection = select_topics(clusters, self.config.ranking.selection, detector,
                                      max_topics=(MAX_ARTICLES_CAP if self.options.research_only
                                                  else self.max_articles),
                                      category=self.options.category,
                                      reserve_size=self.config.ranking.selection.reserve_size,
                                      # chính sách tải toàn văn của từng nguồn + hệ số ưu tiên danh mục
                                      sources={s.id: s for s in self.config.sources},
                                      categories=self.config.categories)
            self.report.clusters = len(clusters)
            self.report.selected_topics = [self._topic_row(c) for c in selection.selected]
            self.report.rejected_topics = [
                {"title": c.title, "trend_score": c.trend.trend_score, "reason": c.rejection_reason}
                for c in sorted(selection.rejected, key=lambda c: -c.trend.trend_score)[:15]
            ]
            self.state.save("clusters.json", {
                "selected": [c.model_dump(mode="json") for c in selection.selected],
                "reserve": [c.model_dump(mode="json") for c in selection.reserve],
            })
            self._save_report()
            for cluster in selection.selected:
                log.info("Chọn chủ đề: %.1f [%s] %s", cluster.trend.trend_score, cluster.category, cluster.title)
            return {"clusters": len(clusters), "selected": len(selection.selected), "reserve": len(selection.reserve)}

    def _rank_tracks(self, items: list[CollectedItem], trends: list[TrendingQuery],
                     trends_available: bool) -> dict[str, Any]:
        tracks = self.config.tracks
        active = self._active_tracks()
        total = self.max_articles if not self.options.research_only else MAX_ARTICLES_CAP
        written_today = count_written_today(self.config.path("articles_dir"), self.target_date, tracks.default_track)
        written_recent = count_written_recent(self.config.path("articles_dir"), self.target_date, tracks.default_track,
                                              self.s.retention.keep_days - 1)
        plan = plan_slots(tracks, total, written_today, forced=self.options.track, written_recent=written_recent)
        per_track, distinct = build_track_clusters(
            active, items, trends, trends_available,
            clusterer=TopicClusterer(self.s.deduplication.clustering), ranking=self.config.ranking,
            categories=self.config.categories, tz_name=self.config.tz, target_date=self.target_date,
            end=self._window_end())
        detector = self._detector(self.site_index())
        selection = select_for_tracks(plan, tracks, per_track, detector, ranking=self.config.ranking,
                                      category=self.options.category,
                                      sources={s.id: s for s in self.config.sources},
                                      categories=self.config.categories)
        self.report.clusters = distinct
        self.report.track_plan = {**plan.as_dict(), "selection": selection.per_track}
        self.report.selected_topics = [self._topic_row(c) for c in selection.selected]
        self.report.rejected_topics = [
            {"title": c.title, "track": c.track, "trend_score": c.trend.trend_score, "reason": c.rejection_reason}
            for c in sorted(selection.rejected, key=lambda c: -c.trend.trend_score)[:15]
        ]
        self.state.save("clusters.json", {
            "selected": [c.model_dump(mode="json") for c in selection.selected],
            "reserve": [c.model_dump(mode="json") for c in selection.reserve],
            "track_plan": plan.as_dict(),
        })
        self._save_report()
        quotas = ", ".join(f"{k}={v}" for k, v in plan.quotas.items()) or "không có suất"
        log.info("Kế hoạch tuyến nội dung: %s (đã viết hôm nay: %s)", quotas, written_today or "0")
        for cluster in selection.selected:
            log.info("Chọn chủ đề [%s]: %.1f [%s] %s", cluster.track, cluster.trend.trend_score, cluster.category,
                     cluster.title)
        return {"clusters": distinct, "selected": len(selection.selected), "reserve": len(selection.reserve),
                "tracks": plan.quotas}

    def _topic_row(self, cluster: TopicCluster) -> dict[str, Any]:
        row = {
            "cluster_id": cluster.cluster_id, "title": cluster.title, "category": cluster.category,
            "trend_score": cluster.trend.trend_score, "data_completeness": cluster.trend.data_completeness,
            "popularity_method": cluster.trend.popularity_method, "sources": len(cluster.items),
            "domains": cluster.domains, "dedup": cluster.dedup.verdict if cluster.dedup else "new",
        }
        if cluster.track:
            track = self.config.tracks.get(cluster.track)
            row["track"] = cluster.track
            row["track_name"] = track.name_vi if track else cluster.track
        return row

    def _clusters(self) -> tuple[list[TopicCluster], list[TopicCluster]]:
        data = self.state.load("clusters.json") or {}
        selected = [TopicCluster.model_validate(c) for c in data.get("selected", [])]
        reserve = [TopicCluster.model_validate(c) for c in data.get("reserve", [])]
        return selected, reserve

    def _track_plan(self) -> TrackPlan | None:
        data = self.state.load("clusters.json") or {}
        return TrackPlan.from_dict(data.get("track_plan"))

    @staticmethod
    def _next_reserve(pending: list[TopicCluster], written: dict[str, int], plan: TrackPlan | None
                      ) -> TopicCluster | None:
        """Next reserve topic: first one of a track still under its quota (its primary topic failed); otherwise,
        with ``allocation.fallback``, any track that may still write today (in plan order)."""
        if plan is None:
            return pending[0] if pending else None
        for cluster in pending:
            track = cluster.track or ""
            if written.get(track, 0) < plan.quotas.get(track, 0):
                return cluster
        if plan.fallback or plan.forced:
            for cluster in pending:
                track = cluster.track or ""
                if plan.forced or written.get(track, 0) < plan.remaining_today.get(track, 0):
                    return cluster
        return None

    def _queue_order(self, queue: list[TopicCluster], reserve: list[TopicCluster], written: dict[str, int],
                     plan: TrackPlan | None):
        """Selected topics in order, then reserve topics chosen one at a time (``written`` is updated by the
        caller after each article, so the choice follows which tracks are still short)."""
        pending: list[TopicCluster] = []
        for cluster in queue:
            if cluster in reserve:
                pending.append(cluster)
            else:
                yield cluster
        while pending:
            cluster = self._next_reserve(pending, written, plan)
            if cluster is None:
                return
            pending.remove(cluster)
            yield cluster

    # ------------------------------------------------------------------ step 3: research
    def _engine(self) -> ResearchEngine:
        if not hasattr(self, "_engine_obj"):
            data = self.state.load("candidates.json") or {}
            pool = [CollectedItem.model_validate(i) for i in data.get("pool", [])]
            self._engine_obj = ResearchEngine(self.config, self.http, pool=pool)
        return self._engine_obj

    def research_topic(self, cluster: TopicCluster) -> ResearchDossier:
        name = f"research/{cluster.cluster_id}.json"
        cached = self.state.load(name)
        if isinstance(cached, dict) and cached.get("dossier"):
            dossier = ResearchDossier.model_validate(cached["dossier"])
            texts = cached.get("texts", {})
            for src in dossier.sources:
                src.text = texts.get(src.sid, "")
            return dossier
        dossier = self._engine().research(cluster)
        self.state.save(name, {"dossier": dossier.model_dump(mode="json"),
                               "texts": {s.sid: s.text for s in dossier.sources}})
        return dossier

    def research(self) -> dict[str, Any]:
        with self.phase("research"):
            selected, _ = self._clusters()
            done = 0
            for cluster in selected:
                try:
                    dossier = self.research_topic(cluster)
                    done += 1
                    log.info("Nghiên cứu '%s': %d/%d nguồn xác minh", cluster.title,
                             len(dossier.verified_sources()), len(dossier.sources))
                except Exception as exc:  # lỗi một chủ đề không dừng cả lần chạy
                    log.exception("Lỗi nghiên cứu chủ đề %s", cluster.title)
                    self.report.errors.append(f"Nghiên cứu '{cluster.title}': {type(exc).__name__}: {exc}")
            self._save_report()
            return {"researched": done}

    # ------------------------------------------------------------------ step 4: generate
    def _export_research(self, outcome: TopicOutcome) -> Path | None:
        if self.options.dry_run or outcome.dossier is None:
            return None
        cluster = outcome.cluster
        slug = slugify(cluster.title, max_words=8) or cluster.cluster_id
        folder = self.config.path("research_dir") / self.target_date.isoformat() / f"{slug}-{cluster.cluster_id[:6]}"
        payload = dossier_payload(outcome.dossier, cluster)
        payload["outcome"] = {"status": outcome.status, "reason": redact(outcome.reason)}
        if outcome.analysis:
            payload["topic_analysis"] = outcome.analysis.model_dump(mode="json")
        if outcome.strategy:
            payload["editorial_strategy"] = outcome.strategy.model_dump(mode="json")
        atomic_write_text(folder / "research.json", dumps(payload) + "\n")
        return folder

    def generate(self) -> dict[str, Any]:
        with self.phase("generate"):
            selected, reserve = self._clusters()
            if not selected:
                self.report.ai_status = "not_needed"
                self._save_report()
                return {"articles": 0}
            if self.options.dry_run:
                self.report.ai_status = "dry_run"
                for row in self.report.selected_topics:
                    row["outcome"] = "dry_run"
                self._save_report()
                return {"articles": 0}
            router = self.router()
            prompts = PromptLibrary(self.config.path("prompts_dir"))
            site = self.site_index()
            detector = self._detector(site)
            editorial = EditorialPipeline(
                self.config, router, prompts, site_index=site, detector=detector,
                existing_slugs=self.history.slugs(), run_id=self.run_id, target_date=self.target_date,
                stage_mode=self.options.stage_mode,
            )
            self.report.ai_status = "available" if router.available() else "unavailable"
            queue = selected if self.options.research_only else selected + reserve
            pending = PendingTopics(self.config.path("state_dir"))
            written = 0
            try:
                written = self._generate_loop(queue, reserve, editorial, detector, pending)
            finally:
                # Lưu quota/chi phí AI kể cả khi bước bị hủy giữa chừng (lần chạy sau không đếm thiếu).
                self.report.provider_usage = [ProviderUsage.model_validate(u) for u in self.usage.run_usage()]
                self.usage.save()
                self._save_report()
            return {"articles": written}

    def _generate_loop(self, queue: list[TopicCluster], reserve: list[TopicCluster], editorial: EditorialPipeline,
                       detector: DuplicateDetector, pending: PendingTopics) -> int:
        rows = {r["cluster_id"]: r for r in self.report.selected_topics}
        started = self.clock()
        budget_s = self.s.run.generate_budget_minutes * 60
        total_s = self.s.run.total_budget_minutes * 60
        if self.report.started_at is not None:
            # Thời gian đã tiêu ở collect/research của CÙNG job (các bước Actions chung một report); quá trần tổng
            # nghĩa là report của một lần chạy cũ (chạy tay "step generate" sau đó) -> không áp trần.
            spent = (utcnow() - ensure_aware(self.report.started_at)).total_seconds()
            if 0 <= spent <= total_s:
                budget_s = min(budget_s, total_s - spent)
        plan = self._track_plan()
        max_per_category = self.config.ranking.selection.max_per_category
        if plan is not None and plan.forced:
            max_per_category = max(max_per_category, self.max_articles)  # --track: mọi suất thuộc một tuyến
        per_category: dict[str, int] = {}
        per_track: dict[str, int] = {}
        written = 0
        for row in self.report.selected_topics:  # chạy lại bước generate của cùng lần chạy: giữ kết quả đã có
            if row.get("outcome") == "article":
                written += 1
                per_category[row.get("category") or ""] = per_category.get(row.get("category") or "", 0) + 1
                per_track[row.get("track") or ""] = per_track.get(row.get("track") or "", 0) + 1
        for cluster in self._queue_order(queue, reserve, per_track, plan):
            if not self.options.research_only and written >= self.max_articles:
                break
            if self.clock() - started > budget_s:
                self._defer_for_time(cluster, queue, reserve, pending, rows)
                break
            if cluster in reserve and per_category.get(cluster.category or "", 0) >= max_per_category:
                continue  # chủ đề dự phòng không được vượt giới hạn số bài mỗi danh mục
            if rows.get(cluster.cluster_id, {}).get("outcome") == "article":
                continue  # đã viết xong trong lần thử trước của bước này — không tốn thêm request AI
            self._save_report()  # lưu tiến độ sau mỗi chủ đề (phòng khi job bị hủy)
            self.usage.save()
            row = rows.setdefault(cluster.cluster_id, {**self._topic_row(cluster), "reserve": True})
            if row not in self.report.selected_topics:
                self.report.selected_topics.append(row)
            topic_started = self.clock()
            try:
                dossier = self.research_topic(cluster)
                outcome = editorial.process(cluster, dossier, research_only=self.options.research_only,
                                            topics_left=max(1, self.max_articles - written))
            except Exception as exc:
                log.exception("Lỗi xử lý chủ đề %s", cluster.title)
                self.report.errors.append(f"Chủ đề '{cluster.title}': {type(exc).__name__}: {exc}")
                row["outcome"] = "failed"
                continue
            finally:
                row["elapsed_s"] = round(self.clock() - topic_started, 1)  # đo thời gian xử lý từng chủ đề
            row["outcome"] = outcome.status
            row["reason"] = outcome.reason
            row["ai_requests"] = outcome.stage_log.requests()
            if outcome.status == "article" and outcome.article is not None:
                article = outcome.article
                try:
                    path = self.store.write(article, self.target_date, cluster=cluster)
                except Exception as exc:
                    log.exception("Không ghi được bài viết %s", article.metadata.slug)
                    self.report.errors.append(f"Ghi bài '{article.metadata.title}': {exc}")
                    # Không để dòng báo cáo ghi "article" cho bài không có trên đĩa (chạy lại generate sẽ bỏ qua
                    # chủ đề vì tưởng đã viết xong); giữ lại nghiên cứu như các chủ đề lỗi khác.
                    row["outcome"] = "failed"
                    row["reason"] = f"Không ghi được bài viết: {type(exc).__name__}"
                    self._export_research(outcome)
                    continue
                written += 1
                per_category[cluster.category or ""] = per_category.get(cluster.category or "", 0) + 1
                per_track[cluster.track or ""] = per_track.get(cluster.track or "", 0) + 1
                if article.quality.ai_review is None:
                    self.report.warnings.append(
                        f"Bài '{article.metadata.title}' chưa được AI Quality Reviewer chấm (lỗi/hết quota giữa chừng) "
                        "— trạng thái needs_review, cần biên tập viên đánh giá.")
                ref = self._folder_reference(path, self.target_date)
                if ref is not None:  # bài sau trong cùng lần chạy được so trùng với bài vừa viết
                    detector.add_recent(ref)
                meta = article.metadata
                self.report.articles.append({
                    "id": meta.id, "title": meta.title, "slug": meta.slug, "status": meta.status,
                    "quality_score": meta.quality_score, "word_count": meta.word_count,
                    "meta_description_length": meta.meta_description_length, "ai_provider": meta.ai_provider,
                    "ai_model": meta.ai_model, "path": path.as_posix(), "category": meta.category,
                    "track": meta.track, "track_name": meta.track_name,
                    "failure_reasons": article.quality.failure_reasons[:6],
                })
                pending.remove({cluster.cluster_id})
                continue
            self._export_research(outcome)
            self.report.researched_topics.append({"title": cluster.title, "status": outcome.status,
                                                  "reason": redact(outcome.reason)[:300]})
            if outcome.status == "failed":
                # Lỗi AI/xử lý của riêng chủ đề này: ghi vào báo cáo để trạng thái lần chạy phản ánh đúng.
                self.report.errors.append(f"Chủ đề '{cluster.title}': {outcome.reason}")
            elif outcome.status == "researched":
                self.history.append(self._research_record(cluster, "researched"))
            elif outcome.status == "skipped":
                self.history.append(self._research_record(cluster, "rejected"))
            elif outcome.status == "pending_ai":
                pending.add({"cluster_id": cluster.cluster_id, "title": cluster.title,
                             "category": cluster.category, "reason": redact(outcome.reason)[:300]})
                self.report.ai_status = "exhausted_or_unconfigured"
                if not self.options.research_only:
                    self.report.warnings.append(
                        "Không còn AI provider khả dụng — đã lưu trạng thái nghiên cứu, bỏ qua bước viết bài "
                        "(không phát sinh chi phí, không tạo nội dung giả).")
                    self._save_remaining_research(cluster, queue, reserve, pending, rows)
                    break
        return written

    def _save_remaining_research(self, cluster: TopicCluster, queue: list[TopicCluster],
                                 reserve: list[TopicCluster], pending: PendingTopics,
                                 rows: dict[str, dict[str, Any]]) -> None:
        """No AI left: keep the research of the remaining selected topics, then stop."""
        for rest in queue[queue.index(cluster) + 1:]:
            if rest in reserve:
                continue
            try:
                dossier_rest = self.research_topic(rest)
            except Exception as exc:
                log.warning("Không lưu được nghiên cứu cho '%s': %s", rest.title, exc)
                continue
            rest_outcome = TopicOutcome(cluster=rest, status="pending_ai", dossier=dossier_rest,
                                        reason="Không có AI provider khả dụng")
            self._export_research(rest_outcome)
            pending.add({"cluster_id": rest.cluster_id, "title": rest.title,
                         "category": rest.category, "reason": rest_outcome.reason})
            rows.setdefault(rest.cluster_id, self._topic_row(rest))["outcome"] = "pending_ai"

    def _defer_for_time(self, cluster: TopicCluster, queue: list[TopicCluster], reserve: list[TopicCluster],
                        pending: PendingTopics, rows: dict[str, dict[str, Any]]) -> None:
        """Time budget exhausted: keep the remaining selected topics for the next run instead of
        risking a GitHub Actions timeout in the middle of writing."""
        minutes = self.s.run.generate_budget_minutes
        deferred = [c for c in queue[queue.index(cluster):] if c not in reserve]
        for rest in deferred:
            pending.add({"cluster_id": rest.cluster_id, "title": rest.title, "category": rest.category,
                         "reason": f"Hết ngân sách thời gian {minutes:g} phút của lần chạy"})
            rows.setdefault(rest.cluster_id, self._topic_row(rest))["outcome"] = "deferred_time_budget"
        if deferred:
            self.report.warnings.append(
                f"Bước viết bài đã chạy quá {minutes:g} phút — hoãn {len(deferred)} chủ đề sang lần chạy sau "
                "(đã lưu vào data/state/pending-topics.json).")

    def _research_record(self, cluster: TopicCluster, status: str) -> HistoryRecord:
        return HistoryRecord(
            article_id=f"topic-{cluster.cluster_id}",
            normalized_title=normalize_title(cluster.title),
            slug=slugify(cluster.title, max_words=8),
            canonical_source_urls=sorted({url_key(u) for u in cluster.source_urls()}),
            topic_signature=cluster.topic_signature,
            event_fingerprint=cluster.event_fingerprint,
            created_date=self.target_date.isoformat(),
            created_at=utcnow(),
            category=cluster.category,
            status=status,  # type: ignore[arg-type]
        )

    # ------------------------------------------------------------------ step 5: finalize
    def finalize(self, *, error: BaseException | None = None) -> RunReport:
        with self.phase("finalize"):
            saved = self.state.load("retention.json")  # bước 12 trên Actions đã chạy retention cho lần chạy này
            if isinstance(saved, dict):
                self.report.retention = saved
            else:
                try:
                    retention = RetentionManager(self.config).run(dry_run=self.options.dry_run,
                                                                  protect=self.target_date)
                    self.report.retention = retention.summary()
                except Exception as exc:  # retention phải chạy kể cả khi bước khác lỗi
                    log.exception("Retention lỗi")
                    self.report.errors.append(f"Retention: {exc}")
            if error is not None:
                self.report.errors.append(f"{type(error).__name__}: {error}")
            self.report.finished_at = utcnow()
            self._set_status(error)
            self._save_report()
            if not self.options.dry_run:
                self._write_run_report()
                try:
                    index = write_index(self.config)
                    write_dashboard(self.config, index)
                except Exception as exc:
                    log.exception("Không cập nhật được index/dashboard")
                    self.report.errors.append(f"Index/dashboard: {redact(str(exc))[:400]}")
                    self._set_status(error)  # trạng thái phải phản ánh cả lỗi cập nhật index/dashboard
                    self._save_report()
                    self._write_run_report()
                last_run = {"run_id": self.run_id, "status": self.report.status,
                            "finished_at": isoformat(self.report.finished_at)}
                atomic_write_json(self.config.path("state_dir") / "last-run.json", last_run)
            return self.report

    def _set_status(self, error: BaseException | None) -> None:
        produced = len(self.report.articles)
        if self.report.errors and not produced:
            self.report.status = "failed" if error is not None else "partial"
        elif self.report.errors:
            self.report.status = "partial"
        elif not self.report.selected_topics:
            self.report.status = "skipped"
        else:
            self.report.status = "success"
        self.report.errors = [redact(e)[:400] for e in self.report.errors]
        self.report.warnings = [redact(w)[:400] for w in dict.fromkeys(self.report.warnings)]

    def _write_run_report(self) -> None:
        report_dir = self.config.path("reports_dir") / self.target_date.isoformat()
        # Toàn bộ báo cáo (lý do chủ đề, thông điệp nguồn, last_error của provider…) đi qua redact trước khi commit;
        # trước đây chỉ errors/warnings được lọc.
        data = _redacted(self.report.model_dump(mode="json"))
        atomic_write_json(report_dir / f"run-{self.run_id}.json", data)
        atomic_write_text(report_dir / f"run-{self.run_id}.md", run_summary_markdown(data))

    # ------------------------------------------------------------------ all steps
    def run_all(self) -> RunReport:
        error: BaseException | None = None
        with self.lock():
            try:
                self.collect()
                self.rank()
                self.research()
                self.generate()
            except Exception as exc:
                log.exception("Lần chạy gặp lỗi")
                error = exc
            except BaseException as exc:  # Ctrl-C/SystemExit: báo cáo không được ghi "success" cho lần chạy bị cắt
                error = exc
                raise
            finally:
                report = self.finalize(error=error)
        self.http.close()
        return report

    def summary_markdown(self) -> str:
        return run_summary_markdown(self.report.model_dump(mode="json"))
