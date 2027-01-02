"""Technical-example checks for tutorials, prompt guides, programming / web-design articles.

``check_technical_examples(body_markdown, dossier, required=...)`` (static — nothing is executed):

* counts code and prompt blocks of the article;
* recognises blocks that are registry samples inserted verbatim via ``[[CODE:Cn]]`` (``injected``);
* flags AI-typed blocks that copy a NON-reusable source sample verbatim or nearly so
  ("code có vẻ chép từ nguồn không cho phép"), and AI-typed blocks that retype a REUSABLE sample with
  deviations ("code nguồn bị gõ lại sai lệch (nên dùng [[CODE:Cn]])");
* reports placeholders that could not be honoured (unknown id, licence not permissive, not on their own
  line) — the writer must build an equivalent example instead;
* when ``required`` and the article has no code/prompt example at all: "bài kỹ thuật không có ví dụ
  code/prompt nào".

Very short blocks (< 3 significant lines / < 25 words) are never reported as copies: one-line commands and
API calls are functional, not creative expression.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Any

from src.core.models import CodeSnippet, ResearchDossier
from src.validation.code_validator import iter_code_blocks

PROMPT_LANGS = frozenset({"prompt", "ai", "chatgpt", "gemini", "claude", "copilot", "llm"})
OUTPUT_LANGS = frozenset({"output", "log"})
NEAR_COPY_RATIO = 0.85  # tỉ lệ giống nhau (difflib) giữa khối AI viết và mẫu nguồn
LINE_CONTAINMENT = 0.6  # tỉ lệ dòng có nghĩa của khối AI trùng dòng của mẫu nguồn
PROMPT_SHINGLE = 0.5  # tỉ lệ cụm 6 từ của prompt AI viết trùng prompt nguồn
_TRIVIAL = re.compile(r"^[\W_]*$|^(?:end|fi|done|else|try|finally|return|break|continue|pass)[;:]?$", re.I)


@dataclass
class TechnicalReport:
    required: bool
    code_blocks: int
    prompt_blocks: int
    source_samples_available: int
    injected: list[str]
    rejected_placeholders: list[str]
    problems: list[str]
    copied_restricted: list[str] = field(default_factory=list)  # "khối #2 ≈ C3"
    retyped_reusable: list[str] = field(default_factory=list)  # "khối #4 ≈ C1"
    reusable_available: list[str] = field(default_factory=list)  # C# được phép chèn
    # Số ví dụ HOÀN CHỈNH (code >= 3 dòng có nghĩa / prompt >= 25 từ); None = không đo (báo cáo dựng tay)
    complete_examples: int | None = None
    # Cấu trúc khối ```prompt (analyze_prompt_structure): số prompt đủ >= MIN_PROMPT_ELEMENTS/5 thành phần, các prompt
    # còn thiếu ("khối #2: thiếu ràng buộc, định dạng đầu ra") và số prompt nhận đầu ra của bước trước (chuỗi prompt).
    structured_prompts: int | None = None
    prompt_gaps: list[str] = field(default_factory=list)
    chained_prompts: int = 0

    @property
    def ok(self) -> bool:
        return not self.problems


COMPLETE_CODE_LINES = 3
COMPLETE_PROMPT_WORDS = 25
_DIAGRAM = re.compile(r"[│├└┌┐┘┴┬┼─▼▲►◄→←↓↑]")
_SETUP_LINE = re.compile(
    r"^\s*(?:\$\s*)?(?:cd|cp|mv|mkdir|ls|cat|echo|export|set|source|git\s+clone|(?:npm|pnpm|yarn|bun)\s+(?:i|install|"
    r"ci|run\s+\w[\w:-]*|start|dev|test)|npx\s+\S+|pip3?\s+install|python3?\s+-m\s+(?:venv|pip)|docker(?:-compose|"
    r"\s+compose)?\s+\w+|brew\s+install|apt(?:-get)?\s+install|sudo\s+apt(?:-get)?\s+install)\b|^\s*#", re.I)
_TEXT_LANGS = frozenset({None, "", "text", "plaintext", "txt", "output", "log", "console-output"})
# Sơ đồ khung chữ ASCII: dòng viền "+-----+" / "|  …  |" chiếm phần lớn khối.
_ASCII_FRAME = re.compile(r"^\s*(?:[+|][-=+|\s]{3,}|\|.*\|\s*)$")


def is_text_diagram(code: str, language: str | None = None) -> bool:
    """A box/arrow diagram drawn with characters (Unicode box-drawing or ASCII "+---+ | |" frames) in a text
    block — decoration, not an example (E2E 01/12/2026: three ASCII boxes in a news analysis, one leaking
    "[S1][S2]")."""
    if (language or "").lower() not in _TEXT_LANGS:
        return False
    lines = [line for line in (code or "").split("\n") if line.strip()]
    if len(lines) < 3:
        return False
    if _DIAGRAM.search(code):
        return True
    return sum(1 for line in lines if _ASCII_FRAME.match(line)) / len(lines) >= 0.6


def is_complete_example(code: str, *, prompt: bool, language: str | None = None) -> bool:
    """A usable example rather than a fragment: a one-line install command or a single config key does not
    teach the reader the article's technique (E2E 30/11/2026: the only "examples" were `brew install …` and a
    one-line JSON fragment). Neither does a text diagram / folder tree or a block of setup commands only
    (`cd`, `npm install`, `docker compose up`) — E2E 01/12/2026: a "production-ready auth" tutorial whose only
    blocks were a diagram, a folder tree and install commands passed as having complete examples."""
    if prompt:
        return len(re.findall(r"\w+", code)) >= COMPLETE_PROMPT_WORDS
    lines = _significant_lines(code)
    if len(lines) < COMPLETE_CODE_LINES:
        return False
    if is_text_diagram(code, language) or (_DIAGRAM.search(code) and (language or "").lower() in _TEXT_LANGS):
        return False  # sơ đồ/cây thư mục
    code_lines = [line for line in code.split("\n") if line.strip()]
    return not all(_SETUP_LINE.match(line) for line in code_lines)


def _norm_line(line: str) -> str:
    return re.sub(r"\s+", " ", line.strip()).lower()


# =========================================================================== prompt structure
# Prompt dùng được để "ra sản phẩm" có 5 thành phần: vai trò, nhiệm vụ, biến đầu vào, ràng buộc, định dạng đầu ra
# (prompt một dòng kiểu "Viết kịch bản TikTok cho sản phẩm X" cho kết quả chung chung, không lặp lại được).
PROMPT_ELEMENTS: dict[str, re.Pattern[str]] = {
    "vai trò": re.compile(r"\b(?:bạn là|đóng vai|vai trò|với tư cách|hãy là|you are|act as|role\s*:|as an? expert)",
                          re.I),
    "nhiệm vụ": re.compile(r"\b(?:nhiệm vụ|mục tiêu|yêu cầu|hãy|viết|tạo|phân tích|đề xuất|lập|soạn|task|goal|"
                           r"objective|your job|write|create|generate|analy[sz]e|produce|draft)\b", re.I),
    "biến đầu vào": re.compile(r"\{\{?\s*[\w.\-][\w.\- ]{0,39}?\s*\}\}?|\[[A-ZĐ][A-ZĐ0-9_ ]{2,40}\]|"
                               r"<[A-Z][A-Z0-9_]{2,40}>|<[a-z]+_[a-z0-9_]+>|\$\{\w+\}"),
    "ràng buộc": re.compile(r"\b(?:ràng buộc|không được|không dùng|không bịa|không viết|không thêm|không sử dụng|"
                            r"không quá|tránh|tối đa|tối thiểu|giới hạn|chỉ dùng|chỉ sử dụng|chỉ dựa|bắt buộc|"
                            r"constraints?|must not|do not|don't|never|avoid|at most|no more than|only use)\b", re.I),
    "định dạng đầu ra": re.compile(r"\b(?:định dạng|đầu ra|trả về|trả lời theo|kết quả gồm|output|format|json|yaml|"
                                   r"csv|markdown|bảng|table|danh sách đánh số|return|respond with|cột)\b", re.I),
}
MIN_PROMPT_ELEMENTS = 4
# Prompt nhận đầu ra của bước trước -> chuỗi prompt nhiều bước (tạo sản phẩm qua nhiều công đoạn).
_CHAIN_REF = re.compile(
    r"\b(?:kết quả (?:của )?bước|đầu ra (?:của )?bước|bước trước|bước \d+ ở trên|output (?:of|from) (?:step|the "
    r"previous)|previous step|step \d+ output)\b|\{\{?\s*(?:ket_qua|dau_ra|output|buoc|step)[\w]*\s*\}\}?", re.I)


def prompt_elements(prompt: str) -> list[str]:
    """Which of the 5 prompt components (PROMPT_ELEMENTS) a prompt block contains."""
    return [name for name, pattern in PROMPT_ELEMENTS.items() if pattern.search(prompt or "")]


def analyze_prompt_structure(body_markdown: str) -> tuple[int, list[str], int]:
    """(prompts with >= MIN_PROMPT_ELEMENTS components, gaps of the complete-length prompts that lack them,
    prompts that take the previous step's output). Only ```prompt/ai/… blocks of >= 25 words count: short
    one-liners are inline examples, not the article's deliverable."""
    structured, gaps, chained = 0, [], 0
    for index, (language, code) in enumerate(iter_code_blocks(body_markdown or ""), start=1):
        if (language or "").lower() not in PROMPT_LANGS or not is_complete_example(code, prompt=True):
            continue
        found = prompt_elements(code)
        if len(found) >= MIN_PROMPT_ELEMENTS:
            structured += 1
        else:
            missing = [name for name in PROMPT_ELEMENTS if name not in found]
            gaps.append(f"khối #{index}: thiếu {', '.join(missing)}")
        if _CHAIN_REF.search(code):
            chained += 1
    return structured, gaps, chained


def _significant_lines(code: str) -> list[str]:
    lines = [_norm_line(line) for line in code.split("\n")]
    return [line for line in lines if len(line) >= 8 and not _TRIVIAL.match(line)]


def _shingles(text: str, size: int = 6) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", text.lower())
    return {tuple(words[i:i + size]) for i in range(max(0, len(words) - size + 1))}


def _similarity(written: str, sample: str, *, prompt: bool) -> float:
    """0..1 — how much of the AI-written block comes from the sample."""
    if prompt:
        mine = _shingles(written)
        if not mine:
            return 0.0
        return len(mine & _shingles(sample)) / len(mine)
    mine = _significant_lines(written)
    if not mine:
        return 0.0
    theirs = set(_significant_lines(sample))
    containment = sum(1 for line in mine if line in theirs) / len(mine)
    a = "\n".join(mine)
    b = "\n".join(_significant_lines(sample))
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    ratio = matcher.ratio() if matcher.quick_ratio() >= NEAR_COPY_RATIO else 0.0
    return max(ratio if ratio >= NEAR_COPY_RATIO else 0.0, containment if containment >= LINE_CONTAINMENT else 0.0)


def _substantial(code: str, *, prompt: bool) -> bool:
    if prompt:
        return len(re.findall(r"\w+", code)) >= 25
    return len(_significant_lines(code)) >= 3


def _resolve_placeholders(body: str, dossier: ResearchDossier) -> tuple[str, Any]:
    from src.editorial.postprocess import CODE_PLACEHOLDER, sanitize_body

    if not CODE_PLACEHOLDER.search(body or ""):
        return body, None
    return sanitize_body(body, dossier, [])


def check_technical_examples(body_markdown: str, dossier: ResearchDossier, *, required: bool,
                             sanitize_report: Any = None) -> TechnicalReport:
    """See module docstring. ``body_markdown``: the sanitised body (``sanitize_body`` output) or a raw body
    that still contains ``[[CODE:Cn]]`` lines (resolved here). ``sanitize_report`` (optional
    ``SanitizeReport``) supplies the placeholders that sanitising had to reject."""
    from src.research.code_registry import ensure_code_registry

    samples: list[CodeSnippet] = ensure_code_registry(dossier)
    body, own_report = _resolve_placeholders(body_markdown or "", dossier)
    report_source = sanitize_report or own_report
    reusable = {s.code: s for s in samples if s.reusable}
    report = TechnicalReport(required=required, code_blocks=0, prompt_blocks=0,
                             source_samples_available=len(samples), injected=[], rejected_placeholders=[],
                             problems=[], reusable_available=[s.id or "" for s in samples if s.reusable],
                             complete_examples=0)
    for index, (language, code) in enumerate(iter_code_blocks(body), start=1):
        lang = (language or "").lower()
        prompt = lang in PROMPT_LANGS
        if prompt:
            report.prompt_blocks += 1
        elif lang not in OUTPUT_LANGS:
            report.code_blocks += 1
        if lang not in OUTPUT_LANGS and is_complete_example(code, prompt=prompt, language=lang):
            report.complete_examples = (report.complete_examples or 0) + 1
        if code in reusable:
            report.injected.append(reusable[code].id or "")
            continue
        if not _substantial(code, prompt=prompt):
            continue
        best: tuple[float, CodeSnippet] | None = None
        for sample in samples:
            sample_prompt = prompt or sample.kind == "prompt"
            score = _similarity(code, sample.code, prompt=sample_prompt)
            if score and (best is None or score > best[0]):
                best = (score, sample)
        if best is None:
            continue
        score, sample = best
        threshold = PROMPT_SHINGLE if (prompt or sample.kind == "prompt") else min(NEAR_COPY_RATIO, LINE_CONTAINMENT)
        if score < threshold:
            continue
        where = f"khối #{index} ≈ {sample.id} ({sample.sid}, {score:.0%})"
        if not sample.reusable:
            report.copied_restricted.append(where)
        else:
            report.retyped_reusable.append(where)
    if report_source is not None:
        report.rejected_placeholders = list(getattr(report_source, "rejected_placeholders", []) or [])
        report.injected = list(dict.fromkeys([*report.injected,
                                               *getattr(report_source, "injected_code", [])]))
    report.injected = list(dict.fromkeys(report.injected))
    report.structured_prompts, report.prompt_gaps, report.chained_prompts = analyze_prompt_structure(body)
    if required and report.code_blocks + report.prompt_blocks == 0:
        hint = ""
        if report.reusable_available:
            hint = f" (nguồn có mẫu được phép chèn: {', '.join(report.reusable_available[:6])} — dùng [[CODE:Cn]])"
        elif samples:
            hint = f" (nguồn có {len(samples)} mẫu chỉ để tham khảo — cần tự viết ví dụ tương đương)"
        report.problems.append("bài kỹ thuật không có ví dụ code/prompt nào" + hint)
    elif required and not report.complete_examples:
        report.problems.append(
            f"bài kỹ thuật không có ví dụ hoàn chỉnh nào (chỉ có lệnh cài đặt/sơ đồ/cây thư mục/đoạn trích ngắn; cần "
            f"ít nhất một khối code >= {COMPLETE_CODE_LINES} dòng có nghĩa hoặc prompt >= {COMPLETE_PROMPT_WORDS} từ "
            "minh họa trực tiếp kỹ thuật chính của bài)")
    if report.copied_restricted:
        report.problems.append("code có vẻ chép từ nguồn không cho phép: " + "; ".join(report.copied_restricted[:4])
                               + " — phải tự viết ví dụ tương đương")
    if report.retyped_reusable:
        ids = sorted({item.split("≈ ")[1].split(" ")[0] for item in report.retyped_reusable})
        report.problems.append("code nguồn bị gõ lại sai lệch (nên dùng " + ", ".join(f"[[CODE:{i}]]" for i in ids)
                               + "): " + "; ".join(report.retyped_reusable[:4]))
    if report.rejected_placeholders:
        reasons = list(getattr(report_source, "rejected_code", []) or [])[:4]
        detail = "; ".join(reasons) if reasons else ", ".join(report.rejected_placeholders)
        report.problems.append("placeholder mã/prompt không dùng được, đã gỡ khỏi bài: " + detail
                               + " — cần tự viết ví dụ tương đương")
    return report


# =========================================================================== technical identifiers
# Tên API/cờ/đường dẫn/tham số đặt trong inline code ở VĂN XUÔI là khẳng định về một thứ có thật. Model nhỏ hay bịa
# hoặc gõ sai (E2E 30/11/2026: "llama.cons", tham số sysfs đoán mò) — Critical Reviewer không bắt được. Chỉ xét
# định danh có dạng kỹ thuật rõ ràng; định danh do chính ví dụ code của bài định nghĩa thì bỏ qua.
_INLINE = re.compile(r"(?<!`)`([^`\n]{4,80})`(?!`)")
_TECHY = re.compile(r"[._/:#=\-]|[a-z][A-Z]|_")
_PLACEHOLDER_ID = re.compile(r"^(?:your[_-]|<|\$\{|\{\{)|_HERE$|^YOUR", re.I)
_TAG_ONLY = re.compile(r"^</?[a-z][\w-]*>$", re.I)
INLINE_CODE_SPAN = re.compile(r"`[^`\n]*`")
_BARE_TECH = re.compile(r"(?<![\w/@.:#-])([a-z][a-z0-9]*(?:[._][a-z0-9]+)+)(?![\w(/-]|\.\w)")
_TLDS = frozenset({"com", "net", "org", "io", "vn", "dev", "ai", "app", "co", "info", "me", "gov", "edu", "html", "htm",
                   "tv", "uk", "us", "jp", "de", "fr"})


def unsourced_identifiers(body_markdown: str, dossier: ResearchDossier, *, limit: int = 8) -> list[str]:
    """Inline-code technical identifiers of the prose that occur in no source text, no source sample and no code
    block of the article itself (case-insensitive) — candidates for an invented API name, flag or path."""
    from src.research.code_registry import ensure_code_registry
    from src.utils.text import FENCE_ANY

    own_code = "\n".join(code for _, code in iter_code_blocks(body_markdown or "")).lower()
    prose = FENCE_ANY.sub("\n", body_markdown or "")
    corpus = "\n".join([*(s.text or s.excerpt or "" for s in dossier.sources),
                        *(s.code for s in ensure_code_registry(dossier)),
                        *(c.code for s in dossier.sources for c in s.code_snippets)]).lower()
    found: list[str] = []
    prose_plain = INLINE_CODE_SPAN.sub(" ", prose)
    tokens = [m.group(1).strip().split()[0].rstrip(",.;:") for m in _INLINE.finditer(prose) if m.group(1).strip()]
    # Tên tệp/thư viện có dấu chấm/gạch dưới viết trần trong câu ("llama.cpp", "nvidia_rs.ko") cũng là khẳng định
    # kỹ thuật — model nhỏ hay gõ sai ("llama.cons").
    tokens += [m.group(1) for m in _BARE_TECH.finditer(prose_plain)
               if m.group(1).rsplit(".", 1)[-1].lower() not in _TLDS]
    for token in tokens:
        if len(token) < 4 or token.endswith(("_", "-")) or not _TECHY.search(token) or "..." in token \
                or _PLACEHOLDER_ID.search(token) or _TAG_ONLY.match(token):
            continue  # "try...catch": dấu ba chấm, không phải tên API
        key = token.lower()
        if key in corpus or key in own_code or token in found:
            continue
        found.append(token)
        if len(found) >= limit:
            break
    return found


def copied_block_numbers(report: TechnicalReport) -> set[int]:
    """1-based numbers of the article's code blocks that copy a NON-reusable source sample ("khối #2 ≈ C61")."""
    return {int(m.group(1)) for item in report.copied_restricted for m in [re.match(r"khối #(\d+)", item)] if m}


def copied_sample_ids(report: TechnicalReport) -> set[str]:
    """Ids of the NON-reusable source samples the article copied ("khối #2 ≈ C61" -> "C61")."""
    return {m.group(1) for item in report.copied_restricted for m in [re.search(r"≈\s*(C\d+)", item)] if m}
