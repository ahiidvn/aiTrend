"""Configuration schemas (Pydantic) and loader for config/*.yaml + environment overrides."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from src.core.errors import ConfigError

ROOT_DIR = Path(__file__).resolve().parents[2]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --------------------------------------------------------------------------- settings.yaml
class ProjectSettings(Strict):
    name: str
    author: str
    website: str
    website_domain: str
    slogan: str
    mission: str
    language: str = "vi"
    timezone: str = "Asia/Ho_Chi_Minh"


# Trần cứng số bài mỗi lần chạy (settings, ENV MAX_ARTICLES_PER_RUN, --max-articles, ranking, tracks).
MAX_ARTICLES_CAP = 6


class RunSettings(Strict):
    max_articles_per_run: int = Field(MAX_ARTICLES_CAP, ge=0, le=MAX_ARTICLES_CAP)
    # Chỉ nhận bài xuất bản trong N giờ trước thời điểm chạy (không phụ thuộc lịch cron).
    window_hours: int = Field(24, ge=1, le=72)
    max_items_per_source: int = Field(30, ge=1, le=200)
    lock_stale_minutes: int = Field(120, ge=5)
    # Không bắt đầu chủ đề mới khi bước viết đã chạy quá ngưỡng này (giữ job trong timeout của GitHub Actions).
    generate_budget_minutes: float = Field(90, ge=1)
    # Trần tổng của cả lần chạy (từ lúc collect bắt đầu) — xem config/settings.yaml.
    total_budget_minutes: float = Field(120, ge=5)
    schedule_delay_warning_minutes: int = 30


class HttpSettings(Strict):
    user_agent: str
    timeout_seconds: float = 20
    connect_timeout_seconds: float = 10
    max_retries: int = Field(3, ge=0, le=10)
    backoff_base_seconds: float = 1.5
    backoff_max_seconds: float = 30
    default_min_interval_seconds: float = 1.0
    respect_robots_txt: bool = True
    robots_cache_hours: float = 24
    cache_ttl_minutes: float = 50
    cache_max_age_hours: float = 48
    max_response_bytes: int = 6_000_000
    block_private_networks: bool = True


class AISettings(Strict):
    max_retries: int = Field(3, ge=0, le=10)
    stage_mode: Literal["full", "economy", "auto"] = "auto"
    max_revisions: int = Field(2, ge=0, le=2)
    tokens_per_word_vi: float = 1.8
    chars_per_token: float = 3.2
    request_timeout_seconds: float = 180


class ResearchSettings(Strict):
    min_sources: int = 3
    min_sources_to_write: int = 2
    max_sources: int = 8
    max_chars_per_source: int = 7000
    # Writer/Critical Reviewer nhận trích đoạn nguồn thật (không chỉ dữ kiện đã tóm tắt) để viết có chiều sâu
    # và để phát hiện bài dịch/viết lại; tự thu nhỏ khi provider có ngữ cảnh nhỏ.
    writer_chars_per_source: int = Field(2500, ge=300, le=7000)
    review_chars_per_source: int = Field(1500, ge=300, le=7000)
    code_samples_max_chars: int = Field(12000, ge=0, le=40000)  # code/prompt mẫu nguyên văn cho AI
    excerpt_chars: int = 400
    max_outbound_links_per_source: int = 25
    use_hn_search: bool = True
    # Tìm bài của các báo khác về cùng sự kiện (Bing News RSS, miễn phí, không cần key) — chủ đề chỉ có một bài
    # trong nguồn thu thập vẫn đạt được >= 2 nguồn độc lập khi chưa cấu hình web search.
    use_news_search: bool = True
    use_github_search: bool = True
    use_wikipedia: bool = True
    wikipedia_languages: list[str] = ["en", "vi"]
    web_search_provider: Literal["none", "brave", "searxng"] = "none"
    preferred_source_domains: list[str] = []
    blocked_domains: list[str] = []


class AIDisclosure(Strict):
    enabled: bool = True
    text: str = ""


class EditorialSettings(Strict):
    word_count_min: int = 1800
    word_count_max: int = 3000
    meta_description_min: int = 140
    meta_description_max: int = 149
    title_preferred_min: int = 45
    title_preferred_max: int = 65
    quality_threshold: int = Field(85, ge=0, le=100)
    reject_below: int = Field(60, ge=0, le=100)
    max_list_ratio: float = 0.30
    max_single_sentence_paragraph_ratio: float = 0.35
    verbatim_ngram_size: int = 8
    max_verbatim_overlap_ratio: float = 0.06
    max_quote_words: int = 60
    min_analysis_ratio: float = Field(0.35, ge=0, le=1)
    max_source_dominance: float = Field(0.6, ge=0, le=1)
    samples_max_chars: int = 6000
    default_status: Literal["draft", "needs_review"] = "draft"
    ai_disclosure: AIDisclosure = AIDisclosure()


class SemanticSettings(Strict):
    enabled: bool = False
    model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    threshold: float = 0.86


class ClusteringSettings(Strict):
    title_fuzzy_threshold: float = 84
    cosine_threshold: float = 0.48
    min_shared_entities: int = 2
    max_hours_apart: float = 72


class DedupSettings(Strict):
    recent_days: int = 3
    title_fuzzy_threshold: float = 88
    cosine_duplicate_threshold: float = 0.62
    cosine_related_threshold: float = 0.40
    simhash_max_distance: int = 6
    entity_overlap_threshold: float = 0.6
    update_min_days: float = 1
    update_min_new_terms_ratio: float = 0.45
    # Cùng chủ đề hẹp (tên sản phẩm/công nghệ ngách) với bài đã viết trong N ngày -> chỉ viết khi là "update" thật
    narrow_repeat_days: int = Field(5, ge=0)
    # Chủ đề bị Topic Analyst loại ("chưa có diễn biến mới", "thiếu chất liệu") chỉ chặn trong N ngày; sau đó tin xuất
    # hiện lại được Topic Analyst xét lại. Bài ĐÃ VIẾT (kể cả bị gate loại) vẫn chặn vĩnh viễn. 0 = không hết hạn.
    rejected_expiry_days: int = Field(14, ge=0)
    semantic: SemanticSettings = SemanticSettings()
    clustering: ClusteringSettings = ClusteringSettings()


class RetentionSettings(Strict):
    keep_days: int = Field(3, ge=1)
    staging_max_age_minutes: int = 60


class SiteIndexSettings(Strict):
    feed_url: str
    sitemap_url: str
    refresh_hours: float = 12
    max_posts: int = 500
    internal_link_min_similarity: float = 0.08
    max_internal_links: int = 3


class PathSettings(Strict):
    output_dir: str = "output"
    articles_dir: str = "output/articles"
    research_dir: str = "output/research"
    reports_dir: str = "output/reports"
    staging_dir: str = "output/.staging"
    index_file: str = "output/index.json"
    dashboard_file: str = "output/dashboard.html"
    dashboard_md_file: str = "output/README.md"  # GitHub tự hiển thị khi mở thư mục output/
    data_dir: str = "data"
    history_dir: str = "data/history"
    cache_dir: str = "data/cache"
    state_dir: str = "data/state"
    prompts_dir: str = "prompts"
    samples_dir: str = "editorial-samples"


class Settings(Strict):
    project: ProjectSettings
    run: RunSettings = RunSettings()
    http: HttpSettings
    ai: AISettings = AISettings()
    research: ResearchSettings = ResearchSettings()
    editorial: EditorialSettings = EditorialSettings()
    deduplication: DedupSettings = DedupSettings()
    retention: RetentionSettings = RetentionSettings()
    site_index: SiteIndexSettings
    paths: PathSettings = PathSettings()


# --------------------------------------------------------------------------- sources.yaml
class RateLimit(Strict):
    requests_per_minute: float = Field(20, gt=0)


class SourceVerification(Strict):
    status: Literal["verified", "unverified", "failed"] = "unverified"
    checked_at: str | None = None
    note: str | None = None


SourceMethod = Literal["api", "rss", "jsonld", "sitemap", "html"]
CollectorName = Literal[
    "rss", "hn_algolia", "devto", "github_search", "reddit", "producthunt_api",
    "google_trends", "sitemap", "jsonld_listing", "html_listing",
]
METHOD_PRIORITY = {"api": 1, "rss": 2, "jsonld": 3, "sitemap": 4, "html": 5}


class SourceConfig(Strict):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    name: str
    domain: str
    url: str
    homepage: str | None = None
    method: SourceMethod
    collector: CollectorName
    role: Literal["content", "signal"] = "content"
    categories: list[str] = []
    language: Literal["en", "vi"] = "en"
    trust_score: float = Field(0.7, ge=0, le=1)
    priority: int = Field(5, ge=1, le=10)
    rate_limit: RateLimit = RateLimit()
    enabled: bool = True
    fetch_full_text: bool = True
    paywall: bool = False
    license: str | None = None
    terms_url: str | None = None
    requires_env: list[str] = []
    options: dict[str, Any] = {}
    verification: SourceVerification = SourceVerification()

    def missing_env(self, env: Mapping[str, str]) -> list[str]:
        return [name for name in self.requires_env if not env.get(name)]


# --------------------------------------------------------------------------- categories.yaml
class KeywordGroup(Strict):
    weight: float = Field(gt=0)
    terms: list[str]


class CategoryConfig(Strict):
    id: str
    name: str
    name_vi: str
    priority: float = Field(1.0, ge=0.1, le=2.0)
    practical_weight: float = Field(0.6, ge=0, le=1)
    blogger_labels: list[str] = []
    keywords: list[KeywordGroup]
    negative: list[str] = []


class CategoryMatching(Strict):
    title_weight: float = 2.0
    tag_weight: float = 1.5
    summary_weight: float = 1.0
    source_hint_bonus: float = 1.5
    min_score: float = 2.5
    max_score_for_relevance: float = 14


class CategoriesFile(Strict):
    matching: CategoryMatching = CategoryMatching()
    categories: list[CategoryConfig]

    def by_id(self) -> dict[str, CategoryConfig]:
        return {c.id: c for c in self.categories}


# --------------------------------------------------------------------------- ranking.yaml
SIGNALS = (
    "popularity", "freshness", "topic_relevance", "source_authority",
    "cross_source_coverage", "practical_value", "search_demand",
)


class FreshnessConfig(Strict):
    half_life_hours: float = 18
    undated_score: float | None = None


class PlatformMetric(Strict):
    primary: Literal["reactions", "comments", "stars", "views", "shares"]
    secondary: Literal["reactions", "comments", "forks", "shares"] | None = None
    secondary_weight: float = 0.5
    reference: float = Field(100, gt=0)
    weight: float = Field(1.0, ge=0, le=1)  # hệ số độ phủ (reach) của nền tảng


class PopularityConfig(Strict):
    min_cohort: int = 5
    platforms: dict[str, PlatformMetric]
    prefer_verified_views: bool = True
    trending_position_weight: float = Field(0.35, ge=0, le=1)


class CoverageConfig(Strict):
    saturation_domains: int = 4


class PracticalValueConfig(Strict):
    base_from_category: float = 0.6
    keyword_bonus: float = 0.12
    max_bonus: float = 0.4
    keywords: list[str] = []


class SearchDemandConfig(Strict):
    min_token_overlap: float = 0.6
    traffic_reference: float = 1_000_000


class SelectionConfig(Strict):
    max_topics: int = Field(MAX_ARTICLES_CAP, ge=0, le=MAX_ARTICLES_CAP)
    min_trend_score: float = 38
    min_data_completeness: float = 0.45
    min_topic_relevance: float = 0.15
    max_per_category: int = 2
    candidate_pool: int = 10
    # Chủ đề dự phòng (chỉ được nghiên cứu khi chủ đề trước bị loại/thiếu nguồn — không tốn quota AI nếu không dùng).
    reserve_size: int = Field(7, ge=0, le=12)


class RankingConfig(Strict):
    weights: dict[str, float]
    freshness: FreshnessConfig = FreshnessConfig()
    popularity: PopularityConfig
    coverage: CoverageConfig = CoverageConfig()
    practical_value: PracticalValueConfig = PracticalValueConfig()
    search_demand: SearchDemandConfig = SearchDemandConfig()
    selection: SelectionConfig = SelectionConfig()

    @field_validator("weights")
    @classmethod
    def _check_weights(cls, value: dict[str, float]) -> dict[str, float]:
        unknown = set(value) - set(SIGNALS)
        if unknown:
            raise ValueError(f"unknown ranking signals: {sorted(unknown)}")
        if any(w < 0 for w in value.values()):
            raise ValueError("weights must be >= 0")
        total = sum(value.values())
        if total <= 0:
            raise ValueError("weights must sum to a positive number")
        # Chuẩn hóa để tổng luôn bằng 1 (cho phép người dùng nhập tỉ lệ bất kỳ)
        return {k: value.get(k, 0.0) / total for k in SIGNALS}


# --------------------------------------------------------------------------- tracks.yaml
CONTENT_TYPES = ("analysis", "tutorial", "prompt_guide", "news_analysis", "review", "opinion", "explainer")


class TrackConfig(Strict):
    """Một tuyến nội dung (Tin mới trong ngày, Thủ thuật Blogger, Prompt AI, Lập trình, Góc nhìn aHí…)."""

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]*$")
    name_vi: str
    description: str = ""
    enabled: bool = True
    categories: list[str] = []
    window_hours: int = Field(24, ge=1, le=336)
    evergreen: bool = False
    content_types: list[str] = []
    max_per_run: int = Field(1, ge=0, le=MAX_ARTICLES_CAP)
    max_per_day: int = Field(3, ge=0, le=20)
    reserve_size: int = Field(2, ge=0, le=12)
    min_trend_score: float | None = None
    freshness_half_life_hours: float | None = Field(None, gt=0)
    min_publishers: int = Field(1, ge=1, le=10)
    blogger_labels: list[str] = []
    brief: str = ""
    checklist: list[str] = []

    @field_validator("content_types")
    @classmethod
    def _types(cls, value: list[str]) -> list[str]:
        unknown = [v for v in value if v not in CONTENT_TYPES]
        if unknown:
            raise ValueError(f"content_types không hợp lệ: {unknown} (cho phép: {list(CONTENT_TYPES)})")
        return value

    def matches_category(self, category: str | None) -> bool:
        return not self.categories or category in self.categories

    def prompt_context(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name_vi,
            "description": self.description,
            "evergreen": self.evergreen,
            "window_hours": self.window_hours,
            "content_types": list(self.content_types),
            "brief": self.brief.strip(),
            "checklist": list(self.checklist),
            "min_publishers": self.min_publishers,
        }


class TrackAllocation(Strict):
    # Suất cố định mỗi lần chạy, ví dụ {daily-news: 1}; phần còn lại xoay vòng giữa các tuyến khác.
    reserved: dict[str, int] = {}
    rotate: bool = True
    # Tuyến không có chủ đề đạt chuẩn nhường suất cho tuyến khác (không bao giờ hạ chuẩn chọn/xuất bản).
    fallback: bool = True


class TracksFile(Strict):
    enabled: bool = False
    default_track: str = "daily-news"
    allocation: TrackAllocation = TrackAllocation()
    tracks: list[TrackConfig] = []

    @model_validator(mode="after")
    def _check(self) -> TracksFile:
        ids = [t.id for t in self.tracks]
        if len(ids) != len(set(ids)):
            raise ValueError("trùng track id")
        if self.enabled:
            known = set(ids)
            if self.default_track not in known:
                raise ValueError(f"default_track '{self.default_track}' không có trong danh sách tuyến")
            unknown = set(self.allocation.reserved) - known
            if unknown:
                raise ValueError(f"allocation.reserved có tuyến không tồn tại: {sorted(unknown)}")
            if any(v < 0 for v in self.allocation.reserved.values()):
                raise ValueError("allocation.reserved phải >= 0")
        return self

    @property
    def active(self) -> bool:
        return self.enabled and any(t.enabled for t in self.tracks)

    def enabled_tracks(self) -> list[TrackConfig]:
        return [t for t in self.tracks if t.enabled] if self.enabled else []

    def get(self, track_id: str | None) -> TrackConfig | None:
        for track in self.tracks:
            if track.id == track_id:
                return track
        return None

    def max_window_hours(self) -> int:
        return max((t.window_hours for t in self.enabled_tracks()), default=0)


# --------------------------------------------------------------------------- providers.yaml
class ProviderLimits(Strict):
    rpm: int | None = None
    rpd: int | None = None
    tpm: int | None = None
    tpd: int | None = None
    max_input_tokens: int | None = None
    max_output_tokens: int | None = None


# Chỉ Gemini API free tier (project Google Cloud KHÔNG bật billing) — không có provider trả phí hay dịch vụ AI khác.
CostModel = Literal["free_tier"]


class ProviderConfig(Strict):
    id: str
    name: str
    protocol: Literal["gemini"]
    enabled: bool = True
    priority: int = 50
    cost_model: CostModel
    api_key_env: str | None = None
    api_key_env_fallbacks: list[str] = []
    base_url: str | None = None
    base_url_env: str | None = None
    model: str = "auto"
    model_env: str | None = None
    model_preferences: list[str] = []
    discover_models: bool = True
    context_window: int = 32768
    max_output_tokens: int = 8192
    temperature: float | None = 0.6
    supports_json_mode: bool = False
    timeout_seconds: float = 180
    limits: ProviderLimits = ProviderLimits()
    # Hạn mức riêng từng model (Gemini tính RPM/TPM/RPD theo model trong mỗi project): khóa = tên model chính xác
    # hoặc "re:<regex>" (giống model_preferences; tên chính xác được ưu tiên, sau đó regex theo thứ tự khai báo).
    # rpd: 0 = model không có hạn mức free tier -> không bao giờ gọi.
    model_limits: dict[str, ProviderLimits] = {}
    quota_reset_timezone: str = "UTC"
    options: dict[str, Any] = {}
    billing_note: str | None = None
    docs_url: str | None = None

    @model_validator(mode="after")
    def _check_url(self) -> ProviderConfig:
        if not self.base_url and not self.base_url_env:
            raise ValueError(f"provider {self.id}: base_url or base_url_env required")
        for key in self.model_limits:
            if key.startswith("re:"):
                try:
                    re.compile(key[3:])
                except re.error as exc:
                    raise ValueError(f"provider {self.id}: model_limits '{key}' không phải regex hợp lệ ({exc})") \
                        from exc
        return self

    def limits_for_model(self, model: str | None) -> ProviderLimits | None:
        """Per-model limits of ``model`` (exact key first, then the first matching ``re:`` key) or None."""
        if not model or not self.model_limits:
            return None
        if model in self.model_limits:
            return self.model_limits[model]
        for key, limits in self.model_limits.items():
            if key.startswith("re:") and re.search(key[3:], model):
                return limits
        return None


class RoutingConfig(Strict):
    circuit_breaker_failures: int = 3
    rpm_wait_max_seconds: float = 65
    # Provider tính quota theo model (Gemini): model quá tải (503/timeout kéo dài) được tạm tránh trong N giây
    # và request chuyển sang model dự phòng của cùng provider thay vì thất bại.
    overload_cooldown_seconds: float = 600
    overload_retries_with_fallback: int = 1


class ProvidersFile(Strict):
    routing: RoutingConfig = RoutingConfig()
    providers: list[ProviderConfig]


# --------------------------------------------------------------------------- blogger.yaml
class BloggerTemplate(Strict):
    source: str | None = None
    xml_path: str | None = None
    verified_classes: list[str] = []


class BloggerHtml(Strict):
    strip_h1: bool = True
    allowed_heading_levels: list[int] = [2, 3, 4]
    external_link_rel: str = "noopener"
    external_link_target: str | None = "_blank"
    citation_style: Literal["end_only", "numeric", "publisher"] = "end_only"
    references_heading: str = "Nguồn tham khảo"
    include_references_in_html: bool = True
    include_ai_disclosure_in_html: bool = True


class BloggerCodeBlocks(Strict):
    class_on: Literal["pre", "code"] = "pre"
    wrap_in_code: bool = True
    languages: dict[str, str] = {}
    prompt_languages: list[str] = ["prompt"]
    prompt_class: str | None = "prompt"
    text_languages: list[str] = ["text"]
    text_class: str | None = "text"
    unknown_language_class: str | None = None


class BloggerCallouts(Strict):
    enabled: bool = True
    element: Literal["div", "aside"] = "div"
    mapping: dict[str, str] = {}


class BloggerTables(Strict):
    wrapper_class: str | None = None


class BloggerInternalLinks(Strict):
    insert: bool = False


class BloggerConfig(Strict):
    template: BloggerTemplate = BloggerTemplate()
    html: BloggerHtml = BloggerHtml()
    code_blocks: BloggerCodeBlocks = BloggerCodeBlocks()
    callouts: BloggerCallouts = BloggerCallouts()
    tables: BloggerTables = BloggerTables()
    internal_links_block: BloggerInternalLinks = BloggerInternalLinks()

    def used_classes(self) -> set[str]:
        classes: set[str] = set()
        classes.update(self.code_blocks.languages.values())
        for value in (self.code_blocks.prompt_class, self.code_blocks.text_class,
                      self.code_blocks.unknown_language_class, self.tables.wrapper_class):
            if value:
                classes.add(value)
        for value in self.callouts.mapping.values():
            classes.update(value.split())
        return classes


# --------------------------------------------------------------------------- app config
_TRUE = {"1", "true", "yes", "on", "y"}
_FALSE = {"0", "false", "no", "off", "n"}


def _env_bool(env: Mapping[str, str], name: str) -> bool | None:
    raw = (env.get(name) or "").strip().lower()
    if raw in _TRUE:
        return True
    if raw in _FALSE:
        return False
    return None


def _env_number(env: Mapping[str, str], name: str, cast=float):
    raw = (env.get(name) or "").strip()
    if not raw:
        return None
    try:
        return cast(raw)
    except ValueError as exc:
        raise ConfigError(f"Biến môi trường {name}={raw!r} không hợp lệ") from exc


class AppConfig:
    """Fully validated configuration with environment overrides applied."""

    def __init__(
        self,
        root: Path,
        settings: Settings,
        sources: list[SourceConfig],
        categories: CategoriesFile,
        ranking: RankingConfig,
        providers: ProvidersFile,
        blogger: BloggerConfig,
        env: Mapping[str, str],
        warnings: list[str],
        tracks: TracksFile | None = None,
    ):
        self.root = root
        self.settings = settings
        self.sources = sources
        self.categories = categories
        self.ranking = ranking
        self.providers = providers
        self.blogger = blogger
        self.env = env
        self.warnings = warnings
        self.tracks = tracks or TracksFile()

    def path(self, attribute: str) -> Path:
        return (self.root / getattr(self.settings.paths, attribute)).resolve()

    @property
    def tz(self) -> str:
        return self.settings.project.timezone

    def secret(self, name: str | None) -> str | None:
        if not name:
            return None
        value = self.env.get(name)
        return value.strip() if value and value.strip() else None

    def enabled_sources(self) -> list[SourceConfig]:
        return [s for s in self.sources if s.enabled]

    def summary(self) -> dict[str, Any]:
        ai = self.settings.ai
        return {
            "root": str(self.root),
            "sources_total": len(self.sources),
            "sources_enabled": len(self.enabled_sources()),
            "categories": [c.id for c in self.categories.categories],
            "providers": [p.id for p in self.providers.providers if p.enabled],
            "max_articles_per_run": self.settings.run.max_articles_per_run,
            "max_retries": ai.max_retries,
            "stage_mode": ai.stage_mode,
            "tracks": [t.id for t in self.tracks.enabled_tracks()],
            "warnings": self.warnings,
        }


def _load_yaml(path: Path) -> Any:
    try:
        with open(path, encoding="utf-8") as handle:
            return yaml.safe_load(handle) or {}
    except FileNotFoundError as exc:
        raise ConfigError(f"Thiếu tệp cấu hình: {path}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"YAML không hợp lệ trong {path}: {exc}") from exc


def _validate(model: type[BaseModel], data: Any, filename: str) -> Any:
    try:
        return model.model_validate(data)
    except ValidationError as exc:
        raise ConfigError(f"Cấu hình không hợp lệ ({filename}):\n{exc}") from exc


def load_config(root: Path | None = None, env: Mapping[str, str] | None = None) -> AppConfig:
    root = Path(root or ROOT_DIR).resolve()
    env = dict(os.environ if env is None else env)
    cfg_dir = root / "config"
    warnings: list[str] = []

    raw_settings = _load_yaml(cfg_dir / "settings.yaml")
    settings: Settings = _validate(Settings, raw_settings, "settings.yaml")

    # ---- environment overrides (đặc tả §7)
    ai = settings.ai
    if (value := _env_number(env, "MAX_RETRIES", int)) is not None:
        ai.max_retries = max(0, min(10, value))
        settings.http.max_retries = ai.max_retries
    if (value := _env_number(env, "MAX_ARTICLES_PER_RUN", int)) is not None:
        if value > MAX_ARTICLES_CAP:
            warnings.append(f"MAX_ARTICLES_PER_RUN > {MAX_ARTICLES_CAP} bị giới hạn về {MAX_ARTICLES_CAP} theo đặc tả.")
        settings.run.max_articles_per_run = max(0, min(MAX_ARTICLES_CAP, value))
    if (value := _env_bool(env, "AHI_SEMANTIC_DEDUP")) is not None:
        settings.deduplication.semantic.enabled = value

    # ---- sources
    raw_sources = _load_yaml(cfg_dir / "sources.yaml")
    defaults = raw_sources.get("defaults") or {}
    merged = []
    for entry in raw_sources.get("sources") or []:
        item = {**defaults, **entry}
        if isinstance(defaults.get("rate_limit"), dict) and isinstance(entry.get("rate_limit"), dict):
            item["rate_limit"] = {**defaults["rate_limit"], **entry["rate_limit"]}
        merged.append(item)
    sources = [_validate(SourceConfig, item, f"sources.yaml#{item.get('id')}") for item in merged]
    ids = [s.id for s in sources]
    if len(ids) != len(set(ids)):
        raise ConfigError("sources.yaml: trùng source id")

    categories: CategoriesFile = _validate(CategoriesFile, _load_yaml(cfg_dir / "categories.yaml"),
                                           "categories.yaml")
    category_ids = set(categories.by_id())
    for source in sources:
        unknown = set(source.categories) - category_ids
        if unknown:
            raise ConfigError(f"sources.yaml#{source.id}: danh mục không tồn tại {sorted(unknown)}")

    ranking: RankingConfig = _validate(RankingConfig, _load_yaml(cfg_dir / "ranking.yaml"), "ranking.yaml")
    providers: ProvidersFile = _validate(ProvidersFile, _load_yaml(cfg_dir / "providers.yaml"),
                                         "providers.yaml")
    pids = [p.id for p in providers.providers]
    if len(pids) != len(set(pids)):
        raise ConfigError("providers.yaml: trùng provider id")
    blogger: BloggerConfig = _validate(BloggerConfig, _load_yaml(cfg_dir / "blogger.yaml"), "blogger.yaml")
    verified = set(blogger.template.verified_classes)
    if verified:
        missing = blogger.used_classes() - verified
        if missing:
            warnings.append(
                "blogger.yaml dùng class chưa xác minh trong template: " + ", ".join(sorted(missing))
            )
    tracks = TracksFile()
    tracks_path = cfg_dir / "tracks.yaml"
    if tracks_path.exists():
        tracks = _validate(TracksFile, _load_yaml(tracks_path), "tracks.yaml")
        for track in tracks.tracks:
            unknown = set(track.categories) - category_ids
            if unknown:
                raise ConfigError(f"tracks.yaml#{track.id}: danh mục không tồn tại {sorted(unknown)}")
    if (value := _env_bool(env, "AHI_TRACKS")) is not None:
        tracks = _validate(TracksFile, {**tracks.model_dump(), "enabled": value and bool(tracks.tracks)},
                           "tracks.yaml (AHI_TRACKS)")
    return AppConfig(root, settings, sources, categories, ranking, providers, blogger, env, warnings, tracks)
