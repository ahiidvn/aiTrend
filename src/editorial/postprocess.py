"""Post-processing of AI-written Markdown.

* ``sanitize_body``: resolve ``[[CODE:Cn]]`` placeholders into the exact registry sample + attribution
  (before any validation), remove fabricated URLs / unknown citation IDs / invalid internal
  links (recording each fix), drop H1, AI-written reference sections/lists and stray
  metadata lines at the edges of the body.
* ``render_article_markdown``: resolve [S#] markers (stripped in ``end_only`` style, or into
  numbered source links), L# into real ahi.id.vn URLs, add honest verification notes under
  code blocks, and append the references section + AI-role disclosure. URLs therefore come
  only from the Source Registry or the site index — never from the model.

Inline code spans (`...`) and fenced code blocks are masked before every prose transform, so
URL removal, spacing cleanup, blank-line collapsing and citation stripping never alter code.
Injected samples are inserted after all prose transforms, so they stay byte-exact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from src.core.models import CodeSnippet, InternalLink, ResearchDossier, ResearchSource
from src.research.code_registry import ensure_code_registry, kind_word, plain_label
from src.utils.text import (
    FENCE_ANY,
    mask_inline_code,
    nfc,
    remove_references_section,
    strip_inline_code,
    unmask_inline_code,
)
from src.validation.citations import EXAMPLE_DOMAINS
from src.validation.code_validator import CodeBlockResult, verification_label

_CITE_GROUP = re.compile(r"((?:\[S\d+\])+)")
_PRIMARY_TYPES = frozenset({"original", "official_docs", "release_notes", "repository", "research_paper", "statistics"})
_ONE_CITE = re.compile(r"\[(S\d+)\]")
# Mã [S#] trong khối code do AI viết: đứng sau khoảng trắng/dấu câu (không sát tên biến như "data[S1]").
_CODE_CITE = re.compile(r"[ \t]?(?<![\w\]])(?:\[S\d+\])+")
_MD_LINK = re.compile(r"(?<!!)\[([^\]]+)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
_BARE_URL = re.compile(r"(?<![(\[\"'=`<])https?://[^\s<>\"')\]`]+", re.I)
_AUTOLINK = re.compile(r"<(https?://[^\s<>]+)>", re.I)
_LEADING_FENCE = re.compile(r"\A\s*```(?:markdown|md)?\s*\n(.*?)\n```\s*\Z", re.S | re.I)

# Dòng metadata do AI tự viết ("Slug: …", "**Meta description:** …"). Chỉ bị loại khi là phần mở đầu của
# thân bài, cụm cuối bài, hoặc cụm >= 2 dòng giữa bài có dấu hiệu rõ là metadata (slug dạng a-b-c, danh sách
# tag, giá trị trong ngoặc kép). Một đoạn định nghĩa "Slug: là phần cuối của URL…" trong bài SEO được giữ.
_META_LABELS = (r"meta description|mô tả meta|slug|tiêu đề seo|seo title|từ khóa chính|từ khóa|primary keyword|"
                r"tags|nhãn bài viết")
_META_SEP = r"\s*(?:(?:\*\*|__)\s*:|:\s*(?:\*\*|__)?)\s*"
_META_LINE = re.compile(r"^\s*(?:\*\*|__)?\s*(?P<label>" + _META_LABELS + r")" + _META_SEP + r"(?P<value>\S.*)$", re.I)
_EDGE_META_LINE = re.compile(r"^\s*(?:\*\*|__)?\s*(?:" + _META_LABELS + r"|tiêu đề|title)" + _META_SEP + r"\S.*$",
                             re.I)
# Nhãn danh sách nguồn do AI tự viết (không phải heading): "**Nguồn tham khảo:**", "Nguồn:", "References"
_REF_LABEL = re.compile(
    r"^[ \t]*(?:\*\*|__)?[ \t]*(?:nguồn tham khảo|tài liệu tham khảo|nguồn dẫn|nguồn trích dẫn|nguồn|references|"
    r"sources)[ \t]*:?[ \t]*(?:\*\*|__)?[ \t]*:?[ \t]*$", re.I)
_LIST_ITEM = re.compile(r"^[ \t]*(?:[-*+]|\d+[.)])[ \t]+\S")


@dataclass
class SanitizeReport:
    removed_urls: list[str] = field(default_factory=list)
    removed_internal: list[str] = field(default_factory=list)
    removed_citations: list[str] = field(default_factory=list)
    demoted_h1: int = 0
    removed_reference_section: bool = False
    removed_meta_lines: list[str] = field(default_factory=list)
    # ---- mã/prompt mẫu [[CODE:Cn]]
    injected_code: list[str] = field(default_factory=list)  # C# đã chèn nguyên văn (kèm ghi nguồn)
    rejected_code: list[str] = field(default_factory=list)  # "C5: lý do" — placeholder bị gỡ (không được phép...)
    misplaced_code: list[str] = field(default_factory=list)  # placeholder không đứng riêng một dòng -> đã gỡ
    normalized_code: list[str] = field(default_factory=list)  # khối AI gõ lại trùng mẫu được phép -> thay bằng gốc
    removed_attributions: int = 0  # dòng "…trích nguyên văn từ…" do AI tự viết

    @property
    def rejected_placeholders(self) -> list[str]:
        """IDs of placeholders that could not be honoured (not reusable, unknown or misplaced)."""
        ids = [item.split(":", 1)[0].strip() for item in self.rejected_code + self.misplaced_code]
        return list(dict.fromkeys(ids))

    def as_notes(self) -> list[str]:
        notes = []
        if self.removed_urls:
            notes.append(f"Đã loại {len(self.removed_urls)} URL do AI tự tạo: {', '.join(self.removed_urls[:5])}")
        if self.removed_internal:
            notes.append(f"Đã loại liên kết nội bộ không hợp lệ: {', '.join(self.removed_internal[:5])}")
        if self.removed_citations:
            notes.append(f"Đã loại mã nguồn không hợp lệ: {', '.join(self.removed_citations[:8])}")
        if self.demoted_h1:
            notes.append(f"Đã bỏ/hạ cấp {self.demoted_h1} heading H1")
        if self.removed_reference_section:
            notes.append("Đã bỏ mục nguồn tham khảo do AI tự viết (hệ thống tự dựng từ Source Registry)")
        if self.removed_meta_lines:
            notes.append("Đã bỏ dòng metadata do AI viết vào thân bài: "
                          + " | ".join(line[:60] for line in self.removed_meta_lines[:3]))
        if self.injected_code:
            notes.append(f"Đã chèn nguyên văn mã/prompt mẫu từ nguồn: {', '.join(dict.fromkeys(self.injected_code))} "
                         "— kèm ghi nguồn và giấy phép; chủ website kiểm tra điều kiện giấy phép trước khi đăng.")
        if self.normalized_code:
            notes.append(f"Khối code AI tự gõ lại trùng mẫu được phép {', '.join(dict.fromkeys(self.normalized_code))}"
                         " — đã thay bằng bản gốc nguyên văn kèm ghi nguồn.")
        if self.rejected_code:
            notes.append("Placeholder mã/prompt bị từ chối và đã gỡ khỏi bài: " + "; ".join(self.rejected_code[:6])
                         + " — cần tự viết ví dụ tương đương.")
        if self.misplaced_code:
            notes.append(f"Placeholder [[CODE:Cn]] không đứng riêng một dòng nên đã bị gỡ: "
                         f"{', '.join(self.misplaced_code[:6])} — cần đặt trên một dòng riêng.")
        if self.removed_attributions:
            notes.append(f"Đã bỏ {self.removed_attributions} dòng ghi nguồn mã do AI tự viết (hệ thống tự tạo dòng "
                         "ghi nguồn cho mẫu chèn nguyên văn).")
        return notes


def clean_ai_markdown(text: str) -> str:
    text = nfc(text).replace("\r\n", "\n").strip()
    match = _LEADING_FENCE.match(text)
    if match:
        text = match.group(1).strip()
    return text


# Mã nguồn viết sai dạng mà prompt đã cấm nhưng model nhỏ vẫn hay dùng: "[S2, S3]", "[S1; S4]", "[S2 và S5]",
# "[Nguồn: S3]", "[S2-S4]". Trước đây chúng lọt nguyên văn ra bài đăng (E2E 30/11/2026: "[S2, S3]").
_GROUPED_CITE = re.compile(
    r"\[[ \t]*(?:(?:nguồn|source|sources|ref)[ \t]*:?[ \t]*)?"
    r"(S\d+(?:[ \t]*(?:[,;/&]|và|and|[-–—])[ \t]*S?\d+)*)[ \t]*\]", re.I)
_CITE_PART = re.compile(r"S?(\d+)(?:[ \t]*[-–—][ \t]*S?(\d+))?", re.I)
# Mã liên kết nội bộ viết trần thay vì [anchor](L1): "[L1]", "(L2)", "[L1, L2]"
_BARE_LID = re.compile(r"[ \t]*(?:\[[ \t]*(L\d+)(?:[ \t]*[,;][ \t]*L\d+)*[ \t]*\](?!\()|(?<!\])\([ \t]*(L\d+)[ \t]*\))")


def _expand_cites(match: re.Match[str]) -> str:
    ids: list[str] = []
    for part in _CITE_PART.finditer(match.group(1)):
        start, end = int(part.group(1)), int(part.group(2) or part.group(1))
        if end < start or end - start > 9:
            end = start
        ids.extend(f"S{n}" for n in range(start, end + 1))
    return "".join(f"[{sid}]" for sid in dict.fromkeys(ids))


def normalize_citation_markers(markdown: str) -> str:
    """Canonical ``[S1][S2]`` markers in prose (code blocks and inline code untouched), so every checker and the
    citation stripper see the same thing the writer meant."""
    def fix(chunk: str) -> str:
        if "[" not in chunk:
            return chunk
        masked, spans = mask_inline_code(chunk)
        return unmask_inline_code(_GROUPED_CITE.sub(_expand_cites, masked), spans)

    return "".join(chunk if is_code else fix(chunk) for is_code, chunk in _split_fences(markdown))


def _split_fences(markdown: str) -> list[tuple[bool, str]]:
    """[(is_code, chunk)] so prose transforms never touch code blocks — including fences indented inside
    list items and fences inside > blockquotes/callouts."""
    parts: list[tuple[bool, str]] = []
    last = 0
    for match in FENCE_ANY.finditer(markdown):
        if match.start() > last:
            parts.append((False, markdown[last:match.start()]))
        parts.append((True, match.group(0)))
        last = match.end()
    if last < len(markdown):
        parts.append((False, markdown[last:]))
    return parts


def _normalized_code(code: str) -> str:
    lines = (re.sub(r"^[ \t]*(?:>[ \t]?)*[ \t]*", "", line).rstrip() for line in (code or "").split("\n"))
    return "\n".join(line for line in lines if line)


def _result_for_fence(chunk: str, position: int, by_position: dict[int, CodeBlockResult],
                      results: list[CodeBlockResult], used: set[int]) -> CodeBlockResult | None:
    """Validation result of this fence: same position when the code matches, otherwise the first unused
    result with identical code (robust if the validator and this splitter ever count fences differently)."""
    fence = FENCE_ANY.match(chunk)
    code = _normalized_code(fence.group("code") if fence else chunk)
    candidate = by_position.get(position)
    if candidate is not None and candidate.index not in used and _normalized_code(candidate.code) == code:
        used.add(candidate.index)
        return candidate
    for result in results:
        if result.index not in used and _normalized_code(result.code) == code:
            used.add(result.index)
            return result
    return None


# =========================================================================== citation stripping
_CAP = "\ue0ff"  # đánh dấu "viết hoa từ kế tiếp" (đầu câu sau khi bỏ cụm "Theo [S1],")
_LEAD_WORDS = (r"(?:theo|dựa theo|dẫn theo|căn cứ theo|căn cứ vào|dựa trên|according to|per|nguồn tin|nguồn|"
               r"source|sources|xem)")
_REPORT_VERBS = r"(?:cho biết|cho thấy|nêu|chỉ ra|ghi nhận|đưa tin|xác nhận|viết|nhận định|nói)"
_GENERIC_RUN = r"\[S\d+\](?:[ \t]*(?:[,;]|và|and|&)?[ \t]*\[S\d+\])*"
_INVALID_RUN = r"\[S0\](?:[ \t]*(?:[,;]|và|and|&)?[ \t]*\[S0\])*"  # mã không hợp lệ được thay tạm bằng [S0]
_BARE_LEAD_HINT = re.compile(r"\b(?:như|theo|dựa theo|dựa trên)[ \t]+S\d+\b", re.I)
_LINE_PREFIX = re.compile(
    r"^([ \t]*(?:>[ \t]?)*[ \t]*(?:(?:[-*+]|\d+[.)])[ \t]+)?(?:\[[ xX]\][ \t]+)?(?:#{1,6}[ \t]+)?)")


@dataclass(frozen=True)
class _StripPatterns:
    marker: str
    paren: re.Pattern[str]
    paren_bare: re.Pattern[str] | None
    lead: re.Pattern[str]
    lead_bare: re.Pattern[str] | None
    enclosed: re.Pattern[str]
    mid: re.Pattern[str]
    colon_end: re.Pattern[str]
    trail: re.Pattern[str]


@lru_cache(maxsize=4)
def _patterns(run: str) -> _StripPatterns:
    generic = run != _INVALID_RUN
    return _StripPatterns(
        marker="[S" if generic else "[S0",
        paren=re.compile(r"[ \t]*\([ \t]*(?:(?:theo|xem|nguồn|see|via|source|cf\.?)[ \t]*:?[ \t]*)?" + run
                         + r"[ \t]*\)", re.I),
        paren_bare=re.compile(r"[ \t]*\([ \t]*S\d+(?:[ \t]*[,;][ \t]*S\d+)*[ \t]*\)") if generic else None,
        lead=re.compile(
            r"(?P<pre>^|(?<=[.!?…:;])[ \t]+)(?P<e1>\*\*|__)?[ \t]*"
            r"(?:" + _LEAD_WORDS + r"[ \t]*:?[ \t]*(?P<e2>\*\*|__)?[ \t]*:?[ \t]*" + run
            + r"(?:[ \t]+(?:thì|" + _REPORT_VERBS + r")(?:[ \t]+rằng)?)?"
            r"|(?:như[ \t]+)?" + run + r"[ \t]+" + _REPORT_VERBS + r"(?:[ \t]+rằng)?)"
            r"[ \t]*(?P<e3>\*\*|__)?[ \t]*(?:(?P<end>[.!?…;])|[,:—–-])?[ \t]*",
            re.I),
        # "Như S1 cho biết, …" / "Theo S2, …" — mã nguồn viết trần (không ngoặc) ở đầu mệnh đề
        lead_bare=re.compile(
            r"(?P<pre>^|(?<=[.!?…:;])[ \t]+)(?:như|theo|dựa theo|dựa trên)[ \t]+S\d+(?:[ \t]*(?:,|và|and)[ \t]*S\d+)*"
            r"(?:[ \t]+" + _REPORT_VERBS + r"(?:[ \t]+rằng)?)?[ \t]*[,:—–-]?[ \t]*(?=\S)", re.I) if generic else None,
        enclosed=re.compile(r"[ \t]*,[ \t]*(?:theo|dựa theo|dựa trên|according to)[ \t]+" + run + r"[ \t]*,[ \t]*",
                            re.I),
        mid=re.compile(r"[ \t]*[,;]?[ \t]*(?:theo|dựa theo|dựa trên|according to)[ \t]+" + run
                       + r"(?=[ \t]*(?:[,.;:!?…)\]]|$))", re.I),
        colon_end=re.compile(r"[ \t]*:[ \t]*" + run + r"[ \t]*[.;]?[ \t]*$"),
        trail=re.compile(r"[ \t]*" + run),
    )


def _capitalize(match: re.Match[str]) -> str:
    word = match.group(1)
    first = word[0]
    # Không viết hoa từ có chữ hoa bên trong (iPhone, eBay, macOS) hay token code.
    if first.isalpha() and first.islower() and not any(ch.isupper() for ch in word[1:]):
        return first.upper() + word[1:]
    return word


def _needs_strip(text: str, pats: _StripPatterns) -> bool:
    if pats.marker in text:
        return True
    return pats.paren_bare is not None and ("(S" in text or bool(_BARE_LEAD_HINT.search(text)))


def _strip_content(content: str, pats: _StripPatterns) -> str:
    if not _needs_strip(content, pats):
        return content
    text = pats.paren.sub("", content)
    if pats.paren_bare is not None:
        text = pats.paren_bare.sub("", text)

    def lead(match: re.Match[str]) -> str:
        groups = match.groupdict()
        consumed = "".join(groups.get(name) or "" for name in ("e1", "e2", "e3"))
        reopen = "**" if consumed.count("**") % 2 else "__" if consumed.count("__") % 2 else ""
        start = match.start()
        sentence_start = start == 0 or text[:start].rstrip()[-1:] in (".", "!", "?", "…")
        return (match.group("pre") or "") + reopen + (_CAP if sentence_start else "")

    text = pats.lead.sub(lead, text)
    if pats.lead_bare is not None:
        text = pats.lead_bare.sub(lead, text)
    text = pats.enclosed.sub(" ", text)
    text = pats.mid.sub("", text)
    text = pats.colon_end.sub("", text)
    text = pats.trail.sub("", text)
    if text == content:
        return content
    text = re.sub(_CAP + r"+(\S+)", _capitalize, text).replace(_CAP, "")
    text = re.sub(r"[ \t]+([.,;:!?…)\]])", r"\1", text)
    text = re.sub(r"([,;:])[ \t]*([.!?…])", r"\2", text)
    text = re.sub(r",[ \t]*,", ",", text)
    text = re.sub(r"\([ \t]*\)", "", text)
    text = re.sub(r"(?<!\*)\*\*\*\*(?!\*)|(?<!_)____(?!_)", "", text)
    text = re.sub(r"^[ \t]*[,;:.]+[ \t]*", "", text)
    text = re.sub(r"[ \t]{2,}", " ", text).strip()
    return "" if re.fullmatch(r"[\s.,;:!?…*_—–-]*", text) else text


def _pad_cell(original: str, new: str) -> str:
    if new == original.strip():
        return original
    lead = original[: len(original) - len(original.lstrip())] or " "
    trail = original[len(original.rstrip()):] or " "
    return lead + new + trail if new else " "


def _strip_lines(text: str, run: str) -> str:
    pats = _patterns(run)
    masked, spans = mask_inline_code(text)
    out: list[str] = []
    for line in masked.split("\n"):
        if not _needs_strip(line, pats):
            out.append(line)
            continue
        if line.lstrip().startswith("|"):
            cells = line.split("|")
            out.append("|".join([cells[0], *(_pad_cell(c, _strip_content(c.strip(), pats)) if c.strip() else c
                                              for c in cells[1:])]))
            continue
        prefix = _LINE_PREFIX.match(line).group(1)  # type: ignore[union-attr]
        content = line[len(prefix):]
        new = _strip_content(content, pats)
        if new == content:
            out.append(line)
        elif new:
            out.append(prefix + new)
        # dòng chỉ còn lại mã nguồn/nhãn "Nguồn:" -> bỏ hẳn (không để "- " hay "> " trống)
    return unmask_inline_code("\n".join(out), spans)


def strip_citation_markers(text: str) -> str:
    """Remove internal [S#] markers so the published article has no per-idea citations.

    "Theo [S1], Google công bố…" -> "Google công bố…";  "… tăng mạnh [S2][S3]." -> "… tăng mạnh.";
    "- Theo [S1] và [S2], các bước…" -> "- Các bước…";  "Nguồn: [S1]" (cả dòng) -> bỏ dòng.
    Works line by line, keeping list/quote/heading/table structure; inline code is never touched.
    """
    return _strip_lines(text, _GENERIC_RUN)


# =========================================================================== sanitize
def _strong_meta(line: str) -> bool:
    """The line is unmistakably generated metadata (not prose that merely starts with "Slug:")."""
    match = _META_LINE.match(line)
    if not match:
        return False
    label = match.group("label").lower()
    value = match.group("value").strip().strip("*_").strip()
    if re.fullmatch(r"[\"“'`].*[\"”'`]\.?", value):
        return True  # giá trị trong ngoặc kép/backtick: "Meta description: “…”"
    if label == "slug":
        return bool(re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)+/?", value.strip("`\"'")))
    if label in ("tags", "nhãn bài viết", "từ khóa", "từ khóa chính", "primary keyword"):
        return "," in value and not value.endswith((".", "!", "?"))
    return False


def _remove_meta_lines(text: str) -> tuple[str, list[str]]:
    lines = text.split("\n")
    remove: set[int] = set()
    filled = [i for i, line in enumerate(lines) if line.strip()]
    for index in filled:  # phần mở đầu do AI tự thêm: "Tiêu đề: …", "Slug: …"
        if not _EDGE_META_LINE.match(lines[index]):
            break
        remove.add(index)
    runs: list[list[int]] = []
    for index in filled:
        match = _META_LINE.match(lines[index])
        if index in remove or not match:
            continue
        value = match.group("value").strip().lstrip("*_ ")
        if value[:1].islower() and not _strong_meta(lines[index]):
            continue  # "Slug: là phần cuối của URL…" — câu định nghĩa trong bài, không phải metadata
        if runs and index - runs[-1][-1] <= 2 and all(not lines[i].strip() for i in range(runs[-1][-1] + 1, index)):
            runs[-1].append(index)
        else:
            runs.append([index])
    last = filled[-1] if filled else -1
    for run in runs:
        strong = any(_strong_meta(lines[i]) for i in run)
        at_end = run[-1] == last
        if strong and (len(run) >= 2 or at_end) or at_end and (len(run) >= 2 or re.match(
                r"^\s*(?:\*\*|__)?\s*(?:meta description|mô tả meta)", lines[run[0]], re.I)):
            remove.update(run)
    removed = [lines[i].strip() for i in sorted(remove)]
    return "\n".join(line for i, line in enumerate(lines) if i not in remove), removed


def _remove_reference_lists(chunk: str) -> tuple[str, bool]:
    """Drop AI-written source lists introduced by a label line (not a heading)."""
    lines = chunk.split("\n")
    out: list[str] = []
    removed = False
    index = 0
    while index < len(lines):
        if _REF_LABEL.match(lines[index]):
            probe = index + 1
            while probe < len(lines) and not lines[probe].strip() and probe - index <= 2:
                probe += 1
            if probe < len(lines) and _LIST_ITEM.match(lines[probe]):
                while probe < len(lines) and (_LIST_ITEM.match(lines[probe]) or
                                              (lines[probe].startswith(("  ", "\t")) and lines[probe].strip())):
                    probe += 1
                index = probe
                removed = True
                continue
        out.append(lines[index])
        index += 1
    return "\n".join(out), removed


# =========================================================================== code samples [[CODE:Cn]]
CODE_PLACEHOLDER = re.compile(r"\[\[\s*CODE\s*:\s*(C\d+)\s*\]\]", re.I)
_PLACEHOLDER_LINE = re.compile(
    r"^(?P<indent>[ \t]*)(?:>[ \t]?)*[ \t]*(?P<wrap>`{1,2}|\*{1,2}|_{1,2})?[ \t]*"
    r"\[\[\s*CODE\s*:\s*(?P<id>C\d+)\s*\]\][ \t]*(?P=wrap)?[ \t]*[.;,:]?[ \t]*$", re.I)
_ATTRIBUTION_LINE = re.compile(
    r"^[ \t]*(?:>[ \t]?)*[ \t]*[*_]{1,2}[ \t]*(?:Mã|Prompt|Cấu trúc|Kết quả)\s+mẫu\s+trích\s+nguyên\s+văn\s+từ\b.*$",
    re.I)
_SLOT_MARK = "\ue0fd"  # dòng giữ chỗ nội bộ: \ue0fd + ký tự chỉ số + \ue0fd (không chữ/số/dấu câu)
_SLOT_LINE = re.compile("^[ \t]*" + _SLOT_MARK + "([\ue300-\uf8fe])" + _SLOT_MARK + "[ \t]*$")
_LIST_LINE = re.compile(r"^[ \t]*(?:[-*+]|\d{1,9}[.)])[ \t]+\S")


def _same_code(written: str, original: str) -> bool:
    """Equal up to trailing whitespace / tab expansion / surrounding blank lines (AI retyping noise)."""
    def norm(code: str) -> str:
        lines = [line.rstrip().expandtabs(4) for line in code.replace("\r\n", "\n").split("\n")]
        return "\n".join(lines).strip("\n")

    return written == original or norm(written) == norm(original)


def _fence_code(chunk: str) -> str | None:
    from src.exporters.html import prepare_markdown

    blocks = prepare_markdown(chunk)[1]
    return blocks[0][1] if len(blocks) == 1 else None


def _normalize_code_references(text: str, samples: dict[str, CodeSnippet], report: SanitizeReport) -> str:
    """Before tokenising: a fence that only wraps a placeholder becomes the placeholder; a fence that
    reproduces a REUSABLE sample (exactly, or with whitespace noise) becomes its placeholder, so the
    exact original + attribution is inserted; "…trích nguyên văn từ…" lines are dropped (the system
    writes them). Makes ``sanitize_body`` idempotent on its own output."""
    reusable = [s for s in samples.values() if s.reusable]
    parts = _split_fences(text)
    out: list[str] = []
    expect_attribution = False  # khối vừa đổi về placeholder: dòng ghi nguồn ngay sau nó là của hệ thống
    for position, (is_code, chunk) in enumerate(parts):
        if is_code:
            fence = FENCE_ANY.match(chunk)
            indent = (fence.group("indent") if fence else "").expandtabs(4)
            code = _fence_code(chunk)
            only = CODE_PLACEHOLDER.fullmatch(code.strip()) if code is not None else None
            match = None if code is None or only else next((s for s in reusable if _same_code(code, s.code)), None)
            if only:
                out.append(f"{indent}[[CODE:{only.group(1).upper()}]]")
                expect_attribution = False
            elif match is not None:
                following = parts[position + 1][1] if position + 1 < len(parts) and not parts[position + 1][0] \
                    else ""
                first = next((line for line in following.split("\n") if line.strip()), "")
                if code != match.code or not _ATTRIBUTION_LINE.match(first):
                    report.normalized_code.append(match.id or "")  # AI tự gõ lại mẫu thay vì dùng placeholder
                out.append(f"{indent}[[CODE:{match.id}]]")
                expect_attribution = True
            else:
                out.append(chunk)
                expect_attribution = False
            continue
        kept: list[str] = []
        for line in chunk.split("\n"):
            if _ATTRIBUTION_LINE.match(line):
                if not expect_attribution:
                    report.removed_attributions += 1
                expect_attribution = False
                continue
            if line.strip():
                expect_attribution = False
            kept.append(line)
        out.append("\n".join(kept))
    return "".join(out)


def _tokenize_placeholders(text: str, samples: dict[str, CodeSnippet],
                           report: SanitizeReport) -> tuple[str, list[tuple[str, CodeSnippet]]]:
    """Standalone ``[[CODE:Cn]]`` lines of REUSABLE samples -> opaque token lines (resolved at the end);
    unknown / non-reusable / inline placeholders are removed and recorded in the report."""
    injections: list[tuple[str, CodeSnippet]] = []
    out: list[str] = []
    for is_code, chunk in _split_fences(text):
        if is_code or "[[" not in chunk:
            out.append(chunk)
            continue
        kept: list[str] = []
        for line in chunk.split("\n"):
            if not CODE_PLACEHOLDER.search(line):
                kept.append(line)
                continue
            standalone = _PLACEHOLDER_LINE.match(line)
            if not standalone:
                for found in CODE_PLACEHOLDER.findall(line):
                    report.misplaced_code.append(found.upper())
                rest = CODE_PLACEHOLDER.sub("", line)
                if rest.strip(" \t>*_`-.,;:"):
                    kept.append(re.sub(r"[ \t]{2,}", " ", rest).rstrip())
                continue
            sample_id = standalone.group("id").upper()
            sample = samples.get(sample_id)
            if sample is None:
                report.rejected_code.append(f"{sample_id}: không có trong registry mẫu của bài")
                continue
            if not sample.reusable:
                report.rejected_code.append(f"{sample_id}: {sample.reuse_reason or 'không được phép chép'}")
                continue
            # Giữ thụt lề khi placeholder thuộc một mục danh sách (bước 1, 2…); trong blockquote -> ra cấp ngoài cùng
            indent = standalone.group("indent").expandtabs(4) if ">" not in line else ""
            previous = next((x for x in reversed(kept) if x.strip()), "")
            in_list = bool(indent) and bool(_LIST_LINE.match(previous) or previous.startswith((" ", "\t")))
            indent = indent if in_list and len(indent) <= 8 else ""
            report.injected_code.append(sample_id)
            kept.append(f"{indent}{_SLOT_MARK}{chr(0xE300 + len(injections))}{_SLOT_MARK}")
            injections.append((indent, sample))
        out.append("\n".join(kept))
    return "".join(out), injections


def _fence_for(code: str) -> str:
    longest = max((len(run) for run in re.findall(r"`+", code)), default=0)
    return "`" * max(3, longest + 1)


def _info_string(sample: CodeSnippet) -> str:
    if sample.kind == "prompt":
        return "prompt"
    language = re.sub(r"[^\w+#.-]", "", sample.language or "")
    if sample.kind == "output" and language in ("", "prompt"):
        return "text"
    return "text" if language == "prompt" else language


def attribution_markdown(sample: CodeSnippet, *, cite: bool = True) -> str:
    """Italic credit line under an injected sample; links only to the Source Registry URL."""
    title = plain_label(sample.title) or plain_label(sample.publisher) or (sample.sid or "")
    url = sample.source_url or ""
    target = url.replace(" ", "%20").replace("(", "%28").replace(")", "%29")
    linked = f"[{title}]({target})" if re.match(r"^https?://[^\s<>]+$", target) else title
    licence = plain_label(sample.license, 60) or "không rõ"
    marker = f" [{sample.sid}]" if cite and sample.sid else ""
    return (f"*{kind_word(sample.kind)} trích nguyên văn từ {plain_label(sample.publisher, 80)} — {linked}, "
            f"giấy phép {licence}{marker}.*")


def render_code_sample(sample: CodeSnippet, *, indent: str = "", cite: bool = True) -> str:
    """Fenced block with the EXACT sample code (fence longer than any backtick run inside) + attribution."""
    fence = _fence_for(sample.code)
    body = "\n".join(indent + line if (indent and line) else line for line in sample.code.split("\n"))
    return (f"{indent}{fence}{_info_string(sample)}\n{body}\n{indent}{fence}\n\n"
            f"{indent}{attribution_markdown(sample, cite=cite)}")


def _inject_samples(text: str, injections: list[tuple[str, CodeSnippet]], dossier: ResearchDossier,
                    report: SanitizeReport) -> str:
    """Replace token lines by the rendered samples (exactly one blank line around each block). Runs after
    every prose transform and never re-processes the inserted code."""
    if not injections:
        return text
    valid = {s.sid for s in dossier.sources if s.verified}
    out: list[str] = []
    placed: set[int] = set()
    skip_blank = False
    for line in text.split("\n"):
        token = _SLOT_LINE.match(line)
        if token:
            number = ord(token.group(1)) - 0xE300
            if number >= len(injections):
                continue
            indent, sample = injections[number]
            placed.add(number)
            while out and not out[-1].strip():
                out.pop()
            if out:
                out.append("")
            out.extend(render_code_sample(sample, indent=indent, cite=sample.sid in valid).split("\n"))
            out.append("")
            skip_blank = True
            continue
        if skip_blank and not line.strip():
            continue
        skip_blank = False
        out.append(line)
    for number, (_, sample) in enumerate(injections):
        if number not in placed:  # dòng giữ chỗ nằm trong phần bị loại (vd. mục nguồn do AI tự viết)
            report.rejected_code.append(f"{sample.id}: nằm trong phần nội dung đã bị loại")
            if sample.id in report.injected_code:
                report.injected_code.remove(sample.id or "")
    return "\n".join(out).rstrip("\n") + "\n"


def restore_code_placeholders(body: str, dossier: ResearchDossier) -> str:
    """Sanitised body -> body with ``[[CODE:Cn]]`` lines again (for revision prompts: the writer sees the
    placeholder, not the expanded code + attribution it must not retype)."""
    samples = {s.id: s for s in ensure_code_registry(dossier) if s.id}
    return _normalize_code_references(body, samples, SanitizeReport())


COPIED_BLOCK_MARKER = ("[KHỐI ĐÃ GỠ — chép nguyên văn mẫu nguồn KHÔNG được phép sao chép. Viết tại đây một ví dụ TỰ "
                       "XÂY DỰNG tương đương (cấu trúc, tên biến, dữ liệu khác) và giải thích ngay sau khối.]")


def drop_code_blocks(markdown: str, codes: list[str], marker: str = COPIED_BLOCK_MARKER) -> str:
    """Replace the fenced blocks whose code is one of ``codes`` by ``marker`` — the previous draft given to a
    revision must not still contain the copied block (E2E 01/12/2026: two revisions kept re-copying it)."""
    targets = {_normalized_code(code) for code in codes if code and code.strip()}
    if not targets:
        return markdown
    return FENCE_ANY.sub(lambda m: marker if _normalized_code(m.group("code")) in targets else m.group(0), markdown)


def sanitize_body(
    body: str, dossier: ResearchDossier, internal_links: list[InternalLink]
) -> tuple[str, SanitizeReport]:
    report = SanitizeReport()
    registry = dossier.source_by_id()
    allowed_lids = {link.lid for link in internal_links}
    valid = {sid for sid, src in registry.items() if src.verified}
    text = clean_ai_markdown(body)
    text = normalize_citation_markers(text)
    # [[CODE:Cn]] -> token giữ chỗ (mẫu thật được chèn SAU mọi phép sửa văn xuôi để giữ nguyên từng byte)
    samples = {s.id: s for s in ensure_code_registry(dossier) if s.id}
    text = _normalize_code_references(text, samples, report)
    text, injections = _tokenize_placeholders(text, samples, report)
    lines = text.split("\n")
    if lines and re.match(r"^#\s+\S", lines[0]):
        lines = lines[1:]
        report.demoted_h1 += 1
    text = "\n".join(lines).strip()
    stripped = remove_references_section(text)
    if stripped != text:
        report.removed_reference_section = True
        text = stripped.strip()
    text, report.removed_meta_lines = _remove_meta_lines(text)

    def fix_prose(chunk: str) -> str:
        chunk, dropped = _remove_reference_lists(chunk)
        report.removed_reference_section |= dropped
        chunk, spans = mask_inline_code(chunk)

        def h1(match: re.Match[str]) -> str:
            report.demoted_h1 += 1
            return "## " + match.group(1)

        chunk = re.sub(r"^#\s+(.+)$", h1, chunk, flags=re.M)

        def link(match: re.Match[str]) -> str:
            label, target = match.group(1), match.group(2)
            if re.fullmatch(r"L\d+", target):
                if target in allowed_lids:
                    return match.group(0)
                report.removed_internal.append(target)
                return label
            if re.fullmatch(r"S\d+", target):
                return f"{label} [{target}]" if target in valid else label
            if any(domain in target for domain in EXAMPLE_DOMAINS):
                return match.group(0)
            report.removed_urls.append(target)
            return label

        chunk = _MD_LINK.sub(link, chunk)

        def bare_lid(match: re.Match[str]) -> str:
            # "[L1]" / "(L1)" đứng trần (không phải liên kết [anchor](L1)) — E2E 30/11/2026 lọt ra bài đăng.
            report.removed_internal.append(match.group(1) or match.group(2))
            return ""

        chunk = _BARE_LID.sub(bare_lid, chunk)

        def autolink(match: re.Match[str]) -> str:
            url = match.group(1)
            if any(domain in url for domain in EXAMPLE_DOMAINS):
                return match.group(0)
            report.removed_urls.append(url)
            return ""

        chunk = _AUTOLINK.sub(autolink, chunk)

        def bare(match: re.Match[str]) -> str:
            url = match.group(0).rstrip(".,;:!?")
            if any(domain in url for domain in EXAMPLE_DOMAINS):
                return match.group(0)
            report.removed_urls.append(url)
            return match.group(0)[len(url):]

        chunk = _BARE_URL.sub(bare, chunk)

        def cite_run(match: re.Match[str]) -> str:
            ids = _ONE_CITE.findall(match.group(0))
            keep = [sid for sid in dict.fromkeys(ids) if sid in valid]
            report.removed_citations.extend(sid for sid in ids if sid not in valid)
            if len(keep) == len(ids):
                return match.group(0)
            return "".join(f"[{sid}]" for sid in keep) if keep else "[S0]"

        chunk = re.sub(_GENERIC_RUN, cite_run, chunk)
        chunk = _strip_lines(chunk, _INVALID_RUN)  # bỏ cả cụm "Theo [S9]," quanh mã không hợp lệ
        fixed_lines = []
        for line in chunk.split("\n"):
            if not line.lstrip().startswith("|"):  # không đụng dòng bảng (căn lề ":---")
                line = re.sub(r"[ \t]+([.,;:!?])(?=\s|$)", r"\1", line)
                line = re.sub(r"(?<=\S)[ \t]{2,}(?=\S)", " ", line)
            fixed_lines.append(line)
        return unmask_inline_code("\n".join(fixed_lines), spans)

    def fix_code(chunk: str) -> str:
        # Mã [S#] trong khối do AI viết (sơ đồ/bảng chữ, chú thích code) — bộ gỡ mã chỉ xử lý văn xuôi nên E2E
        # 01/12/2026 để lộ "[S1][S2]" trong một sơ đồ ASCII của bài "draft". Mẫu nguồn chèn sau bước này nên
        # không bị đụng; "data[S1]" (chỉ số trong code thật) được giữ vì đứng sát tên biến.
        def drop(match: re.Match[str]) -> str:
            ids = _ONE_CITE.findall(match.group(0))
            if not all(sid in registry for sid in ids):
                return match.group(0)
            report.removed_citations.extend(ids)
            return ""

        return _CODE_CITE.sub(drop, chunk)

    parts = [fix_code(chunk) if is_code else fix_prose(chunk) for is_code, chunk in _split_fences(text)]
    cleaned = collapse_blank_lines("".join(parts)).strip() + "\n"
    cleaned = _inject_samples(cleaned, injections, dossier, report)
    return cleaned, report


def collapse_blank_lines(markdown: str) -> str:
    """Collapse 3+ newlines to one blank line in prose only — blank lines inside code are content
    (PEP 8 puts two blank lines between top-level Python definitions)."""
    return "".join(chunk if is_code else re.sub(r"\n{3,}", "\n\n", chunk) for is_code, chunk in _split_fences(markdown))


def citation_order(body: str) -> list[str]:
    order: list[str] = []
    for is_code, chunk in _split_fences(body):
        if is_code:
            continue
        for sid in _ONE_CITE.findall(strip_inline_code(chunk)):
            if sid not in order:
                order.append(sid)
    return order


def _format_date(src: ResearchSource) -> str:
    return src.published_at.strftime("%d/%m/%Y") if src.published_at else "không rõ ngày"


def references_markdown(dossier: ResearchDossier, order: list[str], heading: str, *,
                        numbered_style: bool = False) -> tuple[str, list[str]]:
    """References at the end of the article: cited sources first (citation order), then the other verified
    PRIMARY sources consulted (official docs, release notes, the topic's own repository/announcement). Uncited
    community pages, third-party repos found by search and comment threads are not listed: readers would take
    them as support for the article (E2E 01/12/2026: an unrelated "QuickApp" repo under an Angular/NestJS
    tutorial)."""
    registry = dossier.source_by_id()
    cited = [sid for sid in order if sid in registry]
    extra = [s.sid for s in dossier.verified_sources() if s.sid not in cited and s.source_type in _PRIMARY_TYPES
             and s.via not in ("github_search", "discussion", "hn_search", "related_coverage", "news_search",
                               "web_search", "wikipedia")]
    lines = [f"## {heading}", ""]
    for index, sid in enumerate(cited + extra, start=1):
        src = registry[sid]
        title = (src.title or src.domain).replace("[", "(").replace("]", ")")
        suffix = " — tham khảo bổ sung" if numbered_style and sid not in cited else ""
        lines.append(f"{index}. [{title}]({src.canonical_url}) — {src.publisher}, {_format_date(src)}{suffix}")
    return "\n".join(lines), cited + extra


def citation_map(body: str, dossier: ResearchDossier) -> list[dict]:
    """Paragraph -> internal source IDs, kept in research.json for the owner's fact check."""
    registry = dossier.source_by_id()
    rows: list[dict] = []
    for is_code, chunk in _split_fences(body):
        if is_code:
            continue
        for paragraph in re.split(r"\n\s*\n", chunk):
            sids = list(dict.fromkeys(_ONE_CITE.findall(strip_inline_code(paragraph))))
            if not sids or paragraph.lstrip().startswith("#"):
                continue
            excerpt = re.sub(r"\s+", " ", strip_citation_markers(paragraph)).strip()
            rows.append({
                "excerpt": excerpt[:240] + ("…" if len(excerpt) > 240 else ""),
                "sources": [{"id": s, "url": registry[s].canonical_url, "title": registry[s].title}
                            for s in sids if s in registry],
            })
    return rows


def render_article_markdown(
    body: str,
    dossier: ResearchDossier,
    internal_links: list[InternalLink],
    code_results: list[CodeBlockResult],
    *,
    citation_style: str = "end_only",
    references_heading: str = "Nguồn tham khảo",
    ai_disclosure: str | None = None,
) -> tuple[str, list[str]]:
    """Return (final markdown body incl. references, ordered list of cited source IDs).

    ``end_only`` (mặc định): bài hoàn chỉnh không có ký hiệu nguồn trong thân bài; toàn bộ nguồn
    được tổng hợp ở mục cuối bài. ``numeric``/``publisher``: trích dẫn ngay trong câu.
    """
    registry = dossier.source_by_id()
    links = {link.lid: link.url for link in internal_links}
    order = citation_order(body)
    numbers = {sid: index for index, sid in enumerate(order, start=1)}

    def resolve_prose(chunk: str) -> str:
        chunk, spans = mask_inline_code(chunk)
        chunk = re.sub(r"(?<!!)\[([^\]]+)\]\((L\d+)\)",
                       lambda m: f"[{m.group(1)}]({links[m.group(2)]})" if m.group(2) in links else m.group(1),
                       chunk)
        if citation_style == "end_only":
            return unmask_inline_code(strip_citation_markers(chunk), spans)

        def group(match: re.Match[str]) -> str:
            sids = [s for s in _ONE_CITE.findall(match.group(1)) if s in registry]
            if not sids:
                return ""
            if citation_style == "publisher":
                parts = [f"[{registry[s].publisher}]({registry[s].canonical_url})" for s in dict.fromkeys(sids)]
                return " (" + "; ".join(parts) + ")"
            return "".join(f"[[{numbers[s]}]]({registry[s].canonical_url})" for s in dict.fromkeys(sids))

        chunk = _CITE_GROUP.sub(group, chunk)
        return unmask_inline_code(re.sub(r"\s+(\[\[\d+\]\])", r"\1", chunk), spans)

    out: list[str] = []
    used: set[int] = set()
    by_position = {r.index: r for r in code_results}
    code_index = 0
    for is_code, chunk in _split_fences(body):
        if is_code:
            code_index += 1
            out.append(chunk)
            result = _result_for_fence(chunk, code_index, by_position, code_results, used)
            label = verification_label(result) if result else None
            if label:
                fence = FENCE_ANY.match(chunk)
                prefix = (fence.group("indent") + fence.group("quote")) if fence else ""
                # nhãn nằm cùng mục danh sách / cùng blockquote với khối code (không cắt ngang danh sách)
                out.append(f"\n{prefix.rstrip()}\n{prefix}*{label}*\n")
        else:
            out.append(resolve_prose(chunk))
    final = "".join(out).strip()
    refs, ordered = references_markdown(dossier, order, references_heading,
                                        numbered_style=citation_style == "numeric")
    final += "\n\n<!-- references -->\n" + refs + "\n<!-- /references -->\n"
    if ai_disclosure:
        final += f"\n<!-- ai-disclosure -->\n*{ai_disclosure}*\n<!-- /ai-disclosure -->\n"
    final = collapse_blank_lines(final)
    return final, ordered


_FILE_EXT = {"python": "py", "py": "py", "pycon": "txt", "javascript": "js", "js": "js", "typescript": "ts", "ts": "ts",
             "jsx": "jsx", "tsx": "tsx", "html": "html", "css": "css", "scss": "scss", "json": "json", "yaml": "yaml",
             "yml": "yaml", "sql": "sql", "bash": "sh", "sh": "sh", "shell": "sh", "powershell": "ps1", "ps1": "ps1",
             "xml": "xml", "php": "php", "java": "java", "go": "go", "rust": "rs", "c": "c", "cpp": "cpp",
             "toml": "toml", "markdown": "md", "md": "md", "csharp": "cs", "kotlin": "kt", "ruby": "rb",
             "swift": "swift", "dockerfile": "Dockerfile"}
ATTRIBUTION_FILE = "NGUON-VA-GIAY-PHEP.md"


def extract_code_and_prompts(code_results: list[CodeBlockResult], samples: list[CodeSnippet] | None = None,
                             ) -> tuple[dict[str, str], dict[str, str]]:
    """Files for output code/ and prompts/ directories (content byte-exact, final newline added).

    With ``samples`` (``dossier.code_samples``), every file that reproduces a source sample verbatim is
    listed in ``NGUON-VA-GIAY-PHEP.md`` next to it (source, URL, licence) — licences such as MIT/Apache
    require the notice to travel with copies."""
    code_files: dict[str, str] = {}
    prompt_files: dict[str, str] = {}
    credits: dict[str, list[str]] = {"code": [], "prompt": []}
    reusable = [s for s in samples or [] if s.reusable]
    for result in code_results:
        lang = (result.language or "txt").lower()
        content = result.code if result.code.endswith("\n") else result.code + "\n"
        if result.kind == "prompt":
            name, bucket, target = f"prompt-{result.index:02d}.md", "prompt", prompt_files
        elif result.kind == "code" and result.status != "dangerous":
            name, bucket, target = f"snippet-{result.index:02d}.{_FILE_EXT.get(lang, 'txt')}", "code", code_files
        else:
            continue
        target[name] = content
        sample = next((s for s in reusable if s.code == result.code), None)
        if sample is not None:
            credits[bucket].append(f"- `{name}`: {sample.attribution} URL: {sample.source_url} "
                                   f"(căn cứ giấy phép: {sample.license_basis or 'không rõ'})")
    for bucket, target in (("code", code_files), ("prompt", prompt_files)):
        if credits[bucket]:
            target[ATTRIBUTION_FILE] = ("# Nguồn và giấy phép của mẫu trích nguyên văn\n\n"
                                        + "\n".join(credits[bucket]) + "\n")
    return code_files, prompt_files
