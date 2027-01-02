"""Multi-source research: gather 3-8 related, verifiable sources per topic.

Priority: original source, official documentation, product announcements, repositories,
release notes, research papers, independent analysis, sourced statistics. Every source
is actually fetched (robots.txt respected, paywalls never bypassed) and registered with
an ID (S1..Sn); only *verified* registry entries may be cited in the article. Search hits
(GitHub, Hacker News, web search) must be demonstrably about the topic (entity/term
overlap) and a repository only counts as official when its owner is a topic entity.
"""

from __future__ import annotations

import html as htmllib
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import feedparser
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src.core.config import AppConfig, SourceConfig
from src.core.models import CodeSnippet, CollectedItem, ResearchDossier, ResearchSource, TopicCluster
from src.extractors.article import clean_title as clean_page_title
from src.extractors.article import extract_article
from src.extractors.code import MAX_CHARS as CODE_MAX_CHARS
from src.extractors.code import extract_markdown_code
from src.extractors.license import normalize_license
from src.research.code_registry import build_code_registry, registry_summary
from src.research.evidence import (
    FULL_TEXT_MIN_WORDS,
    PLATFORM_DOMAINS,
    full_text_sources,
    independent_sources,
    is_full_text,
)
from src.research.sanitize import is_high_risk, needs_review, scan_injection
from src.research.search import (
    SearchHit,
    brave_search,
    github_file,
    github_readme,
    github_repo_license,
    github_repo_search,
    hn_discussion,
    hn_search,
    news_search,
    readme_links,
    searxng_search,
    wikipedia_summary,
)
from src.utils.http import HttpClient
from src.utils.log import get_logger
from src.utils.text import (
    count_words,
    is_vietnamese,
    nfc,
    normalize_for_match,
    sha256_hex,
    strip_accents,
    truncate_on_word,
)
from src.utils.timeutil import parse_iso, utcnow
from src.utils.urls import canonicalize_url, domain_matches, hostname, registrable_domain, url_key

log = get_logger(__name__)

_SKIP_EXT = re.compile(r"\.(png|jpe?g|gif|webp|svg|mp4|mp3|zip|gz|exe|dmg|pdf\?|ico|css|js)$", re.I)
_SKIP_PATH = re.compile(r"/(tag|tags|category|author|login|signup|subscribe|share|intent|search)(/|$)", re.I)
# Rút gọn liên kết / tài liệu riêng tư / video: không phải nguồn đọc được và không phải "nguồn gốc".
_SKIP_HOSTS = {
    "t.co", "bit.ly", "goo.gl", "ow.ly", "buff.ly", "tinyurl.com", "lnkd.in", "dlvr.it", "ift.tt", "trib.al",
    "fb.me", "is.gd", "rebrand.ly", "shorturl.at", "cutt.ly", "g.co", "amzn.to", "apple.co", "spoti.fi",
    "forms.gle", "youtu.be", "docs.google.com", "drive.google.com",
}
_SKIP_DOMAINS = {"youtube.com"}
_GITHUB_REPO = re.compile(r"^https?://(?:www\.)?github\.com/([^/#?]+)/([^/#?]+)/?$", re.I)
# Tệp trong repo (liên kết tương đối của README được chuẩn hóa thành /blob/HEAD/<path>)
_GITHUB_BLOB = re.compile(r"^https?://(?:www\.)?github\.com/([^/#?]+)/([^/#?]+)/blob/([^/#?]+)/([^#?]+)$", re.I)
_REPO_DOC_EXT = {"md": "markdown", "markdown": "markdown", "mdx": "markdown", "mdc": "markdown", "rst": "markdown",
                 "txt": "markdown", "prompt": "markdown"}
_REPO_CODE_EXT = {"py": "python", "js": "javascript", "mjs": "javascript", "cjs": "javascript", "ts": "typescript",
                  "tsx": "tsx", "jsx": "jsx", "css": "css", "scss": "scss", "html": "html", "sh": "bash",
                  "sql": "sql", "go": "go", "rs": "rust", "java": "java", "kt": "kotlin", "rb": "ruby", "php": "php",
                  "yaml": "yaml", "yml": "yaml", "json": "json", "toml": "toml", "xml": "xml"}
_STRUCTURE_LANGS = frozenset({"yaml", "json", "toml", "xml"})
# Tệp "thủ tục" của repo: không mang nội dung kỹ thuật của chủ đề
_REPO_BOILERPLATE = re.compile(r"(?:^|/)(?:code_of_conduct|contributing|security|support|funding|governance|"
                               r"maintainers|authors|credits|acknowledge?ments|thanks|notice|third[-_]party[-_]notices|"
                               r"codeowners|pull_request_template|issue_template|"
                               r"readme\.[a-z]{2}(?:[-_][a-z]{2,4})?)(?:\.[a-z]+)?$|(?:^|/)\.github/|"
                               r"(?:^|/)package(?:-lock)?\.json$|(?:^|/)(?:yarn|pnpm-lock)\.", re.I)
MAX_REPO_FILES = 4  # tệp tài liệu/mã của chính repo được đọc thêm mỗi chủ đề (giới hạn GitHub API)
MAX_THIRD_PARTY_REPOS = 2  # repo bên thứ ba được dẫn tới, mỗi nguồn (tham khảo, không phải nguồn chính thức)
SAME_PUBLISHER_MAX = 4  # nguồn tối đa của cùng nhà xuất bản (chừa chỗ cho nguồn độc lập)
README_GENERIC_LINKS = 6  # liên kết ngoài "không xếp loại" (đặc tả, tài liệu dự án liên quan) từ README
_GITHUB_RESERVED = {
    "features", "topics", "orgs", "sponsors", "marketplace", "collections", "about", "pricing", "enterprise",
    "apps", "settings", "login", "explore", "trending", "events", "readme", "customer-stories", "security",
    "site", "team", "solutions", "resources", "search", "notifications", "new", "join", "contact", "home",
}
_TYPE_RULES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^https?://(www\.)?github\.com/[^/]+/[^/]+/(releases|blob/[^/]+/CHANGELOG)", re.I), "release_notes"),
    (re.compile(r"/(releases?|changelog|release-notes|whats-new)(/|$|\.)", re.I), "release_notes"),
    (re.compile(r"^https?://(www\.)?(arxiv\.org|doi\.org|openreview\.net|aclanthology\.org|"
                r"papers\.nips\.cc|proceedings\.)", re.I), "research_paper"),
    # Văn bản pháp lý / cơ quan nhà nước / tổ chức quốc tế = nguồn chính thức
    (re.compile(r"^https?://([\w-]+\.)*(europa\.eu|gov|gov\.[a-z]{2}|gouv\.fr|gob\.[a-z]{2}|go\.[a-z]{2}|"
                r"who\.int|un\.org|oecd\.org|w3\.org|whatwg\.org|ietf\.org|rfc-editor\.org)(/|$)", re.I),
     "official_docs"),
    # Tên miền tài liệu kỹ thuật rõ ràng
    (re.compile(r"^https?://(docs?|developers?|devdocs)\.", re.I), "official_docs"),
    (re.compile(r"wikipedia\.org", re.I), "reference"),
    (re.compile(r"(news\.ycombinator\.com|reddit\.com|dev\.to|medium\.com|stackoverflow\.com)", re.I),
     "community"),
]
# Dấu hiệu tài liệu "yếu" (learn./platform./api. hay đường dẫn /docs/, /reference/, /guide/...): chỉ là tài liệu
# chính thức khi tên miền thuộc chính thực thể của chủ đề (trang báo cũng có mục /guides/, /reference/).
_WEAK_DOCS = re.compile(r"^https?://(learn|platform|api|support|help)\.|"
                        r"/(docs?|documentation|reference|guides?|api)(/|$|[?#])", re.I)
_STAT_DOMAINS = {"statista.com", "ourworldindata.org", "gso.gov.vn", "worldbank.org", "imf.org"}
# Trang tài liệu/tham khảo kỹ thuật uy tín (không thuộc thực thể chủ đề): bài gốc dẫn tới chúng để lấy ví dụ
# code/prompt -> được nhận làm nguồn "reference" để mẫu mã thực sự được tải về (MDN/docs.* đã là official_docs).
TECH_REFERENCE_HOSTS = frozenset({
    "web.dev", "developer.chrome.com", "learn.microsoft.com", "nodejs.org", "react.dev", "vuejs.org", "angular.dev",
    "svelte.dev", "nextjs.org", "vite.dev", "typescriptlang.org", "kotlinlang.org", "go.dev", "doc.rust-lang.org",
    "peps.python.org", "flask.palletsprojects.com", "fastapi.tiangolo.com", "tailwindcss.com", "getbootstrap.com",
    "huggingface.co", "pytorch.org", "tensorflow.org", "caniuse.com", "css-tricks.com", "kubernetes.io",
    "git-scm.com", "deno.com", "bun.sh", "php.net", "ai.google.dev", "promptingguide.ai", "learnprompting.org",
    "platform.openai.com", "cookbook.openai.com", "smashingmagazine.com",
})


def is_tech_reference(url: str) -> bool:
    host = hostname(url).removeprefix("www.")
    return host in TECH_REFERENCE_HOSTS or registrable_domain(url) in TECH_REFERENCE_HOSTS
_STOP = {
    "with", "from", "that", "this", "have", "will", "into", "about", "after", "over", "your", "their", "what",
    "when", "more", "than", "they", "been", "were", "launches", "launched", "launch", "release", "released",
    "releases", "announces", "announced", "says", "update", "updates", "new", "just", "now", "today", "here",
    "using", "first", "best", "year", "week", "could", "would", "should", "make", "makes", "gets", "brings",
}


def _key(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", normalize_for_match(text))


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", normalize_for_match(text))


def _entity_keys(entities: list[str]) -> tuple[set[str], set[str]]:
    """(compact entity keys, distinctive entity words >= 4 chars)."""
    compact = {k for k in (_key(e) for e in entities[:5]) if len(k) >= 2}
    words = {w for e in entities[:5] for w in _words(e) if len(w) >= 4 and w not in _STOP}
    return compact, words


def _label_matches_entity(label: str, entities: list[str]) -> bool:
    """Whole-label match: 'openai' (openai.com) ~ entity "OpenAI"; never substring ('t' in 'openai')."""
    key = _key(label)
    if not key:
        return False
    compact, words = _entity_keys(entities)
    return key in compact or (len(key) >= 4 and key in words)


def _domain_is_entity(url: str, entities: list[str]) -> bool:
    return _label_matches_entity(registrable_domain(url).split(".")[0], entities)


def github_owner_is_entity(url: str, entities: list[str]) -> bool:
    match = _GITHUB_REPO.match(url)
    if not match:
        return False
    owner = match.group(1)
    return _label_matches_entity(owner, entities) or any(_label_matches_entity(part, entities)
                                                         for part in re.split(r"[-_.]", owner) if part)


def _skip_link(url: str) -> bool:
    host = hostname(url).removeprefix("www.")
    return host in _SKIP_HOSTS or registrable_domain(url) in _SKIP_DOMAINS or bool(_NON_CONTENT.search(url))


def _same_site(source_domain: str | None, url: str) -> bool:
    """The collector's own site published this URL (not an aggregator pointing elsewhere)."""
    if not source_domain:
        return False
    host = source_domain.split("://", 1)[-1].split("/", 1)[0]
    return registrable_domain(f"https://{host}") == registrable_domain(url)


def _clean_text_title(title: str | None) -> str:
    """Titles from feeds/pages can carry HTML entities, sometimes double-escaped ("didn&amp;#8217;t")."""
    return clean_page_title(title) or ""


# Trang không phải nội dung (mua hàng, tài khoản, pháp lý/giấy phép, tùy chọn, tuyển dụng...): không bao giờ là
# "nguồn gốc" của một sự kiện dù nằm trên tên miền của thực thể (apple.com/shop/buy-iphone, google.com/preferences).
_NON_CONTENT = re.compile(
    r"^https?://(?:[\w-]+\.)*(?:giay-?phep|license|licence|account|accounts|login|signin|shop|store|checkout|cart|"
    r"careers|jobs|support-legal|legal)\.[\w.-]+(?:/|$)"
    r"|/(?:shop|buy|buy-[\w-]+|checkout|cart|basket|bag|order|orders|subscribe|subscription|"
    r"newsletter|signin|sign-in|signup|sign-up|login|logout|register|account|accounts|profile|profiles|user|users|"
    r"members?|preferences|settings|privacy|privacy-policy|cookies?|cookie-policy|terms|terms-of-service|tos|legal|"
    r"license|licence|licensing|copyright|imprint|impressum|disclaimer|careers?|jobs|contact|contact-us|about-us|"
    r"advertis\w*|sitemap|donate|giay-?phep|gioi-thieu|lien-he|quang-cao|dieu-khoan[\w-]*|chinh-sach[\w-]*)"
    r"(?:/|$|[?#.])",
    re.I,
)
# Đường dẫn trông như một bài viết (slug nhiều từ, có số/ngày, id) — điều kiện để nhận "báo uy tín" làm nguồn
_ARTICLE_PATH = re.compile(r"(?:[a-z0-9]+[-_]){2,}[a-z0-9]+|/\d{4}/\d{1,2}/|/\d{5,}|\.s?html?$"
                           r"|/(?=[a-z0-9]*\d[a-z0-9]*\d)(?=[a-z0-9]*[a-z])[a-z0-9]{8,}/?$", re.I)
NEWS_WINDOW_DAYS = 60  # nguồn kiểu tin tức/thông cáo cũ hơn sự kiện quá mức này không phải nguồn của sự kiện
_DOC_TYPES = frozenset({"official_docs", "reference", "repository", "release_notes", "research_paper", "statistics"})
_DATED_TYPES = frozenset({"news", "analysis", "community"})
# Trang "original" dạng thông cáo/bài blog (có tính thời sự) — khác tài liệu/codelab/trang sản phẩm (không lỗi thời)
_PRESS_LIKE = re.compile(r"^https?://(?:[\w-]+\.)*(?:[\w-]*news|newsroom|press|blogs?|investors?|ir)\.[\w.-]+(?:/|$)"
                         r"|/(?:news|newsroom|press|press-releases?|pressroom|blogs?|announcements?|stories|"
                         r"media-center|updates)(?:/|$)", re.I)


def looks_like_article(url: str) -> bool:
    """Path of an article (multi-word slug, dated path, numeric id) rather than a section/settings page."""
    return bool(_ARTICLE_PATH.search(urlsplit(url).path))


# Ghi nguồn bằng chữ trong bài tổng hợp/dịch ("Theo MacRumors", "Nguồn: TechCrunch", "Via The Verge") -> tìm bài gốc
KNOWN_PUBLISHERS = {
    "techcrunch": "techcrunch.com", "theverge": "theverge.com", "verge": "theverge.com", "engadget": "engadget.com",
    "wired": "wired.com", "arstechnica": "arstechnica.com", "reuters": "reuters.com", "bloomberg": "bloomberg.com",
    "cnbc": "cnbc.com", "zdnet": "zdnet.com", "theregister": "theregister.com", "register": "theregister.com",
    "macrumors": "macrumors.com", "appleinsider": "appleinsider.com", "9to5mac": "9to5mac.com",
    "9to5google": "9to5google.com", "bleepingcomputer": "bleepingcomputer.com",
    "androidauthority": "androidauthority.com", "androidpolice": "androidpolice.com",
    "androidcentral": "androidcentral.com", "tomshardware": "tomshardware.com", "tomsguide": "tomsguide.com",
    "phonearena": "phonearena.com", "gsmarena": "gsmarena.com", "xda": "xda-developers.com",
    "xdadevelopers": "xda-developers.com", "neowin": "neowin.net", "windowscentral": "windowscentral.com",
    "windowslatest": "windowslatest.com", "venturebeat": "venturebeat.com", "theinformation": "theinformation.com",
    "gizmodo": "gizmodo.com", "mashable": "mashable.com", "cnet": "cnet.com", "pcmag": "pcmag.com",
    "pcworld": "pcworld.com", "digitaltrends": "digitaltrends.com", "wccftech": "wccftech.com",
    "notebookcheck": "notebookcheck.net", "sammobile": "sammobile.com", "businessinsider": "businessinsider.com",
    "forbes": "forbes.com", "nikkeiasia": "asia.nikkei.com", "nikkei": "asia.nikkei.com", "scmp": "scmp.com",
    "southchinamorningpost": "scmp.com", "wsj": "wsj.com", "wallstreetjournal": "wsj.com", "ft": "ft.com",
    "financialtimes": "ft.com", "nytimes": "nytimes.com", "newyorktimes": "nytimes.com",
    "theguardian": "theguardian.com", "guardian": "theguardian.com", "bbc": "bbc.com", "apnews": "apnews.com",
    "associatedpress": "apnews.com", "techradar": "techradar.com", "gizmochina": "gizmochina.com",
    "androidheadlines": "androidheadlines.com", "thenextweb": "thenextweb.com", "tnw": "thenextweb.com",
    "semafor": "semafor.com", "axios": "axios.com", "404media": "404media.co",
    "mittechnologyreview": "technologyreview.com", "technologyreview": "technologyreview.com",
    "fortune": "fortune.com", "electrek": "electrek.co", "futurism": "futurism.com", "techspot": "techspot.com",
    "phoronix": "phoronix.com", "thehackernews": "thehackernews.com", "securityweek": "securityweek.com",
    "darkreading": "darkreading.com", "therecord": "therecord.media", "helpnetsecurity": "helpnetsecurity.com",
    "siliconangle": "siliconangle.com", "macworld": "macworld.com", "theinformationcom": "theinformation.com",
}
# Feed RSS/Atom công khai của một số báo công nghệ (đã biết); tên miền khác thử "/feed/" (WordPress) một lần.
PUBLISHER_FEEDS = {
    "techcrunch.com": "https://techcrunch.com/feed/", "theverge.com": "https://www.theverge.com/rss/index.xml",
    "engadget.com": "https://www.engadget.com/rss.xml", "arstechnica.com": "https://arstechnica.com/feed/",
    "macrumors.com": "https://feeds.macrumors.com/MacRumors-All", "bleepingcomputer.com":
        "https://www.bleepingcomputer.com/feed/", "9to5mac.com": "https://9to5mac.com/feed/",
    "9to5google.com": "https://9to5google.com/feed/", "theregister.com": "https://www.theregister.com/headlines.atom",
    "wired.com": "https://www.wired.com/feed/rss", "venturebeat.com": "https://venturebeat.com/feed/",
    "androidauthority.com": "https://www.androidauthority.com/feed/", "tomshardware.com":
        "https://www.tomshardware.com/feeds/all", "xda-developers.com": "https://www.xda-developers.com/feed/",
}
_ATTRIBUTION = re.compile(
    r"(?:^|[\n.!?(]\s*|\s[-–—]\s*)(?:theo|nguồn(?:\s+tin)?|nguồn\s+tham\s+khảo|tham\s+khảo|via|source|sources|"
    r"dịch\s+từ|lược\s+dịch\s+từ|biên\s+dịch\s+từ|tổng\s+hợp\s+từ)\s*[:：]?\s*"
    r"(?P<names>[A-Z0-9][\w.&'’+-]*(?:\s+[A-Z0-9][\w.&'’+-]*){0,3}"
    r"(?:\s*(?:/|,|và|and|&)\s*[A-Z0-9][\w.&'’+-]*(?:\s+[A-Z0-9][\w.&'’+-]*){0,3}){0,4})",
    re.I)


def attributed_publishers(text: str) -> list[str]:
    """Registrable domains of publishers credited in plain text ("Theo MacRumors/BleepingComputer")."""
    found: dict[str, None] = {}
    for match in _ATTRIBUTION.finditer(text or ""):
        for name in re.split(r"\s*(?:/|,|\bvà\b|\band\b|&)\s*", match.group("names")):
            key = re.sub(r"[^a-z0-9]", "", strip_accents(name).lower())
            domain = KNOWN_PUBLISHERS.get(key) or KNOWN_PUBLISHERS.get(key.removesuffix("com"))
            if not domain and re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|net|org|io|co)", name.lower()):
                domain = registrable_domain(f"https://{name.lower()}")
            if domain:
                found.setdefault(domain, None)
    return list(found)

# Báo/tạp chí uy tín được chấp nhận làm nguồn đối chiếu khi bài gốc dẫn tới (bổ sung cho domain trong sources.yaml)
REPUTABLE_NEWS = {
    "reuters.com", "apnews.com", "bbc.com", "bbc.co.uk", "nytimes.com", "theguardian.com", "bloomberg.com",
    "ft.com", "wsj.com", "washingtonpost.com", "economist.com", "politico.eu", "politico.com", "axios.com",
    "cnbc.com", "zdnet.com", "engadget.com", "theregister.com", "techcrunch.com", "theverge.com", "wired.com",
    "arstechnica.com", "technologyreview.com", "scientificamerican.com", "nature.com", "science.org",
    "newscientist.com", "spectrum.ieee.org", "404media.co", "theinformation.com", "semafor.com",
    "vnexpress.net", "tuoitre.vn", "thanhnien.vn", "dantri.com.vn", "vietnamnet.vn", "genk.vn", "tinhte.vn",
}


@dataclass
class _Candidate:
    url: str
    title: str
    via: str
    priority: float
    item: CollectedItem | None = None
    source_cfg: SourceConfig | None = None
    hint_type: str | None = None
    license: str | None = None
    preset_text: str | None = None
    preset_snippets: list | None = None  # mẫu code dựng sẵn (tệp mã của repo = một mẫu nguyên văn)


def classify_source_type(url: str, *, entities: list[str], via: str) -> str:
    for pattern, kind in _TYPE_RULES:
        if pattern.search(url):
            return kind
    repo = _GITHUB_REPO.match(url)
    if repo and repo.group(1).lower() not in _GITHUB_RESERVED:
        return "repository"
    blob = _GITHUB_BLOB.match(url)
    if blob and blob.group(1).lower() not in _GITHUB_RESERVED:
        # Tài liệu/mã trong repo không phải "tin": không bị loại vì "cũ hơn 60 ngày". Chỉ repo của chính thực thể
        # chủ đề mới là nguồn chính thức; repo bên thứ ba là tài liệu tham khảo.
        owner_repo = f"https://github.com/{blob.group(1)}/{blob.group(2)}"
        return "repository" if github_owner_is_entity(owner_repo, entities) else "reference"
    host = hostname(url).removeprefix("www.")
    if registrable_domain(url) in _STAT_DOMAINS or host.startswith(("data.", "stats.", "statistics.")):
        return "statistics"
    if _domain_is_entity(url, entities):
        return "official_docs" if _WEAK_DOCS.search(url) else "original"
    if is_tech_reference(url):
        return "reference"
    return "news" if via in ("cluster", "related_coverage") else "analysis"


class ResearchEngine:
    def __init__(self, config: AppConfig, http: HttpClient, pool: list[CollectedItem] | None = None):
        self.config = config
        self.settings = config.settings.research
        self.http = http
        self.pool = pool or []
        self.sources_by_id = {s.id: s for s in config.sources}
        self._last_outbound: list[str] = []
        self._dropped_code: dict[int, int] = {}  # id(nguồn) -> số mẫu code vượt giới hạn mỗi trang
        self._attributions: dict[str, list[str]] = {}  # item id -> tên miền báo được ghi "Theo …/Nguồn: …"
        self._declared: dict[str, list[str]] = {}  # item id -> "Link bài gốc" khai báo trong hộp nguồn của trang
        self._last_declared: list[str] = []
        self._last_credits: list[str] = []
        self._last_readme = False  # liên kết của lần tải gần nhất lấy từ README GitHub (tác giả repo tự chọn)
        self._readme_items: set[str] = set()  # item id có danh sách liên kết lấy từ README
        self.reputable = REPUTABLE_NEWS | {registrable_domain(s.domain) for s in config.sources
                                           if s.trust_score >= 0.75}

    # ------------------------------------------------------------------ discovery
    def _blocked(self, url: str) -> bool:
        return any(domain_matches(url, d) for d in self.settings.blocked_domains)

    def _preferred(self, url: str) -> bool:
        return any(domain_matches(url, d) for d in self.settings.preferred_source_domains)

    def _reputable(self, url: str) -> bool:
        return registrable_domain(url) in self.reputable

    def _query(self, cluster: TopicCluster) -> str:
        """Search query from named entities and brand/model tokens (English names: "OpenAI", "iPhone 17").

        Keywords of Vietnamese clusters are accent-stripped syllables ("gop dung nhan han") that match nothing
        on English search APIs — they are only used when the topic's titles are not Vietnamese."""
        titles = [i.title for i in cluster.items[:6]] + [cluster.title]
        vietnamese = sum(is_vietnamese(t) for t in titles) * 2 > len(titles)
        terms: dict[str, None] = {}
        for entity in cluster.entities[:4]:
            for word in entity.split():
                if len(word) > 1 and not is_vietnamese(word):
                    terms.setdefault(word, None)
        if vietnamese:
            for title in titles:  # tên riêng/mã sản phẩm không dấu trong tiêu đề: "Galaxy", "S26", "GPT-5"
                for word in re.findall(r"[A-Za-z0-9][\w.+-]*", nfc(title)):
                    if (any(c.isdigit() for c in word) or any(c.isupper() for c in word[1:])) and len(word) > 1:
                        terms.setdefault(word.strip(".-"), None)
        else:
            for keyword in cluster.keywords[:6]:
                if " " not in keyword and len(keyword) > 2:
                    terms.setdefault(keyword, None)
        seen: dict[str, None] = {}
        for term in terms:
            if term.lower() not in {t.lower() for t in seen}:
                seen.setdefault(term, None)
        return " ".join(list(seen)[:6])

    @staticmethod
    def _news_query(cluster: TopicCluster) -> tuple[str, bool]:
        """(query, vietnamese) for same-story news search: the headline itself (best match for one event) without
        the " - Publisher" suffix, quotes and the "via @site" tail, at most 14 words."""
        title = (cluster.items[0].title if cluster.items else "") or cluster.title or ""
        title = re.sub(r"\s+via\s+@.*$", "", nfc(title).strip(), flags=re.I)  # "… via @sejournal, @martinibuster"
        title = re.split(r"\s+[-–—|]\s+[^-–—|]{2,40}$", title)[0]  # "… - The Verge"
        title = re.sub(r"(?<=\w)['’]s\b", "", title)  # "Google’s" -> "Google"
        title = re.sub(r"[\"“”‘’'«»]", " ", title)
        words = re.findall(r"[\w.+#-]+", title)
        return " ".join(words[:14]), is_vietnamese(title)

    def _related_from_pool(self, cluster: TopicCluster, limit: int = 3) -> list[_Candidate]:
        member_ids = {i.id for i in cluster.items}
        # Tin liên quan phải đến từ báo KHÁC: bài khác của chính nhà xuất bản (blog NVIDIA về mạng không dây, GeoNeMo…)
        # chỉ chung tên hãng, không phải đưa tin cùng sự việc — E2E 01/12/2026 lọt vào dossier và mục nguồn tham khảo.
        member_domains = {registrable_domain(i.canonical_url) for i in cluster.items}
        others = [i for i in self.pool if i.id not in member_ids
                  and registrable_domain(i.canonical_url) not in member_domains]
        if not others:
            return []
        query = normalize_for_match(f"{cluster.title} {' '.join(cluster.keywords)} {' '.join(cluster.entities)}")
        docs = [normalize_for_match(f"{i.title} {i.summary or ''}") for i in others]
        try:
            matrix = TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True).fit_transform([*docs, query])
        except ValueError:
            return []
        sims = cosine_similarity(matrix[-1], matrix[:-1]).ravel()
        ranked = sorted(zip(others, sims, strict=True), key=lambda pair: -pair[1])
        out = []
        for item, sim in ranked[:limit]:
            if sim < 0.3:
                break
            out.append(_Candidate(url=item.canonical_url, title=item.title, via="related_coverage",
                                  priority=2.0 + float(sim), item=item,
                                  source_cfg=self.sources_by_id.get(item.source_id)))
        return out

    def _topic_terms(self, cluster: TopicCluster) -> list[str]:
        terms: dict[str, None] = {}
        for text in [cluster.title, *cluster.keywords[:6], *cluster.entities[:5]]:
            for word in _words(text):
                if len(word) >= 4 and word not in _STOP and not word.isdigit():
                    terms.setdefault(word, None)
        return list(terms)[:10]

    def relevance(self, cluster: TopicCluster, text: str) -> tuple[bool, float]:
        """(an entity of the topic appears, share of topic terms present) for a search hit."""
        compact, _ = _entity_keys(cluster.entities)
        hay_words = set(_words(text))
        hay_compact = _key(text)
        entity_hit = any(len(key) >= 3 and key in hay_compact for key in compact)
        terms = self._topic_terms(cluster)
        overlap = sum(1 for term in terms if term in hay_words) / max(1, len(terms))
        return entity_hit, overlap

    def _strong_terms(self, cluster: TopicCluster) -> set[str]:
        """Language-independent topic markers: entity words and model/version tokens ("iphone", "17", "gpt-5")."""
        terms = {w for e in cluster.entities[:5] for w in _words(e) if len(w) >= 2 and w not in _STOP}
        for item in cluster.items[:6]:
            for word in re.findall(r"[A-Za-z0-9][\w.+-]*", nfc(item.title)):
                if any(c.isdigit() for c in word) and len(word) <= 12:
                    terms.add(normalize_for_match(word))
        return {t for t in terms if t}

    def _reference_date(self, cluster: TopicCluster):
        dates = [i.published_at for i in cluster.items if i.published_at]
        return cluster.earliest_published or (min(dates) if dates else None)

    def _original_from_feed(self, cluster: TopicCluster, domain: str) -> _Candidate | None:
        """Credited publisher without a link: look the story up in the publisher's public feed (matched on
        entity/model tokens, published within a few days of the topic)."""
        feed_url = PUBLISHER_FEEDS.get(domain) or f"https://{domain}/feed/"
        result = self.http.get(feed_url, cache_ttl_minutes=60)
        if not result.ok:
            return None
        try:
            entries = feedparser.parse(result.content).entries
        except Exception:  # feed hỏng không được làm hỏng nghiên cứu
            return None
        strong = self._strong_terms(cluster)
        ref = self._reference_date(cluster)
        best: tuple[int, _Candidate] | None = None
        for entry in entries[:60]:
            link, title = entry.get("link") or "", htmllib.unescape(entry.get("title") or "")
            if not link or registrable_domain(link) != domain:
                continue
            words = set(_words(f"{title} {entry.get('summary', '')[:400]}"))
            matched = len(strong & words)
            stamp = entry.get("published_parsed") or entry.get("updated_parsed")
            if stamp and ref is not None:
                when = datetime(*stamp[:6], tzinfo=UTC)
                if not (ref - timedelta(days=4) <= when <= ref + timedelta(days=2)):
                    continue
            if matched >= 2 and (best is None or matched > best[0]):
                best = (matched, _Candidate(url=link, title=title, via="attribution", priority=4.7,
                                            hint_type="news"))
        return best[1] if best else None

    def _off_topic(self, cluster: TopicCluster, src: ResearchSource) -> str | None:
        """Why a fetched non-cluster source must be dropped: unrelated page or old news (None = keep)."""
        if src.via in ("cluster", "wikipedia", "github_search"):
            return None
        hay = f"{src.title}\n{(src.text or '')[:6000]}"
        entity_hit, overlap = self.relevance(cluster, hay)
        strong = self._strong_terms(cluster)
        strong_hits = len(strong & set(_words(hay)))
        if src.source_type in _DOC_TYPES:
            related = entity_hit or overlap >= 0.15 or strong_hits >= 1
        else:
            related = (entity_hit and (overlap >= 0.2 or strong_hits >= 2)) or overlap >= 0.4
        if not related:
            return "không liên quan tới chủ đề"
        ref = self._reference_date(cluster)
        dated = src.source_type in _DATED_TYPES or (src.source_type == "original" and _PRESS_LIKE.search(src.url))
        if dated and src.published_at and ref is not None \
                and src.published_at < ref - timedelta(days=NEWS_WINDOW_DAYS):
            return f"tin cũ ({src.published_at.date().isoformat()}) — không phải nguồn của sự kiện này"
        return None

    NEWS_SAME_STORY_SHARE = 0.4  # tỉ lệ từ nội dung của tiêu đề gốc có trong tiêu đề/mô tả bài báo khác
    # Bài báo khác về cùng sự việc: đăng trước tin gốc tối đa 14 ngày (bản gốc/đưa tin sớm hơn — cũng giúp Topic
    # Analyst thấy tin đã cũ) hoặc sau tối đa 3 ngày.
    NEWS_BEFORE_DAYS = 14
    NEWS_AFTER_DAYS = 3

    def _same_story(self, cluster: TopicCluster, hit: SearchHit) -> bool:
        """News-search hit about the SAME story: an entity of the topic, >= 40 % of the headline's content words, and
        published from two weeks before to a few days after the topic — "Google + AI search" alone matched older,
        different stories (QA 01/12/2026)."""
        entity_hit, _ = self.relevance(cluster, f"{hit.title} {hit.snippet}")
        query, _ = self._news_query(cluster)
        words = {w for w in _words(query) if len(w) >= 3 and w not in _STOP}
        hay = set(_words(f"{hit.title} {hit.snippet}"))
        share = len(words & hay) / max(1, len(words))
        if not entity_hit or share < self.NEWS_SAME_STORY_SHARE:
            return False
        published = parse_iso((hit.extra or {}).get("published"))
        reference = self._reference_date(cluster)
        if published is None or reference is None:
            return True
        days = (published - reference).total_seconds() / 86400
        return -self.NEWS_BEFORE_DAYS <= days <= self.NEWS_AFTER_DAYS

    def _relevant_hit(self, cluster: TopicCluster, hit: SearchHit) -> bool:
        if hit.via == "wikipedia":
            return True  # truy vấn chính là thực thể của chủ đề
        if hit.via == "news_search":
            return self._same_story(cluster, hit)
        if hit.via == "github_search":
            # Repo phải gắn với thực thể chủ đề (chủ sở hữu/tên repo, hoặc mô tả + nhiều từ khóa trùng)
            # — không nhận các "awesome list" nhiều sao chỉ tình cờ chứa đủ từ khóa trong README.
            name = (hit.extra or {}).get("full_name") or ""
            in_name, _ = self.relevance(cluster, name.replace("/", " "))
            in_text, overlap = self.relevance(cluster, hit.title)
            return in_name or (in_text and overlap >= 0.3)
        entity_hit, overlap = self.relevance(cluster, f"{hit.title} {hit.snippet}")
        return (entity_hit and overlap >= 0.25) or overlap >= 0.5

    def discover(self, cluster: TopicCluster, outbound: dict[str, list[str]]) -> list[_Candidate]:
        cands: list[_Candidate] = []
        for item in cluster.items:
            cands.append(_Candidate(url=item.canonical_url, title=item.title, via="cluster",
                                    priority=5.0 + item.source_trust, item=item,
                                    source_cfg=self.sources_by_id.get(item.source_id)))
        # Liên kết gốc được dẫn trong bài (ưu tiên tài liệu chính thức, repo, release notes...)
        member_hosts = {hostname(i.canonical_url) for i in cluster.items}
        attributed = {d for domains in self._attributions.values() for d in domains}
        linked_attributed: set[str] = set()
        for url in dict.fromkeys(u for urls in self._declared.values() for u in urls):
            if not (_skip_link(url) or self._blocked(url) or hostname(url) in member_hosts):
                # "Link bài gốc" do chính trang khai báo: bài gốc của bản tổng hợp/dịch — ưu tiên cao nhất
                cands.append(_Candidate(url=url, title="", via="attribution", priority=4.9, hint_type="news"))
                linked_attributed.add(registrable_domain(url))
        cluster_repos = {f"{m.group(1)}/{m.group(2)}".lower() for i in cluster.items
                         if (m := _GITHUB_REPO.match(i.canonical_url))}
        for item_id, links in outbound.items():
            accepted = 0
            repo_files = generic = third_party_repos = 0
            from_readme = item_id in self._readme_items
            for link in links:
                if accepted >= self.settings.max_outbound_links_per_source:
                    break
                if _SKIP_EXT.search(link) or _SKIP_PATH.search(link) or self._blocked(link) or _skip_link(link):
                    continue
                if hostname(link) in member_hosts and not self._preferred(link):
                    continue
                blob = _GITHUB_BLOB.match(link)
                if blob and f"{blob.group(1)}/{blob.group(2)}".lower() in cluster_repos:
                    # Tài liệu/mã của CHÍNH repo chủ đề (README dẫn tới): nơi chứa prompt, quy tắc, code mẫu thật.
                    if repo_files >= MAX_REPO_FILES or _REPO_BOILERPLATE.search(blob.group(4)) or \
                            blob.group(4).rsplit(".", 1)[-1].lower() not in {*_REPO_DOC_EXT, *_REPO_CODE_EXT}:
                        continue
                    repo_files += 1
                    accepted += 1
                    cands.append(_Candidate(url=link, title="", via="outbound_link", priority=4.0,
                                            hint_type="repository"))
                    continue
                repo = _GITHUB_REPO.match(link)
                if repo and repo.group(1).lower() not in _GITHUB_RESERVED \
                        and f"{repo.group(1)}/{repo.group(2)}".lower() not in cluster_repos \
                        and not github_owner_is_entity(link, cluster.entities):
                    # Repo bên thứ ba được nhắc tới (README "related projects", bài viết dẫn chứng): tài liệu tham
                    # khảo, KHÔNG phải nguồn chính thức — và chỉ vài repo, để một README dài không chiếm hết dossier
                    # (E2E 30/11/2026: 6/8 nguồn của chủ đề Nvdriver là repo bên thứ ba lấy từ README).
                    if third_party_repos >= MAX_THIRD_PARTY_REPOS:
                        continue
                    third_party_repos += 1
                    accepted += 1
                    cands.append(_Candidate(url=link, title="", via="outbound_link", priority=3.0,
                                            hint_type="reference"))
                    continue
                kind = classify_source_type(link, entities=cluster.entities, via="outbound_link")
                score = {"original": 4.6, "release_notes": 4.5, "official_docs": 4.4, "repository": 4.3,
                         "research_paper": 4.2, "statistics": 4.0}.get(kind, 0.0)
                if self._preferred(link):
                    score = max(score, 4.1)
                if not score and kind == "reference" and is_tech_reference(link):
                    score = 3.8  # tài liệu kỹ thuật bài gốc dẫn tới: nơi chứa ví dụ code/prompt nguyên bản
                if registrable_domain(link) in attributed and looks_like_article(link):
                    kind, score = "news", 4.8  # bài gốc mà bài tổng hợp/dịch ghi "Theo …"/"Nguồn: …"
                    linked_attributed.add(registrable_domain(link))
                if not score and self._reputable(link) and looks_like_article(link):
                    kind, score = "news", 3.2  # bài báo uy tín được bài gốc dẫn chứng (không phải trang mục/cài đặt)
                if not score and from_readme and generic < README_GENERIC_LINKS:
                    # Liên kết do tác giả repo tự đặt trong README (đặc tả, tài liệu dự án liên quan): thử với ưu tiên
                    # thấp; trang không liên quan bị _off_topic loại sau khi tải.
                    generic += 1
                    score = 2.2
                if score:
                    accepted += 1
                    cands.append(_Candidate(url=link, title="", via="outbound_link", priority=score,
                                            hint_type=kind))
        for domain in sorted(attributed - linked_attributed - {registrable_domain(i.canonical_url)
                                                               for i in cluster.items}):
            found = self._original_from_feed(cluster, domain)
            if found is not None:
                cands.append(found)
        cands.extend(self._related_from_pool(cluster))
        query = self._query(cluster)
        hits: list[SearchHit] = []
        if self.settings.use_hn_search:
            hits.extend(hn_search(self.http, query, limit=3))
        if self.settings.use_news_search:
            news_query, vietnamese = self._news_query(cluster)
            hits.extend(news_search(self.http, news_query, vietnamese=vietnamese, limit=6))
        token = self.config.secret("GITHUB_TOKEN")
        if self.settings.use_github_search and cluster.category in ("programming", "ai-tools", "useful-apps",
                                                                     "web-design", "prompt-engineering"):
            hits.extend(github_repo_search(self.http, query, token=token, limit=2))
        if self.settings.use_wikipedia and cluster.entities:
            for lang in self.settings.wikipedia_languages[:1]:
                hit = wikipedia_summary(self.http, cluster.entities[0], lang=lang)
                if hit:
                    hits.append(hit)
        provider = self.settings.web_search_provider
        if provider == "brave" and self.config.secret("BRAVE_SEARCH_API_KEY"):
            hits.extend(brave_search(self.http, query, self.config.secret("BRAVE_SEARCH_API_KEY") or ""))
        elif provider == "searxng" and self.config.secret("SEARXNG_BASE_URL"):
            hits.extend(searxng_search(self.http, query, self.config.secret("SEARXNG_BASE_URL") or ""))
        for hit in hits:
            if self._blocked(hit.url) or _skip_link(hit.url):
                continue
            if not self._relevant_hit(cluster, hit):
                log.debug("Bỏ kết quả tìm kiếm không liên quan: %s", hit.url)
                continue
            kind = classify_source_type(hit.url, entities=cluster.entities, via=hit.via)
            base = {"github_search": 2.4, "hn_search": 2.6, "wikipedia": 2.0, "web_search": 3.0,
                    "news_search": 3.4}.get(hit.via, 2.0)
            if registrable_domain(hit.url) in attributed and looks_like_article(hit.url):
                kind, base = "news", 4.7  # bài gốc được ghi nguồn bằng chữ, tìm thấy qua tìm kiếm
            if hit.via == "github_search":
                if kind == "repository" and github_owner_is_entity(hit.url, cluster.entities):
                    base = 3.6  # repo chính thức của thực thể chủ đề
                elif kind == "repository":
                    kind = "community"  # repo bên thứ ba: tham khảo, không phải nguồn chính thức
            preset = None
            if hit.via == "github_search" and hit.extra:
                preset = github_readme(self.http, hit.extra["full_name"], token=token)
            elif hit.via == "wikipedia":
                preset = hit.snippet
            cands.append(_Candidate(url=hit.url, title=hit.title, via=hit.via, priority=base,
                                    hint_type=kind, license=(hit.extra or {}).get("license"),
                                    preset_text=preset))
        # Khử trùng theo URL, giữ ứng viên ưu tiên cao nhất
        best: dict[str, _Candidate] = {}
        for cand in cands:
            key = url_key(cand.url)
            if key not in best or cand.priority > best[key].priority:
                best[key] = cand
        return sorted(best.values(), key=lambda c: -c.priority)

    # ------------------------------------------------------------------ fetching
    def _github_repo_readme(self, cand: _Candidate) -> bool:
        """Repository link: read the README (raw Markdown -> exact code fences) and the repo licence through the
        GitHub API instead of scraping the HTML page (which has no licence and wraps code in UI markup)."""
        match = _GITHUB_REPO.match(cand.url)
        if not match or match.group(1).lower() in _GITHUB_RESERVED or cand.preset_text:
            return False
        full_name = f"{match.group(1)}/{match.group(2).removesuffix('.git')}"
        token = self.config.secret("GITHUB_TOKEN")
        readme = github_readme(self.http, full_name, token=token)
        if not readme:
            return False
        cand.preset_text = readme
        cand.title = cand.title or full_name
        cand.license = cand.license or github_repo_license(self.http, full_name, token=token)
        # Liên kết trong README (tài liệu của repo, đặc tả, release) — trước đây bị bỏ vì README đọc qua API không
        # đi qua bộ trích xuất HTML, nên chủ đề repo không bao giờ tìm được nguồn thứ hai.
        self._last_outbound = readme_links(readme, full_name)
        self._last_readme = True
        return True

    def _github_repo_file(self, cand: _Candidate) -> bool:
        """A file of a repository (README link ``/blob/<ref>/<path>``): raw content through the contents API.
        Markdown docs keep their exact code fences; a code/config file is ONE verbatim sample (repo licence)."""
        match = _GITHUB_BLOB.match(cand.url)
        if not match or match.group(1).lower() in _GITHUB_RESERVED or cand.preset_text:
            return False
        owner, repo, ref, path = match.group(1), match.group(2).removesuffix(".git"), match.group(3), match.group(4)
        ext = path.rsplit(".", 1)[-1].lower() if "." in path.rsplit("/", 1)[-1] else ""
        if ext not in _REPO_DOC_EXT and ext not in _REPO_CODE_EXT:
            return False
        full_name = f"{owner}/{repo}"
        token = self.config.secret("GITHUB_TOKEN")
        content = github_file(self.http, full_name, path, ref=ref, token=token)
        if not content or not content.strip():
            return False
        cand.title = cand.title or f"{full_name}: {path}"
        cand.license = cand.license or github_repo_license(self.http, full_name, token=token)
        if ext in _REPO_DOC_EXT:
            cand.preset_text = content
            return True
        language = _REPO_CODE_EXT[ext]
        truncated = len(content) > CODE_MAX_CHARS
        code = content if not truncated else content[:CODE_MAX_CHARS].rsplit("\n", 1)[0]
        cand.preset_text = (f"Tệp {path} trong repository {full_name} ({language}, {content.count(chr(10)) + 1} "
                            f"dòng):\n\n{code}")
        cand.preset_snippets = [CodeSnippet(
            language=language, code=code.rstrip("\n"), source_url=cand.url, label=path,
            kind="structure" if language in _STRUCTURE_LANGS else "code", truncated=truncated,
            original_chars=len(content) if truncated else None,
        )]
        return True

    def _fetch_source(self, cand: _Candidate, cluster: TopicCluster) -> ResearchSource:
        allow_full = cand.source_cfg.fetch_full_text if cand.source_cfg else True
        item = cand.item
        kind = cand.hint_type or classify_source_type(cand.url, entities=cluster.entities, via=cand.via)
        markdown_readme = cand.via == "github_search" and bool(cand.preset_text)
        if allow_full and not (item and item.paywalled) and (self._github_repo_readme(cand)
                                                              or self._github_repo_file(cand)):
            markdown_readme = cand.preset_snippets is None
        # Tin từ bộ thu thập "trung gian" (Hacker News, DEV API, Reddit) trỏ tới trang của nơi khác: tên nguồn,
        # tác giả (người đăng), giấy phép và độ tin cậy của bộ thu thập KHÔNG thuộc về trang đó.
        own = item is not None and _same_site(item.source_domain, cand.url)
        default_trust = 0.85 if kind in ("official_docs", "original", "release_notes", "repository") \
            else 0.5 if kind == "community" else 0.6
        src = ResearchSource(
            sid="",
            url=cand.url,
            canonical_url=canonicalize_url(cand.url),
            title=_clean_text_title(cand.title or (item.title if item else "")),
            publisher=item.source_name if own and item else registrable_domain(cand.url),
            domain=registrable_domain(cand.url),
            author=item.author if own and item else None,
            published_at=item.published_at if item else None,
            source_type=kind,  # type: ignore[arg-type]
            via=cand.via,
            trust_score=item.source_trust if own and item else default_trust,
            license=normalize_license(cand.license) or (item.license if own and item else None),
        )
        text = ""
        if cand.preset_text:
            text = cand.preset_text
            src.retrieval = "fetched"
            src.fetched_at = utcnow()
            src.http_status = 200
            if cand.preset_snippets is not None:
                src.code_snippets = list(cand.preset_snippets)
            elif markdown_readme:
                src.code_snippets = extract_markdown_code(text, src.canonical_url, page_title=src.title)
        elif allow_full and not (item and item.paywalled):
            result = self.http.get(cand.url, untrusted=True, cache_ttl_minutes=12 * 60)
            src.http_status = result.status or None
            src.fetched_at = utcnow()
            if result.blocked == "robots":
                src.retrieval = "robots_blocked"
            elif result.blocked in ("auth_or_paywall",):
                src.retrieval = "paywalled"
            elif result.blocked:
                src.retrieval = "blocked"
            elif result.status == 202:
                # 202 = trang thử thách chống bot (vd. eur-lex): không có nội dung -> chỉ còn metadata của feed
                src.retrieval = "feed_only" if item and item.summary else "blocked"
            elif result.ok and "html" in (result.content_type or "html"):
                final_url = result.final_url or cand.url
                extracted = extract_article(result.content, cand.url, final_url=final_url,
                                            max_links=self.settings.max_outbound_links_per_source)
                src.title = src.title or _clean_text_title(extracted.title or "")
                src.canonical_url = canonicalize_url(extracted.canonical_url or src.canonical_url)
                page_domain = registrable_domain(src.canonical_url or final_url)
                if not own:
                    # Ghi công đúng trang thật (bản đăng lại có canonical trỏ về bài gốc -> ghi bài gốc)
                    same_page = page_domain == registrable_domain(final_url)
                    src.publisher = (extracted.site_name if same_page and extracted.site_name else page_domain) \
                        or src.publisher
                    src.domain = page_domain or src.domain
                    src.author = extracted.author
                    if extracted.published and extracted.published.value:
                        src.published_at = extracted.published.value
                else:
                    src.author = src.author or extracted.author
                    if not src.published_at and extracted.published and extracted.published.value:
                        src.published_at = extracted.published.value
                src.license = src.license or extracted.license
                src.code_snippets = extracted.code_snippets
                if extracted.code_snippets_dropped:
                    self._dropped_code[id(src)] = extracted.code_snippets_dropped
                if extracted.paywalled:
                    src.retrieval = "paywalled"
                    text = ""
                elif count_words(extracted.text) < 5:
                    # 2xx nhưng không có nội dung (trang JS/thử thách): không phải "đã truy cập toàn văn"
                    src.retrieval = "feed_only" if item and item.summary else "failed"
                else:
                    text = extracted.text
                    src.retrieval = "fetched"
                self._last_outbound = extracted.outbound_links
                self._last_declared = extracted.original_links
                self._last_credits = extracted.credited_names
            else:
                src.retrieval = "failed"
        else:
            src.retrieval = "paywalled" if (item and item.paywalled) else "feed_only"
        if not text and item and item.summary:
            text = item.summary  # đoạn trích từ RSS/API (được phép sử dụng)
        src.text = text
        src.word_count = count_words(text)
        src.excerpt = truncate_on_word(text, self.settings.excerpt_chars) if text else None
        src.content_hash = sha256_hex(text) if text else None
        # Quét cả tiêu đề (dữ liệu do trang kiểm soát); nội dung trong khối code là ví dụ, không phải mệnh lệnh.
        src.injection_flags = scan_injection(f"{src.title}\n{text}" if src.title else text,
                                             code=[snippet.code for snippet in src.code_snippets])
        # "verified" = có thể trích dẫn: truy cập thực tế được toàn văn đủ dài (>= 60 từ) ...
        src.verified = src.retrieval == "fetched" and src.word_count >= FULL_TEXT_MIN_WORDS
        if not src.verified and src.retrieval in ("feed_only", "paywalled", "robots_blocked") and item \
                and src.word_count >= 15:
            # ... hoặc metadata & đoạn trích từ feed chính thức của nguồn ("metadata-only"): bằng chứng có thật
            # cho dữ kiện ở mức tiêu đề/tóm tắt, nhưng KHÔNG được tính vào số nguồn tối thiểu để viết bài và
            # không thể một mình làm dữ kiện thành "verified" (xem src/research/evidence.py).
            src.verified = True
        if is_high_risk(src.injection_flags):
            src.verified = False  # nội dung ra lệnh cho AI -> loại khỏi ngữ cảnh và không dùng làm căn cứ
        return src

    def _discussion_source(self, url: str, cluster: TopicCluster) -> ResearchSource | None:
        """Public Hacker News thread of a cluster story: community opinions (consensus/opposing views) — a
        ``community`` source, never official evidence; comments are paraphrased, not quoted at length."""
        text, comments = hn_discussion(self.http, url)
        if comments < 3:
            return None
        src = ResearchSource(
            sid="", url=url, canonical_url=canonicalize_url(url),
            title=f"Thảo luận trên Hacker News: {_clean_text_title(cluster.title)}"[:300],
            publisher="Hacker News (bình luận cộng đồng)", domain="ycombinator.com", source_type="community",
            via="discussion", trust_score=0.45, retrieval="fetched", fetched_at=utcnow(), http_status=200,
            license="Bình luận công khai của người dùng Hacker News — chỉ diễn đạt lại ý kiến, không chép nguyên văn",
        )
        src.text = text
        src.word_count = count_words(text)
        src.excerpt = truncate_on_word(text, self.settings.excerpt_chars)
        src.content_hash = sha256_hex(text)
        src.injection_flags = scan_injection(text)
        src.verified = src.word_count >= FULL_TEXT_MIN_WORDS and not is_high_risk(src.injection_flags)
        return src if src.verified else None

    def research(self, cluster: TopicCluster) -> ResearchDossier:
        max_sources = self.settings.max_sources
        dossier = ResearchDossier(topic_id=cluster.cluster_id)
        registry: list[ResearchSource] = []
        outbound: dict[str, list[str]] = {}
        self._attributions = {}
        self._declared = {}
        seen: set[str] = set()

        def duplicate_of(src: ResearchSource) -> ResearchSource | None:
            key = url_key(src.canonical_url)
            return next((s for s in registry if url_key(s.canonical_url) == key or url_key(s.url) == key), None)

        # Vòng 1: các bài trong cluster (đồng thời thu liên kết gốc và ghi nguồn "Theo …" trong bài).
        # Cùng một URL đến từ hai feed (vd. genk và genk-ai) chỉ là MỘT nguồn.
        unique_items = list({url_key(i.canonical_url): i for i in reversed(cluster.items)}.values())[::-1]
        self._readme_items = set()
        for item in unique_items[:4]:
            self._last_outbound, self._last_declared, self._last_credits = [], [], []
            self._last_readme = False
            cand = _Candidate(url=item.canonical_url, title=item.title, via="cluster",
                              priority=5.0, item=item, source_cfg=self.sources_by_id.get(item.source_id))
            src = self._fetch_source(cand, cluster)
            outbound[item.id] = list(dict.fromkeys([*self._last_outbound, *item.outbound_links]))
            if self._last_readme:
                self._readme_items.add(item.id)
            credits = "\n".join([src.text or "", *self._last_credits])
            self._attributions[item.id] = [d for d in attributed_publishers(credits)
                                           if d != registrable_domain(src.canonical_url)]
            self._declared[item.id] = list(self._last_declared)
            twin = duplicate_of(src)
            if twin is not None:
                dossier.notes.append(f"Bỏ bản trùng URL {src.url} (cùng bài với {twin.url})")
                continue
            registry.append(src)
            seen |= {url_key(src.canonical_url), url_key(src.url)}
        # Luồng thảo luận công khai của tin (Hacker News): ý kiến đồng thuận/trái chiều của cộng đồng (spec §6).
        for url in list(dict.fromkeys(i.discussion_url for i in unique_items if i.discussion_url))[:2]:
            if url_key(url) in seen:
                continue
            seen.add(url_key(url))
            discussion = self._discussion_source(url, cluster)
            if discussion is None:
                dossier.notes.append(f"Không lấy được thảo luận cộng đồng {url}")
                continue
            registry.append(discussion)
        # Vòng 2: nguồn liên quan (dừng khi đủ nguồn TOÀN VĂN ĐỘC LẬP — đoạn trích feed không tính)
        for cand in self.discover(cluster, outbound):
            if len(independent_sources(registry)) >= max_sources or len(registry) >= max_sources + 4:
                break
            if url_key(cand.url) in seen:
                continue
            # Tối đa SAME_PUBLISHER_MAX nguồn của cùng nhà xuất bản: bài blog doanh nghiệp dẫn tới 8–11 trang của chính
            # họ từng chiếm hết hạn mức trước khi báo khác (tìm tin cùng sự kiện) được tải — E2E 01/12/2026: dossier 12
            # nguồn nhưng chỉ 1 nguồn độc lập.
            publisher = registrable_domain(cand.url)
            same = sum(1 for s in registry if registrable_domain(s.canonical_url or s.url) == publisher)
            if publisher and publisher not in PLATFORM_DOMAINS and same >= SAME_PUBLISHER_MAX:
                continue
            seen.add(url_key(cand.url))
            self._last_outbound = []
            src = self._fetch_source(cand, cluster)
            if src.retrieval in ("failed", "blocked") and not src.text:
                dossier.notes.append(f"Không truy cập được {cand.url} ({src.retrieval}, HTTP {src.http_status})")
                continue
            if src.retrieval == "robots_blocked" and not src.text:
                dossier.notes.append(f"robots.txt không cho phép truy cập {cand.url}")
                continue
            if duplicate_of(src) is not None or url_key(src.canonical_url) in seen - {url_key(cand.url)}:
                dossier.notes.append(f"Bỏ {cand.url}: trùng bài đã có (canonical {src.canonical_url})")
                continue
            reason = self._off_topic(cluster, src)
            if reason:
                dossier.notes.append(f"Bỏ nguồn {cand.url}: {reason}")
                continue
            seen.add(url_key(src.canonical_url))
            registry.append(src)
        order = {"original": 0, "official_docs": 1, "release_notes": 2, "repository": 3, "research_paper": 4,
                 "statistics": 5, "news": 6, "analysis": 7, "reference": 8, "community": 9}
        # Cùng loại nguồn: bài/repo của chính cụm chủ đề đứng trước nguồn tìm thêm (S1 là nguồn chủ đề).
        registry.sort(key=lambda s: (not s.verified, not is_full_text(s), order.get(s.source_type, 10),
                                     s.via != "cluster", -s.trust_score))
        for index, src in enumerate(registry, start=1):
            src.sid = f"S{index}"
        dossier.sources = registry
        # Registry mã/prompt mẫu C1..Cn (nguyên văn + quyết định giấy phép) cho Writer và chủ website
        dossier.code_samples = build_code_registry(dossier)
        summary = registry_summary(dossier.code_samples)
        if summary:
            dossier.notes.append(summary)
        dropped = [f"{s.sid} (+{self._dropped_code[id(s)]})" for s in registry if self._dropped_code.get(id(s))]
        if dropped:
            dossier.notes.append(f"Trang có nhiều mẫu code hơn giới hạn lưu mỗi trang: {', '.join(dropped)}")
        full = independent_sources(dossier)
        metadata_only = [s.sid for s in dossier.verified_sources() if not is_full_text(s)]
        if metadata_only:
            dossier.notes.append(f"Nguồn chỉ có đoạn trích/metadata (không tính vào số nguồn xác minh toàn văn): "
                                 f"{', '.join(metadata_only)}")
        same_publisher = [s.sid for s in full_text_sources(dossier) if s not in full]
        if same_publisher:
            dossier.notes.append(f"Nguồn cùng nhà xuất bản/bản đăng lại của bài khác, chỉ tính một lần khi đếm nguồn "
                                 f"độc lập: {', '.join(same_publisher)}")
        if len(full) < self.settings.min_sources:
            dossier.notes.append(
                f"Chỉ có {len(full)} nguồn xác minh toàn văn độc lập (< {self.settings.min_sources}); bài viết cần "
                "thận trọng hoặc chuyển trạng thái cần biên tập."
            )
        excluded = [s.sid for s in registry if is_high_risk(s.injection_flags)]
        if excluded:
            dossier.notes.append(f"Nguồn ra lệnh cho AI (prompt injection) — đã loại khỏi ngữ cảnh AI: "
                                 f"{', '.join(excluded)}")
        review = [s.sid for s in registry if needs_review(s.injection_flags)]
        if review:
            dossier.notes.append(f"Nguồn có câu giống chỉ dẫn cho AI (đã trung hòa, vẫn dùng làm dữ liệu) — cần biên "
                                 f"tập viên kiểm tra: {', '.join(review)}")
        dossier.main_event = cluster.title
        return dossier
