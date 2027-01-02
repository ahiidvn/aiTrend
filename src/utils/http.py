"""Polite, defensive HTTP client used by collectors, extractors and research.

Features: explicit User-Agent, robots.txt (RFC 9309) with crawl-delay, per-host rate
limiting, on-disk cache with conditional requests (ETag / Last-Modified), retries with
exponential backoff (Tenacity) honouring Retry-After, response size limits, detection
of access-protection pages (CAPTCHA / bot challenges are *never* bypassed) and SSRF
protection for URLs that come from untrusted content.
"""

from __future__ import annotations

import contextlib
import json
import random
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit

import httpx
from tenacity import (
    RetryCallState,
    Retrying,
    retry_if_exception_type,
    retry_if_result,
    stop_after_attempt,
)

from src.utils.log import get_logger
from src.utils.text import sha256_hex
from src.utils.urls import is_public_http_url

log = get_logger(__name__)

RETRY_STATUSES = {429, 500, 502, 503, 504, 520, 522, 524}
_PROTECTION_MARKERS = (
    "captcha", "cf-chl", "challenge-platform", "just a moment...", "attention required",
    "datadome", "px-captcha", "perimeterx", "verify you are human", "bot detection",
)
_ROBOTS_SAFE = "/?=&*$:@!,;+~-._'()"
_BOM = chr(0xFEFF)
ROBOTS_UNREACHABLE_TTL_SECONDS = 300  # nhớ trạng thái "robots.txt không tải được" tối đa 5 phút


def _robots_normalize(value: str) -> str:
    """Same percent-encoding for patterns and paths (RFC 9309 §2.2.2)."""
    return quote(unquote(value), safe=_ROBOTS_SAFE)


@dataclass
class _RobotsGroup:
    agents: list[str]
    rules: list[tuple[bool, str, re.Pattern[str]]] = field(default_factory=list)
    crawl_delay: float | None = None


class RobotsRules:
    """robots.txt per RFC 9309: user-agent groups matched by product token (``*`` as fallback,
    groups for the same agent merged), ``*`` wildcards and ``$`` end anchors in paths, the
    longest matching rule wins and ``allow`` wins ties. (``urllib.robotparser`` supports none of
    the wildcard/longest-match semantics, e.g. it allowed github.com's ``Disallow: /*.atom$``.)"""

    def __init__(self, text: str):
        self.groups: list[_RobotsGroup] = []
        current: _RobotsGroup | None = None
        in_rules = False
        for raw_line in (text or "").removeprefix(_BOM).splitlines():
            line = raw_line.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            key, value = (part.strip() for part in line.split(":", 1))
            key = key.lower()
            if key in ("user-agent", "useragent"):
                if current is None or in_rules:
                    current = _RobotsGroup(agents=[])
                    self.groups.append(current)
                    in_rules = False
                current.agents.append(value.lower())
            elif key in ("allow", "disallow") and current is not None:
                in_rules = True
                if value:  # "Disallow:" rỗng = không cấm gì
                    current.rules.append((key == "allow", value, self._compile(value)))
            elif key == "crawl-delay" and current is not None:
                in_rules = True
                with contextlib.suppress(ValueError):
                    current.crawl_delay = float(value)

    @staticmethod
    def _compile(pattern: str) -> re.Pattern[str]:
        anchored = pattern.endswith("$")
        body = _robots_normalize(pattern[:-1] if anchored else pattern)
        regex = "".join(".*" if ch == "*" else re.escape(ch) for ch in body)
        return re.compile(regex + ("$" if anchored else ""))

    def _groups_for(self, user_agent: str) -> list[_RobotsGroup]:
        token = re.split(r"[/\s]", user_agent.strip(), maxsplit=1)[0].lower()
        specific = [g for g in self.groups if token in g.agents]
        return specific or [g for g in self.groups if "*" in g.agents]

    def can_fetch(self, user_agent: str, url: str) -> bool:
        parts = urlsplit(url)
        path = parts.path or "/"
        if path == "/robots.txt":
            return True
        target = _robots_normalize(path + (f"?{parts.query}" if parts.query else ""))
        best: tuple[int, bool] | None = None
        for group in self._groups_for(user_agent):
            for allow, pattern, regex in group.rules:
                if regex.match(target):
                    candidate = (len(pattern), allow)
                    if best is None or candidate > best:  # dài hơn thắng; bằng nhau thì allow thắng
                        best = candidate
        return True if best is None else best[1]

    def crawl_delay(self, user_agent: str) -> float | None:
        delays = [g.crawl_delay for g in self._groups_for(user_agent) if g.crawl_delay]
        return max(delays) if delays else None


@dataclass
class FetchResult:
    url: str
    final_url: str = ""
    status: int = 0
    headers: dict[str, str] = field(default_factory=dict)
    content: bytes = b""
    from_cache: bool = False
    error: str | None = None
    blocked: str | None = None  # robots | ssrf | access_protection | auth_or_paywall | too_large
    elapsed_ms: int = 0
    attempts: int = 0
    retry_after: float | None = None

    @property
    def ok(self) -> bool:
        return self.error is None and self.blocked is None and 200 <= self.status < 300

    @property
    def content_type(self) -> str:
        return self.headers.get("content-type", "").lower()

    @property
    def text(self) -> str:
        charset = None
        for part in self.content_type.split(";"):
            part = part.strip()
            if part.startswith("charset="):
                charset = part.split("=", 1)[1].strip("\"' ")
        for encoding in (charset, "utf-8"):
            if not encoding:
                continue
            try:
                return self.content.decode(encoding)
            except (LookupError, UnicodeDecodeError):
                continue
        return self.content.decode("utf-8", errors="replace")

    def json(self) -> Any:
        return json.loads(self.content.decode("utf-8", errors="replace"))

    def describe(self) -> str:
        if self.blocked:
            return f"blocked:{self.blocked} (HTTP {self.status})"
        if self.error:
            return f"error:{self.error}"
        return f"HTTP {self.status}"


class _HttpCache:
    """Tiny content-addressed disk cache: <key>.json (metadata) + <key>.bin (body)."""

    def __init__(self, root: Path | None):
        self.root = Path(root) / "http" if root else None

    def _paths(self, key: str) -> tuple[Path, Path] | None:
        if not self.root:
            return None
        folder = self.root / key[:2]
        return folder / f"{key}.json", folder / f"{key}.bin"

    def load(self, key: str) -> tuple[dict, bytes] | None:
        paths = self._paths(key)
        if not paths or not paths[0].exists() or not paths[1].exists():
            return None
        try:
            meta = json.loads(paths[0].read_text(encoding="utf-8"))
            return meta, paths[1].read_bytes()
        except (OSError, json.JSONDecodeError):
            return None

    def store(self, key: str, meta: dict, body: bytes) -> None:
        paths = self._paths(key)
        if not paths:
            return
        try:
            paths[0].parent.mkdir(parents=True, exist_ok=True)
            paths[1].write_bytes(body)
            paths[0].write_text(json.dumps(meta), encoding="utf-8")
        except OSError as exc:  # cache is best-effort
            log.debug("cache write failed: %s", exc)

    def touch(self, key: str, meta: dict) -> None:
        paths = self._paths(key)
        if paths:
            with contextlib.suppress(OSError):
                paths[0].write_text(json.dumps(meta), encoding="utf-8")


class HttpClient:
    def __init__(
        self,
        settings: Any,
        cache_dir: Path | None = None,
        *,
        transport: httpx.BaseTransport | None = None,
        sleep: Any = time.sleep,
    ):
        self.settings = settings
        self.user_agent: str = settings.user_agent
        self._sleep = sleep
        self._client = httpx.Client(
            headers={
                "User-Agent": self.user_agent,
                # Ưu tiên ngôn ngữ gốc: "vi" trước đây khiến tài liệu Google/Chrome trả bản dịch máy (?hl=vi).
                # Trang tiếng Việt vẫn trả tiếng Việt (ngôn ngữ duy nhất của trang).
                "Accept-Language": "en,vi;q=0.8",
                "Accept-Encoding": "gzip, deflate",
            },
            timeout=httpx.Timeout(settings.timeout_seconds, connect=settings.connect_timeout_seconds),
            follow_redirects=False,
            transport=transport,
        )
        self._cache = _HttpCache(cache_dir)
        self._robots_dir = Path(cache_dir) / "robots" if cache_dir else None
        self._robots: dict[str, tuple[RobotsRules | None, float]] = {}
        # origin -> lý do robots.txt KHÔNG TẢI ĐƯỢC (mạng/5xx). RFC 9309 vẫn yêu cầu coi là "cấm toàn bộ",
        # nhưng báo cáo phải ghi đúng là lỗi kết nối, không phải "robots.txt không cho phép".
        self._robots_unreachable: dict[str, str] = {}
        self._last_request: dict[str, float] = {}
        self._host_interval: dict[str, float] = {}
        self._lock = threading.Lock()
        self.stats: Counter[str] = Counter()

    # ------------------------------------------------------------------ lifecycle
    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> HttpClient:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------------ politeness
    def set_host_rate(self, host: str, requests_per_minute: float | None) -> None:
        if requests_per_minute and requests_per_minute > 0:
            self._host_interval[host.lower()] = max(
                self._host_interval.get(host.lower(), 0.0), 60.0 / requests_per_minute
            )

    def _throttle(self, host: str, min_interval: float | None) -> None:
        interval = max(
            self.settings.default_min_interval_seconds,
            self._host_interval.get(host, 0.0),
            min_interval or 0.0,
        )
        with self._lock:
            last = self._last_request.get(host)
            now = time.monotonic()
            wait = 0.0 if last is None else last + interval - now
            self._last_request[host] = now + max(0.0, wait)
        if wait > 0:
            self._sleep(wait)

    def _robots_for(self, url: str) -> RobotsRules | None:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}".lower()
        ttl = self.settings.robots_cache_hours * 3600
        cached = self._robots.get(origin)
        # robots.txt không tải được chỉ được nhớ ngắn hạn: mạng chập chờn không được chặn cả nguồn suốt 24 giờ.
        effective_ttl = ttl if not cached or cached[0] is not None else min(ttl, ROBOTS_UNREACHABLE_TTL_SECONDS)
        if cached and time.time() - cached[1] < effective_ttl:
            return cached[0]
        parser = self._load_robots_from_disk(origin, ttl)
        if parser is None:
            parser = self._fetch_robots(origin)
        self._robots[origin] = (parser, time.time())
        return parser

    def _load_robots_from_disk(self, origin: str, ttl: float) -> RobotsRules | None:
        if not self._robots_dir:
            return None
        path = self._robots_dir / f"{sha256_hex(origin)[:24]}.txt"
        try:
            if time.time() - path.stat().st_mtime > ttl:
                return None
            text = path.read_text(encoding="utf-8")
        except OSError:
            return None
        self._robots_unreachable.pop(origin, None)
        return RobotsRules(text)

    def _fetch_robots(self, origin: str) -> RobotsRules | None:
        """RFC 9309: 4xx -> allow all; 5xx / unreachable -> disallow all (returns None and records *why*
        in ``_robots_unreachable`` so callers report a network failure, not a robots.txt disallow)."""
        url = origin + "/robots.txt"
        text: str | None = None
        reason = ""
        for attempt in range(2):  # một lần thử lại: lỗi mạng thoáng qua không làm "chặn" cả nguồn
            try:
                for _ in range(5):
                    host = urlsplit(url).hostname or ""
                    self._throttle(host, None)
                    response = self._client.get(url)
                    self.stats["robots_fetches"] += 1
                    if response.is_redirect and response.headers.get("location"):
                        url = urljoin(url, response.headers["location"])
                        continue
                    if 200 <= response.status_code < 300:
                        text = response.text
                    elif 400 <= response.status_code < 500:
                        text = ""
                    else:
                        reason = f"robots.txt HTTP {response.status_code}"
                    break
            except httpx.HTTPError as exc:
                reason = f"robots.txt không kết nối được ({type(exc).__name__})"
                log.info("robots.txt unreachable for %s: %s", origin, type(exc).__name__)
            if text is not None:
                break
            if attempt == 0:
                self._sleep(min(self.settings.backoff_max_seconds, self.settings.backoff_base_seconds))
        if text is None:
            self._robots_unreachable[origin] = reason or "robots.txt không tải được"
            self.stats["robots_unreachable"] += 1
            return None
        self._robots_unreachable.pop(origin, None)
        if self._robots_dir:
            try:
                self._robots_dir.mkdir(parents=True, exist_ok=True)
                (self._robots_dir / f"{sha256_hex(origin)[:24]}.txt").write_text(text, encoding="utf-8")
            except OSError:
                pass
        return RobotsRules(text)

    def robots_unreachable(self, url: str) -> str | None:
        """Why robots.txt of this URL's origin could not be fetched (None = fetched or not tried)."""
        parts = urlsplit(url)
        return self._robots_unreachable.get(f"{parts.scheme}://{parts.netloc}".lower())

    def robots_status(self, url: str) -> str:
        """"allowed" | "disallowed" | "unreachable" (for reports such as ``sources check``)."""
        if self.robots_allowed(url):
            return "allowed"
        return "unreachable" if self.robots_unreachable(url) else "disallowed"

    def robots_allowed(self, url: str) -> bool:
        if not self.settings.respect_robots_txt:
            return True
        parser = self._robots_for(url)
        if parser is None:
            return False
        allowed = parser.can_fetch(self.user_agent, url)
        delay = parser.crawl_delay(self.user_agent)
        if delay:
            self.set_host_rate(urlsplit(url).hostname or "", 60.0 / float(delay))
        return allowed

    # ------------------------------------------------------------------ requests
    def _wait_strategy(self, state: RetryCallState) -> float:
        base = self.settings.backoff_base_seconds
        cap = self.settings.backoff_max_seconds
        delay = min(cap, base * (2 ** (state.attempt_number - 1))) + random.uniform(0, 0.5)
        if state.outcome is not None and not state.outcome.failed:
            result = state.outcome.result()
            if isinstance(result, FetchResult) and result.retry_after:
                delay = min(cap, max(delay, result.retry_after))
        return delay

    def get(
        self,
        url: str,
        *,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
        untrusted: bool = False,
        check_robots: bool = True,
        use_cache: bool = True,
        cache_ttl_minutes: float | None = None,
        min_interval: float | None = None,
        max_bytes: int | None = None,
    ) -> FetchResult:
        full_url = url + (("&" if "?" in url else "?") + urlencode(params, doseq=True) if params else "")
        if untrusted and self.settings.block_private_networks and not is_public_http_url(full_url):
            self.stats["ssrf_blocked"] += 1
            return FetchResult(url=full_url, blocked="ssrf")
        if check_robots and not self.robots_allowed(full_url):
            unreachable = self.robots_unreachable(full_url)
            if unreachable:
                # Không lấy trang (RFC 9309) nhưng đây là LỖI MẠNG/MÁY CHỦ, không phải robots.txt cấm.
                self.stats["robots_unreachable_skips"] += 1
                return FetchResult(url=full_url, error=f"unreachable: {unreachable}")
            self.stats["robots_blocked"] += 1
            return FetchResult(url=full_url, blocked="robots")

        cache_key = sha256_hex(full_url + "|" + json.dumps(headers or {}, sort_keys=True))
        cached = self._cache.load(cache_key) if use_cache else None
        ttl = (cache_ttl_minutes if cache_ttl_minutes is not None else self.settings.cache_ttl_minutes) * 60
        conditional: dict[str, str] = {}
        if cached:
            meta, body = cached
            if time.time() - meta.get("fetched_at", 0) < ttl:
                self.stats["cache_hits"] += 1
                return FetchResult(
                    url=full_url, final_url=meta.get("final_url", full_url), status=meta.get("status", 200),
                    headers=meta.get("headers", {}), content=body, from_cache=True,
                )
            if meta.get("etag"):
                conditional["If-None-Match"] = meta["etag"]
            if meta.get("last_modified"):
                conditional["If-Modified-Since"] = meta["last_modified"]

        request_headers = {**(headers or {}), **conditional}
        retrying = Retrying(
            stop=stop_after_attempt(max(1, self.settings.max_retries + 1)),
            wait=self._wait_strategy,
            retry=retry_if_exception_type(httpx.TransportError)
            | retry_if_result(lambda r: isinstance(r, FetchResult) and r.status in RETRY_STATUSES
                              and not r.blocked),
            sleep=self._sleep,
            reraise=False,
            retry_error_callback=lambda state: (
                state.outcome.result() if not state.outcome.failed
                else FetchResult(url=full_url, error=f"{type(state.outcome.exception()).__name__}: "
                                                     f"{state.outcome.exception()}"[:300],
                                 attempts=state.attempt_number)
            ),
        )
        started = time.monotonic()
        try:
            result: FetchResult = retrying(
                self._get_once, full_url, request_headers, untrusted, check_robots, min_interval,
                max_bytes or self.settings.max_response_bytes,
            )
        except Exception as exc:  # malformed URL, decoding errors... never crash a collector
            result = FetchResult(url=full_url, error=f"{type(exc).__name__}: {exc}"[:300])
        result.attempts = max(result.attempts, retrying.statistics.get("attempt_number", 1))
        result.elapsed_ms = int((time.monotonic() - started) * 1000)
        self.stats["requests"] += 1

        if result.status == 304 and cached:
            meta, body = cached
            meta["fetched_at"] = time.time()
            self._cache.touch(cache_key, meta)
            self.stats["revalidated"] += 1
            return FetchResult(
                url=full_url, final_url=meta.get("final_url", full_url), status=meta.get("status", 200),
                headers=meta.get("headers", {}), content=body, from_cache=True,
                elapsed_ms=result.elapsed_ms, attempts=result.attempts,
            )
        if result.ok and use_cache:
            self._cache.store(
                cache_key,
                {
                    "url": full_url,
                    "final_url": result.final_url,
                    "status": result.status,
                    "headers": {k: v for k, v in result.headers.items() if k in ("content-type",)},
                    "etag": result.headers.get("etag"),
                    "last_modified": result.headers.get("last-modified"),
                    "fetched_at": time.time(),
                },
                result.content,
            )
        if not result.ok:
            self.stats["failures"] += 1
        return result

    def _get_once(
        self,
        url: str,
        headers: dict[str, str],
        untrusted: bool,
        check_robots: bool,
        min_interval: float | None,
        max_bytes: int,
    ) -> FetchResult:
        current = url
        for _hop in range(6):
            host = (urlsplit(current).hostname or "").lower()
            self._throttle(host, min_interval)
            with self._client.stream("GET", current, headers=headers) as response:
                if response.is_redirect and response.headers.get("location"):
                    nxt = urljoin(current, response.headers["location"])
                    if untrusted and self.settings.block_private_networks and not is_public_http_url(nxt):
                        return FetchResult(url=url, final_url=nxt, status=response.status_code, blocked="ssrf")
                    if check_robots and urlsplit(nxt).netloc != urlsplit(current).netloc \
                            and not self.robots_allowed(nxt):
                        unreachable = self.robots_unreachable(nxt)
                        return FetchResult(url=url, final_url=nxt, status=response.status_code,
                                           error=f"unreachable: {unreachable}" if unreachable else None,
                                           blocked=None if unreachable else "robots")
                    current = nxt
                    continue
                result = FetchResult(
                    url=url,
                    final_url=str(response.url),
                    status=response.status_code,
                    headers={k.lower(): v for k, v in response.headers.items()},
                )
                declared = int(response.headers.get("content-length") or 0)
                if declared and declared > max_bytes:
                    result.blocked = "too_large"
                    return result
                chunks: list[bytes] = []
                size = 0
                for chunk in response.iter_bytes():
                    size += len(chunk)
                    if size > max_bytes:
                        result.blocked = "too_large"
                        return result
                    chunks.append(chunk)
                result.content = b"".join(chunks)
                retry_after = response.headers.get("retry-after")
                if retry_after:
                    try:
                        result.retry_after = float(retry_after)
                    except ValueError:
                        result.retry_after = None
                if response.status_code in (401, 402):
                    result.blocked = "auth_or_paywall"
                elif response.status_code in (403, 429, 503):
                    sample = result.content[:20000].decode("utf-8", errors="ignore").lower()
                    if any(marker in sample for marker in _PROTECTION_MARKERS):
                        result.blocked = "access_protection"
                elif not 200 <= response.status_code < 300 and response.status_code != 304:
                    result.error = f"HTTP {response.status_code}"
                if response.status_code in RETRY_STATUSES and not result.blocked:
                    result.error = f"HTTP {response.status_code}"
                return result
        return FetchResult(url=url, final_url=current, error="too many redirects")

    def request_json(
        self,
        method: str,
        url: str,
        *,
        headers: dict[str, str] | None = None,
        json_body: Any = None,
        data: dict[str, str] | None = None,
        auth: tuple[str, str] | None = None,
        min_interval: float | None = None,
    ) -> FetchResult:
        """Authenticated API call (no cache, no robots: governed by the API's own terms)."""
        host = (urlsplit(url).hostname or "").lower()
        attempts = 0
        last: FetchResult | None = None
        for attempt in range(max(1, self.settings.max_retries + 1)):
            attempts = attempt + 1
            self._throttle(host, min_interval)
            try:
                response = self._client.request(
                    method, url, headers=headers, json=json_body, data=data, auth=auth
                )
            except httpx.TransportError as exc:
                last = FetchResult(url=url, error=f"{type(exc).__name__}: {exc}"[:300])
            else:
                last = FetchResult(
                    url=url, final_url=str(response.url), status=response.status_code,
                    headers={k.lower(): v for k, v in response.headers.items()},
                    content=response.content,
                )
                if response.status_code not in RETRY_STATUSES:
                    if not 200 <= response.status_code < 300:
                        last.error = f"HTTP {response.status_code}"
                    break
                last.error = f"HTTP {response.status_code}"
                try:
                    last.retry_after = float(response.headers.get("retry-after") or 0) or None
                except ValueError:
                    last.retry_after = None
            if attempt < self.settings.max_retries:
                delay = min(self.settings.backoff_max_seconds,
                            self.settings.backoff_base_seconds * (2 ** attempt))
                if last and last.retry_after:
                    delay = min(self.settings.backoff_max_seconds, max(delay, last.retry_after))
                self._sleep(delay)
        assert last is not None
        last.attempts = attempts
        self.stats["api_requests"] += 1
        return last
