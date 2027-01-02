"""Editorial pipeline orchestrating the 7 stages for one topic.

Stage 1 Topic Analyst -> 2 Researcher -> 3 Editorial Strategist -> 4 Expert Writer
-> 5 Critical Reviewer -> 6 SEO Editor -> 7 Final Quality Gate (Python + AI reviewer).

``full`` mode sends one request per stage; ``economy`` mode combines 1-3 and 5-7 into
single requests while keeping each stage's structured output and checks separate;
``auto`` picks economy when the remaining free quota looks insufficient. Revisions are
bounded by ``ai.max_revisions`` (2) and quota; failures end in needs_review/rejected.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Literal
from urllib.parse import urlsplit

from src.ai_providers.router import ProviderRouter
from src.core.config import AppConfig, TrackConfig
from src.core.errors import AIInvalidOutput, AIProviderError, NoProviderAvailable
from src.core.models import (
    AIQualityReview,
    ArticleMetadata,
    CriticalReview,
    DuplicateVerdict,
    EditorialStrategy,
    GeneratedArticle,
    InternalLink,
    OutlineSection,
    ResearchDossier,
    SEOPackage,
    TopicAnalysis,
    TopicCluster,
)
from src.deduplication.detector import DuplicateDetector
from src.deduplication.fingerprint import simhash64
from src.editorial import context as ctxb
from src.editorial.postprocess import (
    citation_map,
    drop_code_blocks,
    extract_code_and_prompts,
    normalize_citation_markers,
    render_article_markdown,
    restore_code_placeholders,
    sanitize_body,
)
from src.editorial.prompts import PromptLibrary, RenderedPrompt, load_samples
from src.editorial.schemas import STAGE_MODELS, MetaCandidates, ResearchSynthesis, combined_schema
from src.editorial.stages import StageLog, StageRunner
from src.exporters.html import BloggerHtmlRenderer
from src.research.code_registry import ensure_code_registry
from src.research.evidence import fact_status, independent_source_count
from src.research.sanitize import clean_title
from src.seo.meta import MetaCheck, select_meta_description
from src.seo.site_index import SiteIndex
from src.seo.slug import choose_slug, unique_slug
from src.seo.title import check_title, keyword_placement
from src.utils.log import get_logger
from src.utils.text import (
    count_markdown_words,
    markdown_to_plain,
    sha256_hex,
    short_hash,
    truncate_on_word,
)
from src.utils.timeutil import get_tz, today_local, utcnow
from src.utils.urls import url_key
from src.validation.citations import analyze_citations
from src.validation.code_validator import iter_code_blocks, validate_code_blocks
from src.validation.copyright import verbatim_overlap
from src.validation.html_validator import heading_problems, validate_html
from src.validation.originality import analyze_originality, official_source_ids, topic_terms
from src.validation.published import lint_published_markdown
from src.validation.quality_gate import GateInput, QualityGate
from src.validation.readability import analyze_readability
from src.validation.technical import (
    check_technical_examples,
    copied_block_numbers,
    copied_sample_ids,
    unsourced_identifiers,
)

log = get_logger(__name__)
REQUESTS_FULL = 15  # 7 stage + tối đa 2 lần sửa (writer + critical + SEO + quality reviewer)
REVIEW_CODE_CHARS = 5000  # mẫu code/prompt nguồn đưa cho Critical/Quality Reviewer (Writer nhận đầy đủ hơn)
# Lỗi bắt buộc mà viết lại nội dung không sửa được (metadata do SEO Editor/Python, bản chấm AI thiếu do quota/lỗi).
UNFIXABLE_BY_WRITER = frozenset({"metadata_valid", "meta_description_length", "ai_reviews_completed"})
# Câu "thước đo" độ dài meta description (145 ký tự, 30 từ) — chủ đề trung tính để model không chép nội dung.
META_RULER = ("Container queries giúp thành phần giao diện tự đổi bố cục theo khung chứa; bài viết giải thích cách "
              "dùng, giới hạn hỗ trợ và khi nào nên áp dụng.")
ECONOMY_GROUPS = (("topic_analyst", "researcher", "editorial_strategist"),
                  ("critical_reviewer", "seo_editor", "quality_reviewer"))


@dataclass
class TopicOutcome:
    cluster: TopicCluster
    status: Literal["article", "researched", "skipped", "pending_ai", "failed", "insufficient_research"]
    dossier: ResearchDossier | None = None
    analysis: TopicAnalysis | None = None
    strategy: EditorialStrategy | None = None
    article: GeneratedArticle | None = None
    reason: str = ""
    stage_log: StageLog = field(default_factory=StageLog)


def merge_synthesis(dossier: ResearchDossier, synth: ResearchSynthesis, *, provider: str | None,
                    model: str | None) -> ResearchDossier:
    """Merge AI research into the dossier, re-checking every claimed citation in Python."""
    registry = dossier.source_by_id()
    valid = {sid for sid, src in registry.items() if src.verified}
    facts = []
    for fact in synth.verified_facts:
        # "verified" cần bằng chứng toàn văn từ >= 2 domain hoặc 1 nguồn chính thức; tóm tắt RSS không đủ.
        fact.source_ids, fact.status = fact_status(fact.source_ids, registry, fact.status)
        facts.append(fact)
    for conflict in synth.conflicts:
        for position in conflict.positions:
            ids = position.get("source_ids") if isinstance(position, dict) else None
            if isinstance(ids, list):
                position["source_ids"] = [sid for sid in ids if sid in valid]
    dossier.main_event = synth.main_event or dossier.main_event
    dossier.what_is_new_today = synth.what_is_new_today
    dossier.background = synth.background
    dossier.verified_facts = facts
    dossier.notable_changes = synth.notable_changes
    dossier.consensus_views = synth.consensus_views
    dossier.opposing_views = synth.opposing_views
    dossier.reader_value = synth.reader_value
    dossier.limitations_risks = synth.limitations_risks
    dossier.open_questions = synth.open_questions
    dossier.angles = synth.angles
    dossier.unsupported_claims = synth.unsupported_claims
    dossier.predictions = synth.predictions
    dossier.conflicts = synth.conflicts
    dossier.notes.extend(f"Cảnh báo nghiên cứu: {w}" for w in synth.warnings)
    dossier.synthesis_by = {"provider": provider or "", "model": model or ""}
    dossier.deterministic_only = False
    return dossier


def analysis_rejects(analysis: TopicAnalysis) -> bool:
    """Topic Analyst veto: not worth writing, nothing genuinely new in the window (old news re-reported),
    or too little material for an independent argument (rule stated in the prompt, enforced here)."""
    return not analysis.worth_writing or not analysis.is_new_today or analysis.analysis_potential < 5


def _slug_from_url(url: str) -> str:
    return urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1].removesuffix(".html")


def _meta_distance(check: MetaCheck, low: int, high: int) -> int:
    return max(0, low - check.length, check.length - high)


def _meta_advice(check: MetaCheck, low: int, high: int) -> str:
    """Concrete edit for one meta candidate: models cannot count characters but can add/remove a few words
    (~5 characters per Vietnamese word incl. the space)."""
    parts = []
    if check.length < low:
        need_min, need_max = low - check.length, high - check.length
        parts.append(f"thiếu {need_min}–{need_max} ký tự: thêm khoảng {max(1, round((need_min + need_max) / 2 / 5))}"
                     " từ có nghĩa (đối tượng, lợi ích, phạm vi)")
    elif check.length > high:
        cut_min, cut_max = check.length - high, check.length - low
        parts.append(f"thừa {cut_min}–{cut_max} ký tự: bớt khoảng {max(1, round((cut_min + cut_max) / 2 / 5))} từ")
    if not check.has_keyword:
        parts.append("thiếu từ khóa chính")
    other = [p for p in check.problems if not p.startswith(("quá ngắn", "quá dài", "không chứa từ khóa"))]
    return "; ".join(parts + other) or "đạt"


def split_sections(sections: list[OutlineSection], parts: int) -> list[list[OutlineSection]]:
    """Split the outline into ``parts`` groups, never separating an H3/H4 from its H2."""
    groups: list[list[OutlineSection]] = []
    for section in sections:
        if section.level == 2 or not groups:
            groups.append([section])
        else:
            groups[-1].append(section)
    if len(groups) <= parts:
        return groups
    size = math.ceil(len(groups) / parts)
    merged = []
    for index in range(0, len(groups), size):
        merged.append([s for group in groups[index:index + size] for s in group])
    return merged


class EditorialPipeline:
    def __init__(
        self,
        config: AppConfig,
        router: ProviderRouter,
        prompts: PromptLibrary,
        *,
        site_index: SiteIndex,
        detector: DuplicateDetector,
        existing_slugs: set[str],
        run_id: str,
        target_date: date,
        stage_mode: str | None = None,
    ):
        self.config = config
        self.s = config.settings
        self.router = router
        self.prompts = prompts
        self.site_index = site_index
        self.detector = detector
        self.existing_slugs = set(existing_slugs)
        self.run_id = run_id
        self.target_date = target_date
        self.requested_mode = stage_mode or self.s.ai.stage_mode
        self.samples = load_samples(config.path("samples_dir"), self.s.editorial.samples_max_chars)
        self.renderer = BloggerHtmlRenderer(config.blogger, site_domain=self.s.project.website_domain)
        self.gate = QualityGate(self.s.editorial, min_sources_to_write=self.s.research.min_sources_to_write)
        self.categories = config.categories.by_id()
        self._links: dict[str, list[InternalLink]] = {}

    def _article_links(self, cluster: TopicCluster, strategy: EditorialStrategy) -> list[InternalLink]:
        """Links seen by the strategist keep their L# codes; posts found with the strategy keywords are
        appended with the next free codes."""
        links = list(self._links.get(cluster.cluster_id, []))
        known = {link.url for link in links}
        query = f"{cluster.title} {strategy.primary_keyword} {' '.join(strategy.secondary_keywords)}"
        for link in self.site_index.suggest_links(query):
            if len(links) >= self.s.site_index.max_internal_links:
                break
            if link.url not in known:
                known.add(link.url)
                links.append(link.model_copy(update={"lid": f"L{len(links) + 1}"}))
        return links

    # ------------------------------------------------------------------ helpers
    def mode(self, topics_left: int = 1) -> str:
        mode = self.requested_mode if self.requested_mode in ("full", "economy") else "full"
        if self.requested_mode not in ("full", "economy"):
            remaining = self.router.remaining_requests_estimate()
            if remaining is not None and remaining < REQUESTS_FULL * max(1, topics_left):
                mode = "economy"
        if mode == "economy":
            # Một request gộp cần tổng hạn mức đầu ra của các stage; provider nhỏ (8K/4K token) không đáp ứng
            # được -> dùng chế độ full (mỗi stage một request) thay vì thất bại.
            needed = max(sum(self.prompts.template(s).max_output_tokens for s in group) for group in ECONOMY_GROUPS)
            capacity = self.router.max_output_capacity()
            if 0 < capacity < needed:
                return "full"
        return mode

    def _recent_titles(self, limit: int = 20) -> list[str]:
        """Titles of drafts written in the last days (detector "recent" references), cleaned for the prompt."""
        titles = [clean_title(ref.title, 160) for ref in getattr(self.detector, "refs", [])
                  if getattr(ref, "scope", "") == "recent" and ref.title]
        return list(dict.fromkeys(t for t in titles if t))[:limit]

    def _category_name(self, cluster: TopicCluster) -> str:
        cat = self.categories.get(cluster.category or "")
        return cat.name_vi if cat else (cluster.category or "Công nghệ")

    def _track(self, cluster: TopicCluster) -> TrackConfig | None:
        tracks = getattr(self.config, "tracks", None)
        return tracks.get(cluster.track) if tracks is not None and cluster.track else None

    def _apply_track(self, cluster: TopicCluster, strategy: EditorialStrategy | None) -> None:
        """Keep the article type inside the track (e.g. Blogger tips are always tutorials -> the strict example
        checks of the Quality Gate apply)."""
        track = self._track(cluster)
        if strategy is None or track is None or not track.content_types:
            return
        if strategy.content_type not in track.content_types:
            log.info("Tuyến %s: đổi loại bài %s -> %s", track.id, strategy.content_type, track.content_types[0])
            strategy.content_type = track.content_types[0]  # type: ignore[assignment]

    def _base_context(self, cluster: TopicCluster) -> dict:
        project = self.s.project
        verdict = cluster.dedup or DuplicateVerdict()
        track = self._track(cluster)
        return {
            "project": {"name": project.name, "author": project.author, "website": project.website,
                        "slogan": project.slogan, "mission": project.mission},
            # Ngày + giờ biên tập: AI xác định "điều mới trong 24 giờ qua" dựa vào mốc này.
            "today": utcnow().astimezone(get_tz(self.config.tz)).strftime("%d/%m/%Y %H:%M")
            if self.target_date >= today_local(self.config.tz) else self.target_date.strftime("%d/%m/%Y"),
            "topic": ctxb.topic_dict(cluster, self._category_name(cluster), is_update=verdict.verdict == "update",
                                     update_note="; ".join(verdict.reasons) if verdict.verdict == "update" else ""),
            # Tuyến nội dung (config/tracks.yaml): định hướng + checklist bắt buộc cho mọi giai đoạn; None = tin ngày.
            "track": track.prompt_context() if track else None,
            "track_block": ctxb.track_block(track.prompt_context() if track else None),
            "samples": self.samples,
            "word_min": self.s.editorial.word_count_min,
            "word_max": self.s.editorial.word_count_max,
            "title_min": self.s.editorial.title_preferred_min,
            "title_max": self.s.editorial.title_preferred_max,
            "meta_min": self.s.editorial.meta_description_min,
            "meta_max": self.s.editorial.meta_description_max,
            "max_internal_links": self.s.site_index.max_internal_links,
            "topic_analysis_json": "",
            "mode": "",
            "meta_feedback": [],
            "meta_keyword": "",
            "recent_titles": [],
            "previous_seo_json": "",
            "part": None,
            "revision": None,
            "source_snippets": "",
        }

    # ------------------------------------------------------------------ stages 1-3
    def research_stages(
        self, cluster: TopicCluster, dossier: ResearchDossier, runner: StageRunner, *, topics_left: int = 1
    ) -> tuple[TopicAnalysis | None, ResearchDossier, EditorialStrategy | None]:
        ctx = self._base_context(cluster)
        max_chars = self.s.research.max_chars_per_source
        ctx.update({
            "topic_items_block": ctxb.topic_items_block(cluster, self.config.tz),
            # Báo khác đưa cùng sự việc (bước nghiên cứu tìm được) kèm ngày: Topic Analyst nhận ra tin cũ đăng lại.
            "other_coverage_block": ctxb.other_coverage_block(cluster, dossier, self.config.tz),
            "site_titles": [p.title for p in self.site_index.posts[:40]],
            # Bản nháp aHí đã viết trong vài ngày gần đây (chưa có trên website): Topic Analyst/Strategist phải tránh
            # trùng góc tiếp cận — E2E 01/12/2026: hai bài WebMCP liên tiếp, detector chỉ thấy "new" vì khác sự kiện.
            "recent_titles": self._recent_titles(),
            "sources_block": ctxb.sources_block(dossier, max_chars=max_chars),
            "source_list": ctxb.source_list(dossier),
            # Code/prompt mẫu nguyên văn từ nguồn (mã C#, kèm giấy phép) — Strategist lập code_plan theo mã này.
            "code_samples_block": ctxb.code_samples_block(dossier, max_chars=self.s.research.code_samples_max_chars),
        })
        links = self.site_index.suggest_links(f"{cluster.title} {' '.join(cluster.keywords)}")
        self._links[cluster.cluster_id] = links  # bước viết dùng lại đúng các mã L# mà Strategist đã thấy
        ctx["internal_links"] = ctxb.internal_links_ctx(links)
        if self.mode(topics_left) == "economy":
            stages = ["topic_analyst", "researcher", "editorial_strategist"]
            extra = "## Bài viết hiện có trên ahi.id.vn (tránh trùng, có thể liên kết bằng mã L#)\n" + "\n".join(
                f"- {link['lid']}: {link['title']}" for link in ctx["internal_links"]) + "\n\n" \
                + ("## Bản nháp aHí đã viết gần đây (tránh trùng góc tiếp cận)\n"
                   + "\n".join(f"- {t}" for t in ctx["recent_titles"]) + "\n\n" if ctx["recent_titles"] else "") \
                + "## Các bài nguồn trong cụm chủ đề\n" + ctx["topic_items_block"] \
                + ("\n\n## Báo khác đưa cùng sự việc (kèm ngày — tin đã có từ nhiều ngày trước là tin cũ đăng lại)\n"
                   + ctx["other_coverage_block"] if ctx["other_coverage_block"] else "")
            for attempt in range(2):
                try:
                    out = runner.run_combined(stages, STAGE_MODELS, {**ctx, "dossier_json": "(xem giai đoạn 2)"},
                                              user_stage="researcher", schema=combined_schema(stages),
                                              extra_user=extra)
                    break
                except NoProviderAvailable as exc:
                    if getattr(exc, "capacity", False) and attempt == 0:
                        ctx["sources_block"] = ctxb.sources_block(dossier, max_chars=max_chars // 3)
                        continue
                    raise
            analysis = out["topic_analyst"]  # type: ignore[assignment]
            last = runner.log.records[-1]
            dossier = merge_synthesis(dossier, out["researcher"], provider=last.provider, model=last.model)  # type: ignore[arg-type]
            strategy = out["editorial_strategist"]  # type: ignore[assignment]
            if analysis_rejects(analysis):  # type: ignore[arg-type]
                return analysis, dossier, None  # type: ignore[return-value]
            return analysis, dossier, strategy  # type: ignore[return-value]
        analysis = runner.run_json("topic_analyst", TopicAnalysis, ctx)
        if analysis_rejects(analysis):
            return analysis, dossier, None
        ctx["topic_analysis_json"] = analysis.model_dump_json()
        synth = None
        for attempt in range(2):
            try:
                synth = runner.run_json("researcher", ResearchSynthesis, ctx)
                break
            except NoProviderAvailable as exc:
                if getattr(exc, "capacity", False) and attempt == 0:
                    ctx["sources_block"] = ctxb.sources_block(dossier, max_chars=max_chars // 3)
                    continue
                raise
        last = runner.log.records[-1]
        dossier = merge_synthesis(dossier, synth, provider=last.provider, model=last.model)  # type: ignore[arg-type]
        ctx["dossier_json"] = ctxb.dossier_json(dossier)
        strategy = runner.run_json("editorial_strategist", EditorialStrategy, ctx)
        return analysis, dossier, strategy

    # ------------------------------------------------------------------ stage 4
    def _target_words(self, strategy: EditorialStrategy, previous_words: int | None = None) -> int:
        """Words asked from the writer. Models (especially small/free ones) under-deliver against the requested
        length (E2E 30/11/2026: 1.623 words for a ~2.150 target), so the default sits well inside the range and a
        revision of a too-short draft asks proportionally more."""
        e = self.s.editorial
        target = max(strategy.target_word_count or 0, e.word_count_min + 750)
        target = min(target, e.word_count_max - 300)
        if previous_words and previous_words < e.word_count_min:
            target = int(target * min(1.5, target / max(1, previous_words)))
        return min(target, e.word_count_max - 200)

    def write_body(self, ctx: dict, strategy: EditorialStrategy, runner: StageRunner,
                   revision: dict | None = None) -> str:
        target = self._target_words(strategy, (revision or {}).get("previous_words"))
        needed = int(target * self.s.ai.tokens_per_word_vi * 1.15) + 500
        capacity = self.router.max_output_capacity()
        if capacity <= 0:
            raise NoProviderAvailable("Không có AI provider khả dụng cho Expert Writer")
        ctx = {**ctx, "target_words": target, "revision": revision,
               # Ngân sách từng mục: model viết đủ độ dài tốt hơn khi biết mỗi H2 cần bao nhiêu chữ.
               "section_words": max(220, target // max(1, sum(1 for s in strategy.sections if s.level == 2) + 1))}
        # Chất liệu nguồn cho Writer: nhiều nhất trước, thu nhỏ dần khi provider có ngữ cảnh nhỏ.
        full = self.s.research.writer_chars_per_source
        snippet_levels = [full, max(600, full // 3), 250, 0]
        if revision is not None and needed > capacity:
            # Bản sửa cần viết lại cả bài trong một request; provider nhỏ không đủ -> giữ bản hiện tại.
            error = NoProviderAvailable(f"provider khả dụng chỉ cho {capacity} token đầu ra, không đủ viết lại "
                                        f"toàn bài (~{needed} token)")
            error.capacity = True  # type: ignore[attr-defined]
            raise error
        previous_words = int((revision or {}).get("previous_words") or 0)
        h2_sections = sum(1 for s in strategy.sections if s.level == 2)
        # Bản trước quá ngắn: model (nhất là bản miễn phí nhỏ) viết ngắn hơn yêu cầu một cách có hệ thống — E2E
        # 30/11/2026: 1.530–1.629 từ dù đã yêu cầu ~2.500 và sửa 2 lần. Viết lại THEO PHẦN (mỗi lượt vài mục, mục
        # tiêu vài trăm từ) mới kéo được độ dài lên bằng nội dung thật thay vì xin "viết dài hơn" trong một lượt.
        expand = revision is not None and 0 < previous_words < self.s.editorial.word_count_min and h2_sections >= 4
        if (needed <= capacity or revision is not None) and not expand:
            budget = min(capacity, max(needed, 2000))
            for level, chars in enumerate(snippet_levels):
                ctx["source_snippets"] = self._snippets(ctx, chars)
                ctx["code_samples_block"] = self._code_block(ctx, level)
                if level == len(snippet_levels) - 1:
                    ctx["dossier_json"] = ctxb.dossier_json(ctx["_dossier"], compact=True)
                try:
                    return normalize_citation_markers(
                        runner.run_markdown("expert_writer", ctx, max_output_tokens=budget).text)
                except NoProviderAvailable as exc:
                    if not getattr(exc, "capacity", False) or level == len(snippet_levels) - 1:
                        raise
        # Viết theo phần khi model khả dụng giới hạn token đầu ra hoặc khi phải phát
        # triển bản nháp quá ngắn (expand).
        if expand:
            parts = 2 if previous_words >= 0.8 * self.s.editorial.word_count_min else 3
        else:
            parts = max(2, math.ceil(needed / (capacity * 0.85)))
        groups = split_sections(strategy.sections or [OutlineSection(heading="Nội dung chính")], parts)
        text = ""
        ctx["source_snippets"] = self._snippets(ctx, self.s.research.writer_chars_per_source // 2 if expand else 250)
        ctx["code_samples_block"] = self._code_block(ctx, 1 if expand else 2)
        for index, group in enumerate(groups, start=1):
            part = {
                "index": index, "total": len(groups),
                "sections": [{"level": s.level, "heading": s.heading} for s in group],
                "previous_tail": truncate_on_word(text[-900:], 900) if text else "",
                "target_words": max(300, target // len(groups)),
            }
            budget = min(capacity, int(part["target_words"] * self.s.ai.tokens_per_word_vi * 1.2) + 400)
            piece = runner.run_markdown("expert_writer", {**ctx, "part": part}, max_output_tokens=budget).text
            text += ("\n\n" if text else "") + piece.strip()
        return normalize_citation_markers(text)

    @staticmethod
    def _snippets(ctx: dict, chars: int) -> str:
        dossier = ctx.get("_dossier")
        return ctxb.source_snippets(dossier, chars=chars) if dossier and chars else ""

    def _code_block(self, ctx: dict, level: int) -> str:
        """Code/prompt mẫu cho Writer, thu nhỏ theo bậc khi provider có ngữ cảnh nhỏ (giữ mẫu trọn vẹn, bỏ bớt mẫu)."""
        dossier = ctx.get("_dossier")
        if dossier is None:
            return ""
        return ctxb.code_samples_block(dossier, max_chars=max(1500, self.s.research.code_samples_max_chars >> level),
                                       hidden=ctx.get("_hidden_samples") or frozenset())

    # ------------------------------------------------------------------ stages 5-7
    def _seo_stage(self, ctx: dict, runner: StageRunner, primary_keyword: str) -> tuple[SEOPackage, MetaCheck | None,
                                                                                     list[MetaCheck]]:
        seo = runner.run_json("seo_editor", SEOPackage, ctx)
        return self._resolve_meta(ctx, runner, seo, primary_keyword)

    def _resolve_meta(self, ctx: dict, runner: StageRunner, seo: SEOPackage,
                      primary_keyword: str) -> tuple[SEOPackage, MetaCheck | None, list[MetaCheck]]:
        e = self.s.editorial
        keyword = seo.primary_keyword or primary_keyword
        best, checks = select_meta_description(seo.meta_description_candidates, min_len=e.meta_description_min,
                                               max_len=e.meta_description_max, primary_keyword=keyword)
        checks.sort(key=lambda c: (not c.has_keyword, _meta_distance(c, e.meta_description_min,
                                                                     e.meta_description_max)))
        attempts = 0
        while best is None and attempts < 2 and self.router.available():
            attempts += 1
            feedback = [{"text": c.text, "length": c.length, "advice": _meta_advice(c, e.meta_description_min,
                                                                                    e.meta_description_max)}
                        for c in checks[:6]]
            try:
                if attempts == 1:
                    fixed = runner.run_json("seo_editor", SEOPackage, {
                        **ctx, "mode": "meta_fix", "meta_feedback": feedback, "meta_keyword": keyword,
                        "previous_seo_json": seo.model_dump_json()}).meta_description_candidates
                else:
                    # Lượt 2: request nhỏ chỉ để chỉnh độ dài (không kèm cả bài) — E2E 30/11/2026: model nhỏ vẫn trả
                    # 122–125 ký tự sau lượt sửa trong request SEO đầy đủ; prompt tập trung + thước đo độ dài giúp
                    # nó chỉnh đúng số từ cần thêm/bớt.
                    fixed = runner.run_prompt_json("seo_editor:meta_length", MetaCandidates, self._meta_rescue_prompt(
                        feedback, keyword, seo.title or "")).meta_description_candidates
            except (AIProviderError, AIInvalidOutput) as exc:
                log.warning("Không sửa được meta description: %s", exc)
                break
            # Gộp phương án mới với phương án cũ: chọn từ toàn bộ, không đánh mất phương án gần đạt.
            seo.meta_description_candidates = list(dict.fromkeys([*fixed, *seo.meta_description_candidates]))
            best, checks = select_meta_description(seo.meta_description_candidates,
                                                   min_len=e.meta_description_min, max_len=e.meta_description_max,
                                                   primary_keyword=keyword)
            checks.sort(key=lambda c: (not c.has_keyword, _meta_distance(c, e.meta_description_min,
                                                                         e.meta_description_max)))
        return seo, best, checks

    def _meta_rescue_prompt(self, feedback: list[dict], keyword: str, title: str) -> RenderedPrompt:
        e = self.s.editorial
        rows = "\n".join(f"- ({item['length']} ký tự — {item['advice']}) {item['text']}" for item in feedback)
        system = (self.prompts.shared_rules + "\n\nBạn là biên tập viên SEO. Nhiệm vụ DUY NHẤT: chỉnh độ dài các "
                  f"meta description tiếng Việt cho đúng {e.meta_description_min}–{e.meta_description_max} ký tự "
                  "(tính cả khoảng trắng và dấu câu) mà vẫn là câu hoàn chỉnh, tự nhiên, đúng nội dung. Mô hình thường "
                  "viết NGẮN hơn mức tự ước lượng: hãy đếm từ — câu đạt thường có 30–33 từ.")
        keyword_line = f"Từ khóa chính (giữ nguyên cụm trong mọi phương án): {clean_title(keyword, 80)}\n" \
            if keyword else ""
        user = (f"Tiêu đề bài: {clean_title(title, 160)}\n" + keyword_line
                + f"Thước đo độ dài (KHÔNG dùng lại nội dung): «{META_RULER}» — {len(META_RULER)} ký tự, "
                f"{len(META_RULER.split())} từ.\n\nCác phương án hiện tại (Python đã đo):\n{rows}\n\n"
                "Viết 8 phương án mới: sửa từ các phương án trên theo đúng chỉ dẫn trong ngoặc (thêm/bớt số từ được "
                "nêu, thêm ý có giá trị như đối tượng, lợi ích, phạm vi — không lặp từ, không \"…\", không "
                'emoji/HTML). Trả về đúng một đối tượng JSON: {"meta_description_candidates": ["...", "..."]}')
        return RenderedPrompt(system, user, {"max_output_tokens": 1500, "temperature": 0.4})

    def _checks_summary(self, g: GateInput) -> str:
        cites = g.citations
        lines = [
            f"- Số từ nội dung chính (đếm theo khoảng trắng): {g.word_count} (yêu cầu {self.s.editorial.word_count_min}"
            f"-{self.s.editorial.word_count_max})",
            f"- Nguồn xác minh: {g.verified_sources}; mã nguồn đã dùng: {', '.join(cites.citations_used) or 'không'}",
            f"- Số liệu không tìm thấy trong nguồn: {', '.join(cites.unsupported_numbers) or 'không'}",
            f"- Đoạn có số liệu nhưng thiếu mã nguồn: {len(cites.uncited_numeric_paragraphs)}",
            f"- URL/mã nguồn không hợp lệ: {', '.join(cites.fabricated_urls + cites.unknown_ids) or 'không'}",
            f"- Trùng nguyên văn tối đa: {g.overlap.max_ratio:.1%}; "
            f"đoạn chép liền dài nhất: {g.overlap.longest_run_words} từ",
            f"- Văn phong: tỉ lệ bullet {g.readability.list_ratio}, "
            f"đoạn một câu {g.readability.single_sentence_ratio}, "
            f"sáo ngữ: {', '.join(g.readability.cliches) or 'không'}",
            f"- Code: {', '.join(f'#{r.index} {r.language}:{r.status}' for r in g.code) or 'không có'}",
            f"- Heading: {'; '.join(g.heading_problems) or 'đúng phân cấp'}",
        ]
        if g.originality:
            o = g.originality
            lines.append(f"- Tính độc lập: {o.analysis_ratio:.0%} câu là phân tích (không mang mã dữ kiện); "
                         f"nguồn được dựa nhiều nhất: {o.dominant_source or 'không'} ({o.dominant_share:.0%}); "
                         f"mở bài kiểu bản tin: {'có' if o.news_style_opening else 'không'}")
        lines.append(g.readability.summary_line())  # số đo văn phong (sáo ngữ, lặp ý, câu mở đầu lặp…) cho reviewer
        if g.unsourced_identifiers:
            lines.append("- Tên kỹ thuật không có trong nguồn nào (kiểm tra có bịa/gõ sai không): "
                         + ", ".join(g.unsourced_identifiers[:6]))
        formula = getattr(g.readability, "formula_headings", [])
        if formula:
            lines.append("- Heading theo khuôn giật tít/công thức: " + " | ".join(formula[:4]))
        return "\n".join(lines)

    # ------------------------------------------------------------------ full article
    def write_article(self, cluster: TopicCluster, dossier: ResearchDossier, analysis: TopicAnalysis | None,
                      strategy: EditorialStrategy, runner: StageRunner, *, topics_left: int = 1) -> GeneratedArticle:
        e = self.s.editorial
        mode = self.mode(topics_left)
        links = self._article_links(cluster, strategy)
        ctx = self._base_context(cluster)
        ctx.update({
            "_dossier": dossier,
            "strategy_json": ctxb.strategy_json(strategy),
            "dossier_json": ctxb.dossier_json(dossier),
            "source_list": ctxb.source_list(dossier),
            "internal_links": ctxb.internal_links_ctx(links),
            "topic_analysis_json": analysis.model_dump_json() if analysis else "",
            "blogger_labels": self._blogger_labels(cluster),
            # Writer chèn mẫu nguyên văn bằng [[CODE:C#]] (Python thay bằng đúng từng byte + ghi nguồn).
            "code_samples_block": ctxb.code_samples_block(dossier, max_chars=self.s.research.code_samples_max_chars),
        })
        raw_body = self.write_body(ctx, strategy, runner)
        revision_count = 0
        notes: list[str] = []  # lỗi AI giữa chừng -> ghi lại cho biên tập viên, không bỏ bản nháp
        # Reviewer được xem trích đoạn nguồn để phát hiện bài dịch/viết lại (không chỉ so với dossier).
        # Reviewer cần đủ dài để nhận ra bài dịch/viết lại theo trình tự của cả bài nguồn, không chỉ đoạn mở.
        review_snippets = ctxb.source_snippets(dossier, chars=self.s.research.review_chars_per_source)
        critical: CriticalReview | None = None
        critical_for: str | None = None  # bản nháp mà `critical` đang đánh giá
        if mode == "full":
            critical, critical_for = self._critical(ctx, raw_body, runner, review_snippets, notes), raw_body
            if critical and (critical.verdict == "revise" or critical.paraphrase_risk == "high") \
                    and revision_count < self.s.ai.max_revisions:
                issues = [f"[{i.severity}] {i.problem} → {i.fix or 'sửa cho chính xác'}" for i in critical.issues
                          if i.severity in ("critical", "major")] + \
                         [f"Tuyên bố thiếu căn cứ: {c}" for c in critical.unsupported_claims[:5]] + \
                         [f"Lỗ hổng lập luận — bổ sung lý do/bằng chứng hoặc bỏ kết luận: {g}"
                          for g in critical.logic_gaps[:3]] + \
                         [f"Đoạn giống diễn đạt lại nguồn — viết lại bằng phân tích riêng: {e}"
                          for e in critical.paraphrase_evidence[:4]]
                try:
                    raw_body = self.write_body(ctx, strategy, runner, revision={
                        "number": revision_count + 1, "issues": issues, "previous": raw_body,
                        "previous_words": count_markdown_words(raw_body)})
                    revision_count += 1
                except (AIProviderError, AIInvalidOutput) as exc:
                    notes.append(f"Không sửa được bài theo Critical Reviewer: {exc}")
        best: tuple[tuple[int, int, float], GeneratedArticle] | None = None
        bonus_used = False  # một lượt "phát triển mục mỏng" thêm ngoài max_revisions (không viết lại bài)
        while True:
            if mode == "full" and critical_for != raw_body:
                # Bản nháp mới -> phản biện lại; nhận xét cũ không còn đúng với bản đã sửa.
                critical, critical_for = self._critical(ctx, raw_body, runner, review_snippets, notes), raw_body
            body, sanitize_report = sanitize_body(raw_body, dossier, links)
            raw_citations = analyze_citations(raw_body, dossier, allowed_internal_ids={link.lid for link in links})
            code_results = validate_code_blocks(body, ensure_code_registry(dossier))
            word_count = count_markdown_words(body)
            readability = analyze_readability(body)
            overlap = verbatim_overlap(body, [(s.sid, s.text) for s in dossier.sources if s.text],
                                       n=e.verbatim_ngram_size)
            originality = analyze_originality(body, official_sources=official_source_ids(dossier))
            technical = check_technical_examples(body, dossier, required=self._technical_required(cluster, strategy,
                                                                                                    dossier),
                                                 sanitize_report=sanitize_report)
            pre_gate = GateInput(
                article_id="", word_count=word_count, title=check_title(cluster.title), slug="x", meta=None,
                meta_candidates=[], metadata_errors=[], citations=raw_citations, overlap=overlap,
                readability=readability, code=code_results, html_problems=[], heading_problems=heading_problems(body),
                duplicate=DuplicateVerdict(), verified_sources=independent_source_count(dossier),
                originality=originality,
            )
            ctx_review = {**ctx, "article": body, "checks_summary": self._checks_summary(pre_gate),
                          "metadata_json": "{}", "source_snippets": review_snippets,
                          "code_samples_block": self._review_code_block(ctx)}
            ai_review: AIQualityReview | None = None
            try:
                if mode == "economy":
                    # Luôn phản biện lại bản nháp hiện tại (kể cả sau khi sửa) cùng lượt với SEO + chấm điểm.
                    stages = ["critical_reviewer", "seo_editor", "quality_reviewer"]
                    extra = "## Chiến lược nội dung\n" + ctx["strategy_json"] + \
                        "\n\n## Liên kết nội bộ khả dụng\n" + \
                        "\n".join(f"- {link['lid']}: {link['title']}" for link in ctx["internal_links"])
                    out = runner.run_combined(stages, STAGE_MODELS, ctx_review, user_stage="quality_reviewer",
                                              schema=combined_schema(stages), extra_user=extra)
                    critical = out["critical_reviewer"]  # type: ignore[assignment]
                    seo, meta, meta_checks = self._resolve_meta(ctx_review, runner, out["seo_editor"],  # type: ignore[arg-type]
                                                                strategy.primary_keyword)
                    ai_review = out["quality_reviewer"]  # type: ignore[assignment]
                else:
                    seo, meta, meta_checks = self._seo_stage(ctx_review, runner, strategy.primary_keyword)
            except (AIProviderError, AIInvalidOutput) as exc:
                if best is not None:
                    notes.append(f"Dừng sửa bài do lỗi AI ở bước SEO/đánh giá: {exc}")
                    break
                notes.append(f"SEO Editor không chạy được ({exc}) — tiêu đề/từ khóa lấy tạm từ chiến lược nội dung, "
                             "cần biên tập viên hoàn thiện metadata.")
                seo, meta, meta_checks = self._fallback_seo(cluster, strategy), None, []
                if mode == "economy":
                    critical = None
            # ---- metadata & xuất bản thử để kiểm tra
            title_check = check_title(seo.title, preferred_min=e.title_preferred_min,
                                      preferred_max=e.title_preferred_max, primary_keyword=seo.primary_keyword)
            if not title_check.valid:
                for alternative in seo.title_alternatives:
                    alt_check = check_title(alternative, preferred_min=e.title_preferred_min,
                                            preferred_max=e.title_preferred_max, primary_keyword=seo.primary_keyword)
                    if alt_check.valid:
                        title_check = alt_check
                        break
            slug = unique_slug(choose_slug(seo.slug, title_check.title,
                                           keywords=[seo.primary_keyword, *seo.secondary_keywords[:6]]),
                               self.existing_slugs | self._site_slugs())
            chosen_links = [link for link in links if link.lid in set(seo.internal_link_ids)] or links
            final_md, _ = render_article_markdown(
                body, dossier, links, code_results, citation_style=self.config.blogger.html.citation_style,
                references_heading=self.config.blogger.html.references_heading,
                ai_disclosure=e.ai_disclosure.text if e.ai_disclosure.enabled else None,
            )
            html = self.renderer.render(final_md)
            article_id = self._article_id(cluster)
            content_hash = sha256_hex(markdown_to_plain(body))
            duplicate = self.detector.check_article(
                title=title_check.title, slug=slug, text=markdown_to_plain(body), content_hash=content_hash,
                simhash=simhash64(markdown_to_plain(body)), source_urls=cluster.source_urls(),
                signature=cluster.topic_signature, exclude_ids=self._dedup_excludes(cluster),
            )
            gate_input = GateInput(
                article_id=article_id, word_count=word_count, title=title_check, slug=slug, meta=meta,
                meta_candidates=meta_checks, metadata_errors=[], citations=raw_citations, overlap=overlap,
                readability=readability, code=code_results, html_problems=validate_html(html),
                heading_problems=heading_problems(body), duplicate=duplicate,
                verified_sources=independent_source_count(dossier),
                keyword_placement=keyword_placement(body, seo.primary_keyword), critical=critical,
                revision_count=revision_count, originality=originality, technical=technical,
                critical_required=True,  # full & economy đều phản biện bản nháp hiện tại; thiếu -> needs_review
                topic_terms=topic_terms(dossier, title=cluster.title, entities=cluster.entities),
                content_type=strategy.content_type, category=cluster.category or "",
                code_plan=strategy.code_plan, prompt_plan=strategy.prompt_plan,
                publish_lint=lint_published_markdown(final_md, source_ids={s.sid for s in dossier.sources}),
                unsourced_identifiers=unsourced_identifiers(body, dossier),
            )
            if mode == "full":
                metadata_preview = {"title": title_check.title, "slug": slug,
                                    "meta_description": meta.text if meta else None,
                                    "primary_keyword": seo.primary_keyword, "category": cluster.category}
                try:
                    ai_review = runner.run_json("quality_reviewer", AIQualityReview, {
                        **ctx_review, "checks_summary": self._checks_summary(gate_input),
                        "metadata_json": str(metadata_preview)})
                except (AIProviderError, AIInvalidOutput) as exc:
                    notes.append(f"Quality Reviewer không chạy được cho bản nháp này: {exc}")
            gate_input.ai_review = ai_review
            report = self.gate.evaluate(gate_input)
            report.manual_review_items.extend(sanitize_report.as_notes())
            if meta is None and meta_checks:
                # Không có phương án hợp lệ: đưa phương án gần đạt nhất cho chủ website chỉnh tay (metadata để trống).
                near = "; ".join(f"({c.length} ký tự) {c.text}" for c in meta_checks[:2] if c.text)
                report.manual_review_items.append(
                    f"Meta description chưa đạt {e.meta_description_min}–{e.meta_description_max} ký tự — phương án "
                    f"gần đạt nhất để chỉnh tay: {near}")
            article = self._build_article(cluster, dossier, analysis, strategy, seo, title_check.title, slug, meta,
                                          body, final_md, html, code_results, report, chosen_links, runner, mode,
                                          content_hash, duplicate)
            # Giữ bản tốt nhất: đủ bản chấm của AI trước (bản không được chấm "mất" tới 4 lỗi bắt buộc phụ thuộc bản
            # chấm nên trông ít lỗi hơn), rồi ít lỗi bắt buộc nhất, rồi điểm cao nhất (bản sửa có thể tệ hơn bản
            # trước); hòa thì ưu tiên bản mới hơn vì đã xử lý thêm yêu cầu sửa.
            failed = {c.name for c in report.failed_mandatory()}
            rank = (int("ai_reviews_completed" in failed), len(failed), -report.total_score)
            if best is None or rank <= best[0]:
                best = (rank, article)
            if report.passed or not self.router.available():
                break
            if "no_duplicate" in failed:
                # Trùng bài đã viết/đã đăng: viết lại không sửa được (bài vẫn là cùng sự kiện) — E2E #12 tốn ~20
                # request cho 2 lượt sửa một bài chắc chắn bị loại.
                log.info("Bài '%s' trùng %s -> dừng, không sửa", title_check.title, duplicate.matched_title)
                break
            if failed and failed <= UNFIXABLE_BY_WRITER and report.total_score >= report.threshold:
                break  # chỉ còn lỗi metadata/thiếu bản chấm: viết lại nội dung không giúp gì
            # Chỉ còn thiếu độ dài (hụt <= 20%): phát triển 1–2 mục mỏng nhất thay vì viết lại cả bài — viết lại toàn
            # bài thường làm model nhỏ viết NGẮN đi (E2E #6: 1.756 từ sau 2 lần sửa). Được thêm đúng một lượt mở rộng
            # ngoài max_revisions vì không viết lại bài.
            short_only = failed == {"word_count"} and e.word_count_min * 0.8 <= word_count < e.word_count_min
            if revision_count >= self.s.ai.max_revisions and not (short_only and not bonus_used):
                break
            if short_only:
                if revision_count >= self.s.ai.max_revisions:
                    bonus_used = True
                log.info("Bài '%s' chỉ thiếu độ dài (%d/%d từ) -> phát triển các mục mỏng nhất", title_check.title,
                         word_count, e.word_count_min)
                try:
                    longer = self._expand_sections(ctx, runner, raw_body, e.word_count_min - word_count)
                except (AIProviderError, AIInvalidOutput) as exc:
                    notes.append(f"Không phát triển thêm được độ dài bài: {exc}")
                    break
                if longer is None:
                    break
                raw_body = longer
                revision_count += 1
                continue
            issues = self.gate.revision_issues(report, gate_input)
            if word_count < e.word_count_min:
                issues.insert(0, f"ĐỘ DÀI (bắt buộc): bản trước chỉ có {word_count} từ (tối thiểu {e.word_count_min}). "
                                 "Giữ lại các đoạn đã đạt và phát triển đủ độ dài được giao cho từng mục bằng nội dung "
                                 "mới (ví dụ áp dụng cụ thể, các bước làm, trường hợp ngoại lệ, phản biện) — không rút "
                                 "gọn bài, không lặp ý.")
            log.info("Bài '%s' chưa đạt (%.1f điểm, %d từ, lỗi bắt buộc: %s) -> sửa lần %d", title_check.title,
                     report.total_score, word_count, ", ".join(c.name for c in report.failed_mandatory()) or "không",
                     revision_count + 1)
            previous = restore_code_placeholders(body, dossier)
            copied = copied_block_numbers(technical)
            if copied:
                # Bản trước KHÔNG còn khối chép: model nhỏ giữ nguyên khối cũ dù được yêu cầu viết lại.
                blocks = iter_code_blocks(body)
                codes = [blocks[n - 1][1] for n in sorted(copied) if 0 < n <= len(blocks)]
                previous = drop_code_blocks(previous, codes)
                # ... và cũng không còn thấy mẫu nguồn đã chép (nếu không sẽ gõ lại đúng mẫu đó lần nữa).
                ctx["_hidden_samples"] = set(ctx.get("_hidden_samples") or ()) | copied_sample_ids(technical)
                ctx["code_samples_block"] = self._code_block(ctx, 0)
            try:
                raw_body = self.write_body(ctx, strategy, runner, revision={
                    "number": revision_count + 1, "issues": issues, "previous_words": word_count,
                    "previous": previous})
                revision_count += 1
            except (AIProviderError, AIInvalidOutput) as exc:
                notes.append(f"Không thể sửa bài tự động: {exc}")
                break
        assert best is not None
        article = best[1]
        items = article.quality.manual_review_items
        items.extend(n for n in dict.fromkeys(notes) if n not in items)
        return article

    def _expand_sections(self, ctx: dict, runner: StageRunner, raw_body: str, deficit: int) -> str | None:
        """Develop the 1–2 thinnest H2 sections (never the closing one) by about ``deficit`` words in total and splice
        them back; None when the article has no section to develop. A section only replaces the old one when the
        new text is longer and keeps its heading."""
        lines = raw_body.split("\n")
        starts = [i for i, line in enumerate(lines) if re.match(r"^##\s+\S", line)]
        if len(starts) < 2:
            return None
        bounds = [(start, starts[n + 1] if n + 1 < len(starts) else len(lines)) for n, start in enumerate(starts)]
        candidates = bounds[:-1]  # mục cuối là kết bài: không kéo dài
        sized = sorted(candidates, key=lambda b: count_markdown_words("\n".join(lines[b[0]:b[1]])))
        chosen = sorted(sized[:1 if deficit <= 200 else 2])
        share = deficit // len(chosen) + 80
        replacements: dict[tuple[int, int], list[str]] = {}
        for start, end in chosen:
            heading = re.sub(r"^##\s+", "", lines[start]).strip()
            existing = "\n".join(lines[start:end]).strip()
            current = count_markdown_words(existing)
            part = {"index": 2, "total": 3, "sections": [{"level": 2, "heading": heading}],
                    "previous_tail": truncate_on_word("\n".join(lines[max(0, start - 12):start]), 900),
                    "target_words": current + share, "existing": existing}
            budget = min(self.router.max_output_capacity(),
                         int((current + share) * self.s.ai.tokens_per_word_vi * 1.3) + 600)
            text = runner.run_markdown("expert_writer", {**ctx, "part": part}, max_output_tokens=budget).text.strip()
            text = re.sub(r"^#\s+.*\n+", "", text)  # tiêu đề bài (H1) lỡ viết lại
            if not re.match(r"^##\s+\S", text):
                text = f"## {heading}\n\n{text}"
            later = [m.start() for m in re.finditer(r"^##\s+\S", text, re.M)][1:]
            if later:
                text = text[:later[0]].rstrip()  # chỉ nhận đúng mục được giao, không nhận mục H2 mới
            if count_markdown_words(text) > current:
                replacements[(start, end)] = [*normalize_citation_markers(text).split("\n"), ""]
        if not replacements:
            return None
        out: list[str] = []
        index = 0
        for (start, end), new in sorted(replacements.items()):
            out.extend(lines[index:start])
            out.extend(new)
            index = end
        out.extend(lines[index:])
        return "\n".join(out).strip() + "\n"

    def _critical(self, ctx: dict, body: str, runner: StageRunner, snippets: str,
                  notes: list[str]) -> CriticalReview | None:
        try:
            return runner.run_json("critical_reviewer", CriticalReview,
                                   {**ctx, "article": body, "source_snippets": snippets,
                                    "code_samples_block": self._review_code_block(ctx)})
        except (AIProviderError, AIInvalidOutput) as exc:
            notes.append(f"Critical Reviewer không chạy được cho bản nháp này: {exc}")
            return None

    def _review_code_block(self, ctx: dict) -> str:
        """Reviewers only need to recognise copied/retyped samples (Python measures copying exactly): a smaller
        sample block than the writer's saves ~2-3K input tokens per review request (free-tier TPM)."""
        dossier = ctx.get("_dossier")
        if dossier is None:
            return ctx.get("code_samples_block", "")
        return ctxb.code_samples_block(dossier, max_chars=min(REVIEW_CODE_CHARS,
                                                              self.s.research.code_samples_max_chars))

    @staticmethod
    def _fallback_seo(cluster: TopicCluster, strategy: EditorialStrategy) -> SEOPackage:
        """Metadata tạm khi SEO Editor lỗi — bài vẫn được lưu (needs_review) thay vì mất bản nháp."""
        return SEOPackage(title=cluster.title, primary_keyword=strategy.primary_keyword,
                          secondary_keywords=strategy.secondary_keywords, search_intent=strategy.search_intent,
                          long_tail_keywords=strategy.long_tail_keywords, related_entities=strategy.related_entities)

    @staticmethod
    def _technical_required(cluster: TopicCluster, strategy: EditorialStrategy, dossier: ResearchDossier) -> bool:
        """Bài bắt buộc có ví dụ code/prompt: hướng dẫn, bài về prompt, chiến lược đã hứa code/prompt, hoặc bài
        lập trình/thiết kế web mà nguồn có code mẫu (người đọc kỳ vọng thấy code thật)."""
        if strategy.content_type in ("tutorial", "prompt_guide") or strategy.code_plan or strategy.prompt_plan:
            return True
        if cluster.category == "prompt-engineering":
            return True
        return cluster.category in ("programming", "web-design") and bool(ensure_code_registry(dossier))

    def _site_slugs(self) -> set[str]:
        """Slug của bài đã có trên website — bài mới không được trùng liên kết cố định."""
        return {_slug_from_url(post.url) for post in self.site_index.posts} - {""}

    # ------------------------------------------------------------------ assembly
    def _blogger_labels(self, cluster: TopicCluster) -> list[str]:
        cat = self.categories.get(cluster.category or "")
        track = self._track(cluster)
        labels = [*(track.blogger_labels if track else []), *(cat.blogger_labels if cat else [])]
        return list(dict.fromkeys(labels))

    def _article_id(self, cluster: TopicCluster) -> str:
        keys = sorted(url_key(u) for u in cluster.source_urls())[:5]
        return short_hash(f"{self.target_date.isoformat()}|{cluster.event_fingerprint}|{'|'.join(keys)}", 12)

    def _build_article(self, cluster, dossier, analysis, strategy, seo: SEOPackage, title: str, slug: str,
                       meta: MetaCheck | None, body: str, final_md: str, html: str, code_results, report,
                       links: list[InternalLink], runner: StageRunner, mode: str, content_hash: str,
                       duplicate: DuplicateVerdict) -> GeneratedArticle:
        now = utcnow()
        e = self.s.editorial
        verified = dossier.verified_sources()
        research_conf = min(1.0, independent_source_count(dossier) / max(1, self.s.research.min_sources))
        confidence = round(0.4 * research_conf + 0.3 * cluster.trend.data_completeness
                           + 0.3 * (report.total_score / 100), 3)
        writer = next((r for r in reversed(runner.log.records) if r.stage.startswith("expert_writer") and r.provider),
                      None)
        tags = list(dict.fromkeys([*self._blogger_labels(cluster), *seo.tags]))[:8]
        category = self.categories.get(cluster.category or "")
        metadata = ArticleMetadata(
            id=self._article_id(cluster),
            title=title,
            slug=slug,
            meta_description=meta.text if meta else "",
            author=self.s.project.author,
            website=self.s.project.website,
            language="vi",
            category=cluster.category or "uncategorized",
            category_name=category.name_vi if category else None,
            tags=tags,
            primary_keyword=seo.primary_keyword or strategy.primary_keyword,
            secondary_keywords=seo.secondary_keywords or strategy.secondary_keywords,
            long_tail_keywords=seo.long_tail_keywords or strategy.long_tail_keywords,
            related_entities=seo.related_entities or strategy.related_entities,
            search_intent=seo.search_intent or strategy.search_intent,
            excerpt=truncate_on_word(seo.excerpt, 240) if seo.excerpt else "",
            created_at=now,
            updated_at=now,
            source_urls=[s.canonical_url for s in verified],
            source_count=len(verified),
            view_count=cluster.trend.view_count,
            trend_score=cluster.trend.trend_score,
            popularity_method=cluster.trend.popularity_method,
            confidence_score=confidence,
            quality_score=report.total_score,
            word_count=count_markdown_words(body),
            meta_description_length=meta.length if meta else 0,
            ai_provider=writer.provider if writer else None,
            ai_model=writer.model if writer else None,
            content_hash=content_hash,
            suggested_internal_links=links,
            featured_image_prompt=seo.featured_image_prompt,
            featured_image_alt=seo.featured_image_alt,
            status=report.status,
            topic_id=cluster.cluster_id,
            run_id=self.run_id,
            blogger_labels=self._blogger_labels(cluster),
            is_update=(cluster.dedup.verdict == "update") if cluster.dedup else False,
            data_completeness=cluster.trend.data_completeness,
            content_type=strategy.content_type,
            track=cluster.track,
            track_name=self._track(cluster).name_vi if self._track(cluster) else None,
            code_verification={f"block_{r.index}": {"language": r.language, "status": r.status, "kind": r.kind}
                               for r in code_results},
            ai_disclosure=e.ai_disclosure.text if e.ai_disclosure.enabled else None,
            stage_mode=mode,
            ai_usage={"requests": runner.log.requests(), "providers": runner.log.providers(),
                      "models": runner.log.models(),
                      "input_tokens": sum(r.input_tokens for r in runner.log.records),
                      "output_tokens": sum(r.output_tokens for r in runner.log.records)},
        )
        code_files, prompt_files = extract_code_and_prompts(code_results, ensure_code_registry(dossier))
        return GeneratedArticle(
            metadata=metadata, markdown_body=body, markdown=final_md, html=html, dossier=dossier, quality=report,
            strategy=strategy, topic_analysis=analysis, seo=seo, code_files=code_files, prompt_files=prompt_files,
            citation_map=citation_map(body, dossier),
        )

    # ------------------------------------------------------------------ entry point
    @staticmethod
    def _dedup_excludes(cluster: TopicCluster) -> set[str]:
        """References the article must not be compared with: its own topic and, for an "update" topic, the article
        it updates (the article-level check has no "update" verdict -> every update was rejected as a duplicate)."""
        excludes = {cluster.cluster_id}
        if cluster.dedup and cluster.dedup.verdict == "update" and cluster.dedup.matched_id:
            excludes.add(cluster.dedup.matched_id)
        return excludes

    def prewrite_duplicate(self, cluster: TopicCluster, dossier: ResearchDossier,
                           strategy: EditorialStrategy) -> DuplicateVerdict | None:
        """Duplicate of an article already written/published, judged from the researched event and the planned angle
        BEFORE the writer runs. The topic check only sees source titles (often English); the Vietnamese article
        check found "same event" only after writing + 2 revisions (E2E #12: Google Search Console AI report)."""
        text = " ".join([dossier.main_event, dossier.what_is_new_today, strategy.angle, strategy.thesis,
                         *(s.heading for s in strategy.sections)])
        verdict = self.detector.check_article(
            title=(dossier.main_event or cluster.title)[:160], slug="", text=text, content_hash="", simhash=0,
            source_urls=cluster.source_urls(),
            signature=[strategy.primary_keyword, *strategy.secondary_keywords, *strategy.related_entities],
            exclude_ids=self._dedup_excludes(cluster),
        )
        if verdict.verdict == "duplicate" and verdict.matched_scope in ("history", "recent", "site"):
            return verdict
        return None

    def process(self, cluster: TopicCluster, dossier: ResearchDossier, *, research_only: bool = False,
                topics_left: int = 1) -> TopicOutcome:
        outcome = TopicOutcome(cluster=cluster, status="failed", dossier=dossier)
        runner = StageRunner(self.router, self.prompts, outcome.stage_log)
        # Chỉ nguồn có toàn văn mới tính đủ căn cứ để viết; tóm tắt RSS/trang bị chặn chỉ là siêu dữ liệu.
        verified = independent_source_count(dossier)
        if verified < self.s.research.min_sources_to_write and not research_only:
            outcome.status = "insufficient_research"
            outcome.reason = (f"chỉ {verified} nguồn xác minh có toàn văn (< {self.s.research.min_sources_to_write})"
                              " — không viết bài thiếu căn cứ")
            return outcome
        if not self.router.available():
            outcome.status = "researched" if research_only else "pending_ai"
            outcome.reason = "Không có AI provider khả dụng (chưa cấu hình hoặc hết quota) — chỉ lưu nghiên cứu."
            return outcome
        try:
            analysis, dossier, strategy = self.research_stages(cluster, dossier, runner, topics_left=topics_left)
            self._apply_track(cluster, strategy)
            outcome.analysis, outcome.dossier, outcome.strategy = analysis, dossier, strategy
            if analysis is not None and analysis_rejects(analysis):
                outcome.status = "skipped"
                why = analysis.reason
                track = self._track(cluster)
                if not analysis.is_new_today:
                    why = (f"nội dung không còn mới/không còn đúng hoặc aHí đã đề cập ({track.name_vi}) — {why}"
                           if track and track.evergreen else
                           f"không có diễn biến mới trong {track.window_hours if track else 24} giờ qua — {why}")
                elif analysis.worth_writing and analysis.analysis_potential < 5:
                    why = f"chất liệu cho phân tích độc lập thấp ({analysis.analysis_potential:g}/10) — {why}"
                outcome.reason = f"Topic Analyst loại chủ đề: {why}"
                return outcome
            if research_only or strategy is None:
                outcome.status = "researched"
                return outcome
            duplicate = self.prewrite_duplicate(cluster, dossier, strategy)
            if duplicate is not None:
                outcome.status = "skipped"
                outcome.reason = (f"trùng {duplicate.matched_scope} {duplicate.matched_title!r} "
                                  f"({'; '.join(duplicate.reasons[:2])}) — phát hiện trước khi viết")
                return outcome
            outcome.article = self.write_article(cluster, dossier, analysis, strategy, runner, topics_left=topics_left)
            self.existing_slugs.add(outcome.article.metadata.slug)
            outcome.status = "article"
            return outcome
        except NoProviderAvailable as exc:
            if self.router.available() and not getattr(exc, "exhausted", False):
                # Lỗi riêng của chủ đề này (request quá lớn, lỗi tạm thời) — các chủ đề sau vẫn được xử lý.
                outcome.status = "failed"
                outcome.reason = f"AI không xử lý được chủ đề này: {exc}"[:500]
                return outcome
            outcome.status = "pending_ai"
            outcome.reason = str(exc)[:500]
            return outcome
        except (AIProviderError, AIInvalidOutput) as exc:
            outcome.status = "failed"
            outcome.reason = f"{type(exc).__name__}: {exc}"[:500]
            return outcome
