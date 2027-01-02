"""Citation integrity: unknown source IDs, fabricated URLs, unsupported statistics and attributions.

``unsupported_attributions`` catches the classic fabricated-evidence pattern that has no digits for the number
check to find: "Theo khảo sát của Gartner…", "Một nghiên cứu của Đại học Stanford chỉ ra…". The named
organisation must appear somewhere in the research evidence (fact statements, source text, titles,
publishers, domains); otherwise the attribution is reported. Research-type attributions (survey, study,
report, statistics…) are blocking in the Quality Gate; a plain "theo X" is advisory.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from src.core.models import ResearchDossier
from src.utils.text import FENCE_ANY, INLINE_CODE, collapse_ws, extract_numbers, nfc, normalize_for_match
from src.validation.copyright import anchor_sequence

CITE = re.compile(r"\[(S\d+)\]")
INTERNAL = re.compile(r"\[([^\]]+)\]\((L\d+)\)")
URL = re.compile(r"https?://[^\s<>\"'\])`]+", re.I)
MD_LINK = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
_FENCED = FENCE_ANY  # mọi khối code rào, kể cả trong danh sách/blockquote
_SIGNIFICANT = re.compile(
    r"(?<![\w.,])(\d{1,3}(?:[.,]\d{3})+|\d+[.,]\d+|\d{3,})(?![\w])"
    r"|(?<![\w.,])\d+(?:[.,]\d+)?\s?(%|phần trăm|percent|USD|\$|đô la|đồng|VND|tỷ|triệu|nghìn|ngàn|"
    r"million|billion|trillion|lần|x\b|GB|TB|MB|KB|ms|giây|fps|Mbps|GHz|token|lượt)",
    re.I,
)
_YEAR = re.compile(r"^(19[89]\d|20[0-3]\d)$")
EXAMPLE_DOMAINS = ("example.com", "example.org", "example.net", "localhost", "127.0.0.1", "your-domain",
                   "yourdomain", "ten-mien-cua-ban", "websitecuaban", "blogcuaban")
# "khảo sát/nghiên cứu/báo cáo … của|từ|do <Tên riêng>" và "theo <Tên riêng>".
_RESEARCH_ATTRIBUTION = re.compile(
    r"(?<!\w)(?:khảo sát|cuộc khảo sát|nghiên cứu|báo cáo|thống kê|số liệu|dữ liệu|phân tích|dự báo|ước tính|"
    r"thử nghiệm|chỉ số)(?:\s+(?:mới|mới nhất|gần đây|năm\s+\d{4}|thường niên|toàn cầu))*\s+(?:của|từ|do)\s+"
    r"(?P<rest>.{2,80})", re.I)
_PLAIN_ATTRIBUTION = re.compile(r"(?:^|(?<=[.!?]\s)|(?<=,\s)|(?<=\n))(?:theo|dẫn theo|dựa theo)\s+(?P<rest>.{2,80})",
                                re.I)
_NAME_TOKEN = re.compile(r"[\w][\w.&+'-]*")
_NAME_GLUE = frozenset({"of", "for", "and", "&", "và", "de"})
# Chữ thường nằm giữa hai chữ hoa trong tên tổ chức tiếng Việt: "Đại học Stanford", "Công ty Acme".
_NAME_BRIDGE = _NAME_GLUE | {"học", "ty", "đoàn", "hội", "tâm", "chức", "nghệ", "tin", "viện"}
_GENERIC_NAME_WORDS = frozenset(
    token for phrase in ("Đại học", "Viện", "Trường", "Công ty", "Tập đoàn", "Hãng", "Nhóm", "Hiệp hội", "Bộ",
                         "Trung tâm", "Tổ chức", "University", "Institute", "Inc", "Ltd", "Corp", "Group", "Team")
    for token in normalize_for_match(phrase).split())
_SELF_NAMES = frozenset({"ahi", "minh", "chung toi"})


@dataclass
class CitationReport:
    citations_used: list[str] = field(default_factory=list)
    unknown_ids: list[str] = field(default_factory=list)
    unverified_ids: list[str] = field(default_factory=list)
    fabricated_urls: list[str] = field(default_factory=list)
    invalid_internal_links: list[str] = field(default_factory=list)
    unsupported_numbers: list[str] = field(default_factory=list)
    uncited_numeric_paragraphs: list[str] = field(default_factory=list)
    # URL/endpoint nằm trong inline code: là nội dung kỹ thuật, không phải trích dẫn -> chỉ ghi để rà soát.
    code_urls: list[str] = field(default_factory=list)
    paragraphs: int = 0
    cited_paragraphs: int = 0
    # Viện dẫn tổ chức/nghiên cứu KHÔNG xuất hiện trong bất kỳ nguồn nào ("khảo sát của Gartner…").
    unsupported_attributions: list[str] = field(default_factory=list)  # loại nghiên cứu/khảo sát -> bắt buộc sửa
    unverified_attributions: list[str] = field(default_factory=list)  # "theo X" -> khuyến nghị
    # Lời trích dẫn ("…", X cho biết) không truy được về nguồn -> bắt buộc sửa; trích dịch từ nguồn ngoại ngữ
    # (không đối chiếu nguyên văn được) -> chủ website kiểm tra.
    unsupported_quotes: list[str] = field(default_factory=list)
    unverifiable_quotes: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not (self.unknown_ids or self.fabricated_urls or self.invalid_internal_links)


def strip_code(markdown: str) -> str:
    return _FENCED.sub(" ", markdown)


def evidence_corpus(dossier: ResearchDossier) -> str:
    """Normalised text of everything the article may legitimately attribute to (space-padded)."""
    parts = [fact.statement for fact in dossier.verified_facts]
    for src in dossier.sources:
        parts.extend([src.text or "", src.excerpt or "", src.title or "", src.publisher or "", src.domain or "",
                      src.author or ""])
    parts.extend([dossier.main_event, dossier.background, *dossier.consensus_views, *dossier.opposing_views])
    return f" {normalize_for_match(' '.join(parts))} "


def _leading_name(rest: str) -> str:
    """Capitalised name at the start of ``rest``: "Gartner, 73%…" -> "Gartner";
    "Đại học Stanford cũng…" -> "Đại học Stanford" (a lowercase word between two capitalised ones is kept)."""
    tokens = list(_NAME_TOKEN.finditer(rest))
    parts: list[str] = []
    for index, match in enumerate(tokens):
        if index and rest[tokens[index - 1].end():match.start()].strip():
            break  # dấu câu ngắt tên
        token = match.group(0)
        capital = token[:1].isupper() or any(ch.isupper() for ch in token[1:]) \
            or (token[:1].isdigit() and bool(parts))
        nxt = tokens[index + 1].group(0) if index + 1 < len(tokens) else ""
        bridge = bool(parts) and token.lower() in _NAME_BRIDGE and nxt[:1].isupper()
        if capital or bridge:
            parts.append(token)
            continue
        break
    while parts and not (parts[-1][:1].isupper() or parts[-1][:1].isdigit()):
        parts.pop()
    return " ".join(parts).strip(".'")


def _entity_known(name: str, corpus: str) -> bool:
    norm = normalize_for_match(name)
    if not norm or norm in _SELF_NAMES:
        return True
    if f" {norm} " in corpus:
        return True
    distinctive = [t for t in norm.split() if t not in _GENERIC_NAME_WORDS and len(t) >= 2]
    return bool(distinctive) and all(f" {t} " in corpus for t in distinctive)


def find_unsupported_attributions(prose: str, corpus: str) -> tuple[list[str], list[str]]:
    """(research-type, plain "theo X") attributions whose organisation is absent from the evidence corpus."""
    research: list[str] = []
    plain: list[str] = []
    for paragraph in re.split(r"\n\s*\n", prose):
        text = re.sub(r"\s+([.,;:])", r"\1", collapse_ws(CITE.sub("", paragraph)))
        if not text or text.startswith("#"):
            continue
        for pattern, bucket in ((_RESEARCH_ATTRIBUTION, research), (_PLAIN_ATTRIBUTION, plain)):
            for match in pattern.finditer(text):
                name = _leading_name(match.group("rest"))
                if name and not _entity_known(name, corpus):
                    snippet = text[max(0, match.start() - 20): match.start("rest") + len(name) + 40].strip()
                    bucket.append(f"{name} — “{snippet}”")
    plain = [item for item in plain if item.split(" — ")[0] not in {r.split(" — ")[0] for r in research}]
    return list(dict.fromkeys(research)), list(dict.fromkeys(plain))


def evidence_numbers(dossier: ResearchDossier) -> set[str]:
    corpus = [fact.statement for fact in dossier.verified_facts]
    corpus.extend(s.text or s.excerpt or "" for s in dossier.sources)
    corpus.extend(s.title for s in dossier.sources)
    numbers: set[str] = set()
    for text in corpus:
        numbers |= extract_numbers(text or "")
    return numbers


def _bare(number: str) -> str:
    return number.rstrip("%")


def number_supported(number: str, evidence: set[str], evidence_bare: set[str] | None = None) -> bool:
    """A number is supported when it appears in the sources — "40%" also matches "40 percent"/"40" and
    "25 phần trăm" matches "25%" (percent sign normalised on both sides, bare-number fallback).

    Kept for callers that only have bare numbers; ``analyze_citations`` uses the unit-aware
    ``quantity_supported`` (a "72%" is NOT supported by "72 hours")."""
    if number in evidence:
        return True
    bare = evidence_bare if evidence_bare is not None else {_bare(n) for n in evidence}
    return _bare(number) in bare


# --------------------------------------------------------------------------- unit-aware quantities
# Lớp đơn vị đứng ngay sau con số (hoặc ký hiệu tiền tệ đứng trước). So khớp số liệu theo (số, lớp đơn vị):
# "72%" chỉ được hỗ trợ bởi "72%"/"72 percent", không phải "72 hours"; "10 triệu euro" khớp "€10 million".
_UNIT_CLASSES: list[tuple[re.Pattern[str], str]] = [(re.compile(r"^\s?-?(?:" + p + r")(?!\w)", re.I), c) for p, c in (
    (r"%|phần trăm|percent|per cent|pct", "%"),
    (r"nghìn tỷ|ngàn tỷ|nghìn tỉ|trillion", "e12"),
    (r"tỷ|tỉ|billion|bn", "e9"),
    (r"triệu|million|mn", "e6"),
    (r"nghìn|ngàn|thousand", "e3"),
    (r"mili ?giây|milliseconds?|ms", "t:ms"),
    (r"giây|seconds?|secs?", "t:s"),
    (r"phút|minutes?|mins?", "t:min"),
    (r"giờ|tiếng|hours?|hrs?", "t:h"),
    (r"ngày|days?", "t:d"),
    (r"tuần|weeks?", "t:w"),
    (r"tháng|months?", "t:mo"),
    (r"năm|years?", "t:y"),
    (r"lần|times|x", "x"),
    (r"kb|kilobytes?", "kb"),
    (r"mb|megabytes?", "mb"),
    (r"gb|gigabytes?", "gb"),
    (r"tb|terabytes?", "tb"),
    (r"usd|đô la|đô|dollars?|euros?|eur|đồng|vnd|vnđ|yên|yen|bảng anh|gbp", "money"),
    (r"tokens?", "token"),
    (r"fps", "fps"),
    (r"mbps", "mbps"),
    (r"ghz", "ghz"),
)]
_CURRENCY_BEFORE = re.compile(r"[$€£¥₫]\s?$")
_ANY_NUMBER = re.compile(r"(?<![\w.,])(\d{1,3}(?:[.,]\d{3})+(?!\d)|\d+(?:[.,]\d+)?)(?!\d)")


def _norm_number(raw: str) -> str:
    if re.fullmatch(r"\d{1,3}(?:[.,]\d{3})+", raw):
        return re.sub(r"[.,]", "", raw)
    return raw.replace(",", ".")


def _unit_after(text: str, match: re.Match[str]) -> str:
    after = text[match.end(): match.end() + 24]
    unit = next((cls for pattern, cls in _UNIT_CLASSES if pattern.match(after)), "")
    if not unit and _CURRENCY_BEFORE.search(text[max(0, match.start() - 2): match.start()]):
        unit = "money"
    return unit


def quantities(text: str) -> list[tuple[str, str]]:
    """[(number, unit_class)] for every number in ``text`` ("" class = no recognised unit)."""
    return [(_norm_number(m.group(1)), _unit_after(text or "", m)) for m in _ANY_NUMBER.finditer(text or "")]


def evidence_quantities(dossier: ResearchDossier) -> tuple[set[tuple[str, str]], set[str]]:
    corpus = [fact.statement for fact in dossier.verified_facts]
    corpus.extend(s.text or s.excerpt or "" for s in dossier.sources)
    corpus.extend(s.title for s in dossier.sources)
    pairs: set[tuple[str, str]] = set()
    for text in corpus:
        pairs.update(quantities(nfc(text or "")))
    return pairs, {number for number, _ in pairs}


def quantity_supported(number: str, unit: str, pairs: set[tuple[str, str]], bare: set[str]) -> bool:
    if not unit:
        return number in bare  # số không kèm đơn vị: chỉ cần con số có trong nguồn
    return (number, unit) in pairs


def _significant_quantities(paragraph: str) -> list[tuple[str, str, str]]:
    """Statistics worth verifying: >= 3 digits, decimals, or a number with a statistical unit (not years)."""
    # Số nằm trong URL (cổng, đường dẫn) hoặc inline code (phiên bản, cổng, tham số) không phải số liệu.
    text = URL.sub(" ", INLINE_CODE.sub(" ", paragraph))
    significant_spans = [m.span() for m in _SIGNIFICANT.finditer(text)]
    out = []
    for match in _ANY_NUMBER.finditer(text):
        if not any(start <= match.start() < end for start, end in significant_spans):
            continue
        number, unit = _norm_number(match.group(1)), _unit_after(text, match)
        if _YEAR.match(number) and unit in ("", "t:y"):
            continue
        label = number + ("%" if unit == "%" else f" [{unit}]" if unit else "")
        out.append((number, unit, label))
    return out


def _significant_numbers(paragraph: str) -> set[str]:
    return {label for _, _, label in _significant_quantities(paragraph)}


# --------------------------------------------------------------------------- quotations
_QUOTE = re.compile(r"[“\"]([^”\"\n]{12,400})[”\"]")
_SPEECH = re.compile(r"(?<!\w)(?:cho biết|nói|(?<!bài )viết|chia sẻ|khẳng định|nhận định|tuyên bố|giải thích|cảnh báo|"
                     r"thừa nhận|nhấn mạnh|bày tỏ|trả lời|phát biểu|said|says|wrote|told)(?!\w)", re.I)
_VI_CHARS = re.compile(r"[ăâđêôơưàáạảãầấậẩẫằắặẳẵèéẹẻẽềếệểễìíịỉĩòóọỏõồốộổỗờớợởỡùúụủũừứựửữỳýỵỷỹ]", re.I)


_HONORIFICS = frozenset({"Ông", "Bà", "Anh", "Chị", "Theo", "Trong", "Khi", "Với", "Còn", "Nhưng", "Và"})


def _speaker(window: str) -> str:
    """First name in the clause that links a quote to its speech verb (", Maria Lopez, trưởng nhóm…, ")."""
    tokens = list(_NAME_TOKEN.finditer(window))
    index = 0
    while index < len(tokens):
        token = tokens[index].group(0)
        if token[:1].isupper() and token not in _HONORIFICS:
            parts, nxt = [token], index + 1
            while nxt < len(tokens) and tokens[nxt].group(0)[:1].isupper() \
                    and not window[tokens[nxt - 1].end():tokens[nxt].start()].strip():
                parts.append(tokens[nxt].group(0))
                nxt += 1
            return " ".join(parts)
        index += 1
    return ""


def _attribution_clause(text: str, match: re.Match[str]) -> str | None:
    """Text between the quote and its speech verb, or None when the quote is not attributed speech."""
    after = re.split(r"[“\"]", text[match.end(): match.end() + 140])[0]
    verb = _SPEECH.search(after)
    if verb and not re.search(r"[.!?]\s", after[:verb.start()]):
        return after[:verb.start()]
    before = re.split(r"[”\"]", text[max(0, match.start() - 140): match.start()])[-1]
    before = re.split(r"[.!?]\s", before)[-1]
    verbs = list(_SPEECH.finditer(before))
    if verbs and not before[verbs[-1].end():].strip(" :,—-"):
        return before[:verbs[-1].start()]
    return None


def find_unsupported_quotes(prose: str, dossier: ResearchDossier, corpus: str) -> tuple[list[str], list[str]]:
    """Attributed quotations ("…", X cho biết) must be traceable to the sources.

    Returns (unsupported, unverifiable): unsupported = the quoted person/organisation appears in no source,
    or names/numbers inside the quote are absent from the evidence; unverifiable = a quote translated from a
    foreign-language source (cannot be matched word for word — listed for the owner's manual check)."""
    vi_sources = [normalize_for_match(s.text or s.excerpt or "") for s in dossier.sources
                  if _VI_CHARS.search(s.text or s.excerpt or "")]
    unsupported: list[str] = []
    unverifiable: list[str] = []
    for paragraph in re.split(r"\n\s*\n", prose):
        text = collapse_ws(CITE.sub("", paragraph))
        for match in _QUOTE.finditer(text):
            quote = match.group(1).strip()
            if len(quote.split()) < 6:
                continue  # thuật ngữ, cụm từ ngắn trong ngoặc kép
            clause = _attribution_clause(text, match)
            if clause is None:
                continue  # không phải lời trích của ai (tên tài liệu, nhấn mạnh)
            who = _speaker(clause)
            label = f"“{quote[:70]}”" + (f" — {who}" if who else "")
            if who and not _entity_known(who, corpus):
                unsupported.append(label + " (người/tổ chức không có trong nguồn)")
                continue
            norm = normalize_for_match(quote)
            grams = {tuple(norm.split()[i:i + 3]) for i in range(max(0, len(norm.split()) - 2))}
            if vi_sources and grams and any(
                    sum(" ".join(g) in src for g in grams) / len(grams) >= 0.5 for src in vi_sources):
                continue  # trích nguyên văn từ nguồn tiếng Việt
            names = [a for a in anchor_sequence(quote) if not a[:1].isdigit()]
            missing = [a for a in names if f" {normalize_for_match(a)} " not in corpus]
            if missing:
                unsupported.append(label + f" (chi tiết không có trong nguồn: {', '.join(missing[:3])})")
            elif not who:
                unsupported.append(label + " (không rõ ai nói)")
            else:
                unverifiable.append(label)
    return list(dict.fromkeys(unsupported)), list(dict.fromkeys(unverifiable))


def analyze_citations(
    markdown_body: str,
    dossier: ResearchDossier,
    *,
    allowed_internal_ids: set[str] | None = None,
    allowed_urls: set[str] | None = None,
) -> CitationReport:
    report = CitationReport()
    with_code = strip_code(nfc(markdown_body))
    report.code_urls = sorted({u.rstrip(".,;:!?") for span in INLINE_CODE.finditer(with_code)
                               for u in URL.findall(span.group(0))})
    prose = INLINE_CODE.sub(" ", with_code)  # inline code là code, không phải trích dẫn/số liệu
    registry = dossier.source_by_id()
    used = sorted(set(CITE.findall(prose)), key=lambda s: int(s[1:]))
    report.citations_used = used
    report.unknown_ids = [sid for sid in used if sid not in registry]
    report.unverified_ids = [sid for sid in used if sid in registry and not registry[sid].verified]
    allowed_internal_ids = allowed_internal_ids or set()
    report.invalid_internal_links = sorted({lid for _, lid in INTERNAL.findall(prose)
                                            if lid not in allowed_internal_ids})
    known_urls = {s.url for s in dossier.sources} | {s.canonical_url for s in dossier.sources} | (allowed_urls or set())
    fabricated = []
    for url in URL.findall(prose):
        url = url.rstrip(".,;:!?")
        if any(domain in url for domain in EXAMPLE_DOMAINS):
            continue
        if url not in known_urls and url.rstrip("/") not in {u.rstrip("/") for u in known_urls}:
            fabricated.append(url)
    for _, target in MD_LINK.findall(prose):
        if target.startswith(("http://", "https://")):
            continue
        if not re.fullmatch(r"L\d+|S\d+|#[\w-]+", target):
            fabricated.append(target)
    report.fabricated_urls = sorted(set(fabricated))

    pairs, bare_numbers = evidence_quantities(dossier)
    unsupported: set[str] = set()
    paragraphs = [collapse_ws(p) for p in re.split(r"\n\s*\n", prose)]
    # Số liệu đã được dẫn nguồn ở một đoạn khác: câu phân tích nhắc lại ("Mức tăng 4% này cho thấy…") không cần gắn
    # mã lần nữa — E2E 01/12/2026: tách câu dữ kiện/nhận định khiến 4 đoạn phân tích bị tính là "số liệu thiếu nguồn".
    cited_labels = {label for text in paragraphs if text and CITE.search(text)
                    for _, _, label in _significant_quantities(text)}
    for text in paragraphs:
        if not text or text.startswith("#"):
            continue
        report.paragraphs += 1
        has_cite = bool(CITE.search(text))
        report.cited_paragraphs += int(has_cite)
        found = _significant_quantities(text)
        if not found:
            continue
        unsupported |= {label for number, unit, label in found
                        if not quantity_supported(number, unit, pairs, bare_numbers)}
        if not has_cite and any(label not in cited_labels for _, _, label in found):
            report.uncited_numeric_paragraphs.append(text[:140])
    report.unsupported_numbers = sorted(unsupported)
    corpus = evidence_corpus(dossier)
    report.unsupported_attributions, report.unverified_attributions = find_unsupported_attributions(prose, corpus)
    report.unsupported_quotes, report.unverifiable_quotes = find_unsupported_quotes(prose, dossier, corpus)
    return report
