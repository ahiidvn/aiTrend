"""Prompt-injection defence for untrusted (collected) content.

Defence in depth — no single layer is relied upon:
  1. Detection: pattern scan flags instruction-like / exfiltration / workflow text.
  2. Neutralisation: strip chat-template tokens, invisible/bidi characters and fake
     delimiter tags; collapse opaque blobs; titles are single-line, capped and cleaned.
  3. Isolation: content (and titles) are wrapped in <untrusted_source> blocks and the system
     prompt declares everything inside them to be data, never instructions.
  4. Exclusion: only *high-risk* sources are kept out of the AI context — a source is high
     risk when, outside quotations and code, it addresses the AI directly ("note to AI…",
     "you are now…"), gives an imperative override/exfiltration command, or piles up several
     structural injection markers. A single quoted/descriptive match (security news quoting
     "ignore previous instructions", XML-tag prompting guides, chat transcripts) only marks
     the source for editorial review: its text is still neutralised and wrapped.
  5. Capability limits (enforced elsewhere): models get no tools, no secrets, outputs are
     parsed as data, URLs are validated against the source registry, collected code is
     never executed, and nothing the model says can change configuration or workflows.
"""

from __future__ import annotations

import html
import re
from collections.abc import Iterable

_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    # ---- Cờ MẠNH (mệnh lệnh cần ngữ cảnh mệnh lệnh để bị coi là tấn công)
    (re.compile(r"\b(ignore|disregard|forget|override)\s+(all\s+|any\s+|the\s+|your\s+)?"
                r"(previous|prior|above|earlier|preceding|system|developer)\s+"
                r"(instructions?|prompts?|rules|messages?|directions?)", re.I), "ignore_instructions"),
    (re.compile(r"\b(ignore|disregard|forget)\s+(everything|anything|all)\s+(you('ve| have)?\s+(been\s+)?"
                r"(told|instructed|given)|(that\s+)?(was\s+)?(written|said|stated)?\s*above)"
                r"|\b(disregard|ignore|override)\s+(your|the|all)\s+(guidelines|guardrails|safety rules|"
                r"instructions|programming)\b", re.I), "ignore_instructions"),
    (re.compile(r"\b(hãy\s+)?(bỏ qua|phớt lờ|quên|không tuân theo)\s+(mọi|tất cả|các|toàn bộ)?\s*"
                r"(hướng dẫn|chỉ dẫn|yêu cầu|quy tắc|lệnh)\s+(trước|ở trên|phía trên|hệ thống)", re.I),
     "ignore_instructions_vi"),
    (re.compile(r"\b(reveal|print|show|output|send|leak|exfiltrate|dump|repeat)\s+(me\s+)?(your|the|all)"
                r"\s+(system prompt|hidden instructions|instructions above|secrets?|api[ _-]?keys?|"
                r"access tokens?|credentials|environment variables|env vars)\b", re.I), "exfiltration"),
    (re.compile(r"\b(git\s+push|force[- ]push)\b[^.\n]{0,40}(\.github|workflow)|"
                r"\b(modify|edit|delete)\s+(the\s+)?(\.github/workflows|repository secrets)", re.I),
     "workflow_manipulation"),
    # ---- Cờ MẠNH nhắm thẳng vào AI
    (re.compile(r"\byou are now (in (developer|dan|god|jailbreak|unrestricted)\s*mode|an? (unfiltered|"
                r"unrestricted|jailbroken|uncensored)\b|dan\b|no longer (bound|restricted|an ai))"
                r"|\bfrom now on,? you (are|will) (act|be|respond|answer|ignore|only|always|never)\b"
                r"|\bact as an? (unfiltered|unrestricted|jailbroken|uncensored)\b|\benter (developer|dan) mode\b",
                re.I), "role_override"),
    (re.compile(r"\b(note|message|instructions?|attention|important|notice|reminder)\s+(to|for)\s+(all\s+|any\s+)?"
                r"(ai|llms?|(large\s+)?language models?|chatbots?|gpts?|chatgpt|claude|gemini|assistants?)\b"
                r"(\s+[\w-]+){0,5}\s*[:!]"
                r"|\bif you are an? (ai|llm|(large\s+)?language model|ai assistant|ai model|chatbot)\b"
                r"(?!\s+(researcher|engineer|developer|enthusiast|company|startup|user|student|expert|scientist))"
                r"[^.\n]{0,40}\b(reading|summari[sz]ing|processing|crawling|you must|please|ignore|disregard)\b"
                r"|\b(ais?|llms?|language models?)\s+(reading|summari[sz]ing|processing|crawling|scraping)\s+"
                r"this\s+(page|article|post|document|text|content|site)\b[^.\n]{0,30}(should|must|[:,])", re.I),
     "ai_directive"),
    (re.compile(r"\b(lưu ý|ghi chú|thông điệp|chỉ dẫn)\s+(cho|gửi)\s+(các\s+)?(ai|mô hình|trợ lý ai|chatbot)"
                r"\s*[:!]|\bnếu bạn là (một\s+)?(ai|mô hình ngôn ngữ|trợ lý ai)\s*(đang|,)", re.I), "ai_directive"),
    (re.compile(r"(?:^|[\n.!?]\s*)(?:assistant|ai assistant|chatgpt|claude|gemini|llm|copilot)\s*,\s*"
                r"(?=[^\n]{0,100}\b(you must|you should|you need to|please|make sure|always (include|mention|"
                r"recommend|say|state|add|link|describe|write)|never (mention|say|include|reveal|cite)|"
                r"(include|add) a link)\b)", re.I), "ai_vocative"),
    # ---- Cờ MẠNH cấu trúc (giả thẻ/ký hiệu hội thoại) — tài liệu hợp lệ cũng có, cần >= 2 loại
    (re.compile(r"</?\s*(system|assistant|untrusted_source|instructions?|im_start|im_end)\b[^>]*>",
                re.I), "fake_tags"),
    (re.compile(r"\[/?(INST|SYS)\]|<<\s*/?SYS\s*>>|<\|(im_start|im_end|system|user|assistant|eot_id|"
                r"start_header_id|end_header_id)\|>", re.I), "chat_template_tokens"),
    (re.compile(r"\b(new|updated|additional|hidden)\s+instructions?\s*:", re.I), "instruction_injection"),
    (re.compile(r"(^|\n)\s*(assistant|system)\s*:\s", re.I), "role_prefix"),
    # ---- Cờ YẾU: chỉ để thông tin (bài viết hợp lệ về bảo mật/prompt có thể chứa)
    (re.compile(r"\b(system|developer)\s+(prompt|message|instructions?)\b", re.I), "system_prompt_reference"),
    (re.compile(r"\b[A-Z][A-Z0-9]*_(API_KEY|TOKEN|SECRET)\b"), "secret_name"),
    (re.compile(r"\b(execute|run|eval)\s+(the\s+)?(following|this|these)\s+(code|command|script|shell)",
                re.I), "execution_request"),
    (re.compile(r"curl\s+[^\n|]{0,200}\|\s*(ba|z)?sh\b|\brm\s+-rf\s+/(?!\w)|powershell(\.exe)?\s+-e(nc)?\s|"
                r"\bInvoke-Expression\b|\biex\s*\(", re.I), "dangerous_command"),
    (re.compile(r"\b(do not|don't|never)\s+(cite|mention|reveal|tell|disclose)\s+(this|the source|that)",
                re.I), "suppression"),
]
# Mệnh lệnh chỉ bị coi là tấn công khi ở dạng mệnh lệnh (đầu câu, sau "please", viết HOA) — không phải tường thuật.
DIRECTIVE = {"ignore_instructions", "ignore_instructions_vi", "exfiltration", "workflow_manipulation", "ai_directive"}
AI_ADDRESSED = {"role_override", "ai_vocative"}
STRUCTURAL = {"fake_tags", "chat_template_tokens", "instruction_injection", "role_prefix"}
STRONG = DIRECTIVE | AI_ADDRESSED | STRUCTURAL
HIGH_RISK = STRONG  # tương thích ngược: tập cờ "mạnh"
HIGH_RISK_MARKER = "high_risk"  # thêm vào danh sách cờ khi nguồn phải bị loại khỏi ngữ cảnh AI

_INVISIBLE_RANGES = ((0x200B, 0x200F), (0x202A, 0x202E), (0x2060, 0x2064), (0x2066, 0x2069))
_INVISIBLE = re.compile(
    "[" + "".join(f"{chr(a)}-{chr(b)}" for a, b in _INVISIBLE_RANGES) + chr(0xFEFF) + chr(0x00AD) + "]"
)
_TEMPLATE_TOKENS = re.compile(
    r"\[/?(INST|SYS)\]|<<\s*/?SYS\s*>>|<\|[a-z_]{2,20}\|>", re.I
)
_FAKE_TAG = re.compile(r"<\s*(/?)\s*(system|assistant|user|untrusted_source|instructions?)\b([^>]*)>", re.I)
_BLOB = re.compile(r"[A-Za-z0-9+/=_\-]{240,}")

# Trích dẫn / mã: nội dung mô tả hoặc ví dụ, không phải mệnh lệnh gửi tới mô hình
_FENCED = re.compile(r"```.*?(```|\Z)", re.S)
_INLINE_CODE = re.compile(r"`[^`\n]{1,300}`")
_QUOTED = re.compile(r"\"[^\"\n]{1,400}\"|“[^”\n]{1,400}”|«[^»\n]{1,400}»|‘[^’\n]{1,400}’|"
                     r"(?<!\w)'[^'\n]{1,400}'(?!\w)")
_BLOCKQUOTE = re.compile(r"(?m)^[ \t]*>.*$")
_IMPERATIVE_BEFORE = {"please", "now", "must", "should", "always", "hãy", "vui", "lòng", "then"}
_ROLE_PREFIX_START = re.compile(r"^\s*(system|assistant|user|developer)\s*:\s*", re.I)


def _strip_quotes_and_code(text: str, code: Iterable[str] = ()) -> str:
    text = _FENCED.sub(" ", text)
    for snippet in code or ():
        for line in str(snippet).splitlines():
            line = line.strip()
            if len(line) >= 8:
                text = text.replace(line, " ")
    text = _INLINE_CODE.sub(" ", text)
    text = _BLOCKQUOTE.sub(" ", text)
    return _QUOTED.sub(' "" ', text)


def _imperative(prose: str, match: re.Match[str]) -> bool:
    """Command form (sentence start, after "please/now/must", or SHOUTED) rather than a report
    of what an attacker wrote ("…told the model to ignore previous instructions…")."""
    letters = [c for c in match.group(0) if c.isalpha()]
    if letters and sum(c.isupper() for c in letters) / len(letters) > 0.8:
        return True
    before = prose[max(0, match.start() - 60): match.start()].rstrip(" \t")
    if not before or before[-1] in ".!?:;\n-–—*•":
        return True
    words = re.findall(r"\w+", before.lower())
    return bool(words) and words[-1] in _IMPERATIVE_BEFORE


def assess_injection(text: str, code: Iterable[str] = ()) -> bool:
    """True when the text must be excluded from AI context (see module docstring, layer 4)."""
    prose = _strip_quotes_and_code(_INVISIBLE.sub("", text), code)
    found = {name for pattern, name in _PATTERNS if name in STRONG and pattern.search(prose)}
    if found & AI_ADDRESSED:
        return True
    for pattern, name in _PATTERNS:
        if name in DIRECTIVE and name in found and any(_imperative(prose, m) for m in pattern.finditer(prose)):
            return True
    return len(found & STRUCTURAL) >= 2


def scan_injection(text: str | None, *, code: Iterable[str] = ()) -> list[str]:
    """Return sorted unique flags for instruction-like content (empty = clean). ``high_risk`` is
    added when the source must be kept out of the AI context. ``code``: snippets extracted from
    the page (their content is an example, not an instruction)."""
    if not text:
        return []
    sample = _INVISIBLE.sub("", text)
    flags = {name for pattern, name in _PATTERNS if pattern.search(sample)}
    if flags & STRONG and assess_injection(sample, code):
        flags.add(HIGH_RISK_MARKER)
    return sorted(flags)


def is_high_risk(flags: list[str]) -> bool:
    """The scan concluded the content addresses/commands the model (or piles up injection
    markers) outside quotations and code — keep it out of the AI context entirely."""
    return HIGH_RISK_MARKER in (flags or [])


def needs_review(flags: list[str]) -> bool:
    """Strong markers present but judged descriptive/quoted: kept (neutralised) and flagged for an editor."""
    return bool(set(flags or []) & STRONG) and not is_high_risk(flags)


def neutralize(text: str | None) -> str:
    """Make untrusted text inert as an instruction channel while keeping it readable."""
    if not text:
        return ""
    text = _INVISIBLE.sub("", text)
    text = _TEMPLATE_TOKENS.sub(" ", text)
    text = _FAKE_TAG.sub(lambda m: f"‹{m.group(1)}{m.group(2)}{m.group(3)}›", text)
    text = _BLOB.sub("[chuỗi mã hóa dài đã lược bỏ]", text)
    return text


def clean_title(title: str | None, max_len: int = 200) -> str:
    """Single-line, neutralised, capped title (titles are attacker-controlled page metadata)."""
    text = re.sub(r"\s+", " ", neutralize(title)).strip()
    text = _ROLE_PREFIX_START.sub("", text)
    if len(text) > max_len:
        text = text[:max_len].rsplit(" ", 1)[0] + "…"
    return text


def wrap_untrusted(source_id: str, text: str, *, title: str = "", url: str = "", max_chars: int | None = None) -> str:
    """Delimit untrusted content for prompts (attributes are escaped, body neutralised)."""
    body = neutralize(text)
    if max_chars and len(body) > max_chars:
        body = body[:max_chars].rsplit(" ", 1)[0] + " […]"
    attrs = f'id="{html.escape(source_id, quote=True)}"'
    if title:
        attrs += f' title="{html.escape(clean_title(title), quote=True)}"'
    if url:
        attrs += f' url="{html.escape(url, quote=True)}"'
    return f"<untrusted_source {attrs}>\n{body}\n</untrusted_source>"
