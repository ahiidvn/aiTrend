"""Collector registry and orchestration with per-source isolation and circuit breaker."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

from src.collectors.apis import (
    DevToCollector,
    GitHubSearchCollector,
    HackerNewsCollector,
    ProductHuntCollector,
    RedditCollector,
)
from src.collectors.base import BaseCollector, CollectorContext
from src.collectors.listing import HtmlListingCollector, JsonLdListingCollector, SitemapCollector
from src.collectors.rss import RSSCollector
from src.collectors.trends import GoogleTrendsCollector
from src.core.config import METHOD_PRIORITY, SourceConfig
from src.core.errors import CollectorError
from src.core.models import CollectedItem, SourceRunResult, TrendingQuery
from src.utils.fileio import atomic_write_json, read_json
from src.utils.log import get_logger
from src.utils.timeutil import isoformat, parse_iso

log = get_logger(__name__)

COLLECTORS: dict[str, type[BaseCollector]] = {
    "rss": RSSCollector,
    "hn_algolia": HackerNewsCollector,
    "devto": DevToCollector,
    "github_search": GitHubSearchCollector,
    "reddit": RedditCollector,
    "producthunt_api": ProductHuntCollector,
    "google_trends": GoogleTrendsCollector,
    "sitemap": SitemapCollector,
    "jsonld_listing": JsonLdListingCollector,
    "html_listing": HtmlListingCollector,
}
# Nguồn dạng danh sách trending có thể được nhận vì đang nổi bật tại thời điểm thu thập. Mặc định để trống:
# chính sách biên tập chỉ dùng nội dung xuất bản/tạo trong 24 giờ trước lúc chạy (repo GitHub lọc theo ngày tạo).
OBSERVED_COLLECTORS: set[str] = set()
CIRCUIT_FAILURES = 3
CIRCUIT_COOLDOWN_HOURS = 12
# Phần lớn nguồn lỗi KẾT NỐI trong cùng lần chạy = mạng của máy chạy hỏng, không phải lỗi từng nguồn.
NETWORK_DOWN_MIN_SOURCES = 3
NETWORK_DOWN_RATIO = 0.6


@dataclass
class CollectionResult:
    items: list[CollectedItem] = field(default_factory=list)
    results: list[SourceRunResult] = field(default_factory=list)
    trends: list[TrendingQuery] = field(default_factory=list)
    trends_available: bool = False
    observed_sources: set[str] = field(default_factory=set)

    def summary(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for res in self.results:
            counts[res.status] = counts.get(res.status, 0) + 1
        return counts

    def failure_report(self) -> dict[str, object]:
        """How many attempted content sources failed and how many of those were network failures.

        ``network_down`` is True when most attempted sources failed for connection reasons — the run
        should then fail loudly instead of reporting "no new content today" (``skipped``, exit 0)."""
        attempted = [r for r in self.results if r.status != "skipped"]
        failed = [r for r in attempted if r.status in ("failed", "blocked")]
        network = [r for r in failed if is_network_message(r.message)]
        ratio = len(failed) / len(attempted) if attempted else 0.0
        return {
            "attempted": len(attempted), "failed": len(failed), "network": len(network),
            "failed_ratio": round(ratio, 3),
            "network_down": len(network) >= NETWORK_DOWN_MIN_SOURCES
            and len(network) >= NETWORK_DOWN_RATIO * len(attempted),
        }


class SourceHealth:
    """Persistent per-source health (data/state/source-health.json)."""

    def __init__(self, path: Path):
        self.path = path
        self.data: dict[str, dict] = read_json(path, default={}) or {}

    def is_open(self, source_id: str, now) -> bool:
        entry = self.data.get(source_id) or {}
        until = parse_iso(entry.get("disabled_until"))
        return bool(until and until > now)

    def record(self, source_id: str, ok: bool, message: str | None, now) -> None:
        entry = self.data.setdefault(source_id, {"consecutive_failures": 0})
        entry["last_checked"] = isoformat(now)
        if ok:
            entry.update(consecutive_failures=0, last_success=isoformat(now), last_error=None,
                         disabled_until=None)
            return
        entry["consecutive_failures"] = int(entry.get("consecutive_failures", 0)) + 1
        entry["last_error"] = (message or "")[:300]
        if entry["consecutive_failures"] >= CIRCUIT_FAILURES:
            entry["disabled_until"] = isoformat(now + timedelta(hours=CIRCUIT_COOLDOWN_HOURS))

    def save(self) -> None:
        atomic_write_json(self.path, self.data)


_NETWORK_MARKERS = ("unreachable", "không kết nối được", "connecterror", "connecttimeout", "readtimeout",
                    "writetimeout", "pooltimeout", "timeoutexception", "networkerror", "proxyerror",
                    "remoteprotocolerror", "readerror", "writeerror", "name or service not known",
                    "getaddrinfo failed", "temporary failure in name resolution")


def is_network_message(message: str | None) -> bool:
    text = (message or "").lower()
    return text.startswith("lỗi mạng") or any(marker in text for marker in _NETWORK_MARKERS)


def _status_for(exc: Exception) -> str:
    """"blocked" only for real refusals (robots.txt disallow, paywall, bot protection); a robots.txt that
    could not be FETCHED (network down, 5xx) or any connection error is a failure, not a block."""
    text = str(exc)
    if is_network_message(text):
        return "failed"
    return "blocked" if "blocked" in text or "bị chặn" in text else "failed"


def _message_for(exc: Exception) -> str:
    text = str(exc)
    return f"lỗi mạng: {text}" if is_network_message(text) and not text.startswith("lỗi mạng") else text


def source_hosts(source: SourceConfig) -> list[str]:
    """Hostnames a source's collector actually requests (rate limits are keyed by hostname)."""
    hosts = [source.domain.lower()]
    for url in (source.url, *(source.options.get("rate_limit_hosts") or [])):
        host = (urlsplit(str(url)).hostname or "").lower() if "://" in str(url) else str(url).lower()
        if host and host not in hosts:
            hosts.append(host)
    return hosts


def run_collection(
    ctx: CollectorContext,
    sources: list[SourceConfig],
    *,
    category: str | None = None,
    use_circuit_breaker: bool = True,
) -> CollectionResult:
    out = CollectionResult()
    health = SourceHealth(ctx.state_dir / "source-health.json")
    failures: list[tuple[str, str]] = []  # ghi vào circuit breaker sau khi biết có phải mất mạng toàn cục không
    ordered = sorted(sources, key=lambda s: (METHOD_PRIORITY.get(s.method, 9), -s.priority))
    for source in ordered:
        started = time.monotonic()
        if not source.enabled:
            continue
        if category and source.role == "content" and category not in source.categories:
            continue
        missing = source.missing_env(ctx.config.env)
        if missing:
            out.results.append(SourceRunResult(source_id=source.id, status="skipped", method=source.method,
                                               message=f"thiếu biến môi trường {', '.join(missing)}"))
            continue
        if use_circuit_breaker and health.is_open(source.id, ctx.now):
            out.results.append(SourceRunResult(source_id=source.id, status="skipped", method=source.method,
                                               message="tạm ngưng do lỗi liên tiếp (circuit breaker)"))
            continue
        collector_cls = COLLECTORS.get(source.collector)
        if collector_cls is None:
            out.results.append(SourceRunResult(source_id=source.id, status="failed",
                                               message=f"collector không tồn tại: {source.collector}"))
            continue
        # Giới hạn tốc độ áp cho đúng host thực sự được gọi (vd. www.anthropic.com, hn.algolia.com,
        # oauth.reddit.com) — không chỉ cho "domain" hiển thị của nguồn.
        for host in source_hosts(source):
            ctx.http.set_host_rate(host, source.rate_limit.requests_per_minute)
        try:
            # Khởi tạo trong try: tùy chọn sai kiểu của MỘT nguồn (max_items: "30x") không được dừng cả lần thu thập.
            collector = collector_cls(source, ctx)
            if source.role == "signal":
                trends = collector.collect_trends()
                out.trends.extend(trends)
                out.trends_available = out.trends_available or bool(trends)
                count = len(trends)
            else:
                items = collector.collect()
                seen: set[str] = set()
                unique = [i for i in items if not (i.id in seen or seen.add(i.id))]
                out.items.extend(unique)
                count = len(unique)
                if source.collector in OBSERVED_COLLECTORS:
                    out.observed_sources.add(source.id)
            status = "ok" if count else "empty"
            health.record(source.id, True, None, ctx.now)
            out.results.append(SourceRunResult(
                source_id=source.id, status=status, items=count, method=source.method,
                elapsed_ms=int((time.monotonic() - started) * 1000)))
        except CollectorError as exc:
            message = _message_for(exc)
            log.warning("Nguồn %s lỗi: %s", source.id, message)
            failures.append((source.id, message))
            out.results.append(SourceRunResult(
                source_id=source.id, status=_status_for(exc), message=message[:300], method=source.method,
                elapsed_ms=int((time.monotonic() - started) * 1000)))
        except Exception as exc:  # một nguồn lỗi không được làm hỏng cả lần chạy
            log.exception("Nguồn %s lỗi không mong đợi", source.id)
            message = f"{type(exc).__name__}: {exc}"
            failures.append((source.id, message))
            out.results.append(SourceRunResult(
                source_id=source.id, status="failed", message=_message_for(exc)[:300],
                method=source.method, elapsed_ms=int((time.monotonic() - started) * 1000)))
    report = out.failure_report()
    if report["network_down"]:
        log.error("Mất kết nối mạng: %s/%s nguồn lỗi kết nối — không tính vào circuit breaker từng nguồn",
                  report["network"], report["attempted"])
    for source_id, message in failures:
        if not (report["network_down"] and is_network_message(message)):
            health.record(source_id, False, message, ctx.now)
    if not ctx.dry_run:
        health.save()
    return out
