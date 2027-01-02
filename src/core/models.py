"""Unified domain schemas shared by every pipeline stage.

Everything that crosses a module boundary or is persisted is a Pydantic model so
it is validated on the way in and serialised consistently on the way out.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime
from typing import Any, ClassVar, Literal, get_args, get_origin

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# --------------------------------------------------------------------------- AI placeholders
# Mô hình miễn phí hay điền "Không có", "Không phát hiện dấu hiệu sao chép", "N/A" vào danh sách thay vì [].
# Chỉ loại mục THUẦN phủ định: mọi từ đều là từ chung chung + có từ phủ định. "Không có nguồn cho số liệu 40%"
# chứa từ nội dung ("nguồn", "số liệu") nên được giữ như một nhận xét thật.
_PLACEHOLDER_EXACT = frozenset({
    "", "-", "--", "—", "–", "...", "…", "n/a", "na", "none", "null", "nil", "no", "nothing", "ok", "không",
    "không có", "không có gì", "trống", "(trống)", "chưa có", "không áp dụng", "[]", "{}",
})
_NEGATIONS = frozenset({"không", "chưa", "no", "none", "nothing", "not", "nil", "null", "n"})
_GENERIC_TOKENS = frozenset("""
không chưa có gì nào cả hết phát hiện thấy ghi nhận tìm vấn đề lỗi dấu hiệu sao chép vi phạm bản quyền lo ngại
mối tuyên bố thiếu căn cứ sai sót dữ kiện nghiêm trọng đáng kể chú ý cần sửa đạo văn trùng lặp nguyên viết lại dịch
rõ ràng nội dung trong bài này đây thêm khác được là của về với các những một điểm yêu cầu bắt buộc bổ sung chính
xác rủi ro cảnh báo mục đáng ngờ áp dụng nhận xét quan bất thường kỳ phần nhìn chung hiện tại
no none nothing not any issue issues problem problems concern concerns found detected identified significant major
copyright plagiarism unsupported claim claims factual error errors to fix required needed applicable n a na nil
null there are is at all
số liệu dữ kiện nguồn mọi tất đều đã dẫn văn từ every everything source sources cited fact facts
""".split())
# Câu khẳng định "mọi thứ đều ổn" ("Mọi dữ kiện đều có nguồn", "All facts are cited") cũng là mục giữ chỗ.
_ALL_WORDS = frozenset({"mọi", "tất", "all", "every", "everything"})


def is_placeholder_text(value: Any) -> bool:
    """True for empty/negation-only list entries such as "Không có" or "No issues found"."""
    if value is None:
        return True
    if not isinstance(value, str):
        return False
    text = unicodedata.normalize("NFC", value).strip().lower().strip(" \t\n.;:!-–—()[]\"'“”*_")
    if text in _PLACEHOLDER_EXACT:
        return True
    tokens = re.findall(r"\w+", text)
    if not tokens:
        return True
    negated = any(t in _NEGATIONS for t in tokens) or tokens[0] in _ALL_WORDS
    return negated and all(t in _GENERIC_TOKENS for t in tokens)


class Model(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)
    # Bật cho các mô hình nhận đầu ra AI: bỏ mục giữ chỗ ("Không có", "N/A") khỏi danh sách chuỗi.
    _drop_placeholders: ClassVar[bool] = False

    @model_validator(mode="before")
    @classmethod
    def _lenient_lists(cls, data: Any) -> Any:
        """Model outputs often send "x" or null where a list is expected — normalise them."""
        if isinstance(data, dict):
            for name, info in cls.model_fields.items():
                key = info.alias or name
                if key not in data or get_origin(info.annotation) is not list:
                    continue
                value = data[key]
                if value is None:
                    data[key] = []
                elif isinstance(value, str):
                    data[key] = [value] if value.strip() else []
                if cls._drop_placeholders and get_args(info.annotation) == (str,) and isinstance(data[key], list):
                    data[key] = [item for item in data[key] if not is_placeholder_text(item)]
        return data


_SCORE_TEXT = re.compile(r"^\s*(-?\d+(?:[.,]\d+)?)\s*(?:điểm|đ|points?|pts?)?\s*(?:/\s*(\d+(?:[.,]\d+)?))?\s*"
                         r"(?:điểm|đ|points?|pts?)?\s*$", re.I)


def _score_number(value: Any) -> float | None:
    """7, 7.5, "7", "7,5", "17/20" (fraction rescaled later), "8 điểm" -> number; None when unreadable."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    if isinstance(value, str):
        match = _SCORE_TEXT.match(value)
        if match:
            number = float(match.group(1).replace(",", "."))
            if match.group(2):
                denominator = float(match.group(2).replace(",", "."))
                return number / denominator if denominator else None
            return number
    return None


def _fraction_scale(value: Any) -> bool:
    return isinstance(value, str) and "/" in value


def _clamp_scores(data: Any, limits: dict[str, float]) -> Any:
    """Lenient (Topic Analyst signals): "7/10" is read as a fraction, out-of-range values are clamped."""
    if isinstance(data, dict):
        for key, maximum in limits.items():
            value = data.get(key)
            number = _score_number(value)
            if number is None:
                continue
            if _fraction_scale(value):
                number *= maximum
            data[key] = max(0.0, min(maximum, number))
    return data


def _strict_scores(data: Any, limits: dict[str, float]) -> Any:
    """Strict (Quality Reviewer): "17/20" or "85/100" is rescaled to the criterion maximum, but a bare number
    outside 0..max (e.g. a 0-100 scale) or an unreadable value is REJECTED — the model output goes to the JSON
    repair path instead of being silently clamped to full marks."""
    if isinstance(data, dict):
        for key, maximum in limits.items():
            if key not in data:
                continue
            value = data[key]
            number = _score_number(value)
            if number is None:
                raise ValueError(f"{key}: điểm không đọc được ({value!r}) — phải là số trong khoảng 0-{maximum:g}")
            if _fraction_scale(value):
                number = round(number * maximum, 2)
            if not 0 <= number <= maximum:
                raise ValueError(f"{key}: {number:g} ngoài thang điểm 0-{maximum:g} (không tự cắt về mức tối đa)")
            data[key] = number
    return data


# =========================================================================== collection
class Engagement(Model):
    """Public, verifiable engagement signals. ``None`` means "not published"."""

    platform: str | None = None  # hackernews | devto | github | reddit | producthunt | rss_comments
    views: int | None = None
    views_verified: bool = False
    comments: int | None = None
    reactions: int | None = None  # points / upvotes / reactions / votes
    shares: int | None = None
    stars: int | None = None
    forks: int | None = None
    list_name: str | None = None  # tên danh sách trending/popular
    list_position: int | None = None  # 1-based
    list_size: int | None = None

    def has_any(self) -> bool:
        return any(
            v is not None
            for v in (self.views, self.comments, self.reactions, self.shares, self.stars, self.list_position)
        )


class CodeSnippet(Model):
    """Code / prompt / technical structure collected from a page — data only, never executed.

    ``code`` is the exact text a reader sees (indentation, tabs, special characters kept). Once the
    snippet is registered in a dossier (``ResearchDossier.code_samples``, see src/research/code_registry.py)
    it also carries the registry fields: ``id`` (C1..Cn), ``sid`` (S#), the licence decision and the
    attribution line used when the writer inserts it verbatim with ``[[CODE:Cn]]``.
    """

    language: str | None = None
    language_inferred: bool = False  # trang không khai báo ngôn ngữ -> đoán từ nội dung (dấu hiệu chắc chắn)
    code: str
    source_url: str | None = None
    kind: Literal["code", "prompt", "structure", "output"] = "code"
    truncated: bool = False  # cắt ngắn vì quá dài (original_chars = độ dài gốc)
    original_chars: int | None = None
    label: str | None = None  # nhãn/chú thích cạnh khối trên trang ("Prompt:", tên tệp...) — dữ liệu trang
    license: str | None = None  # giấy phép riêng của mã (SPDX trong mã, chính sách mã của trang/tên miền)
    license_basis: str | None = None  # căn cứ xác định giấy phép
    # ---- trường registry (gán khi đưa vào ResearchDossier.code_samples)
    id: str | None = None  # C1..Cn
    sid: str | None = None  # nguồn S#
    publisher: str | None = None
    title: str | None = None
    reusable: bool = False  # được chèn nguyên văn (giấy phép dễ dãi đã biết)
    reuse_reason: str = ""
    attribution: str = ""


class CollectedItem(Model):
    """A normalised candidate article/post from any source."""

    id: str
    source_id: str
    source_name: str
    source_domain: str
    source_trust: float = 0.7
    source_priority: int = 5
    source_language: str = "en"
    extraction_method: str
    title: str
    url: str
    canonical_url: str
    published_at: datetime | None = None
    updated_at: datetime | None = None
    published_at_raw: str | None = None
    date_confidence: str = "missing"  # exact | date_only | assumed_tz | fuzzy | missing | invalid
    author: str | None = None
    summary: str | None = None  # đoạn trích được phép sử dụng (đã cắt ngắn)
    tags: list[str] = []
    categories: list[str] = []  # gán bởi classifier
    category_scores: dict[str, float] = {}
    keywords: list[str] = []
    language: str = "en"
    engagement: Engagement = Engagement()
    license: str | None = None
    paywalled: bool = False
    code_snippets: list[CodeSnippet] = []
    outbound_links: list[str] = []
    # Trang thảo luận công khai của tin (Hacker News item) — nguồn ý kiến cộng đồng cho bước nghiên cứu.
    discussion_url: str | None = None
    injection_flags: list[str] = []
    collected_at: datetime
    within_window: bool = False  # xuất bản trong cửa sổ N giờ trước thời điểm chạy
    raw: dict[str, Any] = Field(default_factory=dict, exclude=True)


class SourceRunResult(Model):
    source_id: str
    status: Literal["ok", "empty", "failed", "skipped", "blocked"]
    items: int = 0
    message: str | None = None
    elapsed_ms: int = 0
    method: str | None = None


class TrendingQuery(Model):
    """Google Trends daily trending search (Search Demand signal)."""

    geo: str
    query: str
    approx_traffic: int | None = None
    published_at: datetime | None = None
    news_titles: list[str] = []


# =========================================================================== ranking
class SignalScores(Model):
    popularity: float | None = None
    freshness: float | None = None
    topic_relevance: float | None = None
    source_authority: float | None = None
    cross_source_coverage: float | None = None
    practical_value: float | None = None
    search_demand: float | None = None


class TrendBreakdown(Model):
    trend_score: float = 0.0
    signals: SignalScores = SignalScores()
    weights_used: dict[str, float] = {}
    data_completeness: float = 0.0
    popularity_method: str = "unavailable"
    view_count: int | None = None  # chỉ khi lượt xem được nguồn công bố & xác minh
    notes: list[str] = []


class DuplicateVerdict(Model):
    verdict: Literal["new", "update", "duplicate", "related"] = "new"
    score: float = 0.0
    matched_id: str | None = None
    matched_title: str | None = None
    matched_scope: str | None = None  # current_run | recent | history | site
    reasons: list[str] = []
    narrow_repeat: bool = False  # chỉ liên quan vì cùng chủ đề hẹp với bài đã viết vài ngày gần đây


class TopicCluster(Model):
    cluster_id: str
    title: str
    items: list[CollectedItem]
    primary_item_id: str
    category: str | None = None
    category_scores: dict[str, float] = {}
    keywords: list[str] = []
    entities: list[str] = []
    event_fingerprint: str = ""
    topic_signature: list[str] = []
    domains: list[str] = []
    earliest_published: datetime | None = None
    latest_published: datetime | None = None
    trend: TrendBreakdown = TrendBreakdown()
    dedup: DuplicateVerdict | None = None
    status: Literal["candidate", "selected", "rejected"] = "candidate"
    rejection_reason: str | None = None
    # Tuyến nội dung (config/tracks.yaml) mà chủ đề được chọn cho; None = chạy không dùng tuyến.
    track: str | None = None

    @property
    def primary(self) -> CollectedItem:
        for item in self.items:
            if item.id == self.primary_item_id:
                return item
        return self.items[0]

    def source_urls(self) -> list[str]:
        return [item.canonical_url for item in self.items]


# =========================================================================== research
SourceType = Literal[
    "original", "official_docs", "repository", "release_notes", "research_paper",
    "news", "analysis", "community", "reference", "statistics",
]


class ResearchSource(Model):
    sid: str  # S1..Sn
    url: str
    canonical_url: str
    title: str
    publisher: str
    domain: str
    author: str | None = None
    published_at: datetime | None = None
    fetched_at: datetime | None = None
    http_status: int | None = None
    retrieval: Literal["fetched", "feed_only", "robots_blocked", "failed", "paywalled", "blocked"] = "feed_only"
    source_type: SourceType = "news"
    via: str = "cluster"  # cluster | outbound_link | hn_search | github_search | wikipedia | web_search
    trust_score: float = 0.6
    license: str | None = None
    content_hash: str | None = None
    excerpt: str | None = None
    word_count: int = 0
    injection_flags: list[str] = []
    verified: bool = False  # truy cập thực tế thành công & trích xuất được nội dung
    code_snippets: list[CodeSnippet] = []
    text: str = Field(default="", exclude=True)  # toàn văn chỉ giữ trong bộ nhớ


class Fact(Model):
    statement: str
    source_ids: list[str] = []
    status: Literal["verified", "single_source", "disputed", "unverified"] = "unverified"
    kind: Literal["fact", "statistic", "quote", "date", "prediction", "opinion", "author_view"] = "fact"


class Conflict(Model):
    topic: str
    positions: list[dict[str, Any]] = []
    resolution: str | None = None


class ResearchDossier(Model):
    topic_id: str
    main_event: str = ""
    what_is_new_today: str = ""  # điều thực sự MỚI trong 24 giờ qua (phân biệt với bối cảnh cũ)
    background: str = ""
    verified_facts: list[Fact] = []
    notable_changes: list[str] = []
    consensus_views: list[str] = []
    opposing_views: list[str] = []
    reader_value: str = ""
    limitations_risks: list[str] = []
    open_questions: list[str] = []
    angles: list[str] = []
    unsupported_claims: list[str] = []
    predictions: list[str] = []
    conflicts: list[Conflict] = []
    sources: list[ResearchSource] = []
    # Registry mã/prompt mẫu C1..Cn (đủ nguyên văn + quyết định giấy phép) — xem src/research/code_registry.py
    code_samples: list[CodeSnippet] = []
    synthesis_by: dict[str, str] | None = None  # provider/model đã tổng hợp
    deterministic_only: bool = True
    notes: list[str] = []

    def source_by_id(self) -> dict[str, ResearchSource]:
        return {s.sid: s for s in self.sources}

    def verified_sources(self) -> list[ResearchSource]:
        return [s for s in self.sources if s.verified]


# =========================================================================== editorial stages
_YES = frozenset({"có", "co", "yes", "true", "đúng", "1", "nên", "đáng viết"})
_NO = frozenset({"không", "khong", "no", "false", "sai", "0", "không nên", "chưa"})


class TopicAnalysis(Model):
    _drop_placeholders: ClassVar[bool] = True
    # "{}" bị TỪ CHỐI (sửa JSON) thay vì ngầm hiểu là "đáng viết, tin mới"; thiếu worth_writing -> False.
    worth_writing: bool = False
    is_new_today: bool = True  # có diễn biến MỚI trong 24 giờ qua (không phải tin cũ đăng lại)
    what_is_new: str = ""
    why_now: str = ""
    reason: str = ""
    audience: str = ""
    interest_level: float = Field(5, ge=0, le=10)
    timeliness: float = Field(5, ge=0, le=10)
    practical_value: float = Field(5, ge=0, le=10)
    analysis_potential: float = Field(5, ge=0, le=10)  # đủ chất liệu cho lập luận độc lập?
    content_value: str = ""
    suggested_category: str | None = None
    content_type: str = "analysis"
    risks: list[str] = []

    @model_validator(mode="before")
    @classmethod
    def _clamp(cls, data: Any) -> Any:
        if isinstance(data, dict):
            # "{}" (hoặc chỉ khóa lạ) -> sửa JSON/thất bại (không ghi lịch sử), KHÔNG coi là "đáng viết" hay "loại"
            # (chủ đề bị loại được ghi vĩnh viễn vào lịch sử). Thiếu worth_writing cũng vậy: trước đây ngầm hiểu
            # là False -> một phản hồi AI thiếu trường biến thành quyết định loại VĨNH VIỄN (QA 01/12/2026).
            if not any(key in data and data[key] is not None for key in cls.model_fields):
                raise ValueError("Topic Analyst trả về đối tượng rỗng — thiếu worth_writing/is_new_today/"
                                 "analysis_potential")
            if data.get("worth_writing") is None or (isinstance(data.get("worth_writing"), str)
                                                     and not data["worth_writing"].strip()):
                raise ValueError("Topic Analyst thiếu worth_writing — cần trả lời rõ true/false")
            for key in ("worth_writing", "is_new_today"):
                value = data.get(key)
                if isinstance(value, str):
                    text = value.strip().lower().strip(".!")
                    data[key] = True if text in _YES else False if text in _NO else value
            for key in ("interest_level", "timeliness", "practical_value", "analysis_potential"):
                # Thang 0–100 ("analysis_potential": 40) trước đây bị cắt về 10 = điểm tối đa -> chủ đề yếu qua mặt
                # ngưỡng analysis_potential < 5. Số trần 10 < x <= 100 được quy về thang 10.
                number = _score_number(data.get(key))
                if number is not None and not _fraction_scale(data.get(key)) and 10 < number <= 100:
                    data[key] = number / 10
        return _clamp_scores(data, {"interest_level": 10, "timeliness": 10, "practical_value": 10,
                                    "analysis_potential": 10})


class OutlineSection(Model):
    heading: str
    level: int = Field(2, ge=2, le=4)
    purpose: str = ""
    key_points: list[str] = []
    source_ids: list[str] = []

    @field_validator("level", mode="before")
    @classmethod
    def _level(cls, value: Any) -> Any:
        """"H2", "##", 1 (mở bài) hay 5 -> mức hợp lệ 2..4 thay vì làm hỏng cả chiến lược."""
        if isinstance(value, str):
            text = value.strip().lower()
            digits = re.findall(r"\d", text)
            value = int(digits[0]) if digits else (text.count("#") or 2)
        try:
            return min(4, max(2, int(value)))
        except (TypeError, ValueError):
            return 2


class ArgumentPoint(Model):
    """One step of the article's independent argument (claim -> evidence -> reasoning -> implication)."""

    claim: str
    evidence_source_ids: list[str] = []
    reasoning: str = ""
    implication: str = ""


def _plan_text(value: Any) -> str | None:
    """code_plan/prompt_plan: models often return a list or an object instead of a string."""
    if value is None:
        return None
    if isinstance(value, str):
        # "..."/"null" chép từ khuôn JSON của chế độ tiết kiệm: không phải kế hoạch code (trước đây biến bài tin tức
        # thành "bài kỹ thuật bắt buộc có code").
        text = value.strip()
        return None if text.lower().strip(".…") in ("", "null", "none", "n/a", "không", "không có") else text
    if isinstance(value, dict):
        lines = [f"{key}: {_plan_text(item) or ''}".strip() for key, item in value.items()]
        return "\n".join(line for line in lines if line) or None
    if isinstance(value, list | tuple):
        lines = [_plan_text(item) for item in value]
        return "\n".join(f"- {line}" for line in lines if line) or None
    return str(value)


class EditorialStrategy(Model):
    _drop_placeholders: ClassVar[bool] = True
    angle: str
    thesis: str
    what_is_new_today: str = ""
    search_intent: Literal["informational", "navigational", "commercial", "transactional"] = "informational"
    primary_keyword: str
    secondary_keywords: list[str] = []
    long_tail_keywords: list[str] = []
    related_entities: list[str] = []
    target_reader: str = ""
    differentiation: str = ""
    original_contributions: list[str] = []  # giá trị aHí bổ sung mà các bài nguồn KHÔNG có
    argument_map: list[ArgumentPoint] = []
    avoid: list[str] = []  # điều người viết phải tránh (ví dụ: thuật lại theo trình tự bài S2)
    content_type: Literal[
        "analysis", "tutorial", "prompt_guide", "news_analysis", "review", "opinion", "explainer"
    ] = "analysis"
    sections: list[OutlineSection] = []
    include_faq: bool = False
    code_plan: str | None = None
    prompt_plan: str | None = None
    # Lập luận phản biện mạnh nhất với thesis + cách aHí trả lời; kết luận dứt khoát (ai nên làm gì, khi nào).
    counter_argument: str = ""
    verdict: str = ""
    target_word_count: int = 2200

    @field_validator("search_intent", mode="before")
    @classmethod
    def _intent(cls, value: Any) -> Any:
        value = str(value or "informational").strip().lower()
        return value if value in {"informational", "navigational", "commercial", "transactional"} \
            else "informational"

    @field_validator("content_type", mode="before")
    @classmethod
    def _ctype(cls, value: Any) -> Any:
        allowed = {"analysis", "tutorial", "prompt_guide", "news_analysis", "review", "opinion", "explainer"}
        value = str(value or "analysis").strip().lower()
        return value if value in allowed else "analysis"

    @field_validator("code_plan", "prompt_plan", mode="before")
    @classmethod
    def _plans(cls, value: Any) -> Any:
        return _plan_text(value)

    @field_validator("counter_argument", "verdict", mode="before")
    @classmethod
    def _texts(cls, value: Any) -> Any:
        return _plan_text(value) or ""

    @field_validator("target_word_count", mode="before")
    @classmethod
    def _word_target(cls, value: Any) -> Any:
        """"2.300", "2,300", "khoảng 2300 từ", 2300.0 -> 2300; không đọc được -> 2200."""
        if isinstance(value, bool):
            return 2200
        if isinstance(value, int | float):
            return int(value)
        digits = re.sub(r"[^\d]", "", str(value or ""))
        return int(digits) if digits else 2200


# Nhãn tự do của mô hình miễn phí ("Critical - fabricated", "blocking", "REVISE!", "cần sửa", "cao") được quy về
# nhãn chuẩn theo từ khóa; nhãn KHÔNG rõ nghĩa được quy về phía NGHIÊM NGẶT (critical/revise/high).
_SEVERITY_WORDS = (
    ("critical", ("critical", "blocker", "blocking", "severe", "nghiêm trọng", "fatal", "chặn", "bịa", "fabricat",
                  "sai nghiêm", "đặc biệt nghiêm")),
    ("major", ("major", "high", "cao", "lớn", "important", "quan trọng", "significant", "serious", "đáng kể")),
    ("minor", ("minor", "low", "thấp", "nhỏ", "nhẹ", "trivial", "nit", "cosmetic", "medium", "trung bình", "moderate",
               "vừa", "info", "suggestion", "gợi ý", "optional", "tùy chọn", "style", "văn phong", "format")),
)
_PASS_WORDS = ("pass", "passed", "đạt", "ok", "approve", "approved", "accept", "accepted", "chấp nhận", "good",
               "không cần sửa", "đạt yêu cầu", "publish", "xuất bản được")
_RISK_WORDS = (
    ("high", ("high", "cao", "nghiêm trọng", "severe", "critical", "rõ ràng", "bản dịch", "translation")),
    ("medium", ("medium", "trung bình", "moderate", "vừa", "một phần", "partial")),
    ("low", ("low", "thấp", "không", "none", "no", "minimal", "rất thấp", "nil")),
)


def _label(value: Any) -> str:
    return re.sub(r"[^\w\s/-]", " ", unicodedata.normalize("NFC", str(value or "")).lower()).strip()


def _severity_label(value: Any) -> str:
    if value is None or not str(value).strip():
        return "minor"
    text = _label(value)
    if not text:
        return "major"  # "???", "!!" — nhãn không rõ nghĩa: phải sửa nhưng không chặn cả bài
    if re.match(r"^(?:không|not|non)\s", text):
        return "minor"  # "không nghiêm trọng", "not critical"
    for label, words in _SEVERITY_WORDS:
        if any(re.search(r"(?<!\w)" + re.escape(word), text) for word in words):
            return label
    # Nhãn lạ ("style", "warning", "lưu ý"): "major" (được sửa, hạ điểm) chứ không "critical" — critical là lỗi BẮT
    # BUỘC (critical_issues_resolved) nên một nhãn tự do của model không được chặn cả bài.
    return "major"


class ReviewIssue(Model):
    severity: Literal["critical", "major", "minor"] = "minor"
    type: str = "other"
    location: str | None = None
    problem: str
    fix: str | None = None

    @field_validator("severity", mode="before")
    @classmethod
    def _severity(cls, value: Any) -> Any:
        return _severity_label(value)


class CriticalReview(Model):
    _drop_placeholders: ClassVar[bool] = True
    verdict: Literal["pass", "revise"] = "pass"
    paraphrase_risk: Literal["low", "medium", "high"] = "low"  # nguy cơ chỉ viết lại/dịch bài nguồn
    paraphrase_evidence: list[str] = []
    issues: list[ReviewIssue] = []
    unsupported_claims: list[str] = []
    logic_gaps: list[str] = []
    repetition: list[str] = []
    strengths: list[str] = []

    @model_validator(mode="before")
    @classmethod
    def _require_verdict(cls, data: Any) -> Any:
        """"{}" hay đối tượng không có verdict/issues KHÔNG phải một lượt phản biện "pass" (mặc định cũ làm mọi phản
        hồi rỗng/lệch khóa thành "đạt", qua luôn critical_issues_resolved) -> sửa JSON. Có issues mà thiếu verdict
        thì verdict suy từ mức độ lỗi (model_validator "after")."""
        if isinstance(data, dict) and data.get("verdict") in (None, "") and not data.get("issues"):
            raise ValueError("Critical Reviewer thiếu verdict (pass|revise)")
        return data

    @field_validator("issues", mode="before")
    @classmethod
    def _issues(cls, value: Any) -> Any:
        """Drop placeholder issues ("Không có") and accept plain strings as minor issues."""
        if value is None:
            return []
        items = value if isinstance(value, list) else [value]
        issues: list[Any] = []
        for item in items:
            if isinstance(item, str):
                if not is_placeholder_text(item):
                    issues.append({"problem": item.strip(), "severity": "minor"})
            elif isinstance(item, dict):
                if not is_placeholder_text(item.get("problem")):
                    issues.append(item)
            else:
                issues.append(item)
        return issues

    @field_validator("verdict", mode="before")
    @classmethod
    def _verdict(cls, value: Any) -> Any:
        """Only an explicit pass is a pass: "REVISE!", "cần sửa", "fail", "?" -> revise."""
        text = _label(value)
        return "pass" if text in _PASS_WORDS else "revise"

    @field_validator("paraphrase_risk", mode="before")
    @classmethod
    def _risk(cls, value: Any) -> Any:
        if value is None or not str(value).strip():
            return "low"
        text = _label(value)
        if not text:
            return "high"  # "??" — nhãn không rõ nghĩa -> phía nghiêm ngặt
        for label, words in _RISK_WORDS:
            if any(re.search(r"(?<!\w)" + re.escape(word) + r"(?!\w)", text) for word in words):
                return label
        return "high"

    @model_validator(mode="after")
    def _consistent_verdict(self) -> CriticalReview:
        """A "pass" with critical/major issues or high paraphrase risk is contradictory -> revise."""
        if self.verdict == "pass" and (self.paraphrase_risk == "high" or any(
                i.severity in ("critical", "major") for i in self.issues)):
            self.verdict = "revise"
        return self


class SEOPackage(Model):
    _drop_placeholders: ClassVar[bool] = True
    title: str
    title_alternatives: list[str] = []
    slug: str | None = None
    meta_description_candidates: list[str] = []
    primary_keyword: str
    secondary_keywords: list[str] = []
    long_tail_keywords: list[str] = []
    related_entities: list[str] = []
    search_intent: str = "informational"
    tags: list[str] = []
    excerpt: str = ""
    internal_link_ids: list[str] = []
    featured_image_prompt: str = ""
    featured_image_alt: str = ""
    heading_suggestions: list[str] = []
    readability_notes: list[str] = []


class CriterionScore(Model):
    score: float
    max: float
    rationale: str = ""


class AIQualityReview(Model):
    _drop_placeholders: ClassVar[bool] = True
    # Điểm BẮT BUỘC (thiếu -> sửa JSON, không ngầm hiểu là 0 hay đạt) và phải nằm đúng thang (không tự cắt).
    originality_added_value: float = Field(ge=0, le=20)
    factual_accuracy: float = Field(ge=0, le=20)
    research_quality: float = Field(ge=0, le=15)
    expert_analysis: float = Field(ge=0, le=15)
    practical_usefulness: float = Field(ge=0, le=10)
    writing_quality: float = Field(ge=0, le=10)
    seo_quality: float = Field(ge=0, le=10)
    rationale: dict[str, str] = {}
    # Trích NGUYÊN VĂN một câu/cụm trong bài làm bằng chứng cho điểm cao (Python đối chiếu với bài viết;
    # điểm >= 90% mức tối đa mà không có bằng chứng kiểm chứng được sẽ bị hạ — chống chấm điểm "nể nang").
    evidence: dict[str, str] = {}
    is_rewrite_of_source: bool = False  # bài chỉ là bản dịch/viết lại một bài nguồn?
    unsupported_claims: list[str] = []
    factual_concerns: list[str] = []
    copyright_concerns: list[str] = []
    must_fix: list[str] = []

    @field_validator("rationale", "evidence", mode="before")
    @classmethod
    def _text_map(cls, value: Any) -> Any:
        """Free models send null, a string, a list or {"key": ["quote"]} — keep a {criterion: text} map."""
        if not isinstance(value, dict):
            return {}
        out: dict[str, str] = {}
        for key, item in value.items():
            if isinstance(item, list | tuple):
                item = " | ".join(str(x) for x in item if x)
            if item is not None and not is_placeholder_text(item):
                out[str(key)] = str(item).strip()
        return out

    @model_validator(mode="before")
    @classmethod
    def _clamp(cls, data: Any) -> Any:
        return _strict_scores(data, {
            "originality_added_value": 20, "factual_accuracy": 20, "research_quality": 15,
            "expert_analysis": 15, "practical_usefulness": 10, "writing_quality": 10, "seo_quality": 10,
        })


class CheckResult(Model):
    name: str
    passed: bool
    mandatory: bool = True
    details: str = ""
    data: dict[str, Any] = {}


class QualityReport(Model):
    article_id: str
    total_score: float = 0.0
    criteria: dict[str, CriterionScore] = {}
    checks: list[CheckResult] = []
    ai_review: AIQualityReview | None = None
    critical_review: CriticalReview | None = None
    passed: bool = False
    status: Literal["draft", "needs_review", "rejected"] = "needs_review"
    revision_count: int = 0
    failure_reasons: list[str] = []
    manual_review_items: list[str] = []
    threshold: float = 85
    note: str = "Quality Score là chỉ số nội bộ, không phải điểm đánh giá của Google."

    def failed_mandatory(self) -> list[CheckResult]:
        return [c for c in self.checks if c.mandatory and not c.passed]


# =========================================================================== output
ArticleStatus = Literal["draft", "needs_review", "rejected"]


class InternalLink(Model):
    lid: str
    url: str
    title: str
    similarity: float = 0.0


class ArticleMetadata(Model):
    """metadata.json — contains every field required by the specification (§15)."""

    id: str
    title: str
    slug: str
    meta_description: str
    author: str
    website: str
    language: str = "vi"
    category: str
    tags: list[str] = []
    primary_keyword: str
    secondary_keywords: list[str] = []
    search_intent: str = "informational"
    excerpt: str = ""
    created_at: datetime
    updated_at: datetime
    source_urls: list[str] = []
    source_count: int = 0
    view_count: int | None = None
    trend_score: float = 0.0
    popularity_method: str = "unavailable"
    confidence_score: float = 0.0
    quality_score: float = 0.0
    word_count: int = 0
    meta_description_length: int = 0
    ai_provider: str | None = None
    ai_model: str | None = None
    content_hash: str = ""
    suggested_internal_links: list[InternalLink] = []
    featured_image_prompt: str = ""
    featured_image_alt: str = ""
    status: ArticleStatus = "needs_review"
    # ---- mở rộng (không bắt buộc theo đặc tả, phục vụ truy vết)
    topic_id: str | None = None
    run_id: str | None = None
    category_name: str | None = None
    blogger_labels: list[str] = []
    long_tail_keywords: list[str] = []
    related_entities: list[str] = []
    is_update: bool = False
    data_completeness: float = 0.0
    content_type: str | None = None
    track: str | None = None
    track_name: str | None = None
    code_verification: dict[str, Any] = {}
    ai_disclosure: str | None = None
    stage_mode: str | None = None
    ai_usage: dict[str, Any] = {}


class GeneratedArticle(Model):
    """Everything needed to export one article."""

    metadata: ArticleMetadata
    markdown_body: str  # thân bài do AI viết (đã chuẩn hóa liên kết/mã nguồn)
    markdown: str = ""  # article.md hoàn chỉnh
    html: str = ""  # article.html (Blogger-ready, đã sanitize)
    dossier: ResearchDossier
    quality: QualityReport
    strategy: EditorialStrategy | None = None
    topic_analysis: TopicAnalysis | None = None
    seo: SEOPackage | None = None
    code_files: dict[str, str] = {}
    prompt_files: dict[str, str] = {}
    # Bản đồ đoạn văn <-> nguồn (mã S# nội bộ) để chủ website đối chiếu; không hiển thị trong bài.
    citation_map: list[dict[str, Any]] = []


# =========================================================================== run report
class ProviderUsage(Model):
    provider: str
    model: str | None = None
    requests: int = 0
    successes: int = 0
    failures: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    estimated_cost_usd: float = 0.0
    total_latency_ms: int = 0
    last_status: str | None = None
    last_error: str | None = None


class RunReport(Model):
    run_id: str
    trigger: str = "local"
    started_at: datetime
    finished_at: datetime | None = None
    target_date: str
    options: dict[str, Any] = {}
    schedule: dict[str, Any] = {}
    sources: list[SourceRunResult] = []
    candidates: int = 0
    candidates_window: str = ""
    clusters: int = 0
    track_plan: dict[str, Any] = {}
    selected_topics: list[dict[str, Any]] = []
    rejected_topics: list[dict[str, Any]] = []
    researched_topics: list[dict[str, Any]] = []
    articles: list[dict[str, Any]] = []
    provider_usage: list[ProviderUsage] = []
    ai_status: str = "not_used"
    errors: list[str] = []
    warnings: list[str] = []
    retention: dict[str, Any] = {}
    phases_ms: dict[str, int] = {}
    status: Literal["success", "partial", "failed", "skipped"] = "success"
