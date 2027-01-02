"""HTML validity & safety checks for Blogger-ready output."""

from __future__ import annotations

import re
from html.parser import HTMLParser

VOID_TAGS = {"br", "hr", "img", "wbr", "col", "source", "track", "area", "base", "input", "link", "meta"}
FORBIDDEN_TAGS = {"script", "style", "iframe", "object", "embed", "form", "input", "button", "textarea",
                  "select", "link", "meta", "html", "head", "body", "base", "frame", "frameset", "svg",
                  "math", "noscript", "template", "applet"}
_JS_URL = re.compile(r"^\s*(javascript|vbscript|data:text/html)", re.I)
_TRACKING = re.compile(r"(google-analytics|googletagmanager|gtag\(|fbq\(|matomo|hotjar|doubleclick|"
                       r"facebook\.com/tr)", re.I)


class _Checker(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.problems: list[str] = []
        self.tags: dict[str, int] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags[tag] = self.tags.get(tag, 0) + 1
        if tag in FORBIDDEN_TAGS:
            self.problems.append(f"thẻ không được phép: <{tag}>")
        for name, value in attrs:
            if name.lower().startswith("on"):
                self.problems.append(f"inline event handler {name} trên <{tag}>")
            if name.lower() in ("href", "src", "action", "formaction", "xlink:href") and value \
                    and _JS_URL.search(value):
                self.problems.append(f"URL nguy hiểm trong {name} của <{tag}>")
            if name.lower() == "style" and value and re.search(r"expression\(|url\(\s*['\"]?javascript", value, re.I):
                self.problems.append(f"CSS nguy hiểm trên <{tag}>")
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS and self.stack and self.stack[-1] == tag:
            self.stack.pop()

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID_TAGS:
            return
        if tag in self.stack:
            while self.stack:
                top = self.stack.pop()
                if top == tag:
                    break
                self.problems.append(f"thẻ <{top}> không được đóng trước </{tag}>")
        else:
            self.problems.append(f"thẻ đóng thừa </{tag}>")


def validate_html(fragment: str, *, allow_h1: bool = False) -> list[str]:
    """Return a list of problems (empty = valid & safe)."""
    checker = _Checker()
    try:
        checker.feed(fragment)
        checker.close()
    except Exception as exc:  # pragma: no cover - HTMLParser is lenient
        return [f"không phân tích được HTML: {exc}"]
    problems = list(checker.problems)
    problems.extend(f"thẻ <{tag}> không được đóng" for tag in checker.stack)
    if not allow_h1 and checker.tags.get("h1"):
        problems.append("HTML body chứa <h1> (Blogger đã hiển thị tiêu đề dạng H1)")
    if _TRACKING.search(fragment):
        problems.append("phát hiện mã theo dõi (tracking)")
    return problems


def heading_problems(markdown: str) -> list[str]:
    """Heading hierarchy rules: no H1, no skipped levels (H2 -> H4)."""
    problems: list[str] = []
    previous = 1
    in_fence = False
    for line in markdown.splitlines():
        if line.strip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = re.match(r"^(#{1,6})\s+\S", line)
        if not match:
            continue
        level = len(match.group(1))
        if level == 1:
            problems.append(f"có H1 trong thân bài: {line.strip()[:60]}")
        elif level > previous + 1:
            problems.append(f"nhảy cấp heading H{previous}->H{level}: {line.strip()[:60]}")
        elif level > 4:
            problems.append(f"dùng heading H{level} (chỉ cho phép H2-H4)")
        previous = level
    return problems
