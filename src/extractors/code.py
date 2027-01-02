"""Code / prompt / technical-structure extraction from HTML (and Markdown READMEs) + outbound links.

Collected code is treated strictly as data: it is never executed by the pipeline.

Fidelity rule — the extracted text is what a reader sees and copies, not the highlighter markup:

* text nodes are kept verbatim inside ``<pre>``/code: indentation, tabs, trailing spaces, ``<``, ``&``,
  backticks, Unicode (entities are decoded once by the HTML parser, exactly like the browser);
* ``<br>`` is one newline; block elements and per-line wrappers (Shiki ``span.line``, Prism/Docusaurus
  ``token-line``, one ``div`` per line, table rows of line-number tables) produce exactly one line
  break — never two when the highlighter already puts "\\n" between its line wrappers;
* excluded: line-number gutters, copy buttons/toolbars, screen-reader-only labels, non-selectable
  prompt markers (``user-select:none``, ``aria-hidden``, Pygments ``.gp`` shell prompts such as ``$ ``;
  Python REPL ``>>>``/``...`` are kept because doctest sessions are a format of their own), twoslash
  pop-ups, ``<script>``/``<style>``/``<button>``/``<svg>``;
* non-breaking spaces (blog editors indent with ``&nbsp;``) become spaces; zero-width spaces and BOMs
  (rendering artefacts) are removed. Bidi controls are kept — the code registry refuses to reuse them.

Beyond ``<pre>``: prompts written in prompt boxes (``div.prompt``, ``.ai-input``, monospace boxes on
prompt-engineering pages), in blockquotes introduced by a "Prompt:" label, in the "Prompt" column of a
table, and multi-line block-level ``<code>`` outside ``<pre>``. Inline ``<code>`` inside a sentence is
never a snippet.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from urllib.parse import urljoin

from bs4 import BeautifulSoup, NavigableString, Tag
from bs4.element import Comment, Declaration, Doctype, ProcessingInstruction

from src.core.models import CodeSnippet
from src.extractors.license import spdx_in_code
from src.utils.log import get_logger
from src.utils.urls import canonicalize_url, is_http_url

log = get_logger(__name__)

MAX_SNIPPETS = 60  # mỗi trang — đủ cho trang tài liệu dài; vượt quá thì ghi nhận số bị bỏ
MAX_CHARS = 20000  # mỗi mẫu — vượt quá thì cắt ở ranh giới dòng và đánh dấu truncated=True
MIN_CHARS = 6

# --------------------------------------------------------------------------- language detection
_LANG_ALIASES = {
    "js": "javascript", "javascript": "javascript", "mjs": "javascript", "cjs": "javascript", "node": "javascript",
    "ecmascript": "javascript", "ts": "typescript", "typescript": "typescript", "jsx": "jsx", "tsx": "tsx",
    "py": "python", "py3": "python", "python": "python", "python3": "python", "gyp": "python",
    "pycon": "pycon", "pytb": "pytb", "ipython": "python", "ipython3": "python",
    "sh": "bash", "bash": "bash", "zsh": "bash", "shell": "shell", "shellscript": "bash", "fish": "fish",
    "console": "console", "shell-session": "console", "shellsession": "console", "sh-session": "console",
    "terminal": "console", "powershell": "powershell", "ps1": "powershell", "pwsh": "powershell", "ps": "powershell",
    "bat": "batch", "batch": "batch", "cmd": "batch",
    "html": "html", "htm": "html", "xhtml": "html", "markup": "html", "html-basic": "html", "vue-html": "html",
    "xml": "xml", "svg": "xml", "css": "css", "scss": "scss", "sass": "sass", "less": "less", "stylus": "stylus",
    "json": "json", "jsonc": "jsonc", "json5": "json5", "yaml": "yaml", "yml": "yaml", "toml": "toml", "ini": "ini",
    "dotenv": "dotenv", "env": "dotenv", "properties": "properties", "csv": "csv",
    "sql": "sql", "mysql": "sql", "postgresql": "sql", "postgres": "sql", "plsql": "sql", "tsql": "sql",
    "sqlite": "sql",
    "graphql": "graphql", "gql": "graphql", "php": "php", "html-php": "php", "java": "java", "kotlin": "kotlin",
    "kt": "kotlin", "go": "go", "golang": "go", "rust": "rust", "rs": "rust", "c": "c", "h": "c", "cpp": "cpp",
    "c++": "cpp", "cc": "cpp", "hpp": "cpp", "cs": "csharp", "csharp": "csharp", "c#": "csharp", "dotnet": "csharp",
    "rb": "ruby", "ruby": "ruby", "swift": "swift", "dart": "dart", "r": "r", "lua": "lua", "perl": "perl",
    "scala": "scala", "haskell": "haskell", "elixir": "elixir", "erlang": "erlang", "clojure": "clojure",
    "julia": "julia", "matlab": "matlab", "objectivec": "objectivec", "objc": "objectivec", "vb": "vb",
    "vba": "vba", "vbnet": "vb", "dax": "dax", "latex": "latex", "tex": "latex", "makefile": "makefile",
    "make": "makefile", "cmake": "cmake", "groovy": "groovy", "gradle": "groovy", "hcl": "hcl", "terraform": "hcl",
    "tf": "hcl", "solidity": "solidity", "sol": "solidity", "wasm": "wasm", "wat": "wasm", "astro": "astro",
    "svelte": "svelte", "vue": "vue", "mdx": "mdx", "liquid": "liquid", "handlebars": "handlebars", "hbs": "handlebars",
    "twig": "twig", "ejs": "ejs", "pug": "pug", "jinja": "jinja", "jinja2": "jinja", "django": "jinja",
    "dockerfile": "dockerfile", "docker": "dockerfile", "nginx": "nginx", "apache": "apacheconf",
    "apacheconf": "apacheconf", "diff": "diff", "patch": "diff", "http": "http", "regex": "regex",
    "md": "markdown", "markdown": "markdown", "gfm": "markdown", "rst": "rst", "restructuredtext": "rst",
    "text": "text", "txt": "text", "plain": "text", "plaintext": "text", "none": "text", "nohighlight": "text",
    "output": "output", "log": "log", "prompt": "prompt", "ai": "prompt", "llm": "prompt", "chatgpt": "prompt",
    "gpt": "prompt", "gemini": "prompt", "claude": "prompt", "copilot": "prompt", "system-prompt": "prompt",
    "mermaid": "mermaid", "proto": "protobuf", "protobuf": "protobuf", "wgsl": "wgsl", "glsl": "glsl",
}
# Từ khóa ngôn ngữ chỉ được nhận khi đứng trần trong class của <pre>/<code> (dev.to "highlight shell",
# pandoc "sourceCode python", hljs "python hljs"): danh sách chặt, không lấy class tùy ý ("highlight", "hljs").
_BARE_OK = frozenset(set(_LANG_ALIASES) - {"c", "h", "r", "cc", "rs", "ts", "go", "vb", "ps", "env", "ai", "gpt",
                                           "log", "output", "text", "plain", "none", "make", "patch", "node"})
_EXPLICIT_CLASS = re.compile(
    r"(?:^|\s)(?:language|lang)-(?P<a>[\w+#.-]+)"
    r"|(?:^|\s)brush:\s*(?P<b>[\w+#-]+)"
    r"|(?:^|\s)highlight-(?:source|text)-(?P<c>[\w+#.-]+)"
    r"|(?:^|\s)highlight-(?P<d>(?!source-|text-|line|lines|ed\b)[\w+#.-]+)",
    re.I,
)
_LANG_ATTRS = ("data-lang", "data-language", "data-code-language", "data-code-block-lang", "data-highlight-language",
               "data-syntax", "syntax", "data-ext")
_GENERIC_TOKENS = {"default", "auto", "source", "code", "block", "notranslate", "brush", "highlight", "hljs",
                   "prettyprint", "codehilite", "sourcecode"}


def normalize_language(value: str | None, *, explicit: bool = True) -> str | None:
    """Canonical language name ("JavaScript" / "js" -> "javascript"); None when unknown.

    ``explicit``: the value comes from a deliberate declaration (``language-x``, ``data-language``,
    a Markdown info string) — unknown but plausible names are kept; bare class tokens must be known."""
    if not value:
        return None
    token = value.strip().lower().removeprefix("language-").removeprefix("lang-").strip(".{}")
    token = re.split(r"[\s,;:{]", token, maxsplit=1)[0]
    if not token or token in _GENERIC_TOKENS:
        return None
    if token in _LANG_ALIASES:
        return _LANG_ALIASES[token] if explicit or token in _BARE_OK else None
    if explicit and re.fullmatch(r"[a-z][a-z0-9+#.-]{0,19}", token):
        return token
    return None


def _language_of(node: Tag, *, bare: bool) -> str | None:
    for attr in _LANG_ATTRS:
        value = node.get(attr)
        if isinstance(value, str) and value.strip():
            lang = normalize_language(value)
            if lang:
                return lang
    classes = node.get("class") or []
    joined = " ".join(classes)
    for match in _EXPLICIT_CLASS.finditer(joined):
        lang = normalize_language(next(g for g in match.groups() if g))
        if lang:
            return lang
    if bare:
        for cls in classes:
            lang = normalize_language(cls, explicit=False)
            if lang:
                return lang
    return None


def _repl_language(language: str | None, code: str) -> str | None:
    """A Python REPL session (">>> ...") is "pycon" whatever the page says (it is not runnable Python)."""
    first = next((line for line in code.split("\n") if line.strip()), "")
    if first.startswith(">>> ") and language in (None, "python", "text", "pycon", "default"):
        return "pycon"
    return language


_PY_SIGNS = re.compile(
    r"^(?:from [\w.]+ import [\w*(]|import [\w.]+(?:\s+as\s+\w+)?(?:\s*,\s*[\w.]+)*\s*$|(?:async )?def \w+\(.*\)\s*"
    r"(?:->.*)?:\s*$|class \w+(?:\(.*\))?:\s*$|@\w[\w.]*(?:\(.*\))?\s*$|if __name__ == )", re.M)
_JS_SIGNS = re.compile(
    r"^(?:import .+ from ['\"][^'\"]+['\"];?\s*$|(?:export )?(?:const|let|var) [\w{}\[\], ]+ = "
    r"|(?:export )?(?:default )?(?:async )?function\*? ?\w*\(|module\.exports\b|.*\brequire\(['\"]|.*\)\s*=>\s*[{(])",
    re.M)
_SHELL_LINE = re.compile(
    r"^(?:\$ )?(?:pip3?|python3?(?: -m)?|npm|npx|yarn|pnpm|bun|bunx|uv|uvx|poetry|git|curl|wget|docker|kubectl|helm|"
    r"brew|apt(?:-get)?|sudo|cd|export|mkdir|cp|mv|rm|ls|cat|echo|chmod|source|go (?:get|run|build|install)|cargo|"
    r"gcloud|az|aws|ollama|deno|conda)\b")
_HTML_START = re.compile(r"^<(?:!doctype html|html|head|body|div|section|main|script|style|link|meta|template)\b",
                         re.I)
_CSS_RULE = re.compile(r"^[.#@:*\w\[-][^{}\n;]*\{\s*$|^\s+-?[\w-]+\s*:\s*[^;{}]+;\s*$", re.M)


def _shell_block(lines: list[str]) -> bool:
    """Every line is a shell command, a comment, an indented/continued argument line."""
    if not lines or not _SHELL_LINE.match(lines[0].strip()):
        return False
    for previous, line in zip(lines, lines[1:], strict=False):
        text = line.strip()
        if _SHELL_LINE.match(text) or text.startswith("#") or previous.rstrip().endswith("\\") \
                or line.startswith((" ", "\t")):
            continue
        return False
    return True


def guess_language(code: str) -> str | None:
    """Language from unmistakable content signals when the page declares none (None when unsure)."""
    import json

    stripped = code.strip()
    if not stripped:
        return None
    if stripped[0] in "{[":
        try:
            json.loads(stripped)
            return "json"
        except ValueError:
            pass
    lines = [line for line in stripped.split("\n") if line.strip()]
    if _shell_block(lines):
        return "bash"
    if _HTML_START.match(lines[0].strip()):
        return "html"
    python, javascript = len(_PY_SIGNS.findall(stripped)), len(_JS_SIGNS.findall(stripped))
    if python and not javascript and not re.search(r";\s*$", stripped, re.M):
        return "python"
    if javascript and not python:
        return "javascript"
    if len(_CSS_RULE.findall(stripped)) >= 2 and "(" not in lines[0]:
        return "css"
    return None


# --------------------------------------------------------------------------- text reconstruction
_BLOCK_TAGS = frozenset({
    "address", "article", "aside", "blockquote", "dd", "details", "dialog", "div", "dl", "dt", "fieldset",
    "figcaption", "figure", "footer", "form", "h1", "h2", "h3", "h4", "h5", "h6", "header", "hr", "li", "main",
    "nav", "ol", "p", "pre", "section", "summary", "table", "tbody", "thead", "tfoot", "tr", "ul", "caption",
})
_LINE_CLASSES = frozenset({"line", "token-line", "code-line", "highlight-line", "cm-line", "view-line", "ec-line",
                           "react-code-line", "line-content", "codeline", "code-line-content"})
_SKIP_TAGS = frozenset({"script", "style", "button", "svg", "template", "noscript", "clipboard-copy", "select",
                        "input", "textarea", "img", "iframe", "object", "video", "audio", "canvas", "head"})
_SKIP_CLASS = re.compile(
    r"^(?:line-?numbers?-rows|linenos?|lineno|linenodiv|gutter|gl|rouge-gutter|hljs-ln-numbers|hljs-ln-n|"
    r"ln-num|line-num|line-number|code-line-number|react-line-number|blob-num|copy|copy-?button|copy-code-button|"
    r"btn-copy|clipboard|clipboard-copy|code-copy|copy-code|copy-to-clipboard|code-toolbar-button|toolbar|"
    r"command-line-prompt|twoslash-popup-container|twoslash-popup-info|twoslash-meta-line|twoslash-error-line|"
    r"twoslash-completion-cursor|sr-only|visually-hidden|screen-reader-text|screenreader-only|a11y-hidden)$",
    re.I,
)
# Tổ tiên của <pre> chỉ bị loại khi là cột số dòng (gutter) — không dùng class chung như "copy"/"toolbar".
_GUTTER_CLASS = re.compile(r"^(?:gutter|gl|rouge-gutter|linenos?|lineno|linenodiv|line-?numbers?-rows|"
                           r"hljs-ln-numbers|blob-num)$", re.I)
_NO_SELECT = re.compile(r"user-select\s*:\s*none|display\s*:\s*none|visibility\s*:\s*hidden", re.I)
_BLOCK_STYLE = re.compile(r"display\s*:\s*(?:block|flex|grid|list-item|table-row)\b", re.I)
_SHELL_PROMPT = re.compile(r"^\s*(?:\([\w.-]+\)\s*)?(?:[$%#>❯➜]|PS [^>]*>|[A-Za-z]:\\[^>]*>|[\w.-]*@[\w.-]+[^$#]*[$#])"
                           r"\s*$")
_SKIP_STRINGS = (Comment, Declaration, Doctype, ProcessingInstruction)
_ARTEFACTS = re.compile("[\u200b\ufeff]")  # khoảng trắng độ rộng 0 / BOM do trình tô màu chèn


def _excluded(tag: Tag) -> bool:
    if tag.name in _SKIP_TAGS:
        return True
    if tag.name in ("code", "pre"):
        return False
    if tag.get("aria-hidden") == "true" or tag.has_attr("hidden"):
        return True
    style = tag.get("style")
    if isinstance(style, str) and _NO_SELECT.search(style):
        return True
    classes = tag.get("class") or []
    if "gp" in classes:  # Pygments Generic.Prompt: bỏ dấu nhắc shell "$ ", giữ ">>>"/"..." của phiên doctest
        return bool(_SHELL_PROMPT.match(tag.get_text()))
    return any(_SKIP_CLASS.match(cls) for cls in classes)


def _inside(node: Tag, ancestor: Tag) -> bool:
    return any(parent is ancestor for parent in node.parents)


def _is_line_box(tag: Tag) -> bool:
    if tag.name in _BLOCK_TAGS:
        return True
    classes = tag.get("class") or []
    # Prism đặt tên token "line" (vd. ngữ pháp diff: "token deleted line") — đó là token trong dòng, không phải
    # wrapper dòng; wrapper dòng của Prism/Docusaurus là "token-line".
    if "token" not in classes and any(cls in _LINE_CLASSES for cls in classes):
        return True
    style = tag.get("style")
    return isinstance(style, str) and bool(_BLOCK_STYLE.search(style))


def _blank_line_box(tag: Tag) -> bool:
    """Shiki-based renderers (Nextra) write an empty source line as ``<span class="line"> </span>``."""
    return "line" in (tag.get("class") or []) and tag.get_text() == " "


class _Builder:
    """innerText-like serialisation with "required line break" semantics for line boxes.

    ``preserve=True`` (code in ``<pre>``): text kept verbatim. ``preserve=False`` (prompt boxes, quotes,
    table cells): runs of spaces/tabs collapse to one space, but newlines typed by the author are kept —
    prompt boxes are usually rendered with ``white-space: pre-wrap`` and each line matters."""

    def __init__(self, preserve: bool) -> None:
        self.preserve = preserve
        self.parts: list[str] = []
        self.pending = False  # một ngắt dòng đang chờ (cuối một khối dòng)
        self.tail = ""
        self.marks: list[int] = []
        self.last_box_empty = False  # khối dòng vừa đóng không có nội dung (dòng trống kiểu Shiki)

    def _emit(self, text: str) -> None:
        if text:
            self.parts.append(text)
            self.tail = text[-1]

    @property
    def started(self) -> bool:
        return bool(self.parts)

    def text(self, value: str) -> None:
        if not self.preserve:
            value = re.sub(r" ?\n ?", "\n", re.sub(r"[ \t\r\f\v]+", " ", value))
            if self.tail in ("", "\n") or self.pending:
                value = value.lstrip(" ")
        if not value:
            return
        if self.pending:
            if not value.startswith("\n"):
                self._emit("\n")
            self.pending = False
        self._emit(value)

    def newline(self) -> None:
        self.pending = False
        self._emit("\n")

    def block_start(self) -> None:
        if self.started and (self.pending or self.tail != "\n"):
            self._emit("\n")
        self.pending = False
        self.marks.append(len(self.parts))

    def block_end(self) -> None:
        mark = self.marks.pop() if self.marks else len(self.parts)
        self.last_box_empty = len(self.parts) == mark
        if self.started and self.tail != "\n":
            self.pending = True

    def separator(self) -> None:
        """Whitespace with a newline between two line wrappers (Shiki joins its ``span.line`` with "\\n")."""
        if not self.started:
            return
        if self.tail != "\n" or (self.preserve and self.last_box_empty):
            # sau một dòng trống (<span class="line"></span>\n) dấu "\n" này chính là dòng trống đó
            self.pending = True


def _neighbour_is_line_box(node: NavigableString, forward: bool) -> bool | None:
    sibling = node.next_sibling if forward else node.previous_sibling
    while sibling is not None and isinstance(sibling, NavigableString) and not str(sibling).strip():
        sibling = sibling.next_sibling if forward else sibling.previous_sibling
    if sibling is None:
        return None  # ở mép phần tử cha
    return isinstance(sibling, Tag) and _is_line_box(sibling)


def _walk(node: Tag, out: _Builder, *, list_depth: int = 0) -> None:
    ordinal = 0
    for child in node.children:
        if isinstance(child, _SKIP_STRINGS):
            continue
        if isinstance(child, NavigableString):
            value = str(child)
            if not value.strip() and "\n" in value:
                before = _neighbour_is_line_box(child, forward=False)
                after = _neighbour_is_line_box(child, forward=True)
                if (before or after) and before is not False and after is not False:
                    out.separator()  # khoảng trắng định dạng giữa các wrapper dòng, không phải nội dung
                    continue
            out.text(value)
            continue
        if not isinstance(child, Tag) or _excluded(child):
            continue
        if child.name == "br":
            out.newline()
            continue
        if child.name == "hr":
            out.block_start()
            out.block_end()
            continue
        block = _is_line_box(child)
        if block:
            out.block_start()
        if block and out.preserve and _blank_line_box(child):
            out.block_end()
            continue
        if not out.preserve and child.name == "li":
            ordinal += 1
            marker = f"{ordinal}. " if node.name == "ol" else "- "
            out.text("  " * max(0, list_depth - 1) + marker)
        if not out.preserve and child.name in ("td", "th") and out.tail not in ("", "\n"):
            out.text(" | ")
        _walk(child, out, list_depth=list_depth + (1 if child.name in ("ul", "ol") else 0))
        if block:
            out.block_end()


def node_text(node: Tag, *, preserve: bool = True) -> str:
    """Visible text of a code/prompt container following the module's fidelity rules."""
    builder = _Builder(preserve)
    _walk(node, builder)
    text = "".join(builder.parts).replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ")
    text = _ARTEFACTS.sub("", text)
    lines = text.split("\n")
    if not preserve:
        lines = [line.strip() for line in lines]
        collapsed: list[str] = []
        for line in lines:
            if line or (collapsed and collapsed[-1]):
                collapsed.append(line)
        lines = collapsed
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join(lines)


# --------------------------------------------------------------------------- kind detection
_PROMPT_LABEL = re.compile(
    r"\b(?:prompts?|system (?:prompt|message)|user (?:prompt|message)|lời nhắc|câu lệnh(?: mẫu)?|mẫu lệnh|"
    r"instructions?|chỉ dẫn|yêu cầu gửi (?:ai|chatgpt|gemini|claude))\b", re.I)
_OUTPUT_LABEL = re.compile(
    r"\b(?:outputs?|responses?|results?|kết quả|đầu ra|phản hồi|câu trả lời|answers?|completions?|"
    r"(?:the )?model (?:outputs|responds|returns|replies)|ai output|returns? the following)\b", re.I)
_PROMPT_PAGE = re.compile(r"prompt", re.I)
_PROMPTY = re.compile(
    r"\b(?:you are an?|act as|bạn là(?: một)?|hãy đóng vai|đóng vai trò|your task is|nhiệm vụ của bạn|"
    r"step[- ]by[- ]step|từng bước|let's think|i want you to)\b|\{\{\s*[\w.-]+\s*\}\}|\[[A-Z][A-Z_ ]{2,}\]",
    re.I)
_TEXTUAL = frozenset({None, "text", "markdown", "plaintext", "xml", "html", "prompt", "output", "log", "mdx"})
_STRUCTURE_LANGS = frozenset({"json", "jsonc", "json5", "yaml", "toml", "ini", "dotenv", "properties", "csv", "xml"})
_TREE = re.compile(r"[├└]──|│\s{2,}")
_CODE_SYMBOLS = re.compile(r"[;{}=()<>\[\]$#|\\]")


def natural_language(text: str) -> bool:
    """Mostly sentences (a prompt) rather than code. Short instructions ("Create an analytics dashboard")
    count when they are plain words only."""
    plain = re.sub(r"<[^>\n]{1,60}>|\{\{[^}]*\}\}", " ", text)
    tokens = plain.split()
    if len(tokens) < 3:
        return False
    words = [t for t in tokens if re.fullmatch(r"[\"'“‘(]?[^\W\d_]{1,}[\w'’-]*[.,:;!?\"'”’)]*", t)]
    symbols = len(_CODE_SYMBOLS.findall(plain))
    if len(tokens) < 6:
        return len(words) == len(tokens) and symbols == 0
    return len(words) / len(tokens) >= 0.6 and symbols / max(1, len(plain)) < 0.04


_LABEL_LEAD = (r"^(?:(?:an?|the|this|your|our|my|example|sample|system|user|final|full|complete|improved|better|"
               r"basic|simple|bad|good|zero-shot|one-shot|few-shot|chain-of-thought|ví dụ|mẫu|câu)\s+){0,3}")
_LABEL_PROMPT_LEAD = re.compile(_LABEL_LEAD + r"(?:prompts?|lời nhắc|system message|user message|instructions?|"
                                r"chỉ dẫn|câu lệnh)\b", re.I)
_LABEL_OUTPUT_LEAD = re.compile(_LABEL_LEAD + r"(?:outputs?|responses?|results?|answers?|completions?|kết quả|"
                                r"đầu ra|phản hồi|câu trả lời|ai output)\b", re.I)
_LABEL_PROMPT_END = re.compile(r"\b(?:prompts?|lời nhắc|instructions?|câu lệnh)\s*(?:sau|sau đây|below|như sau|mẫu)?"
                               r"\s*:\s*$", re.I)
_LABEL_OUTPUT_END = re.compile(r"\b(?:outputs?|responds?|returns?|replies|trả về|kết quả|đầu ra)\b[^.:]{0,40}:\s*$",
                               re.I)


def label_kind(label: str | None) -> str | None:
    """"prompt" / "output" when the caption or the clause right before the block announces it.

    Only label-like clauses count ("Prompt:", "Sample prompt for …", "Zero-Shot Prompt", "…the following
    prompt:", "Output:", "The model outputs the following:") — not a sentence that merely mentions a
    prompt ("One prompt to the deployed web app, then … :")."""
    for part in reversed(re.split(r"\s\|\s", label or "")):
        clause = re.split(r"(?<=[.!?])\s+", part.strip())[-1].strip(" *_\"'“”")
        if not clause:
            continue
        short = len(clause) <= 50
        prompt = bool(_LABEL_PROMPT_LEAD.match(clause) or _LABEL_PROMPT_END.search(clause)
                      or (short and _PROMPT_LABEL.search(clause)))
        output = bool(_LABEL_OUTPUT_LEAD.match(clause) or _LABEL_OUTPUT_END.search(clause)
                      or (short and _OUTPUT_LABEL.search(clause)))
        if prompt:
            return "prompt"
        if output:
            return "output"
    return None


def classify_kind(language: str | None, code: str, label: str | None, *, prompt_page: bool,
                  default: str = "code") -> str:
    """code | prompt | output | structure."""
    if language == "prompt":
        return "prompt"
    textual = language in _TEXTUAL
    if textual or default != "code":
        announced = label_kind(label)
        if announced:
            return announced
        if language in ("output", "log"):
            return "output"
        if prompt_page and natural_language(code):
            return "prompt"
        if default != "code":
            return default
    if language in _STRUCTURE_LANGS or len(_TREE.findall(code)) >= 2:
        return "structure"
    return "code"


# --------------------------------------------------------------------------- candidates
_STOP_CONTAINERS = frozenset({"body", "main", "article", "section", "html", "[document]"})
_INLINE_PARENTS = frozenset({"p", "li", "td", "th", "a", "span", "h1", "h2", "h3", "h4", "h5", "h6", "em", "strong",
                             "b", "i", "label", "button", "summary", "dt", "caption", "small", "sup", "sub",
                             "figcaption", "q", "cite", "mark", "abbr", "kbd"})
_PROMPT_CLASS = re.compile(r"(?:^|[-_:])(?:prompts?|ai-(?:input|output|prompt)|chat-?input)(?:$|[-_])", re.I)
_MONO_CLASS = re.compile(r"^(?:font-mono|monospace|mono|code-block|codeblock|prompt-text)$", re.I)
_LABEL_TAGS = ("figcaption", "[data-rehype-pretty-code-title]", "[class*=title]", "[class*=caption]",
               "[class*=filename]", "[class*=file-name]")


@dataclass
class _Candidate:
    node: Tag
    order: int
    language: str | None
    code: str
    label: str | None
    default_kind: str = "code"
    extra: dict = field(default_factory=dict)


def _is_gutter_pre(pre: Tag) -> bool:
    """Line-number column rendered as its own <pre> (Rouge/Pygments table mode)."""
    return any(_GUTTER_CLASS.match(cls) for node in (pre, *pre.parents) if isinstance(node, Tag)
               for cls in node.get("class") or [])


def _wrapper(node: Tag) -> Tag:
    """Outermost ancestor that still wraps only this one code block (code-group, figure, highlight div)."""
    container = node
    for _ in range(6):  # pre > td > tr > tbody > table > div.language-x (Rouge/Pygments có bảng số dòng)
        parent = container.parent
        if parent is None or not isinstance(parent, Tag) or parent.name in _STOP_CONTAINERS:
            break
        blocks = [pre for pre in parent.find_all("pre") if not _is_gutter_pre(pre)]
        if len(blocks) > (1 if node.name == "pre" else 0):
            break
        container = parent
    return container


def _short(text: str, limit: int = 200) -> str:
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= limit else "…" + text[-limit:]


def _label(node: Tag, container: Tag) -> str | None:
    """Caption inside the wrapper (file name/title) or the text just before the block ("Prompt:")."""
    parts: list[str] = []
    for selector in _LABEL_TAGS:
        for caption in container.select(selector):
            if caption is node or _inside(caption, node) or caption.find("pre") or caption.find("code"):
                continue
            text = _short(caption.get_text(" ", strip=True), 120)
            if text and text not in parts:
                parts.append(text)
        if parts:
            break
    probe: Tag | None = container
    for _ in range(3):
        if probe is None:
            break
        prev = probe.find_previous_sibling(lambda t: isinstance(t, Tag) and t.name not in ("hr", "br", "script",
                                                                                           "style"))
        if prev is not None:
            text = _short(prev.get_text(" ", strip=True))
            if text and not prev.find("pre"):
                parts.insert(0, text)
            break
        probe = probe.parent if isinstance(probe.parent, Tag) and probe.parent.name not in _STOP_CONTAINERS \
            else None
    label = " | ".join(parts).strip()
    return label or None


def _pre_candidates(soup: BeautifulSoup, order: dict[int, int]) -> list[_Candidate]:
    out = []
    for pre in soup.find_all("pre"):
        if pre.find_parent("pre") is not None or _is_gutter_pre(pre):
            continue  # gutter <pre class="lineno"> của Rouge/Pygments nằm trong td.gutter / td.linenos
        code_tag = pre.find("code")
        container = _wrapper(pre)
        language = None
        for probe, bare in ((code_tag, True), (pre, True), *((p, False) for p in pre.parents)):
            if probe is None or not isinstance(probe, Tag):
                continue
            if probe is not pre and probe is not code_tag and (probe is container.parent or probe.name in
                                                                 _STOP_CONTAINERS):
                break
            language = _language_of(probe, bare=bare)
            if language:
                break
        text = node_text(pre, preserve=True)
        if len(text.strip()) < MIN_CHARS:
            continue
        out.append(_Candidate(pre, order.get(id(pre), 0), _repl_language(language, text), text,
                              _label(pre, container)))
    return out


def _block_code_candidates(soup: BeautifulSoup, order: dict[int, int]) -> list[_Candidate]:
    """Multi-line block-level <code> outside <pre> (inline <code> in a sentence is never a snippet)."""
    out = []
    for code in soup.find_all("code"):
        if code.find_parent("pre") is not None or code.find("pre") is not None:
            continue
        parent = code.parent
        if not isinstance(parent, Tag) or parent.name in _INLINE_PARENTS:
            continue
        siblings_text = "".join(str(s) for s in parent.find_all(string=True, recursive=False)).strip()
        if siblings_text:
            continue  # có chữ khác cùng cấp -> code nằm trong câu
        if code.find("br") is None and "\n" not in code.get_text().strip():
            continue
        text = node_text(code, preserve=True)
        if len(text.strip()) < 20:
            continue
        language = _language_of(code, bare=True)
        out.append(_Candidate(code, order.get(id(code), 0), _repl_language(language, text), text,
                              _label(code, _wrapper(code))))
    return out


def _prompt_box_candidates(soup: BeautifulSoup, order: dict[int, int], prompt_page: bool) -> list[_Candidate]:
    boxes: list[Tag] = []
    for tag in soup.find_all(["div", "section", "aside", "figure", "blockquote", "p"]):
        if tag.find("pre") is not None:
            continue
        classes = tag.get("class") or []
        if any(_PROMPT_CLASS.search(cls) for cls in classes) or \
                (prompt_page and tag.name != "p" and any(_MONO_CLASS.match(cls) for cls in classes)):
            boxes.append(tag)
    chosen = [box for box in boxes if not any(other is not box and _inside(other, box) for other in boxes)]
    out = []
    for box in chosen:
        if box.find("code") is not None and box.find("code").find("br") is not None:
            continue  # khối <code> nhiều dòng bên trong đã được lấy riêng
        text = node_text(box, preserve=False)
        if len(text.split()) < 4:
            continue
        out.append(_Candidate(box, order.get(id(box), 0), None, text, _label(box, box), default_kind="prompt"))
    return out


def _blockquote_candidates(soup: BeautifulSoup, order: dict[int, int], prompt_page: bool) -> list[_Candidate]:
    out = []
    for quote in soup.find_all("blockquote"):
        classes = " ".join(quote.get("class") or [])
        if quote.find("pre") is not None or re.search(r"twitter|tweet|instagram|embed", classes, re.I):
            continue
        text = node_text(quote, preserve=False)
        if len(text.split()) < 6:
            continue
        label = _label(quote, quote)
        first_line = text.split("\n", 1)[0]
        labelled = label_kind(label) == "prompt" or bool(
            re.match(r"^\s*(?:\*\*)?(?:prompt|system prompt|lời nhắc)\b[^:\n]{0,30}:", first_line, re.I))
        if not labelled and not (prompt_page and _PROMPTY.search(text)):
            continue
        out.append(_Candidate(quote, order.get(id(quote), 0), None, text, label, default_kind="prompt"))
    return out


def _table_candidates(soup: BeautifulSoup, order: dict[int, int]) -> list[_Candidate]:
    out = []
    for table in soup.find_all("table"):
        rows = [row for row in table.find_all("tr") if row.find_parent("table") is table]
        if len(rows) < 2:
            continue
        header = [cell.get_text(" ", strip=True) for cell in rows[0].find_all(["th", "td"], recursive=False)]
        columns = [i for i, name in enumerate(header) if len(name) <= 40 and _PROMPT_LABEL.search(name)
                   and not _OUTPUT_LABEL.search(name)]
        if not columns:
            continue
        for row in rows[1:]:
            cells = row.find_all(["td", "th"], recursive=False)
            for index in columns:
                if index >= len(cells) or cells[index].find("pre") is not None:
                    continue
                text = node_text(cells[index], preserve=False)
                if len(text.split()) < 6:
                    continue
                row_name = cells[0].get_text(" ", strip=True) if index != 0 and cells else ""
                label = " — ".join(part for part in (header[index], _short(row_name, 80)) if part)
                out.append(_Candidate(cells[index], order.get(id(cells[index]), 0), None, text, label,
                                      default_kind="prompt"))
    return out


def _finalize(cands: list[_Candidate], source_url: str | None, *, prompt_page: bool, max_snippets: int,
              max_chars: int) -> tuple[list[CodeSnippet], int]:
    nodes = {id(c.node) for c in cands}
    # Khối lồng nhau (hộp prompt chứa <code> nhiều dòng...) -> giữ khối trong cùng
    kept = [c for c in cands if not any(id(d) in nodes for d in c.node.find_all(True))]
    kept.sort(key=lambda c: c.order)
    snippets: list[CodeSnippet] = []
    seen: set[str] = set()
    for cand in kept:
        if cand.code in seen:
            continue  # cùng một mẫu xuất hiện hai lần (bản ẩn để sao chép + bản hiển thị)
        seen.add(cand.code)
        code = cand.code
        truncated = len(code) > max_chars
        if truncated:
            cut = code[:max_chars]
            code = cut[: cut.rfind("\n")] if cut.rfind("\n") > max_chars // 2 else cut
        kind = classify_kind(cand.language, cand.code, cand.label, prompt_page=prompt_page,
                             default=cand.default_kind)
        language = cand.language
        inferred = False
        if language is None and kind == "code":
            language = guess_language(cand.code)
            inferred = language is not None
            if language == "json":
                kind = "structure"
        if kind == "prompt" and language in (None, "text", "plaintext"):
            language = "prompt"
        own_license = spdx_in_code(cand.code)
        snippets.append(CodeSnippet(
            language=language, language_inferred=inferred, code=code, source_url=source_url,
            kind=kind,  # type: ignore[arg-type]
            truncated=truncated, original_chars=len(cand.code) if truncated else None,
            label=cand.label[:240] if cand.label else None,
            license=own_license, license_basis="SPDX-License-Identifier trong mã" if own_license else None,
        ))
    dropped = max(0, len(snippets) - max_snippets)
    if dropped:
        # Trang hướng dẫn dài (freeCodeCamp: 132 khối) — giữ các mẫu giá trị nhất thay vì 60 khối ĐẦU trang (thường là
        # sơ đồ/cây thư mục/lệnh cài đặt), rồi trả lại đúng thứ tự trong trang.
        ranked = sorted(range(len(snippets)), key=lambda i: (-_snippet_value(snippets[i]), i))
        keep = set(ranked[:max_snippets])
        snippets = [s for i, s in enumerate(snippets) if i in keep]
        log.info("Trang %s có thêm %d mẫu code/prompt vượt giới hạn %d — giữ các mẫu giá trị nhất", source_url,
                 dropped, max_snippets)
    return snippets, dropped


def _snippet_value(snippet: CodeSnippet) -> float:
    """Priority when a page has more samples than the per-page limit: prompts, then substantial code, then
    structures; one-line commands and outputs last."""
    lines = [line for line in snippet.code.split("\n") if line.strip()]
    base = {"prompt": 3.0, "code": 2.0, "structure": 1.0, "output": 0.5}.get(snippet.kind, 1.0)
    if snippet.kind == "code" and len(lines) < 3:
        base = 0.8
    return base + min(len(lines), 40) / 40


def code_extraction(html: str | None, source_url: str | None = None, *, page_title: str | None = None,
                    max_snippets: int = MAX_SNIPPETS, max_chars: int = MAX_CHARS) -> tuple[list[CodeSnippet], int]:
    """(snippets in document order, number of further samples dropped by ``max_snippets``)."""
    if not html:
        return [], 0
    lowered = html.lower()
    prompt_page = bool(_PROMPT_PAGE.search(f"{page_title or ''} {source_url or ''}"))
    if "<pre" not in lowered and "<code" not in lowered and "prompt" not in lowered and "<blockquote" not in lowered:
        return [], 0
    soup = BeautifulSoup(html, "lxml")
    order = {id(tag): index for index, tag in enumerate(soup.find_all(True))}
    cands = _pre_candidates(soup, order) + _block_code_candidates(soup, order)
    cands += _prompt_box_candidates(soup, order, prompt_page)
    cands += _blockquote_candidates(soup, order, prompt_page)
    cands += _table_candidates(soup, order)
    return _finalize(cands, source_url, prompt_page=prompt_page, max_snippets=max_snippets, max_chars=max_chars)


def extract_code_snippets(
    html: str | None, source_url: str | None = None, *, max_snippets: int = MAX_SNIPPETS,
    max_chars: int = MAX_CHARS, page_title: str | None = None,
) -> list[CodeSnippet]:
    return code_extraction(html, source_url, page_title=page_title, max_snippets=max_snippets,
                           max_chars=max_chars)[0]


# --------------------------------------------------------------------------- Markdown (GitHub README)
_TOKEN_LINE = re.compile(r"AHICODEBLOCK(\d+)X")
_MD_QUOTE = re.compile(r"^ {0,3}>[ ]?(.*)$")


def extract_markdown_code(markdown: str | None, source_url: str | None = None, *, page_title: str | None = None,
                          max_snippets: int = MAX_SNIPPETS, max_chars: int = MAX_CHARS) -> list[CodeSnippet]:
    """Fenced code blocks (exact content, CommonMark fence rules) and labelled prompt blockquotes of a
    Markdown document such as a GitHub README fetched through the API."""
    if not markdown:
        return []
    from src.exporters.html import prepare_markdown  # lazy: tránh vòng import khi khởi động

    prompt_page = bool(_PROMPT_PAGE.search(f"{page_title or ''} {source_url or ''}"))
    factory = BeautifulSoup("", "lxml")
    text, blocks = prepare_markdown(markdown)
    cands: list[_Candidate] = []
    out_lines = text.split("\n")

    def label_before(position: int) -> str | None:
        for j in range(position - 1, max(-1, position - 4), -1):
            line = out_lines[j].strip().lstrip(">").strip()
            if line and not _TOKEN_LINE.search(line):
                return _short(line, 160)
        return None

    for index, line in enumerate(out_lines):
        token = _TOKEN_LINE.search(line)
        if token and int(token.group(1)) < len(blocks):
            language, code = blocks[int(token.group(1))]
            if len(code.strip()) >= MIN_CHARS:
                cands.append(_Candidate(factory.new_tag("pre"), index,
                                        _repl_language(normalize_language(language), code), code,
                                        label_before(index)))
    # Prompt trong blockquote của README (vd. danh sách prompt): chỉ khi có nhãn "Prompt" hoặc trang về prompt
    index = 0
    while index < len(out_lines):
        if _MD_QUOTE.match(out_lines[index]) and not _TOKEN_LINE.search(out_lines[index]):
            start = index
            quote_lines = []
            while index < len(out_lines) and (match := _MD_QUOTE.match(out_lines[index])):
                quote_lines.append(match.group(1))
                index += 1
            body = "\n".join(quote_lines).strip()
            label = label_before(start)
            labelled = label_kind(label) == "prompt"
            if len(body.split()) >= 6 and (labelled or (prompt_page and _PROMPTY.search(body))):
                cands.append(_Candidate(factory.new_tag("blockquote"), start, None, body, label,
                                        default_kind="prompt"))
            continue
        index += 1
    snippets, _ = _finalize(cands, source_url, prompt_page=prompt_page, max_snippets=max_snippets,
                            max_chars=max_chars)
    return snippets


# --------------------------------------------------------------------------- links
def extract_links(html: str | None, base_url: str | None = None, *, limit: int = 50) -> list[str]:
    if not html or "href" not in html:
        return []
    soup = BeautifulSoup(html, "lxml")
    seen: dict[str, None] = {}
    for anchor in soup.find_all("a", href=True):
        href = anchor["href"].strip()
        if href.startswith(("#", "mailto:", "javascript:", "tel:")):
            continue
        url = urljoin(base_url, href) if base_url else href
        if not is_http_url(url):
            continue
        seen.setdefault(canonicalize_url(url), None)
        if len(seen) >= limit:
            break
    return list(seen)
