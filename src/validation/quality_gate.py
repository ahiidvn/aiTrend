"""Final Quality Gate: Python checks + AI reviewer scores -> QualityReport (spec §14).

Scoring (100): Originality 20, Factual accuracy 20, Research 15, Expert analysis 15,
Practical usefulness 10, Writing 10, SEO 10. AI reviewer scores the qualitative
criteria; Python computes SEO and applies objective caps (unsupported statistics,
verbatim overlap, source count, style violations). An article is accepted only with
score >= threshold AND every mandatory check passing. The score is internal — it is
not a Google metric — and AI-detection scores are never used.

"Technically generated" is not "editorially acceptable": besides the spec's mandatory conditions the gate
measures (in Python, see readability/copyright/citations) generic AI boilerplate, padding by repetition,
cross-language retelling of one source, fabricated attributions, promised-but-missing code and missing
technical examples. Objective, clearly measured defects are mandatory; softer signals are advisory checks
that cap the AI's scores and produce concrete revision instructions. Free models inflate scores, so a
top-band score (>= 90% of a criterion's maximum) also needs a verbatim quote from the article as evidence.

Status decisions ("rejected" vs "needs_review") are made from structured, Python-measured
facts only (dangerous code, measured verbatim copying, duplicates, very low score) — never
from words inside AI free text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from src.core.config import EditorialSettings
from src.core.models import (
    AIQualityReview,
    CheckResult,
    CriterionScore,
    CriticalReview,
    DuplicateVerdict,
    QualityReport,
)
from src.seo.meta import MetaCheck
from src.seo.slug import is_valid_slug
from src.seo.title import TitleCheck
from src.utils.text import normalize_for_match
from src.validation.citations import CitationReport
from src.validation.code_validator import CodeBlockResult
from src.validation.copyright import OverlapReport
from src.validation.originality import OriginalityReport, topic_relevance
from src.validation.published import PublishLint
from src.validation.readability import ReadabilityReport
from src.validation.technical import MIN_PROMPT_ELEMENTS, is_text_diagram

if TYPE_CHECKING:  # module của phần kiểm tra ví dụ kỹ thuật; chỉ cần cho chú thích kiểu
    from src.validation.technical import TechnicalReport

MAX = {
    "originality_added_value": 20, "factual_accuracy": 20, "research_quality": 15,
    "expert_analysis": 15, "practical_usefulness": 10, "writing_quality": 10, "seo_quality": 10,
}
LABELS = {
    "originality_added_value": "Originality & Added Value", "factual_accuracy": "Factual Accuracy",
    "research_quality": "Research Quality", "expert_analysis": "Expert Analysis",
    "practical_usefulness": "Practical Usefulness", "writing_quality": "Writing Quality",
    "seo_quality": "SEO Quality",
}
# Chống chấm điểm "nể nang": điểm >= TOP_BAND * tối đa cần trích dẫn bằng chứng có thật trong bài.
# Prompt Quality Reviewer yêu cầu evidence cho MỌI khóa chấm ở mốc cao nhất — Python kiểm tra đủ các khóa đó
# (trước đây bỏ sót factual_accuracy/research/writing: E2E "b4" lọt draft nhờ 20/20 Factual không bằng chứng).
EVIDENCE_KEYS = ("originality_added_value", "factual_accuracy", "research_quality", "expert_analysis",
                 "practical_usefulness", "writing_quality")
TOP_BAND = 0.9
UNEVIDENCED_CAP = 0.85
# Bản chấm KHÔNG có trường evidence (mô hình bỏ qua yêu cầu) cũng bị hạ điểm ở tiêu chí điểm rất cao: kiểm thử
# E2E cho thấy reviewer "dễ dãi" không kèm bằng chứng đã đưa được một bài dịch khéo (có trích dẫn + vài câu chính
# kiến, Critical Reviewer qua loa) lên draft 89,5 khi chỉ cảnh báo.
CAP_WITHOUT_EVIDENCE = True
# Ngưỡng văn mẫu/chiều sâu (hiệu chỉnh bằng tests/test_qa_editorial_*.py — bài tốt không chạm ngưỡng nào).
BOILERPLATE_MANDATORY_SIGNALS = 2  # hoặc >= 3 sáo ngữ "cứng" (persona đã cấm đích danh)
HARD_CLICHE_MANDATORY = (6, 2.5)  # số lần, mật độ /1.000 từ
REPETITION_MANDATORY = 0.12
REPETITION_ADVISORY = 0.05
TRANSITION_RATIO = 0.15
TRANSITION_SINGLE = 5
QUESTIONS_MIN = 4
HEDGE_PER_1K = 6.0
INTENSIFIER_PER_1K = 5.0  # "hoàn toàn/tuyệt đối/triệt để/cực kỳ…" (bài tốt trong bộ kiểm thử: <= 2/1.000 từ)
INTENSIFIER_MIN = 6
BOLD_PER_1K = 6.0
SOFT_PER_1K = 8.0
GENERIC_SECTION_SHARE = 0.3
MIN_STANCE_SENTENCES = 2
MAX_SELF_FORMULA = 3  # câu khuôn tự xưng tối đa mỗi bài
EDITORIAL_MINIMUM_FAILURES = 3  # >= N kiểm tra biên tập (văn phong/chiều sâu/giọng) cùng trượt -> bắt buộc sửa
TECH_CATEGORIES = frozenset({"prompt-engineering", "programming", "web-design", "blogger"})
TECH_CONTENT_TYPES = frozenset({"tutorial", "prompt_guide"})
# Trừ điểm CỘNG DỒN theo từng kiểm tra khuyến nghị trượt (trần = tối đa - tổng trừ): nhiều lỗi nhỏ cộng lại
# không thể vẫn được 9-10/10 chỉ vì AI reviewer "nể nang".
PENALTIES: dict[str, dict[str, float]] = {
    "style_cliches": {"writing_quality": 1.5},
    "style_ai_phrases": {"writing_quality": 1.5},
    "style_opening_closing": {"writing_quality": 1.5, "practical_usefulness": 1},
    "style_sentence_openers": {"writing_quality": 1},
    "style_rhetorical_questions": {"writing_quality": 1},
    "style_hedging": {"writing_quality": 1, "expert_analysis": 1},
    "style_intensifiers": {"writing_quality": 1},
    "style_heading_formula": {"writing_quality": 1, "seo_quality": 0.5},
    "style_text_diagrams": {"writing_quality": 1, "practical_usefulness": 0.5},
    "vague_evidence": {"factual_accuracy": 1.5},
    "technical_terms_sourced": {"factual_accuracy": 1.5},
    "style_formatting": {"writing_quality": 1},
    "style_lists": {"writing_quality": 1.5},
    "style_paragraphs": {"writing_quality": 1.5},
    "depth_specifics": {"expert_analysis": 2, "practical_usefulness": 2},
    "depth_argument": {"expert_analysis": 3, "originality_added_value": 2},
    "voice_editorial_stance": {"originality_added_value": 2, "expert_analysis": 2},
    "voice_self_reference": {"writing_quality": 1},
    "originality_analysis_ratio": {"originality_added_value": 3, "expert_analysis": 2},
    "originality_source_balance": {"originality_added_value": 2},
    "originality_source_order": {"originality_added_value": 3},
    "originality_opening": {"writing_quality": 1},
    "topic_focus": {"originality_added_value": 2, "practical_usefulness": 2},
    "attribution_verified": {"factual_accuracy": 2},
    "technical_examples_quality": {"practical_usefulness": 2, "originality_added_value": 1},
    "prompt_structure_complete": {"practical_usefulness": 1.5},
    "prompt_chain": {"practical_usefulness": 1, "originality_added_value": 0.5},
    "critical_review_major_issues": {"expert_analysis": 1.5},
    "published_text_clean": {"writing_quality": 1},
}
EDITORIAL_CHECKS = frozenset(name for name in PENALTIES if name.startswith(("style_", "depth_", "voice_")))


@dataclass
class GateInput:
    article_id: str
    word_count: int
    title: TitleCheck
    slug: str
    meta: MetaCheck | None
    meta_candidates: list[MetaCheck]
    metadata_errors: list[str]
    citations: CitationReport
    overlap: OverlapReport
    readability: ReadabilityReport
    code: list[CodeBlockResult]
    html_problems: list[str]
    heading_problems: list[str]
    duplicate: DuplicateVerdict
    verified_sources: int
    keyword_placement: dict[str, bool] = field(default_factory=dict)
    ai_review: AIQualityReview | None = None
    critical: CriticalReview | None = None  # phải là bản phản biện của CHÍNH bản nháp đang chấm
    revision_count: int = 0
    originality: OriginalityReport | None = None
    publish_lint: PublishLint | None = None  # lint_published_markdown(final_md) — văn bản người đọc thấy
    # check_technical_examples(body, dossier, required=...) — None khi pipeline chưa tính (dùng dự phòng bên dưới)
    technical: TechnicalReport | None = None
    # True khi pipeline chạy chế độ có Critical Reviewer: thiếu bản phản biện -> needs_review (không bao giờ đạt)
    critical_required: bool = False
    # originality.topic_terms(dossier, title=cluster.title, entities=cluster.entities) — kiểm tra lệch chủ đề
    topic_terms: list[str] = field(default_factory=list)
    # Dự phòng khi chưa có ``technical``: chiến lược/danh mục cho biết bài có bắt buộc ví dụ kỹ thuật không
    content_type: str = ""  # strategy.content_type
    category: str = ""  # cluster.category
    code_plan: str | None = None  # strategy.code_plan
    prompt_plan: str | None = None  # strategy.prompt_plan
    # technical.unsourced_identifiers(body, dossier): tên API/cờ/tệp trong văn xuôi không có ở nguồn nào
    unsourced_identifiers: list[str] = field(default_factory=list)


def evidence_verified(quote: str | None, article_plain: str) -> bool:
    """A reviewer's evidence quote really comes from the article (accent/punctuation-insensitive; "…" may
    elide words). Without the article text only a non-trivial quote is required."""
    text = re.sub(r"\[(?:S|L)\d+\]", " ", quote or "")
    fragments = [normalize_for_match(f) for f in re.split(r"\.\.\.|…|\[\.\.\.\]", text)]
    fragments = [f for f in fragments if len(f.split()) >= 4]
    if not fragments or sum(len(f.split()) for f in fragments) < 6:
        return False
    if not article_plain:
        return True
    hay = f" {normalize_for_match(article_plain)} "
    return all(f" {fragment} " in hay for fragment in fragments)


def _attr(obj: Any, name: str, default: Any) -> Any:
    value = getattr(obj, name, default)
    return default if value is None else value


class QualityGate:
    def __init__(self, settings: EditorialSettings, *, min_sources_to_write: int = 2):
        self.s = settings
        self.min_sources = min_sources_to_write

    def _measured_copying(self, g: GateInput) -> bool:
        return g.overlap.max_ratio > self.s.max_verbatim_overlap_ratio or \
            g.overlap.longest_run_words > self.s.max_quote_words

    def _dominance_flag(self, g: GateInput) -> bool:
        """Heavy reliance on one NON-official source (relying on the official docs is good practice)."""
        o = g.originality
        return bool(o and g.verified_sources >= 3 and o.citations_total >= 4
                    and o.dominant_share > self.s.max_source_dominance and not o.dominant_is_official)

    # ------------------------------------------------------------------ measured signals
    @staticmethod
    def _technical_state(g: GateInput) -> tuple[bool, int, int, str] | None:
        """(required, code_blocks, prompt_blocks, basis) from ``technical`` or, when it is absent, from the
        strategy/category fields (contract: technical categories, tutorials and prompt guides need examples)."""
        t = g.technical
        if t is not None:
            return (bool(_attr(t, "required", False)), int(_attr(t, "code_blocks", 0)),
                    int(_attr(t, "prompt_blocks", 0)), "technical")
        if not (g.content_type or g.category or g.code_plan or g.prompt_plan):
            return None
        required = bool(g.code_plan or g.prompt_plan) or g.content_type in TECH_CONTENT_TYPES \
            or g.category in TECH_CATEGORIES
        code = sum(1 for c in g.code if c.kind == "code")
        prompt = sum(1 for c in g.code if c.kind == "prompt")
        return required, code, prompt, "strategy"

    def _technical_missing(self, g: GateInput) -> bool:
        state = self._technical_state(g)
        return bool(state and state[0] and state[1] + state[2] == 0)

    def _technical_incomplete(self, g: GateInput) -> bool:
        """Technical article whose blocks are all fragments/one-line commands (no complete example)."""
        state = self._technical_state(g)
        complete = _attr(g.technical, "complete_examples", None) if g.technical is not None else None
        return bool(state and state[0] and state[1] + state[2] > 0 and complete == 0)

    @staticmethod
    def _technical_problems(g: GateInput) -> list[str]:
        """Advisory technical problems (missing examples and restricted copies are mandatory checks)."""
        t = g.technical
        if t is None:
            return []
        problems = [p for p in _attr(t, "problems", [])
                    if "không có ví dụ" not in p and "không cho phép" not in p]
        rejected = _attr(t, "rejected_placeholders", [])
        if rejected and not any("placeholder" in p for p in problems):
            problems.append("placeholder không dùng được: " + ", ".join(rejected[:6]))
        retyped = _attr(t, "retyped_reusable", [])
        if retyped and not any("gõ lại" in p for p in problems):
            problems.append("code nguồn bị gõ lại thay vì chèn bằng [[CODE:Cn]]: " + "; ".join(retyped[:3]))
        broken_samples = [f"khối #{c.index} ({c.source_sample})" for c in g.code
                          if c.status == "syntax_error" and getattr(c, "source_sample", None)]
        if broken_samples:
            problems.append("mẫu nguồn chèn nguyên văn là đoạn trích không chạy độc lập: " + ", ".join(broken_samples))
        return problems

    @staticmethod
    def _measured(g: GateInput) -> bool:
        """The readability report was computed from a real body (tests may pass an empty report)."""
        return g.readability.words > 0

    def _boilerplate_failure(self, g: GateInput) -> list[str]:
        r = g.readability
        if not self._measured(g):
            return []
        signals = list(r.boilerplate_signals)
        hits, density = HARD_CLICHE_MANDATORY
        if len(signals) >= 2 or r.ai_phrase_hits >= 3 or (r.ai_phrase_hits >= hits and r.ai_phrase_per_1k >= density):
            return signals or [f"{r.ai_phrase_hits} sáo ngữ: " + ", ".join(r.cliches[:5])]
        return []

    def _padding_failure(self, g: GateInput) -> bool:
        r = g.readability
        return self._measured(g) and (r.repetition_ratio >= REPETITION_MANDATORY or
                                       (r.repeated_words >= 60 and r.effective_words < self.s.word_count_min))

    @staticmethod
    def _opener_overuse(r: ReadabilityReport) -> list[str]:
        return [f"'{k}' x{v}" for k, v in r.transition_openers.items() if v >= TRANSITION_SINGLE]

    @staticmethod
    def _question_overuse(r: ReadabilityReport) -> bool:
        return r.rhetorical_questions >= QUESTIONS_MIN and (
            (r.h2_count and r.question_sections / r.h2_count >= 0.4) or
            (r.words and r.rhetorical_questions * 1000 / r.words >= 2.5))

    @staticmethod
    def _shallow_sections(r: ReadabilityReport) -> bool:
        return len(r.generic_sections) >= 2 or bool(r.h2_count and r.generic_sections
                                                    and len(r.generic_sections) / r.h2_count >= GENERIC_SECTION_SHARE)

    def _evidence_gaps(self, g: GateInput) -> list[str]:
        """Top-band criteria (>= 90% of max) without a verbatim quote that really occurs in the article."""
        ai = g.ai_review
        if ai is None:
            return []
        plain = g.readability.plain
        return [key for key in EVIDENCE_KEYS if float(getattr(ai, key)) >= TOP_BAND * MAX[key]
                and not evidence_verified(ai.evidence.get(key), plain)]

    def _unevidenced(self, g: GateInput) -> list[str]:
        """Gaps that lower the score: the reviewer used the evidence contract (or CAP_WITHOUT_EVIDENCE) but the
        quotes are missing for a top score or do not occur in the article (invented evidence)."""
        if g.ai_review is None or not (g.ai_review.evidence or CAP_WITHOUT_EVIDENCE):
            return []
        return self._evidence_gaps(g)

    # ------------------------------------------------------------------ checks
    def checks(self, g: GateInput) -> list[CheckResult]:
        s = self.s
        r = g.readability
        checks: list[CheckResult] = []

        def add(name: str, passed: bool, details: str = "", mandatory: bool = True, **data: Any) -> None:
            checks.append(CheckResult(name=name, passed=passed, mandatory=mandatory, details=details, data=data))

        meta_problems = g.metadata_errors + g.title.problems
        if not is_valid_slug(g.slug):
            meta_problems.append(f"slug không hợp lệ: {g.slug!r}")
        add("metadata_valid", not meta_problems, "; ".join(meta_problems) or "metadata hợp lệ")
        if g.meta is not None:
            add("meta_description_length", True, f"{g.meta.length} ký tự (NFC): {g.meta.text}",
                length=g.meta.length)
        else:
            measured = "; ".join(f"{c.length} ký tự: {', '.join(c.problems)}" for c in g.meta_candidates[:5])
            add("meta_description_length", False,
                f"không có phương án {s.meta_description_min}-{s.meta_description_max} ký tự hợp lệ ({measured})")
        add("word_count", s.word_count_min <= g.word_count <= s.word_count_max,
            f"{g.word_count} từ (yêu cầu {s.word_count_min}-{s.word_count_max}, đếm theo khoảng trắng)",
            word_count=g.word_count)
        add("no_duplicate", g.duplicate.verdict != "duplicate",
            "không trùng lặp" if g.duplicate.verdict != "duplicate" else
            f"trùng với {g.duplicate.matched_scope}: {g.duplicate.matched_title} ({'; '.join(g.duplicate.reasons)})")
        ai_unsupported = list(g.ai_review.unsupported_claims) if g.ai_review else []
        attributions = list(_attr(g.citations, "unsupported_attributions", []))
        quotes = list(_attr(g.citations, "unsupported_quotes", []))
        facts_ok = not g.citations.unsupported_numbers and not g.citations.uncited_numeric_paragraphs \
            and not ai_unsupported and not attributions and not quotes
        details = []
        if g.citations.unsupported_numbers:
            details.append("số liệu không có trong nguồn: " + ", ".join(g.citations.unsupported_numbers[:8]))
        if g.citations.uncited_numeric_paragraphs:
            details.append(f"{len(g.citations.uncited_numeric_paragraphs)} đoạn có số liệu nhưng thiếu mã nguồn")
        if attributions:
            details.append("viện dẫn tổ chức/nghiên cứu không có trong nguồn: " + " | ".join(attributions[:3]))
        if quotes:
            details.append("lời trích dẫn không truy được về nguồn: " + " | ".join(quotes[:3]))
        if ai_unsupported:
            details.append("AI reviewer: " + " | ".join(ai_unsupported[:3]))
        add("facts_sourced", facts_ok, "; ".join(details) or "dữ kiện quan trọng đều có nguồn")
        fake = g.citations.unknown_ids + g.citations.fabricated_urls + g.citations.invalid_internal_links
        add("no_fabricated_citations", not fake,
            ("trích dẫn/URL không hợp lệ: " + ", ".join(fake[:8])) if fake else "mọi trích dẫn thuộc Source Registry")
        dangerous = [c for c in g.code if c.status == "dangerous"]
        # Mẫu nguồn chèn nguyên văn ([[CODE:Cn]]) thường là đoạn trích không đầy đủ (chỉ thân hàm…): lỗi cú pháp
        # của nó chỉ là cảnh báo; code AI tự viết mà sai cú pháp vẫn là lỗi bắt buộc. Mã nguy hiểm luôn bắt buộc.
        broken = [c for c in g.code if c.status == "syntax_error" and c.kind == "code"
                  and not getattr(c, "source_sample", None)]
        add("code_safe_and_valid", not dangerous and not broken,
            "; ".join([f"khối #{c.index} ({c.language}): {c.status} — {c.message}" for c in dangerous + broken])
            or f"{len(g.code)} khối code/prompt đạt kiểm tra tĩnh", dangerous=len(dangerous))
        copy_problems = []
        if g.overlap.max_ratio > s.max_verbatim_overlap_ratio:
            copy_problems.append(f"trùng nguyên văn {g.overlap.max_ratio:.1%} với {g.overlap.max_ratio_source}")
        if g.overlap.longest_run_words > s.max_quote_words:
            copy_problems.append(f"đoạn chép liền {g.overlap.longest_run_words} từ từ {g.overlap.longest_run_source}")
        if g.ai_review and g.ai_review.copyright_concerns:
            copy_problems.append("AI reviewer: " + " | ".join(g.ai_review.copyright_concerns[:2]))
        copied = list(_attr(g.technical, "copied_restricted", [])) if g.technical is not None else []
        if copied:
            copy_problems.append("code/prompt chép từ mẫu nguồn KHÔNG được phép sao chép: " + "; ".join(copied[:3]))
        add("no_copyright_violation", not copy_problems, "; ".join(copy_problems) or "không phát hiện vi phạm",
            measured=self._measured_copying(g))
        add("html_valid_and_safe", not g.html_problems and not g.heading_problems,
            "; ".join((g.html_problems + g.heading_problems)[:6]) or "HTML hợp lệ, an toàn")
        add("no_fabricated_experience", not r.fabricated_experience,
            ("câu ngụ ý trải nghiệm không có căn cứ: " + " | ".join(r.fabricated_experience[:3]))
            if r.fabricated_experience else "không bịa đặt trải nghiệm")
        foreign = list(_attr(r, "foreign_script", []))
        add("text_integrity", not foreign,
            ("văn bản có ký tự chữ viết lạ (đầu ra AI hỏng): " + " | ".join(foreign[:3])) if foreign
            else "không có ký tự hỏng/chữ viết lạ trong văn xuôi")
        add("research_sources", g.verified_sources >= self.min_sources,
            f"{g.verified_sources} nguồn xác minh (tối thiểu {self.min_sources})")
        # Thiếu bản chấm/phản biện của AI (hết quota, lỗi giữa chừng) không bao giờ được coi là đạt.
        missing_reviews = [name for name, missing in (
            ("Quality Reviewer", g.ai_review is None),
            ("Critical Reviewer", g.critical_required and g.critical is None)) if missing]
        add("ai_reviews_completed", not missing_reviews,
            ("thiếu kết quả " + ", ".join(missing_reviews) + " cho bản nháp này — cần chạy lại hoặc biên tập viên đọc"
             " duyệt") if missing_reviews else "đủ kết quả phản biện và chấm điểm của AI")
        # Lỗi nghiêm trọng (critical) do Critical Reviewer nêu trên CHÍNH bản nháp này phải được sửa.
        critical_issues = [i for i in (g.critical.issues if g.critical else []) if i.severity == "critical"]
        add("critical_issues_resolved", not critical_issues,
            "; ".join(f"[{i.type}] {i.problem}" for i in critical_issues[:4])
            or "Critical Reviewer không nêu lỗi nghiêm trọng")
        # Nội dung độc lập: không phải bản dịch/viết lại bài nguồn (đánh giá kết hợp AI + Python)
        rewrite_reasons = []
        if g.ai_review and g.ai_review.is_rewrite_of_source:
            rewrite_reasons.append("AI reviewer: bài có dấu hiệu là bản dịch/viết lại bài nguồn")
        if g.critical and g.critical.paraphrase_risk == "high":
            evidence = " | ".join(g.critical.paraphrase_evidence[:2])
            rewrite_reasons.append("Critical Reviewer: nguy cơ diễn đạt lại/dịch bài nguồn CAO"
                                   + (f" ({evidence})" if evidence else ""))
        o = g.originality
        # Giữ tiêu chí tỉ trọng nguồn ở đây cả với nguồn chính thức: dịch lại thông cáo chính thức vẫn là viết lại.
        if o and o.paragraphs >= 6 and o.analysis_ratio < s.min_analysis_ratio / 2 \
                and o.dominant_share > s.max_source_dominance:
            rewrite_reasons.append(f"gần như mọi câu chỉ thuật lại dữ kiện (câu phân tích {o.analysis_ratio:.0%}) "
                                   f"và dựa chủ yếu vào {o.dominant_source} ({o.dominant_share:.0%} trích dẫn)")
        if g.overlap.translation_strong:
            rewrite_reasons.append("Python: bài kể lại nguồn theo đúng trình tự — " + g.overlap.translation_note())
        add("independent_content", not rewrite_reasons,
            "; ".join(rewrite_reasons) or "bài có lập luận và giá trị riêng, không phải bản viết lại nguồn")
        if g.publish_lint is not None:
            add("no_internal_codes_published", not g.publish_lint.leaked_codes,
                ("mã nội bộ/placeholder lộ ra bài đăng: " + " | ".join(g.publish_lint.leaked_codes[:4]))
                if g.publish_lint.leaked_codes else "bài đăng không còn mã nguồn nội bộ")
            unsafe = list(_attr(g.publish_lint, "unsafe_html", []))
            add("no_unsafe_html_in_markdown", not unsafe,
                ("HTML/URL nguy hiểm trong bản Markdown: " + " | ".join(unsafe[:4])) if unsafe
                else "Markdown không chứa HTML nguy hiểm")
        # ---- tiêu chuẩn biên tập đo được (bắt buộc khi lỗi khách quan, rõ ràng)
        state = self._technical_state(g)
        if state is not None:
            required, code_blocks, prompt_blocks, basis = state
            samples = _attr(g.technical, "source_samples_available", 0) if g.technical is not None else 0
            missing, incomplete = self._technical_missing(g), self._technical_incomplete(g)
            if missing:
                details = ("bài thuộc loại bắt buộc có ví dụ kỹ thuật (danh mục/kiểu bài/kế hoạch code) nhưng không có "
                           "khối code/prompt nào" + (f"; nguồn có {samples} mẫu" if samples else ""))
            elif incomplete:
                details = (f"{code_blocks} khối code, {prompt_blocks} khối prompt nhưng không có ví dụ hoàn chỉnh nào "
                           "(chỉ lệnh cài đặt/đoạn trích ngắn) — bài kỹ thuật cần ít nhất một ví dụ dùng được ngay")
            else:
                details = (f"{code_blocks} khối code, {prompt_blocks} khối prompt" if required
                           else "không bắt buộc ví dụ kỹ thuật")
            add("technical_examples", not (missing or incomplete), details, basis=basis)
        structured = _attr(g.technical, "structured_prompts", None) if g.technical is not None else None
        prompt_gaps = list(_attr(g.technical, "prompt_gaps", [])) if g.technical is not None else []
        full_prompts = (structured or 0) + len(prompt_gaps)
        if structured is not None and g.content_type == "prompt_guide" and full_prompts:
            add("prompt_structure", structured > 0,
                f"{structured}/{full_prompts} prompt đủ >= {MIN_PROMPT_ELEMENTS}/5 thành phần (vai trò, nhiệm vụ, "
                "biến đầu vào, ràng buộc, định dạng đầu ra)"
                + (f"; {'; '.join(prompt_gaps[:3])}" if prompt_gaps else ""), structured=structured)
        rejected = list(_attr(g.technical, "rejected_placeholders", [])) if g.technical is not None else []
        if g.technical is not None:
            add("code_placeholders_resolved", not rejected,
                ("placeholder mẫu code/prompt bị từ chối (mã không tồn tại hoặc không được phép chèn): "
                 + ", ".join(rejected[:6])) if rejected else "mọi placeholder [[CODE:Cn]] hợp lệ")
        add("promised_examples_present", not r.promised_code_missing,
            ("bài hứa đưa code/prompt nhưng không có khối code ngay sau: " + " | ".join(r.promised_code_missing[:3]))
            if r.promised_code_missing else "không có câu dẫn tới đoạn mã bị thiếu")
        add("prose_structure", not r.bullets_dominate,
            (f"bài chủ yếu là gạch đầu dòng ({r.list_word_share:.0%} số chữ trong bullet, {r.paragraphs} đoạn văn)")
            if r.bullets_dominate else "bài viết bằng đoạn văn có lập luận")
        if g.topic_terms:
            relevance = topic_relevance(r.plain or "", g.topic_terms)
            add("topic_relevance", not relevance.off_topic or not self._measured(g),
                f"bài dùng {len(relevance.matched)}/{len(relevance.matched) + len(relevance.missing)} thuật ngữ của "
                f"chủ đề ({relevance.coverage:.0%}); thiếu: {', '.join(relevance.missing[:8]) or 'không'}",
                coverage=relevance.coverage)
            if self._measured(g):
                add("topic_focus", not relevance.weak,
                    f"độ bám chủ đề {relevance.coverage:.0%}; thiếu: {', '.join(relevance.missing[:6]) or 'không'}",
                    mandatory=False)
        boilerplate = self._boilerplate_failure(g)
        add("no_ai_boilerplate", not boilerplate,
            ("văn mẫu AI rõ rệt: " + "; ".join(boilerplate)) if boilerplate else
            f"{r.ai_phrase_hits} sáo ngữ, {len(r.boilerplate_signals)} dấu hiệu văn mẫu (ngưỡng chặn: "
            f"{BOILERPLATE_MANDATORY_SIGNALS})")
        add("no_padding_repetition", not self._padding_failure(g),
            (f"{len(r.repeated_sentences)} câu lặp lại ý đã viết ({r.repetition_ratio:.0%} số từ); độ dài thực sau "
             f"khi bỏ câu lặp: {r.effective_words} từ") if self._padding_failure(g) else
            f"câu lặp ý: {r.repetition_ratio:.0%} số từ", repeated=len(r.repeated_sentences))
        # ---- khuyến nghị (không bắt buộc)
        add("title_length_advisory", not g.title.warnings, "; ".join(g.title.warnings) or "đạt", mandatory=False)
        if o:
            add("originality_analysis_ratio", o.analysis_ratio >= s.min_analysis_ratio,
                f"tỉ lệ câu phân tích/giải thích độc lập = {o.analysis_ratio:.0%} "
                f"(tối thiểu {s.min_analysis_ratio:.0%})", mandatory=False)
            add("originality_source_balance", not self._dominance_flag(g),
                f"nguồn được dựa vào nhiều nhất: {o.dominant_source} ({o.dominant_share:.0%} trích dẫn"
                + (", nguồn chính thức" if o.dominant_is_official else "") + ")",
                mandatory=False)
            add("originality_opening", not o.news_style_opening,
                "mở bài kiểu bản tin (thuật lại sự kiện)" if o.news_style_opening else "mở bài đi vào vấn đề",
                mandatory=False)
        if g.overlap.translation_source:
            add("originality_source_order", not g.overlap.translation_weak, g.overlap.translation_note(),
                mandatory=False)
        if g.publish_lint is not None:
            add("published_text_clean", not g.publish_lint.problems,
                "; ".join(g.publish_lint.problems[:4]) or "không có lỗi trình bày sau khi bỏ mã nguồn",
                mandatory=False)
        if g.critical:
            major = [i for i in g.critical.issues if i.severity == "major"]
            add("critical_review_major_issues", not major and g.critical.verdict != "revise",
                "; ".join(i.problem for i in major[:3]) or
                ("Critical Reviewer đề nghị sửa" if g.critical.verdict == "revise" else "đạt"), mandatory=False)
        if g.technical is not None:
            problems = self._technical_problems(g)
            add("technical_examples_quality", not problems, "; ".join(problems[:4]) or
                f"mẫu nguồn đã chèn: {', '.join(_attr(g.technical, 'injected', [])) or 'không'}", mandatory=False)
        if structured is not None and full_prompts:
            add("prompt_structure_complete", not prompt_gaps,
                "; ".join(prompt_gaps[:4]) or f"cả {full_prompts} prompt đủ thành phần", mandatory=False)
            if g.content_type == "prompt_guide" and full_prompts >= 2:
                chained = int(_attr(g.technical, "chained_prompts", 0))
                add("prompt_chain", chained > 0,
                    f"{full_prompts} prompt, {chained} prompt nhận đầu ra của bước trước", mandatory=False)
        add("style_lists", r.list_ratio <= s.max_list_ratio,
            f"tỉ lệ dòng bullet/đoạn văn = {r.list_ratio}", mandatory=False)
        add("style_paragraphs", r.single_sentence_ratio <= s.max_single_sentence_paragraph_ratio,
            f"tỉ lệ đoạn một câu = {r.single_sentence_ratio}", mandatory=False)
        add("style_cliches", len(r.cliches) == 0,
            ", ".join(r.cliches) or "không có sáo ngữ", mandatory=False)
        if self._measured(g):
            self._editorial_checks(g, add)
        unverified = list(_attr(g.citations, "unverified_attributions", []))
        add("attribution_verified", not unverified,
            ("dẫn 'theo X' nhưng X không có trong nguồn: " + " | ".join(unverified[:3])) if unverified
            else "mọi viện dẫn đều có trong nguồn", mandatory=False)
        weak_evidence = self._evidence_gaps(g)
        if g.ai_review is not None:
            add("ai_review_evidence", not weak_evidence,
                ("điểm rất cao không kèm trích dẫn bằng chứng có thật trong bài: "
                 + ", ".join(LABELS[k] for k in weak_evidence)) if weak_evidence else
                "điểm cao của AI reviewer có bằng chứng trong bài", mandatory=False)
        suspect = [c for c in g.code if c.status == "suspect"]
        add("code_heuristics", not suspect,
            "; ".join(f"khối #{c.index}: {c.message}" for c in suspect) or "đạt", mandatory=False)
        # Ngưỡng tối thiểu do Python đo, độc lập với điểm AI: nhiều lỗi biên tập cùng lúc = bản nháp chưa đạt.
        editorial = [c.name for c in checks if not c.mandatory and not c.passed and c.name in EDITORIAL_CHECKS]
        add("editorial_minimum", len(editorial) < EDITORIAL_MINIMUM_FAILURES,
            (f"{len(editorial)} tiêu chuẩn biên tập chưa đạt cùng lúc: " + ", ".join(editorial))
            if len(editorial) >= EDITORIAL_MINIMUM_FAILURES else
            f"{len(editorial)} tiêu chuẩn biên tập chưa đạt (ngưỡng chặn {EDITORIAL_MINIMUM_FAILURES})")
        return checks

    def _editorial_checks(self, g: GateInput, add: Any) -> None:
        """AI-stereotype, depth and voice measurements (advisory; they cap scores and accumulate)."""
        r = g.readability
        soft = r.ai_soft_per_1k >= SOFT_PER_1K
        add("style_ai_phrases", not soft,  # sáo ngữ "cứng" đã do style_cliches đo; ở đây là mật độ cụm văn mẫu
            f"cụm văn mẫu {r.ai_soft_hits} ({r.ai_soft_per_1k:g}/1.000 từ, ngưỡng {SOFT_PER_1K:g}): "
            + ", ".join([*r.soft_phrases[:6], *r.evaluative_triplets[:2]]) + f"; sáo ngữ cứng {r.ai_phrase_hits}",
            mandatory=False, per_1k=r.ai_phrase_per_1k, soft_per_1k=r.ai_soft_per_1k)
        frame = [x for x in (f"mở bài: '{r.generic_opening}'" if r.generic_opening else "",
                             f"kết bài tóm tắt: '{r.recap_ending}'" if r.recap_ending else "",
                             ("heading chung chung: " + ", ".join(r.generic_headings[:4]))
                             if r.generic_headings else "",
                             "khuôn Ưu điểm/Nhược điểm" if r.pros_cons_template else "") if x]
        add("style_opening_closing", not frame, "; ".join(frame) or "mở/kết bài và heading cụ thể",
            mandatory=False)
        formula = list(_attr(r, "formula_headings", []))
        add("style_heading_formula", len(formula) < 2 and not (r.h2_count and len(formula) / r.h2_count >= 0.4),
            ("heading theo khuôn giật tít/lặp lại: " + " | ".join(formula[:4])) if formula
            else "heading không theo khuôn công thức", mandatory=False)
        # Sơ đồ khung chữ (ASCII/box-drawing) do AI vẽ: trang trí, không phải ví dụ; bài không kỹ thuật thì không cần
        # sơ đồ nào, bài kỹ thuật tối đa một.
        diagrams = sum(1 for c in g.code if not getattr(c, "source_sample", None)
                       and is_text_diagram(getattr(c, "code", ""), c.language))
        state = self._technical_state(g)
        technical = bool(state and state[0])
        add("style_text_diagrams", diagrams == 0 or (technical and diagrams == 1),
            f"{diagrams} sơ đồ khung chữ trong bài {'kỹ thuật' if technical else 'không phải hướng dẫn kỹ thuật'}"
            if diagrams else "không có sơ đồ khung chữ trang trí", mandatory=False)
        openers = self._opener_overuse(r)
        add("style_sentence_openers", r.transition_opener_ratio < TRANSITION_RATIO and not openers,
            f"{r.transition_opener_ratio:.0%} câu mở bằng từ nối rập khuôn"
            + (": " + ", ".join(openers) if openers else ""), mandatory=False)
        add("style_rhetorical_questions", not self._question_overuse(r),
            f"{r.rhetorical_questions} câu hỏi tu từ, ở {r.question_sections}/{r.h2_count} mục", mandatory=False)
        add("style_hedging", r.hedge_per_1k < HEDGE_PER_1K,
            f"{r.hedges} cụm rào đón ({r.hedge_per_1k:g}/1.000 từ)", mandatory=False)
        add("style_intensifiers", r.intensifier_per_1k < INTENSIFIER_PER_1K or r.intensifiers < INTENSIFIER_MIN,
            f"{r.intensifiers} từ nhấn mạnh/cường điệu ({r.intensifier_per_1k:g}/1.000 từ): "
            + ", ".join(r.intensifier_words[:6]), mandatory=False)
        vague = list(_attr(r, "vague_evidence", []))
        add("vague_evidence", not vague,
            ("viện dẫn bằng chứng mơ hồ, không có nguồn: " + " | ".join(vague[:3])) if vague
            else "không có viện dẫn mơ hồ kiểu 'nhiều chuyên gia/thực tế cho thấy' thiếu nguồn", mandatory=False)
        add("technical_terms_sourced", not g.unsourced_identifiers,
            ("tên API/cờ/tệp/thư viện không có trong nguồn nào (có thể bịa hoặc gõ sai): "
             + ", ".join(g.unsourced_identifiers[:6])) if g.unsourced_identifiers
            else "mọi tên kỹ thuật trong văn xuôi đều truy được về nguồn hoặc ví dụ của bài", mandatory=False)
        add("style_formatting", r.bold_per_1k < BOLD_PER_1K and not r.emoji_count,
            f"{r.bold_spans} cụm in đậm ({r.bold_per_1k:g}/1.000 từ), {r.emoji_count} emoji", mandatory=False)
        add("depth_specifics", not self._shallow_sections(r),
            ("mục không có chi tiết cụ thể nào (số liệu, tên phiên bản/sản phẩm, ví dụ, code): "
             + " | ".join(r.generic_sections[:4])) if r.generic_sections else "mọi mục đều có chi tiết cụ thể",
            mandatory=False)
        add("depth_argument", not r.tips_structure and len(r.claimless_sections) < 2,
            ("bố cục danh sách mẹo (" + f"{r.tip_heading_ratio:.0%} heading đánh số/mẹo, "
             f"{r.list_word_share:.0%} chữ nằm trong bullet)" if r.tips_structure else "")
            + ("; mục không có lập luận: " + " | ".join(r.claimless_sections[:3]) if r.claimless_sections else "")
            or "các mục có nhận định và lý lẽ", mandatory=False)
        add("voice_editorial_stance", r.stance_sentences >= MIN_STANCE_SENTENCES,
            f"{r.stance_sentences} câu nêu nhận định/khuyến nghị có chủ kiến (tối thiểu {MIN_STANCE_SENTENCES})",
            mandatory=False)
        self_formula = int(_attr(r, "self_formula_sentences", 0))
        claims = list(_attr(r, "expertise_claims", []))
        add("voice_self_reference", self_formula <= MAX_SELF_FORMULA and not claims,
            "; ".join(x for x in (
                f"{self_formula} câu khuôn tự xưng ('Mình cho rằng…', 'Từ góc nhìn của aHí…'; "
                f"tối đa {MAX_SELF_FORMULA})"
                if self_formula > MAX_SELF_FORMULA else "",
                ("tự nhận chuyên gia/kinh nghiệm: " + " | ".join(claims[:2])) if claims else "") if x)
            or "chính kiến nằm trong lập luận, không lạm dụng tự xưng", mandatory=False)

    # ------------------------------------------------------------------ scoring
    def seo_score(self, g: GateInput) -> tuple[float, str]:
        score = 10.0
        notes = []
        if not g.title.valid:
            score -= 4
            notes.append("tiêu đề không hợp lệ")
        score -= min(2, len(g.title.warnings))
        if g.meta is None:
            score -= 4
            notes.append("meta description không đạt")
        if not is_valid_slug(g.slug):
            score -= 2
            notes.append("slug không hợp lệ")
        if g.heading_problems:
            score -= 2
            notes.append("phân cấp heading lỗi")
        if g.keyword_placement and not g.keyword_placement.get("first_paragraph", True):
            score -= 1
            notes.append("từ khóa chính chưa có ở đoạn mở")
        return max(0.0, score), "; ".join(notes) or "đạt các kiểm tra SEO kỹ thuật"

    def score(self, g: GateInput, checks: list[CheckResult] | None = None) -> dict[str, CriterionScore]:
        s = self.s
        ai = g.ai_review
        scores: dict[str, CriterionScore] = {}
        for key, maximum in MAX.items():
            if key == "seo_quality":
                continue
            value = float(getattr(ai, key)) if ai else 0.0
            rationale = (ai.rationale.get(key, "") if ai else "Không có AI reviewer — không thể chấm tiêu chí này.")
            scores[key] = CriterionScore(score=min(value, maximum), max=maximum, rationale=rationale)

        def cap(key: str, limit: float, why: str) -> None:
            item = scores[key]
            if item.score > limit:
                item.score = limit
                item.rationale = (item.rationale + f" [Python giới hạn {limit:g}: {why}]").strip()

        for key in self._unevidenced(g):
            cap(key, round(UNEVIDENCED_CAP * MAX[key], 2), "điểm rất cao nhưng không có trích dẫn bằng chứng "
                                                           "kiểm chứng được trong bài")
        if g.overlap.max_ratio > s.max_verbatim_overlap_ratio:
            cap("originality_added_value", 8, f"trùng nguyên văn {g.overlap.max_ratio:.1%}")
        if g.overlap.longest_run_words > s.max_quote_words:
            cap("originality_added_value", 6, f"đoạn chép liền {g.overlap.longest_run_words} từ")
        if g.overlap.translation_strong:
            cap("originality_added_value", 6, "kể lại một nguồn theo đúng trình tự (dấu hiệu bản dịch)")
            cap("expert_analysis", 8, "phần lớn bài là nội dung của nguồn")
        elif g.overlap.translation_weak:
            cap("originality_added_value", 12, "bám theo trình tự một nguồn")
        o = g.originality
        if o:
            if o.analysis_ratio < s.min_analysis_ratio:
                cap("originality_added_value", 12, f"chỉ {o.analysis_ratio:.0%} câu là phân tích độc lập")
                cap("expert_analysis", 10, "bài thiên về thuật lại dữ kiện")
            if self._dominance_flag(g):
                cap("originality_added_value", 12, f"phụ thuộc {o.dominant_source} ({o.dominant_share:.0%})")
        if g.ai_review and g.ai_review.is_rewrite_of_source:
            cap("originality_added_value", 6, "AI reviewer: bản viết lại/dịch bài nguồn")
        if g.critical and g.critical.paraphrase_risk == "high":
            cap("originality_added_value", 10, "Critical Reviewer: nguy cơ diễn đạt lại bài nguồn cao")
        unsupported = len(g.citations.unsupported_numbers)
        if unsupported:
            cap("factual_accuracy", max(6, 20 - 4 * unsupported), f"{unsupported} số liệu không có trong nguồn")
        if _attr(g.citations, "unsupported_attributions", []):
            cap("factual_accuracy", 10, "viện dẫn tổ chức/nghiên cứu không có trong nguồn")
        elif _attr(g.citations, "unverified_attributions", []):
            cap("factual_accuracy", 16, "viện dẫn 'theo X' chưa kiểm chứng được")
        if g.citations.unknown_ids or g.citations.fabricated_urls:
            cap("factual_accuracy", 8, "có trích dẫn/URL không thuộc Source Registry")
        if ai and ai.factual_concerns:
            cap("factual_accuracy", 14, "AI reviewer nêu lo ngại về độ chính xác")
        if g.critical and any(i.severity == "critical" and i.type in ("accuracy", "unsupported", "fabrication")
                              for i in g.critical.issues):
            cap("factual_accuracy", 12, "Critical Reviewer nêu lỗi dữ kiện nghiêm trọng")
        research_caps = {0: 3, 1: 4, 2: 8, 3: 11, 4: 13}
        if g.verified_sources in research_caps:
            cap("research_quality", research_caps[g.verified_sources], f"{g.verified_sources} nguồn xác minh")
        if len(g.citations.citations_used) < 2:
            cap("research_quality", 8, "dẫn chứng từ dưới 2 nguồn")
        if g.critical and len(g.critical.logic_gaps) > 2:
            cap("expert_analysis", 11, "nhiều lỗ hổng lập luận")
        r = g.readability
        measured = self._measured(g)
        # ---- chiều sâu & chính kiến (chỉ khi có số đo thật của thân bài)
        if measured and r.tips_structure:
            cap("expert_analysis", 9, "bố cục danh sách mẹo, thiếu lập luận")
            cap("originality_added_value", 12, "danh sách mẹo chung chung")
        if measured and self._shallow_sections(r):
            cap("expert_analysis", 10, f"{len(r.generic_sections)} mục không có chi tiết cụ thể")
            cap("practical_usefulness", 7, "nhiều mục chung chung, không áp dụng được")
        if measured and len(r.claimless_sections) >= 2:
            cap("expert_analysis", 11, f"{len(r.claimless_sections)} mục không có nhận định/lý lẽ")
        if measured and r.stance_sentences == 0:
            cap("originality_added_value", 15, "không có nhận định riêng nào của aHí")
            cap("expert_analysis", 12, "không có chính kiến được lập luận")
        if r.pros_cons_template:
            cap("expert_analysis", 12, "khuôn Ưu/Nhược điểm thay cho phân tích đánh đổi")
        if r.promised_code_missing:
            cap("practical_usefulness", 6, "bài hứa đưa code nhưng không có")
        if self._technical_missing(g):
            cap("practical_usefulness", 5, "bài kỹ thuật không có ví dụ code/prompt")
            cap("expert_analysis", 10, "thiếu ví dụ kỹ thuật minh họa")
        elif self._technical_incomplete(g):
            cap("practical_usefulness", 6, "bài kỹ thuật chỉ có lệnh/đoạn trích ngắn, không có ví dụ hoàn chỉnh")
        if g.technical is not None and _attr(g.technical, "copied_restricted", []):
            cap("originality_added_value", 12, "code chép từ nguồn không cho phép")
        if r.bullets_dominate:
            cap("writing_quality", 4, "bài chủ yếu là gạch đầu dòng")
            cap("expert_analysis", 8, "không có đoạn văn lập luận")
        # ---- văn phong
        if r.list_ratio > s.max_list_ratio:
            cap("writing_quality", 7, "lạm dụng bullet list")
        if r.single_sentence_ratio > s.max_single_sentence_paragraph_ratio:
            cap("writing_quality", 7, "nhiều đoạn văn một câu rời rạc")
        if len(r.cliches) >= 2:
            cap("writing_quality", 7, "nhiều câu sáo rỗng")
        if r.ai_phrase_per_1k >= 2:
            cap("writing_quality", 5, f"mật độ sáo ngữ {r.ai_phrase_per_1k:g}/1.000 từ")
        if r.ai_soft_per_1k >= SOFT_PER_1K:
            cap("writing_quality", 7, f"mật độ cụm văn mẫu {r.ai_soft_per_1k:g}/1.000 từ")
        if r.generic_opening:
            cap("writing_quality", 7, "mở bài sáo rỗng")
        if r.recap_ending:
            cap("writing_quality", 8, "kết bài chỉ tóm tắt lại")
            cap("practical_usefulness", 8, "kết bài không đưa nhận định/hành động mới")
        if r.transition_opener_ratio >= TRANSITION_RATIO or self._opener_overuse(r):
            cap("writing_quality", 7, "câu mở đầu bằng từ nối rập khuôn")
        if self._question_overuse(r):
            cap("writing_quality", 8, "lạm dụng câu hỏi tu từ")
        if r.hedge_per_1k >= HEDGE_PER_1K:
            cap("writing_quality", 8, "rào đón quá nhiều")
        if r.bold_per_1k >= BOLD_PER_1K:
            cap("writing_quality", 8, "lạm dụng in đậm")
        if r.repetition_ratio >= REPETITION_ADVISORY:
            cap("writing_quality", 7, f"{r.repetition_ratio:.0%} số từ nằm trong câu lặp ý")
        if r.repetition_ratio >= REPETITION_MANDATORY:
            cap("originality_added_value", 12, "độn bài bằng câu lặp lại")
        if r.emoji_count:
            cap("writing_quality", 8, "có emoji")
        if r.fabricated_experience:
            cap("writing_quality", 5, "bịa đặt trải nghiệm")
        if g.publish_lint is not None and (g.publish_lint.leaked_codes or len(g.publish_lint.problems) >= 3):
            cap("writing_quality", 8, "bài đăng còn lỗi trình bày sau khi bỏ mã nguồn")
        # SEO chấm TRƯỚC phần trừ cộng dồn: style_heading_formula trừ cả seo_quality — trước đây mục này chưa có trong
        # `scores` lúc trừ điểm -> KeyError làm mất cả bài đã viết xong (E2E #13, 02/12/2026).
        seo_python, seo_note = self.seo_score(g)
        seo_value = min(seo_python, float(ai.seo_quality)) if ai else seo_python
        scores["seo_quality"] = CriterionScore(
            score=seo_value, max=10,
            rationale=f"Python: {seo_python:g}/10 ({seo_note})" + (f"; AI: {ai.seo_quality:g}/10" if ai else ""),
        )
        # ---- trừ điểm cộng dồn: trần = tối đa - tổng mức trừ của mọi kiểm tra khuyến nghị đã trượt
        failed_advisory = [c.name for c in (checks if checks is not None else self.checks(g))
                           if not c.mandatory and not c.passed and c.name in PENALTIES]
        totals: dict[str, float] = {}
        for name in failed_advisory:
            for key, points in PENALTIES[name].items():
                totals[key] = totals.get(key, 0.0) + points
        for key, points in totals.items():
            if key in scores:
                cap(key, max(0.0, MAX[key] - points), f"trừ cộng dồn {points:g} điểm cho {len(failed_advisory)} "
                                                      "tiêu chuẩn chưa đạt")
        return scores

    # ------------------------------------------------------------------ verdict
    def evaluate(self, g: GateInput) -> QualityReport:
        checks = self.checks(g)
        criteria = self.score(g, checks)
        total = round(sum(c.score for c in criteria.values()), 1)
        failed = [c for c in checks if c.mandatory and not c.passed]
        passed = not failed and total >= self.s.quality_threshold
        # Chỉ dựa vào dữ kiện đo bằng Python (không suy từ chữ trong nhận xét tự do của AI).
        severe = any(c.status == "dangerous" for c in g.code) or self._measured_copying(g)
        reviews_missing = any(c.name == "ai_reviews_completed" for c in failed)
        if passed:
            status = self.s.default_status
        elif severe or any(c.name == "no_duplicate" for c in failed):
            status = "rejected"
        elif reviews_missing:
            status = "needs_review"  # thiếu bản chấm của AI (quota/lỗi) không phải lỗi của bài -> không loại bỏ
        elif total < self.s.reject_below:
            status = "rejected"
        else:
            status = "needs_review"
        reasons = [f"{c.name}: {c.details}" for c in failed]
        if total < self.s.quality_threshold:
            reasons.append(f"Quality Score {total} < {self.s.quality_threshold}")
        manual = [
            "Kiểm tra lại các dữ kiện, số liệu và trích dẫn quan trọng với nguồn gốc.",
            "Rà soát nhận định chuyên môn và mọi đoạn code/prompt trước khi xuất bản.",
        ]
        if g.ai_review and g.ai_review.must_fix:
            manual.extend(f"AI reviewer yêu cầu sửa: {item}" for item in g.ai_review.must_fix[:5])
        if g.code:
            manual.append("Code chỉ được kiểm tra tĩnh (cú pháp/an toàn) — chưa chạy thử thực tế.")
        if g.citations.code_urls:
            manual.append("Kiểm tra URL/endpoint kỹ thuật trong inline code (không phải nguồn trích dẫn): "
                          + ", ".join(g.citations.code_urls[:5]))
        if g.publish_lint is not None and g.publish_lint.problems:
            manual.append("Rà soát lỗi trình bày sau khi bỏ mã nguồn: " + " | ".join(g.publish_lint.problems[:3]))
        if _attr(g.citations, "unverified_attributions", []):
            manual.append("Kiểm tra các câu viện dẫn 'theo X' không tìm thấy trong nguồn: "
                          + " | ".join(g.citations.unverified_attributions[:3]))
        if _attr(g.citations, "unverifiable_quotes", []):
            manual.append("Đối chiếu lời trích dẫn (dịch từ nguồn ngoại ngữ) với câu gốc: "
                          + " | ".join(g.citations.unverifiable_quotes[:3]))
        if reviews_missing:
            manual.append("Bản nháp chưa được AI phản biện/chấm điểm đầy đủ (hết quota hoặc lỗi) — biên tập viên "
                          "đọc duyệt toàn bộ hoặc chạy lại khi có quota.")
        if g.technical is not None and _attr(g.technical, "injected", []):
            manual.append("Mẫu code/prompt chèn nguyên văn từ nguồn (giữ dòng ghi nguồn và giấy phép): "
                          + ", ".join(g.technical.injected[:6]))
        return QualityReport(
            article_id=g.article_id, total_score=total, criteria=criteria, checks=checks,
            ai_review=g.ai_review, critical_review=g.critical, passed=passed, status=status,
            revision_count=g.revision_count, failure_reasons=reasons, manual_review_items=manual,
            threshold=self.s.quality_threshold,
        )

    def revision_issues(self, report: QualityReport, g: GateInput) -> list[str]:
        """Concrete instructions for the writer's next revision (most blocking first)."""
        issues: list[str] = []
        s = self.s
        r = g.readability
        critical_items: list[str] = []
        if g.critical:  # lỗi nghiêm trọng của Critical Reviewer luôn đứng đầu danh sách sửa
            critical_items.extend(f"[critical] {i.problem} → {i.fix or 'sửa cho chính xác'}"
                                  for i in g.critical.issues if i.severity == "critical")
        for check in report.failed_mandatory():
            if check.name == "word_count":
                if g.word_count < s.word_count_min:
                    issues.append(
                        f"Bài mới có {g.word_count} từ, cần {s.word_count_min}-{s.word_count_max} từ: phát triển "
                        "sâu hơn phần phân tích (cơ chế, hệ quả, ví dụ thực tế, phản biện, hạn chế) dựa trên dossier "
                        "— không độn chữ, không lặp ý (Python trừ câu lặp khỏi độ dài thực).")
                else:
                    issues.append(f"Bài dài {g.word_count} từ, vượt {s.word_count_max}: "
                                  "cắt phần lặp ý, giữ luận điểm chính.")
            elif check.name == "facts_sourced":
                issues.append("Mọi số liệu/dữ kiện và mọi viện dẫn tổ chức/nghiên cứu phải có trong dossier và gắn mã "
                              "nguồn [S#]; XÓA (không diễn đạt lại) các chi tiết không có nguồn: " + check.details)
            elif check.name == "no_fabricated_citations":
                issues.append("Chỉ dùng mã nguồn S# và liên kết L# được cung cấp, không tự viết URL: " + check.details)
            elif check.name == "code_safe_and_valid":
                issues.append("Sửa code: " + check.details)
            elif check.name == "no_copyright_violation":
                if "KHÔNG được phép sao chép" in check.details:
                    issues.append("Khối code/prompt đang chép mẫu nguồn không cho phép sao chép: xóa khối đó và tự "
                                  "viết một ví dụ tương đương (cấu trúc, tên biến, cách tiếp cận khác), giải thích "
                                  "từng phần; chỉ mẫu được phép mới chèn bằng [[CODE:Cn]]: " + check.details)
                else:
                    issues.append("Viết lại bằng diễn đạt riêng các đoạn quá giống nguồn: " + check.details)
            elif check.name == "no_fabricated_experience":
                issues.append("Bỏ các câu ngụ ý aHí đã tự trải nghiệm/kiểm thử: " + check.details)
            elif check.name == "text_integrity":
                issues.append("Sửa các chữ bị hỏng (ký tự ngoại ngữ lẫn vào câu tiếng Việt), viết lại câu cho đúng "
                              "nghĩa: " + check.details)
            elif check.name == "html_valid_and_safe":
                issues.append("Sửa cấu trúc heading (chỉ H2-H4, không nhảy cấp): " + check.details)
            elif check.name == "independent_content":
                issues.append("Bài đang giống bản viết lại/dịch bài nguồn: dựng lại toàn bài theo luận điểm của aHí "
                              "(argument_map), mỗi phần là phân tích/giải thích/ứng dụng riêng; chỉ dùng dữ kiện nguồn "
                              "làm bằng chứng, không đi theo trình tự hay câu chữ của bất kỳ bài nguồn nào"
                              + (f" ({check.details})" if "Python" in check.details else "") + ".")
            elif check.name == "no_internal_codes_published":
                issues.append("Mã nguồn chỉ được đặt dạng [S#] ở CUỐI câu chứa dữ kiện; không viết 'theo [S1]', "
                              "'S1 cho biết', '(S2)', không nhắc mã mẫu 'C2' trong câu; [[CODE:Cn]] phải nằm một mình "
                              "trên một dòng và chỉ dùng mã mẫu được phép chèn: " + check.details)
            elif check.name == "technical_examples":
                available = _attr(g.technical, "reusable_available", [])
                fragments = self._technical_incomplete(g)
                issues.append(
                    ("Các khối code hiện chỉ là lệnh cài đặt/đoạn trích ngắn — " if fragments else "")
                    + "Bài kỹ thuật bắt buộc có ví dụ dùng được ngay: thêm ít nhất một khối code (```ngôn-ngữ) hoặc "
                    "prompt (```prompt) HOÀN CHỈNH (code >= 3 dòng có nghĩa / prompt >= 25 từ), TỰ VIẾT để minh họa "
                    "trực tiếp vấn đề chính của bài (ví dụ: đoạn gây lỗi và bản đã sửa), chạy/dán được, rồi giải "
                    "thích từng phần quan trọng ngay sau khối"
                    + (f"; có thể chèn thêm nguyên văn mẫu nguồn được phép bằng một dòng [[CODE:{available[0]}]]"
                       if available else "; không gõ lại code của nguồn") + ".")
            elif check.name == "prompt_structure":
                issues.append("Bài hướng dẫn prompt phải có prompt dùng được để ra sản phẩm (" + check.details + "): "
                              "viết lại ít nhất prompt chính trong khối ```prompt gồm đủ 5 phần — VAI TRÒ (Bạn là…), "
                              "NHIỆM VỤ cụ thể, BIẾN ĐẦU VÀO dạng {ten_san_pham}/{doi_tuong}, RÀNG BUỘC (không bịa "
                              "số liệu, độ dài, giọng, điều cấm) và ĐỊNH DẠNG ĐẦU RA (bảng/JSON/danh sách đánh số); "
                              "sau khối giải thích vì sao từng phần cần thiết và người đọc thay biến thế nào.")
            elif check.name == "promised_examples_present":
                issues.append("Câu dẫn hứa đưa đoạn mã/prompt nhưng không có khối code ngay sau: đặt khối code hoàn "
                              "chỉnh ngay sau câu dẫn hoặc viết lại câu dẫn: " + check.details)
            elif check.name == "no_ai_boilerplate":
                issues.append("Bỏ văn mẫu AI (" + check.details + "): mở bài bằng vấn đề cụ thể của người đọc và "
                              "luận điểm của aHí; xóa mọi sáo ngữ đã nêu (không thay bằng sáo ngữ khác); heading phải "
                              "là nhận định cụ thể; kết bài bằng khuyến nghị hành động hoặc nhận định mới, không "
                              "'Kết luận/Tóm lại'.")
            elif check.name == "no_padding_repetition":
                sample = " | ".join(r.repeated_sentences[:3])
                issues.append(f"Bài được kéo dài bằng câu lặp ý ({check.details}). Xóa các câu lặp như: {sample} — "
                              "thay bằng nội dung mới có giá trị (ví dụ áp dụng, phản biện, trường hợp ngoại lệ, "
                              "bước làm cụ thể) dựa trên dossier.")
            elif check.name == "prose_structure":
                issues.append("Bài gần như chỉ có gạch đầu dòng: viết lại thành các đoạn văn lập luận 3–6 câu (nhận "
                              "định → bằng chứng → giải thích → hệ quả); bullet chỉ cho bước làm/tham số.")
            elif check.name == "topic_relevance":
                issues.append("Bài lệch khỏi chủ đề đã nghiên cứu (" + check.details + "): viết lại theo đúng "
                              "Research Dossier và luận điểm đã duyệt; mọi phần phải nói về chủ đề này.")
            elif check.name == "no_unsafe_html_in_markdown":
                issues.append("Xóa HTML thô/script/iframe/form/thuộc tính on…= khỏi bài (chỉ dùng Markdown; mã HTML "
                              "minh họa phải nằm trong khối ```html): " + check.details)
            elif check.name == "code_placeholders_resolved":
                available = ", ".join(_attr(g.technical, "reusable_available", [])) or "không có"
                issues.append(f"Placeholder mẫu nguồn không hợp lệ ({check.details}): chỉ dùng [[CODE:Cn]] với mã "
                              f"được phép chèn ({available}), một mình trên một dòng; mẫu khác phải tự viết ví dụ "
                              "tương đương và xóa câu dẫn tới mẫu đã bị gỡ.")
            elif check.name == "editorial_minimum":
                issues.append("Bản nháp trượt nhiều tiêu chuẩn biên tập cùng lúc (" + check.details + "): sửa theo "
                              "các mục văn phong/chiều sâu bên dưới trước khi nộp lại.")
        notes: list[str] = []  # nhận xét tự do của AI reviewer
        if g.critical and g.critical.paraphrase_risk in ("medium", "high"):
            notes.extend(f"Đoạn giống diễn đạt lại nguồn: {e}" for e in g.critical.paraphrase_evidence[:3])
        if g.ai_review:
            notes.extend(g.ai_review.must_fix[:5])
            notes.extend(f"Tuyên bố thiếu căn cứ: {c}" for c in g.ai_review.unsupported_claims[:3])
            # Trước đây factual_concerns chỉ hạ điểm: Writer không bao giờ biết dữ kiện nào bị nghi sai.
            notes.extend(f"Dữ kiện có thể sai — đối chiếu dossier, sửa hoặc bỏ: {c}"
                         for c in g.ai_review.factual_concerns[:3])
        if g.critical:
            notes.extend(f"[{i.severity}] {i.problem} → {i.fix or 'sửa cho chính xác'}"
                         for i in g.critical.issues if i.severity == "major")
            notes.extend(f"Lỗ hổng lập luận — bổ sung lý do/bằng chứng hoặc bỏ kết luận: {gap}"
                         for gap in g.critical.logic_gaps[:3])
        advisory = {c.name: c for c in report.checks if not c.mandatory and not c.passed}
        guidance = {
            "originality_analysis_ratio": "Tăng phần phân tích độc lập ({d}): giải thích cơ chế, nguyên nhân-hệ quả, "
                                          "so sánh, cách áp dụng cho một nhóm người đọc cụ thể — thay vì liệt kê dữ "
                                          "kiện; không suy đoán đặc điểm thị trường Việt Nam khi dossier không có.",
            "voice_editorial_stance": "Thể hiện chính kiến ({d}) bằng câu khẳng định có lý do ở luận điểm chính, phần "
                                      "phản biện và khuyến nghị cuối ('Cách này chỉ đáng dùng khi…, vì…', 'Nếu bạn… "
                                      "thì chưa nên…') — dứt khoát, không cần mở bằng 'mình cho rằng'.",
            "depth_argument": "Chuyển danh sách mẹo thành lập luận ({d}): mỗi H2 = một nhận định + lý do + bằng chứng "
                              "+ điều kiện áp dụng; bullet chỉ dùng cho bước làm/tham số.",
            "depth_specifics": "Thêm chi tiết cụ thể cho các mục chung chung ({d}): số liệu từ dossier kèm bối cảnh "
                               "(so với gì, đo ở đâu), tên phiên bản/sản phẩm, tình huống áp dụng hoặc đoạn mã — "
                               "không viết câu áp được cho mọi chủ đề.",
            "voice_self_reference": "Bớt tự xưng ({d}): viết nhận định thành câu khẳng định có lý do; bỏ câu khuôn "
                                    "'Từ góc nhìn của aHí…' và mọi câu tự nhận chuyên gia/kinh nghiệm.",
            "originality_source_balance": "Giảm phụ thuộc một nguồn ({d}): đối chiếu nhiều nguồn, nêu điểm khác biệt.",
            "originality_source_order": "Đừng kể lại nguồn theo trình tự của nó ({d}): sắp xếp bài theo các bước lập "
                                        "luận của aHí.",
            "originality_opening": "Viết lại mở bài: đi thẳng vào vấn đề và lý do người đọc nên quan tâm; sự kiện chỉ "
                                   "nhắc ngắn gọn, không mở bằng 'Vừa qua/Mới đây… công bố'.",
            "style_opening_closing": "Sửa khung bài ({d}): mở bằng vấn đề/luận điểm, heading là nhận định cụ thể, "
                                     "phân tích đánh đổi thay cho khuôn Ưu/Nhược, kết bằng hành động hoặc nhận định "
                                     "mới.",
            "style_ai_phrases": "Xóa sáo ngữ/cụm văn mẫu ({d}); diễn đạt bằng dữ kiện hoặc nhận định cụ thể.",
            "style_cliches": "Xóa sáo ngữ: {d}.",
            "style_sentence_openers": "Đa dạng cách mở câu ({d}): nối ý bằng quan hệ nhân quả cụ thể hoặc bỏ từ nối.",
            "style_rhetorical_questions": "Bớt câu hỏi tu từ ({d}): trả lời thẳng bằng nhận định.",
            "style_hedging": "Bớt rào đón ({d}): nói rõ mức chắc chắn một lần, kèm căn cứ.",
            "style_intensifiers": "Bớt cường điệu ({d}): thay 'hoàn toàn/tuyệt đối/triệt để/cực kỳ…' bằng điều kiện, "
                                  "phạm vi hoặc số liệu cụ thể; câu khẳng định mạnh phải có căn cứ.",
            "style_heading_formula": "Đặt lại heading ({d}): mỗi heading là một nhận định cụ thể bằng lời thường, "
                                     "không dùng khuôn 'Cú sốc/Giải mã/Giải phẫu/Bóc tách/Vạch trần…' hay "
                                     "'Nhãn: Khi …'.",
            "style_text_diagrams": "Bỏ sơ đồ khung chữ ({d}): diễn đạt quy trình/so sánh bằng văn xuôi hoặc bảng "
                                   "Markdown; không đặt dữ kiện hay mã [S#] trong khối code.",
            "vague_evidence": "Bỏ viện dẫn mơ hồ ({d}): hoặc dẫn dữ kiện có trong dossier kèm mã [S#], hoặc viết rõ "
                              "đó là nhận định của aHí kèm lý do — không viện 'nhiều chuyên gia/thực tế cho thấy'.",
            "technical_terms_sourced": "Kiểm tra lại tên kỹ thuật ({d}): viết đúng chính tả như trong nguồn/tài "
                                       "liệu chính thức, hoặc bỏ nếu nguồn không có — không đoán tên API, cờ, tệp.",
            "style_formatting": "Bớt in đậm/emoji ({d}): chỉ in đậm thuật ngữ quan trọng lần đầu xuất hiện.",
            "style_lists": "Văn phong: {d} — chuyển bullet thành đoạn văn có lập luận.",
            "style_paragraphs": "Văn phong: {d} — gộp các câu rời thành đoạn 3–6 câu.",
            "technical_examples_quality": "Sửa ví dụ kỹ thuật ({d}): mẫu nguồn được phép thì chèn bằng một dòng "
                                          "[[CODE:Cn]] thay vì gõ lại; đoạn trích không chạy độc lập thì nói rõ cần "
                                          "ghép vào đâu.",
            "prompt_structure_complete": "Hoàn thiện các prompt còn thiếu thành phần ({d}): bổ sung vai trò, nhiệm "
                                         "vụ, biến {{…}}, ràng buộc và định dạng đầu ra để người đọc dán dùng được.",
            "prompt_chain": "Nối các prompt thành chuỗi nhiều bước ({d}): đánh số Bước 1, 2, 3…; prompt sau nhận "
                            "{{ket_qua_buoc_N}} của bước trước làm đầu vào; sau mỗi bước nêu đầu ra mong đợi và cách "
                            "kiểm tra trước khi sang bước tiếp.",
            "code_heuristics": "Sửa khối code ({d}): nhãn ngôn ngữ phải khớp cú pháp thật để người đọc dán chạy được.",
            "attribution_verified": "Bỏ hoặc dẫn đúng nguồn các viện dẫn chưa kiểm chứng: {d}.",
            "topic_focus": "Bám sát chủ đề hơn ({d}): dùng đúng tên sản phẩm/tổ chức/khái niệm của dossier.",
            "published_text_clean": "Đặt mã [S#] ngay trước dấu chấm câu ở cuối câu, không làm thành phần ngữ pháp "
                                    "(không 'Theo [S1],', 'Nguồn: [S1]'): {d}",
        }
        measured = [template.format(d=advisory[name].details) for name, template in guidance.items()
                    if name in advisory]
        if report.total_score < s.quality_threshold:
            weak = sorted(report.criteria.items(), key=lambda kv: kv[1].score / kv[1].max)[:2]
            notes.extend(f"Nâng chất lượng tiêu chí {LABELS[k]} ({v.score:g}/{v.max:g}): {v.rationale[:200]}"
                         for k, v in weak)

        def unique(items: list[str]) -> list[str]:
            return list(dict.fromkeys(i for i in items if i))

        # Lỗi chặn trước, rồi các số đo của Python (luôn có chỗ: trước đây ~6 lỗi "major" + must_fix lấp đủ 16 dòng
        # nên Writer không bao giờ nhận hướng dẫn văn phong/chiều sâu mà editorial_minimum đòi), rồi nhận xét của AI.
        blocking = unique(critical_items[:4] + issues)[:10]
        measured = [m for m in unique(measured) if m not in blocking][:6]
        rest = [n for n in unique(critical_items[4:] + notes) if n not in blocking and n not in measured]
        return blocking + measured + rest[:max(0, 20 - len(blocking) - len(measured))]
