"""Code block validation — static only. Collected or generated code is NEVER executed.

Each fenced block gets a status:
  * ``syntax_ok``      : parsed successfully by a real parser (Python ``ast``, ``json``,
                         ``yaml.safe_load``, lxml for XML/HTML) — still *not* run;
  * ``syntax_error``   : parser rejected it (serious if the block claims to be runnable);
  * ``abbreviated``    : illustrative JSON shortened with "..." or comments (not runnable as-is);
  * ``balanced``       : bracket/quote balance check passed (JS/TS/CSS/SQL...);
  * ``suspect``        : bracket heuristic failed (warning only — may be a false positive);
  * ``not_checked``    : no checker for the language (shell, prompt, text...);
  * ``dangerous``      : matches destructive / exfiltration / remote-execution patterns or a real secret.
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field

import yaml
from lxml import etree

from src.exporters.html import prepare_markdown
from src.utils.text import FENCE_ANY

# Khớp mọi khối code rào (cấp cao nhất, trong danh sách, trong blockquote) — dùng chung với postprocess.
FENCE = FENCE_ANY
DANGEROUS = [
    (re.compile(r"\brm\s+-(?:[a-z]*r[a-z]*f|[a-z]*f[a-z]*r)\w*\s+(/|~|\$HOME|\*)(\s|$)", re.I),
     "xóa đệ quy thư mục gốc/home"),
    (re.compile(r":\(\)\s*\{\s*:\|:&\s*\};:"), "fork bomb"),
    (re.compile(r"\b(curl|wget)\b[^\n|]*\|\s*(sudo\s+)?(ba|z|da)?sh\b", re.I), "tải và chạy script từ Internet"),
    (re.compile(r"\b(Invoke-Expression|iex)\b\s*[\(\$]", re.I), "PowerShell Invoke-Expression"),
    (re.compile(r"powershell(\.exe)?\s+[^\n]*-e(nc(odedcommand)?)?\s+[A-Za-z0-9+/=]{20,}", re.I),
     "PowerShell lệnh mã hóa base64"),
    (re.compile(r"\beval\s*\(\s*(atob|unescape|String\.fromCharCode)\s*\(", re.I), "eval mã bị làm rối"),
    (re.compile(r"document\.cookie[^\n]{0,80}(fetch|XMLHttpRequest|new Image|sendBeacon)|"
                r"(fetch|sendBeacon)\([^\n]{0,120}document\.cookie", re.I), "gửi cookie ra ngoài"),
    (re.compile(r"\b(coinhive|cryptonight|xmrig|coin-hive)\b", re.I), "mã đào tiền ảo"),
    (re.compile(r"\bmkfs(\.\w+)?\s+/dev/|dd\s+if=/dev/(zero|random)\s+of=/dev/[sh]d", re.I), "ghi đè ổ đĩa"),
    (re.compile(r"\bchmod\s+(-R\s+)?777\s+/(\s|$)"), "chmod 777 thư mục gốc"),
    (re.compile(r"base64\s+(-d|--decode)[^\n|]*\|\s*(ba)?sh", re.I), "giải mã base64 rồi chạy"),
]
SECRET = re.compile(r"\b(AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}|AIza[0-9A-Za-z_\-]{30,}|"
                    r"xox[baprs]-[A-Za-z0-9-]{10,})\b")
_SECRET_PREFIX = re.compile(r"^(AKIA|sk-|ghp_|AIza|xox[baprs]-)")
_PLACEHOLDER_WORDS = ("example", "your", "xxxx", "placeholder", "dummy", "fake", "sample", "demo", "redacted",
                      "1234567890", "abcdef", "0000")
PY_LANGS = {"python", "py", "python3"}
JSON_LANGS = {"json", "jsonc"}
YAML_LANGS = {"yaml", "yml"}
XML_LANGS = {"xml", "svg"}
HTML_LANGS = {"html", "htm", "markup"}
BRACKET_LANGS = {"javascript", "js", "mjs", "ts", "typescript", "jsx", "tsx", "css", "scss", "sql", "java",
                 "c", "cpp", "c++", "cs", "csharp", "go", "golang", "rust", "php", "kotlin", "swift", "dax"}
TEXT_LANGS = {"prompt", "text", "txt", "plain", "plaintext", "output", "log", "ai", "chatgpt", "gemini",
              "claude", "copilot", "markdown", "md"}
# Phiên tương tác (dấu nhắc + kết quả) — không phải mã chạy trực tiếp, không kiểm tra cú pháp
SESSION_LANGS = {"pycon", "console", "shell-session", "shellsession", "pytb"}
SQL_LANGS = {"sql", "dax"}
CSS_LANGS = {"css", "scss"}
JS_LANGS = {"javascript", "js", "mjs", "jsx"}
# Cú pháp chỉ có ở TypeScript: tham số/kết quả có kiểu, interface/type alias, generic kiểu, non-null "env.X!".
_TS_SYNTAX = re.compile(
    r"[(,]\s*\w+\??\s*:\s*(?:string|number|boolean|any|unknown|void|never|Record<|Array<|Promise<)\b"
    r"|\)\s*:\s*(?:Promise<|string\b|number\b|boolean\b|void\b)"
    r"|^\s*(?:export\s+)?(?:interface\s+\w+\s*\{|type\s+\w+\s*=)"
    r"|\bprocess\.env\.\w+!", re.M)
_ABBREVIATED = re.compile(r"\.\.\.|…")
_JSON_COMMENT = re.compile(r"^\s*(//|/\*|#)", re.M)


@dataclass
class CodeBlockResult:
    index: int
    language: str | None
    lines: int
    status: str
    message: str = ""
    kind: str = "code"  # code | prompt | text
    code: str = field(default="", repr=False)
    source_sample: str | None = None  # C# khi khối là mẫu nguồn chèn nguyên văn (không phải AI viết)


def iter_code_blocks(markdown: str) -> list[tuple[str | None, str]]:
    """[(language, code)] for EVERY fenced block — top level, inside list items, inside > quotes/callouts,
    with extra info text — in document order (same order and extraction as the Blogger HTML renderer)."""
    return prepare_markdown(markdown or "")[1]


def is_placeholder_secret(token: str) -> bool:
    """"sk-xxxxxxxx…", "AKIAIOSFODNN7EXAMPLE", "AIzaSyXXXXXXXX…" are documentation placeholders, not secrets."""
    body = _SECRET_PREFIX.sub("", token)
    lowered = body.lower()
    if any(word in lowered for word in _PLACEHOLDER_WORDS):
        return True
    return len(set(lowered)) <= 4  # khóa thật có entropy cao; "xxxx…", "aaaa…", "x1x1…" là chỗ giữ chỗ


def _strip_json_comments(code: str) -> str:
    """Remove // and /* */ comments outside strings (JSONC)."""
    out: list[str] = []
    i = 0
    in_string = False
    while i < len(code):
        ch = code[i]
        if in_string:
            out.append(ch)
            if ch == "\\" and i + 1 < len(code):
                out.append(code[i + 1])
                i += 2
                continue
            if ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
        elif code.startswith("//", i):
            end = code.find("\n", i)
            i = len(code) if end == -1 else end
            continue
        elif code.startswith("/*", i):
            end = code.find("*/", i + 2)
            i = len(code) if end == -1 else end + 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _balanced(code: str, lang: str = "") -> str | None:
    """Bracket balance ignoring strings and comments. Returns an error message or None.

    Comment syntax depends on the language: ``--`` is a comment only in SQL/DAX (in CSS it starts a
    custom property, in JS it is the decrement operator); ``//`` is not a comment in plain CSS, and the
    unquoted argument of CSS ``url(...)`` is skipped as a whole (it may contain "//")."""
    pairs = {")": "(", "]": "[", "}": "{"}
    stack: list[str] = []
    i = 0
    quote: str | None = None
    line_comment_slash = lang != "css"
    while i < len(code):
        ch = code[i]
        nxt = code[i + 1] if i + 1 < len(code) else ""
        if quote:
            if ch == "\\":
                i += 2
                continue
            if ch == quote:
                quote = None
            i += 1
            continue
        if lang in CSS_LANGS and code[i:i + 4].lower() == "url(" and code[i + 4:i + 5] not in ("'", '"'):
            end = code.find(")", i + 4)
            i = len(code) if end == -1 else end + 1  # url(https://…) không trích dẫn: bỏ qua cả đối số
            continue
        if line_comment_slash and ch == "/" and nxt == "/":
            end = code.find("\n", i)
            i = len(code) if end == -1 else end
            continue
        if ch == "/" and nxt == "*":
            end = code.find("*/", i + 2)
            i = len(code) if end == -1 else end + 2
            continue
        if lang in SQL_LANGS and ch == "-" and nxt == "-":  # chú thích SQL
            end = code.find("\n", i)
            i = len(code) if end == -1 else end
            continue
        if ch in "\"'`":
            quote = ch
        elif ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if not stack or stack[-1] != pairs[ch]:
                return f"ngoặc '{ch}' không khớp"
            stack.pop()
        i += 1
    if quote:
        return "chuỗi không được đóng"
    if stack:
        return f"thiếu ngoặc đóng cho '{stack[-1]}'"
    return None


def check_block(index: int, language: str | None, code: str) -> CodeBlockResult:
    lang = (language or "").lower()
    lines = code.count("\n") + 1
    for pattern, label in DANGEROUS:
        if pattern.search(code):
            return CodeBlockResult(index, language, lines, "dangerous", label, code=code)
    if any(not is_placeholder_secret(m.group(0)) for m in SECRET.finditer(code)):
        return CodeBlockResult(index, language, lines, "dangerous", "chứa khóa bí mật thật", code=code)
    kind = "prompt" if lang in ("prompt", "ai", "chatgpt", "gemini", "claude", "copilot") else \
        "text" if lang in TEXT_LANGS else "code"
    try:
        if lang in PY_LANGS:
            ast.parse(code)
            return CodeBlockResult(index, language, lines, "syntax_ok", "Python ast.parse", code=code)
        if lang in JSON_LANGS:
            try:
                json.loads(_strip_json_comments(code) if lang == "jsonc" else code)
            except json.JSONDecodeError:
                if _ABBREVIATED.search(code) or _JSON_COMMENT.search(code):
                    return CodeBlockResult(index, language, lines, "abbreviated",
                                           "JSON minh họa rút gọn ('...' hoặc chú thích) — không chạy trực tiếp được",
                                           code=code)
                raise
            return CodeBlockResult(index, language, lines, "syntax_ok", "json.loads", code=code)
        if lang in YAML_LANGS:
            yaml.safe_load(code)
            return CodeBlockResult(index, language, lines, "syntax_ok", "yaml.safe_load", code=code)
        if lang in XML_LANGS:
            etree.fromstring(code.encode("utf-8"), parser=etree.XMLParser(resolve_entities=False, no_network=True))
            return CodeBlockResult(index, language, lines, "syntax_ok", "lxml XML parser", code=code)
    except SyntaxError as exc:
        return CodeBlockResult(index, language, lines, "syntax_error", f"dòng {exc.lineno}: {exc.msg}", code=code)
    except (json.JSONDecodeError, yaml.YAMLError, etree.XMLSyntaxError) as exc:
        return CodeBlockResult(index, language, lines, "syntax_error", str(exc)[:160], code=code)
    if lang in HTML_LANGS:
        from src.validation.html_validator import _Checker

        checker = _Checker()
        checker.feed(code)
        checker.close()
        unclosed = [t for t in checker.stack if t not in ("html", "body", "head", "p", "li")]
        if unclosed:
            return CodeBlockResult(index, language, lines, "syntax_error", f"thẻ chưa đóng: {unclosed[:3]}",
                                   code=code)
        return CodeBlockResult(index, language, lines, "balanced", "cân bằng thẻ HTML", code=code)
    if lang in BRACKET_LANGS:
        error = _balanced(code, lang)
        if error:
            # Heuristic only (regex literals, nested template strings...) -> warning, not a hard error.
            return CodeBlockResult(index, language, lines, "suspect", error, code=code)
        if lang in JS_LANGS and _TS_SYNTAX.search(code):
            # E2E #12: khối ```javascript có "accountId: string", "Record<string, any>" -> dán vào tệp .js là lỗi.
            return CodeBlockResult(index, language, lines, "suspect",
                                   "ghi nhãn javascript nhưng dùng cú pháp TypeScript (chú thích kiểu) — đổi nhãn "
                                   "thành typescript hoặc bỏ chú thích kiểu", code=code)
        return CodeBlockResult(index, language, lines, "balanced", "cân bằng ngoặc/chuỗi", code=code)
    if lang in SESSION_LANGS:
        return CodeBlockResult(index, language, lines, "not_checked", "phiên tương tác (dấu nhắc + kết quả)",
                               kind="text", code=code)
    return CodeBlockResult(index, language, lines, "not_checked", "không có bộ kiểm tra cho ngôn ngữ", kind=kind,
                           code=code)


def validate_code_blocks(markdown: str, samples: list | None = None) -> list[CodeBlockResult]:
    """Static checks of every fenced block. ``samples`` (``dossier.code_samples``): blocks whose code is
    exactly a REUSABLE registry sample are tagged ``source_sample`` = C# (inserted verbatim by the system
    from a source, not written by the AI) — their status is still reported honestly."""
    by_code = {s.code: s.id for s in samples or [] if getattr(s, "id", None) and getattr(s, "reusable", False)}
    results = []
    for index, (language, code) in enumerate(iter_code_blocks(markdown), start=1):
        result = check_block(index, language, code)
        if result.kind == "code" and (language or "").lower() in TEXT_LANGS:
            result.kind = "prompt" if (language or "").lower() in ("prompt", "ai") else "text"
        result.source_sample = by_code.get(code)
        results.append(result)
    return results


def verification_label(result: CodeBlockResult) -> str | None:
    """Honest, standardised note shown under each code block (never claims execution)."""
    if result.kind in ("prompt", "text"):
        return None
    if result.source_sample:  # dòng ghi nguồn ngay dưới đã nói "trích nguyên văn" -> nhãn chỉ nói về kiểm thử
        if result.status == "syntax_ok":
            return f"Đã kiểm tra cú pháp tự động ({result.message}), chưa chạy thử trong môi trường thực tế."
        if result.status == "balanced":
            return "Đã kiểm tra cấu trúc cơ bản tự động, chưa chạy thử trong môi trường thực tế."
        if result.status in ("syntax_error", "suspect", "abbreviated"):
            return ("Đoạn trích từ nguồn có thể chưa đầy đủ — kiểm tra tự động chưa xác nhận được cú pháp, cần ghép "
                    "đúng ngữ cảnh trước khi dùng.")
        if result.status == "not_checked":
            return "Chưa được kiểm thử tự động."
        return None
    if result.status == "syntax_ok":
        return f"Mã minh họa — đã kiểm tra cú pháp tự động ({result.message}), chưa chạy thử trong môi trường thực tế."
    if result.status == "balanced":
        return "Mã minh họa — đã kiểm tra cấu trúc cơ bản (cân bằng ngoặc/thẻ), chưa chạy thử trong môi trường thực tế."
    if result.status == "not_checked":
        return "Mã minh họa — chưa được kiểm thử tự động."
    if result.status == "suspect":
        return "Mã minh họa — kiểm tra tự động nghi ngờ lỗi cấu trúc, cần chủ website rà soát trước khi dùng."
    if result.status == "abbreviated":
        return "Mã minh họa rút gọn (có phần lược bớt) — cần bổ sung trước khi dùng thực tế."
    return None
