"""Lint of the PUBLISHED article text (after internal [S#] codes were stripped).

The writer marks facts with internal codes that ``strip_citation_markers`` removes. This lint
looks at what the reader will actually see and reports leftovers of that process:

* leaked internal codes (blocking) — "[S2]", "[L1]", "(S1, S3)", "Như S1 cho biết…" and the free-model
  variants "[S1, S2]", "[S3-S4]", "[s3]", "[Nguồn: S3]", "[S 3]", a table cell containing only "S2";
* leftover template tokens (blocking) — "[[CODE:C3]]" the injector did not replace (unknown id,
  non-reusable sample, not on its own line), "[[PROMPT:P3]]", "{{code_block_2}}", "{% … %}", and prose
  references to sample ids ("mẫu C2 cho thấy…");
* unsafe raw HTML in the Markdown (blocking) — <script>, <iframe>, <form>, <object>/<embed>, inline event
  handlers (onerror=…), javascript:/data:text/html URLs, srcdoc. The HTML export is sanitised, but
  article.md is published/copied as is. Other raw tags (<br>, <img>…) are reported as layout problems;
* punctuation artefacts — lines/cells starting with ",", ",." / ":.", "(xem)", "()";
* dangling attributions — "theo ," / "Nguồn:" with nothing after it;
* broken bold — "**Theo **," (closing ** preceded by a space is not bold in Markdown).

Fenced code, inline code, HTML comments and the system-generated references/AI-disclosure
blocks are ignored.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from src.utils.text import FENCE_ANY, INLINE_CODE

_FENCED = FENCE_ANY
_MARKED = re.compile(r"<!--\s*(references|ai-disclosure|status-note)\s*-->.*?<!--\s*/\1\s*-->", re.S | re.I)
_COMMENT = re.compile(r"<!--.*?-->", re.S)
_MD_LINK_TARGET = re.compile(r"\]\([^)\s]*\)")
_LINK_TARGET = re.compile(r"\]\(\s*([^)\s]*)")

_ID_RUN = r"S\s*\d+(?:\s*(?:[-–,;&/]|và|and)\s*S?\s*\d+)*"
_BRACKET_CODE = re.compile(r"\[\s*(?:(?:nguồn|nguon|source|sources|ref|xem|see|theo)\s*:?\s*)?(" + _ID_RUN + r")\s*\]",
                           re.I)
_BRACKET_LINK_CODE = re.compile(r"\[\s*L\s*\d+\s*\](?!\()", re.I)
_PAREN_CODES = re.compile(r"\(\s*(?:(?:nguồn|nguon|source|xem|see|theo)\s*:?\s*)?(" + _ID_RUN + r")\s*\)", re.I)
_CELL_CODES = re.compile(r"^\s*(?:(?:nguồn|nguon|source)\s*:?\s*)?(" + _ID_RUN + r")\s*\.?\s*$", re.I)
_TEMPLATE_TOKEN = re.compile(r"\[\[(?=[^\]\n]*[A-Za-z_])[^\[\]\n]{1,80}\]\]|\{\{[^{}\n]{1,80}\}\}|\{%[^%\n]{1,80}%\}")
_CODE_PLACEHOLDER = re.compile(r"\[\s*CODE\s*:\s*[A-Z]?\d*\s*\]", re.I)  # dạng một ngoặc "[CODE:C3]"
_SAMPLE_REFERENCE = re.compile(r"(?<!\w)(?:mẫu|sample|mẫu mã|đoạn mã|mã nguồn|code|ví dụ)\s+C\d+(?!\w)", re.I)
_BARE_ATTRIBUTION = re.compile(
    r"\b(?:theo|như|nguồn|xem|dựa theo|dựa trên)\s+(S\d+)\b"
    r"|\b(S\d+)\s+(?:cho biết|cho thấy|nêu|chỉ ra|đưa tin|xác nhận)",
    re.I)
_HTML_TAG = re.compile(r"<(/?)([a-zA-Z][a-zA-Z0-9-]*)(\s[^<>]*)?/?>")
_DANGEROUS_TAGS = frozenset({"script", "iframe", "frame", "frameset", "object", "embed", "applet", "form", "input",
                             "button", "textarea", "select", "style", "link", "meta", "base", "svg", "math",
                             "noscript", "template", "portal"})
_DANGEROUS_ATTR = re.compile(r"(?<![\w-])on[a-z]+\s*=|javascript\s*:|vbscript\s*:|srcdoc\s*=|data\s*:\s*text/html",
                             re.I)
_DANGEROUS_TAG_START = re.compile(r"<\s*/?\s*(" + "|".join(sorted(_DANGEROUS_TAGS)) + r")(?![\w-])", re.I)
_UNSAFE_URL = re.compile(r"^\s*(?:javascript|vbscript|data)\s*:", re.I)
_LEADING_PUNCT = re.compile(r"^\s*(?:>\s*)*(?:[-*+](?=[,;:.])|\d+[.)](?=[,;:]))?\s*[,;:]")
_CELL_PUNCT = re.compile(r"\|\s*[,;:](?!-)")
_DOUBLE_PUNCT = re.compile(r"[,;:]\s*[.!?](?=\s|$)")
_EMPTY_PARENS = re.compile(r"\(\s*(?:xem|theo|nguồn|see)?\s*\)", re.I)
_DANGLING = re.compile(r"(?<!tiếp )(?<!kéo )(?<!sau )(?<!như )\b(?:theo|dựa theo)\s*(?:,|$)"
                       r"|\bnguồn\s*:\s*(?=[.,;!?)]|$)", re.I)
_BROKEN_BOLD = re.compile(r"\*\*(?=\S)[^*\n]*?\s\*\*(?!\*)")
_FENCE_CITE = re.compile(r"(?<![\w\]])(?:\[S\d+\])+")
_VERBATIM_CREDIT = re.compile(r"^\s*(?:>\s*)*\*[^*\n]*trích nguyên văn từ", re.M)


@dataclass
class PublishLint:
    problems: list[str] = field(default_factory=list)  # lỗi trình bày (khuyến nghị sửa)
    leaked_codes: list[str] = field(default_factory=list)  # mã nội bộ/placeholder lộ ra bài đăng (bắt buộc sửa)
    unsafe_html: list[str] = field(default_factory=list)  # HTML thô nguy hiểm trong Markdown (bắt buộc sửa)

    @property
    def clean(self) -> bool:
        return not self.problems and not self.leaked_codes and not self.unsafe_html


def _visible_lines(markdown: str) -> list[str]:
    text = _MARKED.sub("\n", markdown or "")
    text = _COMMENT.sub(" ", _FENCED.sub("\n", text))
    text = INLINE_CODE.sub("CODE", text)
    return text.split("\n")


def _ids(run: str) -> list[str]:
    return [f"S{n}" for n in re.findall(r"\d+", run)]


def lint_published_markdown(markdown: str, *, source_ids: Iterable[str] | None = None) -> PublishLint:
    """Lint the final article Markdown (``render_article_markdown`` output, end_only style).

    ``source_ids`` (the dossier's S# codes) restricts bare-code detection so product names such as
    "Galaxy S24" are not reported when the dossier only has S1–S8."""
    known = set(source_ids) if source_ids is not None else None
    lint = PublishLint()

    def leak(code: str, line: str, ids: list[str] | None = None) -> None:
        ids = ids if ids is not None else _ids(code)
        if known is not None and ids and not any(i in known for i in ids):
            return
        lint.leaked_codes.append(f"{code} — {line.strip()[:80]}")

    def problem(kind: str, line: str) -> None:
        lint.problems.append(f"{kind}: {line.strip()[:80]}")

    for line in _visible_lines(markdown):
        if not line.strip():
            continue
        for match in _BRACKET_CODE.finditer(line):
            leak(match.group(0), line, _ids(match.group(1)))
        for match in _BRACKET_LINK_CODE.finditer(line):
            lint.leaked_codes.append(f"{match.group(0)} — {line.strip()[:80]}")
        for match in _PAREN_CODES.finditer(line):
            leak(match.group(0), line, _ids(match.group(1)))
        for match in _BARE_ATTRIBUTION.finditer(line):
            leak(match.group(1) or match.group(2), line)
        if line.lstrip().startswith("|"):
            for cell in line.strip().strip("|").split("|"):
                cell_match = _CELL_CODES.match(cell)
                if cell_match:
                    leak(cell.strip(), line, _ids(cell_match.group(1)))
        for match in _TEMPLATE_TOKEN.finditer(line):
            lint.leaked_codes.append(f"{match.group(0)} (placeholder chưa được thay) — {line.strip()[:80]}")
        for match in _CODE_PLACEHOLDER.finditer(line):
            if not _TEMPLATE_TOKEN.search(line[max(0, match.start() - 1): match.end() + 1]):
                lint.leaked_codes.append(f"{match.group(0)} (placeholder chưa được thay) — {line.strip()[:80]}")
        for match in _SAMPLE_REFERENCE.finditer(line):
            lint.leaked_codes.append(f"{match.group(0)} (mã mẫu nội bộ) — {line.strip()[:80]}")
        dangerous_tags = {m.group(1).lower() for m in _DANGEROUS_TAG_START.finditer(line)}
        for tag in sorted(dangerous_tags):  # "<iframe srcdoc="<p>…">" không khớp được như một thẻ trọn vẹn
            lint.unsafe_html.append(f"<{tag}> — {line.strip()[:80]}")
        for match in _HTML_TAG.finditer(line):
            if match.group(1):
                continue  # thẻ đóng không thêm rủi ro; thẻ mở đã được báo
            tag, attrs = match.group(2).lower(), match.group(3) or ""
            if tag in dangerous_tags:
                continue
            if tag in _DANGEROUS_TAGS or _DANGEROUS_ATTR.search(attrs):
                lint.unsafe_html.append(f"{match.group(0)[:60]} — {line.strip()[:80]}")
            else:
                problem("HTML thô trong Markdown (đặt tên thẻ trong `inline code` hoặc dùng cú pháp Markdown)",
                        line)
        for target in _LINK_TARGET.findall(line):
            if _UNSAFE_URL.match(target):
                lint.unsafe_html.append(f"liên kết {target[:40]} — {line.strip()[:80]}")
        prose = _MD_LINK_TARGET.sub("]", line)
        if _LEADING_PUNCT.match(prose) or (prose.lstrip().startswith("|") and _CELL_PUNCT.search(prose)):
            problem("dòng/ô bảng bắt đầu bằng dấu câu", line)
        if _DOUBLE_PUNCT.search(prose):
            problem("dấu câu thừa", line)
        if _EMPTY_PARENS.search(prose):
            problem("ngoặc rỗng", line)
        if _DANGLING.search(prose):
            problem("cụm dẫn nguồn bị treo", line)
        if _BROKEN_BOLD.search(prose):
            problem("định dạng đậm bị lỗi", line)
    # Bên trong khối code: mã [S#] đứng sau khoảng trắng/dấu câu (sơ đồ chữ, chú thích) — "data[S1]" là code thật.
    # Mẫu nguồn chèn nguyên văn (có dòng ghi nguồn "… trích nguyên văn từ …" ngay sau) là nội dung gốc: bỏ qua.
    visible = _MARKED.sub("\n", markdown or "")
    for fence in _FENCED.finditer(visible):
        after = visible[fence.end(): fence.end() + 400]
        nxt = _FENCED.search(after)
        if _VERBATIM_CREDIT.search(after[: nxt.start()] if nxt else after):
            continue
        for line in fence.group(0).split("\n"):
            for match in _FENCE_CITE.finditer(line):
                leak(match.group(0).strip(), f"(trong khối code) {line}", _ids(match.group(0)))
    lint.problems = list(dict.fromkeys(lint.problems))[:20]
    lint.leaked_codes = list(dict.fromkeys(lint.leaked_codes))[:20]
    lint.unsafe_html = list(dict.fromkeys(lint.unsafe_html))[:20]
    return lint
