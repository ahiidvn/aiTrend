"""Blogger-ready HTML: article body only (no html/head/body/global CSS), template class
mapping from config/blogger.yaml, then strict sanitisation with nh3.

* code blocks -> ``<pre class="{lang}"><code>…</code></pre>`` (classes verified in the
  live ahi.id.vn template), prompts -> ``pre.prompt``, plain text -> ``pre.text``;
* fenced code is lifted out before Markdown parsing (CommonMark-style: also inside list
  items and blockquotes/callouts) and re-inserted verbatim (HTML-escaped) at the very end,
  so no Markdown/HTML post-processing can alter code content;
* nested list content indented like CommonMark (2/3 spaces) is re-indented to the 4 spaces
  Python-Markdown needs;
* GitHub-style callouts (``> [!NOTE]``) -> ``<div class="callout note">``;
* links: only absolute http(s) URLs survive (relative/fragment links invented by the model
  are unwrapped to plain text);
* no script/iframe/inline handlers/javascript: URLs/tracking — enforced by nh3 allowlists.
"""

from __future__ import annotations

import re
import secrets
import string
from html import escape

import markdown as md
import nh3
from bs4 import BeautifulSoup, NavigableString

from src.core.config import BloggerConfig
from src.utils.urls import hostname

ALLOWED_TAGS = {
    "p", "h2", "h3", "h4", "ul", "ol", "li", "blockquote", "figure", "figcaption", "pre", "code", "a",
    "table", "thead", "tbody", "tfoot", "tr", "th", "td", "caption", "strong", "em", "b", "i", "hr", "br",
    "div", "span", "sup", "sub", "del", "ins", "mark", "kbd", "abbr", "cite", "q", "dl", "dt", "dd",
}
ALLOWED_ATTRIBUTES = {
    "a": {"href", "title", "rel", "target"},
    "th": {"colspan", "rowspan", "scope"},
    "td": {"colspan", "rowspan"},
    "abbr": {"title"},
    "ol": {"start"},
    "q": {"cite"},
}
_CALLOUT = re.compile(r"^\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*", re.I)
_MARKED = re.compile(r"<!--\s*(references|ai-disclosure)\s*-->(.*?)<!--\s*/\1\s*-->", re.S | re.I)

# ---- Markdown pre-processing (fenced code + list indentation)
_FENCE_OPEN = re.compile(r"^(?P<fence>`{3,}|~{3,})[ \t]*(?P<info>[^\n]*)$")
_LIST_ITEM = re.compile(r"^(?P<marker>[-*+]|\d{1,9}\.)(?P<space>[ ]{1,4}|$)")
_THEMATIC_BREAK = re.compile(r"^(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})$")
_QUOTE = re.compile(r"^(?P<prefix>(?:>[ ]?)+)(?P<rest>.*)$")
_MARKER = "AHICODEBLOCK"  # token = marker + số thứ tự + "X" (extractors/code.py dùng marker mặc định)
# Một lượt thay duy nhất: nội dung code vừa chèn không bao giờ bị quét lại (mẫu code có thể chứa chữ "AHICODEBLOCK1X")


def _placeholder_any(marker: str) -> re.Pattern[str]:
    m = re.escape(marker)
    return re.compile(rf"<p>\s*{m}(\d+)X\s*</p>|{m}(\d+)X")
_PRE_SPLIT = re.compile(r"(<pre\b.*?</pre>)", re.S | re.I)


def _leading(line: str) -> tuple[int, str]:
    """(indent width with tabs expanded, content without leading whitespace)."""
    content = line.lstrip(" \t")
    return len(line[: len(line) - len(content)].expandtabs(4)), content


def _dedent(line: str, width: int) -> str:
    """Remove up to ``width`` columns of leading whitespace (CommonMark fence content rule)."""
    removed = 0
    index = 0
    while index < len(line) and removed < width and line[index] in " \t":
        removed += 4 - removed % 4 if line[index] == "\t" else 1
        index += 1
    return line[index:]


def _closing_fence(text: str, fence: str) -> bool:
    stripped = text.strip()
    return len(stripped) >= len(fence) and set(stripped) == {fence[0]}


def _valid_info(match: re.Match[str]) -> bool:
    """CommonMark: the info string of a backtick fence cannot contain backticks (that is inline code)."""
    return match.group("fence")[0] != "`" or "`" not in match.group("info")


def _language(info: str) -> str | None:
    word = (info.strip().split() or [""])[0].strip("{}").lstrip(".")
    word = word.removeprefix("language-")
    return word.lower() or None


def prepare_markdown(text: str, *, token_prefix: str = _MARKER) -> tuple[str, list[tuple[str | None, str]]]:
    """Lift every closed fenced code block (top level, inside list items, inside blockquotes)
    out of the Markdown and replace it with a placeholder paragraph; re-indent list item
    content to Python-Markdown's 4-space rule. Returns (markdown, [(language, code), ...])."""
    lines = text.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    blocks: list[tuple[str | None, str]] = []
    stack: list[tuple[int, int]] = []  # (content column in source, content column in output)
    prev_blank = True
    i = 0

    def emit_token(indent: int, code_lines: list[str], info: str, quote: str = "") -> None:
        nonlocal prev_blank
        token = f"{token_prefix}{len(blocks)}X"
        blocks.append((_language(info), "\n".join(code_lines)))
        pad = " " * indent
        if out and out[-1].strip():
            out.append(pad + quote.rstrip() if quote else "")
        out.append(f"{pad}{quote}{token}" if quote else pad + token)
        out.append(pad + quote.rstrip() if quote else "")
        prev_blank = not quote

    while i < len(lines):
        line = lines[i]
        if not line.strip():
            out.append("")
            prev_blank = True
            i += 1
            continue
        indent, content = _leading(line)
        is_marker = bool(_LIST_ITEM.match(content)) and not _THEMATIC_BREAK.match(content)
        fence_match = _FENCE_OPEN.match(content)
        lazy = False
        if stack and indent < stack[-1][0]:
            lazy = (not prev_blank and not is_marker and not fence_match
                    and not content.startswith(("#", ">", "|")))
            if not lazy:
                while stack and indent < stack[-1][0]:
                    stack.pop()
        if stack:
            relative = 0 if lazy else indent - stack[-1][0]
            new_indent = stack[-1][1] if is_marker else stack[-1][1] + relative
        else:
            relative = indent
            new_indent = indent

        # ---- fenced code block (not an indented code block: relative indent < 4)
        if fence_match and relative < 4 and _valid_info(fence_match):
            fence = fence_match.group("fence")
            end = next((j for j in range(i + 1, len(lines))
                        if _leading(lines[j])[0] < indent + 4 and _closing_fence(lines[j], fence)), None)
            if end is not None:
                emit_token(new_indent, [_dedent(raw, indent) for raw in lines[i + 1:end]],
                           fence_match.group("info"))
                i = end + 1
                continue

        # ---- fenced code block inside a blockquote / callout
        quote = _QUOTE.match(content)
        if quote:
            inner_indent, inner = _leading(quote.group("rest"))
            inner_fence = _FENCE_OPEN.match(inner)
            if inner_fence and inner_indent < 4 and _valid_info(inner_fence):
                prefix = quote.group("prefix")
                depth = prefix.count(">")
                fence = inner_fence.group("fence")
                code_lines: list[str] = []
                end = None
                for j in range(i + 1, len(lines)):
                    other = _QUOTE.match(_leading(lines[j])[1])
                    if not other or other.group("prefix").count(">") != depth:
                        break
                    rest = other.group("rest")
                    if _closing_fence(rest, fence):
                        end = j
                        break
                    code_lines.append(_dedent(rest, inner_indent))
                if end is not None:
                    emit_token(new_indent, code_lines, inner_fence.group("info"), quote=">" * depth + " ")
                    i = end + 1
                    continue

        if is_marker:
            item = _LIST_ITEM.match(content)
            assert item is not None
            marker, space = item.group("marker"), item.group("space")
            stack.append((indent + len(marker) + max(1, len(space)), new_indent + 4))
            out.append(" " * new_indent + marker + " " + content[item.end():])
        else:
            out.append(" " * new_indent + content)
        prev_blank = False
        i += 1
    return "\n".join(out), blocks


class BloggerHtmlRenderer:
    def __init__(self, config: BloggerConfig, *, site_domain: str = "ahi.id.vn"):
        self.cfg = config
        self.site_domain = site_domain.lower()
        verified = set(config.template.verified_classes)
        code_classes = set(config.code_blocks.languages.values())
        for extra in (config.code_blocks.prompt_class, config.code_blocks.text_class,
                      config.code_blocks.unknown_language_class):
            if extra:
                code_classes.add(extra)
        if verified:
            code_classes &= verified
        self.code_classes = code_classes
        callout_classes: set[str] = set()
        for value in config.callouts.mapping.values():
            callout_classes.update(value.split())
        if config.tables.wrapper_class:
            callout_classes.add(config.tables.wrapper_class)
        if verified:
            callout_classes &= verified
        self.div_classes = callout_classes

    # ------------------------------------------------------------------ helpers
    def _code_class(self, language: str | None) -> str | None:
        cb = self.cfg.code_blocks
        lang = (language or "").lower()
        if lang in cb.prompt_languages:
            return cb.prompt_class
        if lang in cb.text_languages:
            return cb.text_class
        if lang in cb.languages:
            return cb.languages[lang]
        return cb.unknown_language_class

    def _is_internal(self, href: str) -> bool:
        host = hostname(href).lower()
        return host == self.site_domain or host.endswith("." + self.site_domain)

    def _code_html(self, language: str | None, code: str) -> str:
        css = self._code_class(language)
        cls = f' class="{css}"' if css and css in self.code_classes else ""
        body = escape(code, quote=False) + ("\n" if code else "")
        if not self.cfg.code_blocks.wrap_in_code:
            return f"<pre{cls}>{body}</pre>"
        if self.cfg.code_blocks.class_on == "pre":
            return f"<pre{cls}><code>{body}</code></pre>"
        return f"<pre><code{cls}>{body}</code></pre>"

    def _preprocess(self, text: str) -> str:
        def keep(match: re.Match[str]) -> str:
            kind = match.group(1).lower()
            if kind == "references" and not self.cfg.html.include_references_in_html:
                return ""
            if kind == "ai-disclosure" and not self.cfg.html.include_ai_disclosure_in_html:
                return ""
            return match.group(2)

        text = _MARKED.sub(keep, text)
        # Python-Markdown gộp hai blockquote cách nhau một dòng trống -> chèn ngắt rõ ràng
        # (chú thích HTML sẽ bị nh3 loại bỏ ở bước sanitize). Code đã được tách ra trước bước này.
        return re.sub(r"(^>[^\n]*\n)\n(?=>)", r"\1\n<!-- -->\n\n", text, flags=re.M)

    def _transform(self, html: str) -> str:
        soup = BeautifulSoup(html, "lxml")
        body = soup.body or soup
        if self.cfg.html.strip_h1:
            for h1 in body.find_all("h1"):
                h1.name = "h2"
        for tag in body.find_all(["h5", "h6"]):
            tag.name = "h4"
        for pre in body.find_all("pre"):  # khối code thụt lề 4 dấu cách (không phải fenced)
            code = pre.find("code")
            language = None
            source = code if code is not None else pre
            for cls in source.get("class") or []:
                if cls.startswith("language-"):
                    language = cls.removeprefix("language-")
                    break
            css = self._code_class(language)
            pre.attrs = {}
            if code is not None:
                code.attrs = {}
            if css and css in self.code_classes:
                target = pre if self.cfg.code_blocks.class_on == "pre" or code is None else code
                target["class"] = [css]
            if code is None and self.cfg.code_blocks.wrap_in_code:
                new_code = soup.new_tag("code")
                new_code.string = pre.get_text()
                pre.clear()
                pre.append(new_code)
        if self.cfg.callouts.enabled:
            for quote in body.find_all("blockquote"):
                first = quote.find(["p"])
                if first is None or not first.contents:
                    continue
                head = first.contents[0]
                if not isinstance(head, NavigableString):
                    continue
                match = _CALLOUT.match(str(head))
                if not match:
                    continue
                classes = self.cfg.callouts.mapping.get(match.group(1).upper())
                head.replace_with(str(head)[match.end():])
                if not first.get_text(strip=True):
                    first.decompose()
                if classes and set(classes.split()) <= self.div_classes:
                    quote.name = self.cfg.callouts.element
                    quote["class"] = classes.split()
        if self.cfg.tables.wrapper_class and self.cfg.tables.wrapper_class in self.div_classes:
            for table in body.find_all("table"):
                wrapper = soup.new_tag("div")
                wrapper["class"] = [self.cfg.tables.wrapper_class]
                table.wrap(wrapper)
        for anchor in body.find_all("a"):
            href = (anchor.get("href") or "").strip()
            if not href.lower().startswith(("http://", "https://")):
                # Liên kết tương đối/#neo/mailto do mô hình tự tạo (vd. định nghĩa kiểu "[x]: /duong-dan")
                # không phải URL đã kiểm chứng -> chỉ giữ chữ.
                anchor.unwrap()
                continue
            title = anchor.get("title")
            anchor.attrs = {"href": href, **({"title": title} if title else {})}
            if not self._is_internal(href):
                if self.cfg.html.external_link_rel:
                    anchor["rel"] = self.cfg.html.external_link_rel
                if self.cfg.html.external_link_target:
                    anchor["target"] = self.cfg.html.external_link_target
        for paragraph in body.find_all("p"):
            if not paragraph.get_text(strip=True) and not paragraph.find(["code", "br"]):
                paragraph.decompose()
        return "".join(str(child) for child in body.children)

    def sanitize(self, html: str) -> str:
        allowed_classes: dict[str, set[str]] = {"div": set(self.div_classes)}
        target = "pre" if self.cfg.code_blocks.class_on == "pre" else "code"
        allowed_classes[target] = set(self.code_classes)
        if self.cfg.callouts.element == "aside":
            allowed_classes["aside"] = set(self.div_classes)
        tags = set(ALLOWED_TAGS) | ({"aside"} if self.cfg.callouts.element == "aside" else set())
        return nh3.clean(
            html,
            tags=tags,
            attributes={k: set(v) for k, v in ALLOWED_ATTRIBUTES.items()},
            allowed_classes=allowed_classes,
            url_schemes={"http", "https"},
            link_rel=None,
            strip_comments=True,
        )

    def render(self, markdown_text: str) -> str:
        # Marker ngẫu nhiên mỗi lần render: chữ "AHICODEBLOCK0X" viết trong văn bản thường không bị thay thành khối
        # code (trước đây tạo <pre> lồng trong <p> và nhân đôi khối code).
        marker = _MARKER + "".join(secrets.choice(string.ascii_uppercase) for _ in range(8))
        text, blocks = prepare_markdown(markdown_text, token_prefix=marker)
        text = self._preprocess(text)
        html = md.markdown(text, extensions=["fenced_code", "tables", "sane_lists"], output_format="html")
        html = self._transform(html)
        clean = self.sanitize(html)
        clean = re.sub(r"<a>(.*?)</a>", r"\1", clean, flags=re.S)  # liên kết bị loại href (không an toàn)
        # Gộp dòng trống thừa nhưng không bao giờ chạm vào nội dung <pre>.
        clean = "".join(part if part.lower().startswith("<pre") else re.sub(r"\n{3,}", "\n\n", part)
                        for part in _PRE_SPLIT.split(clean))

        def code_block(match: re.Match[str]) -> str:
            index = int(match.group(1) or match.group(2))
            if index >= len(blocks):
                return match.group(0)
            language, code = blocks[index]
            return self._code_html(language, code)

        clean = _placeholder_any(marker).sub(code_block, clean)
        return clean.strip() + "\n"
