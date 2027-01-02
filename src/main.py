"""Command-line interface: ``python -m src.main <command> [options]``.

Main commands
  run                      full pipeline (collect → rank → research → generate → finalize)
  step <name> --run-id ID  one step (used by the GitHub Actions workflow)
  summary --run-id ID      Markdown job summary of a run
  retention [--dry-run]    retention cleanup only
  index                    rebuild output/index.json and output/dashboard.html
  sources check            verify every source (status, items, robots.txt)
  providers check          AI provider readiness, cost policy, model discovery (--ping to test)
  config check             validate all configuration files
  site-index refresh       refresh the ahi.id.vn article index
  blogger analyze-template analyse a Blogger template XML / page for supported CSS classes
  validate <article_dir>   re-run Python quality checks on an exported article
  dedup calibrate          precision/recall of duplicate thresholds on a labelled dataset
  samples import           import the owner's own posts from the site feed as style samples
  recover                  repair unfinished article writes (journal)
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import time
import warnings
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from src import __version__
from src.core.config import MAX_ARTICLES_CAP, ROOT_DIR, AppConfig, load_config
from src.core.errors import ConfigError, LockHeldError
from src.utils.log import get_logger, setup_logging

log = get_logger("src.main")


# --------------------------------------------------------------------------- helpers
def _opt_str(value: str | None) -> str | None:
    value = (value or "").strip()
    return value or None


def _opt_int(value: str | None) -> int | None:
    value = (value or "").strip()
    return int(value) if value else None


def _attempt(value: str | None) -> int:
    """github.run_attempt (1 = first attempt); anything unparsable counts as a first attempt."""
    try:
        return max(1, int((value or "").strip() or 1))
    except ValueError:
        return 1


def _opt_date(value: str | None) -> date | None:
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise ConfigError(f"Ngày '{value}' không hợp lệ — dùng định dạng YYYY-MM-DD (vd. 2026-11-30).") from exc


def _checked_target_date(value: str | None, config: AppConfig) -> date | None:
    """--date must lie inside the retention window: an older day would be written and then deleted by
    retention in the same run (never committed) while the history index marks the topic as done."""
    target = _opt_date(value)
    if target is None:
        return None
    from src.utils.timeutil import today_local

    today = today_local(config.tz)
    keep_days = config.settings.retention.keep_days
    oldest = today - timedelta(days=keep_days - 1)
    if target > today:
        raise ConfigError(f"Ngày mục tiêu {target.isoformat()} nằm trong tương lai (hôm nay theo "
                          f"{config.tz} là {today.isoformat()}).")
    if target < oldest:
        raise ConfigError(
            f"Ngày mục tiêu {target.isoformat()} cũ hơn thời gian lưu trữ ({keep_days} ngày: "
            f"{oldest.isoformat()} → {today.isoformat()}). Bài viết của ngày này sẽ bị bước dọn dữ liệu xóa ngay "
            "trong lần chạy và không bao giờ được commit — chọn ngày trong khoảng trên.")
    return target


def _bool(value: str | bool | None) -> bool:
    if isinstance(value, bool):
        return value
    return str(value or "").strip().lower() in {"1", "true", "yes", "on"}


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2, default=str))


def _table(rows: list[list[Any]], headers: list[str]) -> str:
    cells = [[str(c) for c in row] for row in rows]
    widths = [max(len(h), *(len(r[i]) for r in cells)) if cells else len(h) for i, h in enumerate(headers)]
    line = "  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True))
    out = [line, "  ".join("-" * w for w in widths)]
    out += ["  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)) for row in cells]
    return "\n".join(out)


def _run_options(args: argparse.Namespace, config: AppConfig, *, check_date: bool = True):
    """Build RunOptions. ``check_date``: validate --date against the retention window — done where a run
    starts (``run``, ``step collect``); later steps must not fail on it (e.g. after local midnight)."""
    from src.pipeline import RunOptions

    return RunOptions(
        category=_opt_str(args.category),
        track=_opt_str(getattr(args, "track", None)),
        target_date=_checked_target_date(args.date, config) if check_date else _opt_date(args.date),
        max_articles=_opt_int(args.max_articles),
        provider=_opt_str(args.provider),
        dry_run=_bool(args.dry_run),
        research_only=_bool(args.research_only),
        trigger=_opt_str(args.trigger) or ("github-actions" if os.environ.get("GITHUB_ACTIONS") else "local"),
        schedule_cron=_opt_str(args.schedule),
        run_attempt=_attempt(args.run_attempt),
        run_id=_opt_str(getattr(args, "run_id", None)),
        stage_mode=_opt_str(args.stage_mode),
        use_lock=not args.no_lock,
    )


def _write_summary(markdown: str, target: str | None) -> None:
    path = target or os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(markdown + "\n")


# --------------------------------------------------------------------------- commands
def cmd_run(config: AppConfig, args: argparse.Namespace) -> int:
    from src.pipeline import EditorialRun

    run = EditorialRun(config, _run_options(args, config))
    report = run.run_all()
    summary = run.summary_markdown()
    print(summary)
    _write_summary(summary, args.summary_file)
    return 0 if report.status in ("success", "partial", "skipped") else 1


def cmd_step(config: AppConfig, args: argparse.Namespace) -> int:
    from src.pipeline import EditorialRun

    options = _run_options(args, config, check_date=args.name == "collect")
    if not options.run_id:
        raise ConfigError("step cần --run-id để chia sẻ trạng thái giữa các bước")
    run = EditorialRun(config, options)
    if args.name == "finalize":
        error = RuntimeError(args.failed_step) if _opt_str(args.failed_step) else None
        report = run.finalize(error=error)
        _print_json({"status": report.status, "articles": len(report.articles)})
        return 0
    with run.lock():
        result = getattr(run, args.name)()
    run.http.close()
    _print_json(result)
    return 0


def cmd_summary(config: AppConfig, args: argparse.Namespace) -> int:
    from src.exporters.summary import run_summary_markdown
    from src.storage.state import RunStateStore

    data = RunStateStore(config.path("state_dir"), args.run_id).load("report.json")
    if not isinstance(data, dict):
        reports = sorted(config.path("reports_dir").rglob(f"run-{args.run_id}.json"))
        data = json.loads(reports[-1].read_text(encoding="utf-8")) if reports else None
    if not isinstance(data, dict):
        print(f"Không tìm thấy báo cáo cho run {args.run_id}")
        return 1
    markdown = run_summary_markdown(data)
    print(markdown)
    _write_summary(markdown, args.output)
    return 0


def cmd_retention(config: AppConfig, args: argparse.Namespace) -> int:
    from src.storage.retention import RetentionManager
    from src.storage.state import RunStateStore

    run_id = _opt_str(args.run_id)
    protect = None
    if run_id:  # ngày mục tiêu của lần chạy đang commit: không bao giờ bị dọn (chạy qua nửa đêm với --date cũ)
        report = RunStateStore(config.path("state_dir"), run_id).load("report.json")
        try:
            protect = date.fromisoformat(str(report.get("target_date"))[:10]) if isinstance(report, dict) else None
        except ValueError:
            protect = None
    result = RetentionManager(config).run(dry_run=args.dry_run, today=_opt_date(args.date), protect=protect)
    for action in result.actions:
        print(f"{'[dry-run] ' if args.dry_run else ''}{action.kind:10} {action.path}  ({action.reason})")
    summary = result.summary()
    if run_id:
        # Bước "finalize" của cùng lần chạy dùng lại kết quả này thay vì dọn lần thứ hai (khi đó báo cáo luôn 0/0).
        RunStateStore(config.path("state_dir"), run_id).save("retention.json", summary)
    _print_json(summary)
    return 0


def cmd_index(config: AppConfig, _args: argparse.Namespace) -> int:
    from src.exporters.dashboard import write_dashboard
    from src.exporters.index import write_index

    index = write_index(config)
    path = write_dashboard(config, index)
    print(f"index.json: {index['stats']['articles_total']} bài, {len(index['research'])} chủ đề nghiên cứu; "
          f"dashboard: {path}")
    return 0


def cmd_sources(config: AppConfig, args: argparse.Namespace) -> int:
    from src.collectors.base import CollectorContext
    from src.collectors.registry import run_collection
    from src.utils.fileio import atomic_write_json
    from src.utils.http import HttpClient
    from src.utils.timeutil import isoformat, utcnow

    sources = [s for s in config.sources if (args.all or s.enabled) and (not args.id or s.id in args.id)]
    if args.all:
        sources = [s.model_copy(update={"enabled": True}) for s in sources]
    http = HttpClient(config.settings.http, config.path("cache_dir"))
    ctx = CollectorContext(config, http, utcnow(), config.path("state_dir"), dry_run=True)
    result = run_collection(ctx, sources, use_circuit_breaker=False)
    rows = []
    report = {}
    by_id = {s.id: s for s in sources}
    for res in result.results:
        src = by_id.get(res.source_id)
        robots = "-"
        if src and src.method in ("rss", "sitemap", "html", "jsonld"):
            robots = http.robots_status(src.url)  # allowed | disallowed | unreachable (lỗi mạng)
        rows.append([res.source_id, src.method if src else "-", res.status, res.items, f"{res.elapsed_ms}ms", robots,
                     (res.message or "")[:70]])
        report[res.source_id] = {"status": res.status, "items": res.items, "robots": robots,
                                 "message": res.message, "checked_at": isoformat(utcnow())}
    http.close()
    print(_table(rows, ["source", "method", "status", "items", "time", "robots.txt", "message"]))
    atomic_write_json(config.path("state_dir") / "source-check.json", report)
    ok = len([r for r in result.results if r.status in ("ok", "empty")])
    print(f"\n{ok}/{len(result.results)} nguồn hoạt động. Kết quả lưu tại data/state/source-check.json")
    return 0


def cmd_providers(config: AppConfig, args: argparse.Namespace) -> int:
    from src.ai_providers.base import AIRequest
    from src.ai_providers.cost import CostGuard
    from src.ai_providers.registry import build_providers
    from src.ai_providers.router import ProviderRouter
    from src.ai_providers.usage import UsageTracker

    providers, statuses = build_providers(config)
    usage = UsageTracker(config.path("state_dir") / "ai-usage.json", cost_timezone=config.tz)
    guard = CostGuard()
    by_id = {p.id: p for p in providers}
    rows = []
    for status in statuses:
        provider = by_id.get(status.id)
        model = limits = policy = "-"
        exhausted = usage.exhausted(status.id)[1] or ""
        if provider:
            policy = guard.policy_block(provider) or "OK"
            if policy == "OK" or args.list_models:
                try:
                    model = provider.resolve_model()
                    ctx_w, out_w = provider.limits_for(model)
                    limits = f"{ctx_w}/{out_w}"
                except Exception as exc:
                    model = f"lỗi: {exc}"[:60]
            if args.list_models:
                names = [m.id for m in provider.models()][:40]
                print(f"\n[{status.id}] {len(provider.models())} model: {', '.join(names)}")
                if provider.discovery_error:
                    print(f"  discovery error: {provider.discovery_error}")
        rows.append([status.id, status.cost_model, "yes" if status.configured else "no",
                     status.reason or policy, model, limits, exhausted])
    print(_table(rows, ["provider", "cost_model", "configured", "status/policy", "model", "ctx/out", "quota"]))
    for provider in providers:
        if not provider.cfg.model_limits:
            continue
        print(f"\nHạn mức theo model ({provider.id}, reset theo {provider.cfg.quota_reset_timezone}):")
        limit_rows = []
        for key, lim in provider.cfg.model_limits.items():
            used = "" if key.startswith("re:") else str(usage.model_requests_today(provider.cfg, key))
            limit_rows.append([key, "-" if lim.rpm is None else str(lim.rpm), "-" if lim.tpm is None else str(lim.tpm),
                               "-" if lim.rpd is None else str(lim.rpd), used])
        print(_table(limit_rows, ["model", "RPM", "TPM", "RPD", "đã dùng hôm nay"]))
    print("\nChỉ dùng Gemini API free tier — GEMINI_API_KEY phải thuộc Google Cloud project KHÔNG bật billing.")
    if args.ping:
        router = ProviderRouter(config, providers, usage, preferred=_opt_str(args.provider))
        request = AIRequest(system="Bạn là trợ lý kiểm tra kết nối. Trả lời đúng một từ.",
                            user="Trả lời: OK", max_output_tokens=16, stage="ping")
        started = time.monotonic()
        try:
            response = router.generate(request)
            print(f"\nPING OK: {response.provider}/{response.model} trong {int((time.monotonic() - started) * 1000)}ms "
                  f"-> {response.text.strip()[:40]!r}")
        except Exception as exc:
            print(f"\nPING thất bại: {exc}")
            usage.save()
            return 1
        usage.save()
    return 0


def cmd_config(config: AppConfig, _args: argparse.Namespace) -> int:
    from src.editorial.prompts import PromptLibrary

    PromptLibrary(config.path("prompts_dir"))
    summary = config.summary()
    summary["prompts"] = "OK"
    _print_json(summary)
    return 0


def cmd_site_index(config: AppConfig, _args: argparse.Namespace) -> int:
    from src.seo.site_index import SiteIndex
    from src.utils.http import HttpClient

    http = HttpClient(config.settings.http, config.path("cache_dir"))
    site = SiteIndex(config.settings.site_index, config.path("history_dir")).refresh(http, force=True)
    http.close()
    for post in site.posts[:20]:
        print(f"- {post.title}  <{post.url}>  {', '.join(post.labels)}")
    print(f"\n{len(site.posts)} bài (nguồn: {site.source}), lưu tại data/history/site-index.json")
    return 0


def cmd_blogger(config: AppConfig, args: argparse.Namespace) -> int:
    from src.exporters.blogger_template import analyze_template, compare_with_config
    from src.utils.http import HttpClient

    source = args.source
    if source.startswith(("http://", "https://")):
        http = HttpClient(config.settings.http, config.path("cache_dir"))
        result = http.get(source, cache_ttl_minutes=60)
        http.close()
        if not result.ok:
            print(f"Không tải được {source}: {result.describe()}")
            return 1
        text = result.text
    else:
        text = Path(source).read_text(encoding="utf-8")
    analysis = analyze_template(text)
    comparison = compare_with_config(analysis, config.blogger)
    _print_json({"analysis": {k: v for k, v in analysis.items() if k != "classes"},
                 "classes_sample": analysis["classes"][:80], **comparison})
    return 0 if not comparison["missing_in_template"] else 1


def cmd_validate(config: AppConfig, args: argparse.Namespace) -> int:
    from src.exporters.markdown import article_body_from_document
    from src.seo.meta import check_meta_description
    from src.seo.slug import is_valid_slug
    from src.seo.title import check_title
    from src.utils.fileio import read_json
    from src.utils.text import count_markdown_words
    from src.validation.citations import URL, strip_code
    from src.validation.code_validator import validate_code_blocks
    from src.validation.html_validator import heading_problems, validate_html

    folder = Path(args.article_dir)
    meta = read_json(folder / "metadata.json", default={}) or {}
    research = read_json(folder / "research.json", default={}) or {}
    markdown = (folder / "article.md").read_text(encoding="utf-8")
    html = (folder / "article.html").read_text(encoding="utf-8")
    e = config.settings.editorial
    # Bỏ front matter, dòng "# Tiêu đề" (Blogger tự hiển thị H1) và ghi chú trạng thái do exporter thêm vào.
    body = article_body_from_document(markdown)
    sources = research.get("sources", [])
    allowed = {s.get("canonical_url") for s in sources} | {s.get("url") for s in sources}
    site = read_json(config.path("history_dir") / "site-index.json", default={}) or {}
    allowed |= {p.get("url") for p in site.get("posts", [])}
    urls = [u.rstrip(".,;:)") for u in URL.findall(strip_code(body))]
    unknown_urls = sorted({u for u in urls if u not in allowed})
    meta_check = check_meta_description(meta.get("meta_description"), min_len=e.meta_description_min,
                                        max_len=e.meta_description_max, primary_keyword=meta.get("primary_keyword"))
    title = check_title(meta.get("title"), preferred_min=e.title_preferred_min, preferred_max=e.title_preferred_max)
    words = count_markdown_words(body)
    report = {
        "word_count": words, "word_count_ok": e.word_count_min <= words <= e.word_count_max,
        "meta_description_length": meta_check.length, "meta_ok": meta_check.valid, "meta_problems": meta_check.problems,
        "title_ok": title.valid, "title_problems": title.problems + title.warnings,
        "slug_ok": is_valid_slug(meta.get("slug")),
        "html_problems": validate_html(html), "heading_problems": heading_problems(body),
        "code": [{"index": r.index, "language": r.language, "status": r.status, "message": r.message}
                 for r in validate_code_blocks(body)],
        "urls_not_in_sources_or_site": unknown_urls,
    }
    _print_json(report)
    ok = report["word_count_ok"] and report["meta_ok"] and report["title_ok"] and report["slug_ok"] \
        and not report["html_problems"] and not unknown_urls
    return 0 if ok else 1


def cmd_calibrate(config: AppConfig, args: argparse.Namespace) -> int:
    from src.deduplication.calibration import calibrate

    dataset = Path(args.dataset) if args.dataset else ROOT_DIR / "tests" / "fixtures" / "dedup_pairs.jsonl"
    _print_json(calibrate(dataset, config.settings.deduplication))
    return 0


def cmd_samples(config: AppConfig, args: argparse.Namespace) -> int:
    from bs4 import BeautifulSoup

    from src.seo.slug import slug_from_url, slugify
    from src.utils.fileio import atomic_write_text
    from src.utils.http import HttpClient

    feed_url = args.feed_url or config.settings.site_index.feed_url
    http = HttpClient(config.settings.http, config.path("cache_dir"))
    sep = "&" if "?" in feed_url else "?"
    result = http.get(f"{feed_url}{sep}max-results={args.max_posts}", cache_ttl_minutes=30)
    http.close()
    if not result.ok:
        print(f"Không tải được feed: {result.describe()}")
        return 1
    entries = result.json().get("feed", {}).get("entry", [])
    folder = config.path("samples_dir")
    saved = 0
    for entry in entries[: args.max_posts]:
        title = (entry.get("title") or {}).get("$t", "")
        link = next((lk.get("href") for lk in entry.get("link", []) if lk.get("rel") == "alternate"), "")
        soup = BeautifulSoup((entry.get("content") or {}).get("$t", ""), "lxml")
        lines = [f"# {title}", ""]
        for node in soup.find_all(["h2", "h3", "h4", "p", "li", "blockquote", "pre"]):
            text = node.get_text(" ", strip=True)
            if not text:
                continue
            if node.name in ("h2", "h3", "h4"):
                lines.append("#" * int(node.name[1]) + " " + text)
            elif node.name == "li":
                lines.append(f"- {text}")
            elif node.name == "blockquote":
                lines.append(f"> {text}")
            elif node.name == "pre":
                lines.append("```\n" + node.get_text() + "\n```")
            else:
                lines.append(text)
            lines.append("")
        name = slug_from_url(link) if link else slugify(title)
        atomic_write_text(folder / f"{name}.md", "\n".join(lines).strip() + "\n")
        saved += 1
        print(f"Đã lưu mẫu: {folder / (name + '.md')}")
    print(f"{saved} bài mẫu từ {feed_url}")
    return 0


def cmd_recover(config: AppConfig, _args: argparse.Namespace) -> int:
    from src.storage.articles import ArticleStore
    from src.storage.history import HistoryIndex

    store = ArticleStore(config.path("articles_dir"), config.path("staging_dir"), config.path("state_dir"),
                         HistoryIndex(config.path("history_dir")))
    actions = store.recover()
    print("\n".join(actions) or "Không có giao dịch dang dở.")
    return 0


# --------------------------------------------------------------------------- parser
def cmd_tracks(config: AppConfig, args: argparse.Namespace) -> int:
    from src.ranking.tracks import count_written_recent, count_written_today, plan_slots
    from src.utils.timeutil import today_local

    tracks = config.tracks
    if not tracks.active:
        print("Tuyến nội dung đang tắt (config/tracks.yaml không có hoặc enabled: false) — pipeline chạy như cũ "
              "(chỉ tin trong ngày).")
        return 0
    target = _opt_date(args.date) or today_local(config.tz)
    max_articles = _opt_int(args.max_articles)
    total = config.settings.run.max_articles_per_run if max_articles is None else max_articles
    written = count_written_today(config.path("articles_dir"), target, tracks.default_track)
    recent = count_written_recent(config.path("articles_dir"), target, tracks.default_track,
                                  config.settings.retention.keep_days - 1)
    plan = plan_slots(tracks, total, written, written_recent=recent)
    rows = [[t.id, t.name_vi, f"{t.window_hours}h", "evergreen" if t.evergreen else "tin mới",
             ", ".join(t.categories) or "(mọi danh mục)", f"{written.get(t.id, 0)}/{t.max_per_day}",
             recent.get(t.id, 0), plan.quotas.get(t.id, 0)] for t in tracks.enabled_tracks()]
    print(f"Ngày {target.isoformat()} — tối đa {max(0, min(MAX_ARTICLES_CAP, total))} bài/lần chạy; fallback: "
          f"{'bật' if tracks.allocation.fallback else 'tắt'}")
    print(_table(rows, ["id", "tên", "cửa sổ", "loại", "danh mục", "hôm nay", "ngày trước", "suất lần tới"]))
    return 0


def _add_run_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--category", default=None, help="chỉ xử lý một danh mục (id trong categories.yaml)")
    parser.add_argument("--track", default=None,
                        help="chỉ viết cho một tuyến nội dung (id trong config/tracks.yaml, vd blogger-template)")
    parser.add_argument("--date", default=None, help="ngày mục tiêu YYYY-MM-DD (mặc định: hôm nay, Asia/Ho_Chi_Minh)")
    parser.add_argument("--max-articles", default=None, help=f"số bài tối đa (0-{MAX_ARTICLES_CAP})")
    parser.add_argument("--provider", default=None, help="ưu tiên provider (vd gemini) hoặc chỉ dùng nó (gemini!)")
    parser.add_argument("--dry-run", nargs="?", const="true", default="false",
                        help="thu thập & xếp hạng, không gọi AI, không ghi output/history")
    parser.add_argument("--research-only", nargs="?", const="true", default="false",
                        help="chỉ nghiên cứu (dossier), không viết bài")
    parser.add_argument("--stage-mode", default=None, choices=[None, "", "full", "economy", "auto"])
    parser.add_argument("--trigger", default=None, help="schedule | workflow_dispatch | local")
    parser.add_argument("--schedule", default=None, help="biểu thức cron đã kích hoạt (github.event.schedule)")
    parser.add_argument("--run-attempt", default="1",
                        help="github.run_attempt — lần chạy lại (>1) không bị ghi nhận là chạy trễ lịch")
    parser.add_argument("--no-lock", action="store_true", help="không dùng khóa cục bộ (đã có concurrency của CI)")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m src.main", description="aHí Editorial Intelligence")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--log-level", default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("run", help="chạy toàn bộ pipeline")
    _add_run_args(p)
    p.add_argument("--run-id", default=None)
    p.add_argument("--summary-file", default=None, help="ghi Markdown tóm tắt vào tệp (ngoài $GITHUB_STEP_SUMMARY)")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("step", help="chạy một bước của pipeline")
    p.add_argument("name", choices=["collect", "rank", "research", "generate", "finalize"])
    p.add_argument("--run-id", required=True)
    p.add_argument("--failed-step", default=None, help="(finalize) tên bước đã lỗi trước đó")
    _add_run_args(p)
    p.set_defaults(func=cmd_step)

    p = sub.add_parser("summary", help="in/ghi Job Summary của một lần chạy")
    p.add_argument("--run-id", required=True)
    p.add_argument("--output", default=None)
    p.set_defaults(func=cmd_summary)

    p = sub.add_parser("retention", help="dọn dữ liệu hết hạn")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--date", default=None, help="giả lập ngày hiện tại (kiểm thử)")
    p.add_argument("--run-id", default=None,
                   help="lưu kết quả vào data/state/runs/<run-id>/retention.json cho bước finalize của lần chạy")
    p.set_defaults(func=cmd_retention)

    sub.add_parser("index", help="dựng lại index.json và dashboard").set_defaults(func=cmd_index)

    p = sub.add_parser("sources", help="quản lý nguồn")
    p.add_argument("action", choices=["check"])
    p.add_argument("--id", nargs="*", default=None)
    p.add_argument("--all", action="store_true", help="kiểm tra cả nguồn đang tắt")
    p.set_defaults(func=cmd_sources)

    p = sub.add_parser("providers", help="kiểm tra AI provider")
    p.add_argument("action", choices=["check"])
    p.add_argument("--ping", action="store_true", help="gửi 1 request rất nhỏ để xác minh key (tốn 1 request quota)")
    p.add_argument("--list-models", action="store_true")
    p.add_argument("--provider", default=None)
    p.set_defaults(func=cmd_providers)

    p = sub.add_parser("config", help="kiểm tra cấu hình")
    p.add_argument("action", choices=["check"])
    p.set_defaults(func=cmd_config)

    p = sub.add_parser("site-index", help="chỉ mục bài viết ahi.id.vn")
    p.add_argument("action", choices=["refresh"])
    p.set_defaults(func=cmd_site_index)

    p = sub.add_parser("blogger", help="công cụ Blogger")
    p.add_argument("action", choices=["analyze-template"])
    p.add_argument("source", help="đường dẫn tệp template XML hoặc URL trang")
    p.set_defaults(func=cmd_blogger)

    p = sub.add_parser("validate", help="kiểm tra lại một bài đã xuất")
    p.add_argument("article_dir")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("dedup", help="chống trùng lặp")
    p.add_argument("action", choices=["calibrate"])
    p.add_argument("--dataset", default=None)
    p.set_defaults(func=cmd_calibrate)

    p = sub.add_parser("samples", help="bài mẫu văn phong")
    p.add_argument("action", choices=["import"])
    p.add_argument("--max-posts", type=int, default=3)
    p.add_argument("--feed-url", default=None)
    p.set_defaults(func=cmd_samples)

    sub.add_parser("recover", help="phục hồi giao dịch ghi bài dang dở").set_defaults(func=cmd_recover)

    p = sub.add_parser("tracks", help="xem tuyến nội dung và kế hoạch chia suất cho lần chạy kế tiếp")
    p.add_argument("--date", default=None, help="ngày mục tiêu YYYY-MM-DD (mặc định: hôm nay)")
    p.add_argument("--max-articles", default=None, help=f"số bài tối đa (0-{MAX_ARTICLES_CAP})")
    p.set_defaults(func=cmd_tracks)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        with contextlib.suppress(AttributeError, ValueError):
            stream.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
    warnings.filterwarnings("ignore", message=".*SOCKS support.*")
    args = build_parser().parse_args(argv)
    try:
        from dotenv import load_dotenv

        load_dotenv(ROOT_DIR / ".env", override=False)
    except ImportError:  # pragma: no cover
        pass
    setup_logging(args.log_level)
    try:
        config = load_config()
        for warning in config.warnings:
            log.warning(warning)
        return int(args.func(config, args) or 0)
    except ConfigError as exc:
        log.error("Lỗi cấu hình: %s", exc)
        return 2
    except LockHeldError as exc:
        log.error("%s", exc)
        return 3


if __name__ == "__main__":
    sys.exit(main())
