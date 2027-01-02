"""Markdown editorial dashboard (output/README.md).

GitHub renders a folder's README.md automatically, so opening ``output/`` in the repository
web UI shows this page — also for private repositories, where GitHub Pages may be
unavailable. Built from the same ``index.json`` data as dashboard.html; links are relative
to ``output/``. Text from sources/AI is escaped so it cannot break the Markdown tables.
"""

from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path
from typing import Any

from src.core.config import AppConfig
from src.utils.fileio import atomic_write_text
from src.utils.timeutil import get_tz, parse_iso

STATUS = {"draft": "✅ Đạt chuẩn (draft)", "needs_review": "📝 Cần biên tập", "rejected": "⛔ Bị loại"}
RESEARCH_STATUS = {"researched": "🔎 Đã nghiên cứu", "pending_ai": "⏳ Chờ AI", "skipped": "⏭️ Bỏ qua",
                   "insufficient_research": "📉 Thiếu nguồn", "rejected": "⛔ Bị loại"}
FILE_LABELS = (("article.html", "HTML Blogger"), ("metadata.json", "Metadata"),
               ("quality-report.json", "Chất lượng"), ("research.json", "Nghiên cứu"))


def _plain(value: Any, limit: int = 220) -> str:
    text = " ".join(str(value if value is not None else "").split())
    return text[: limit - 1].rstrip() + "…" if len(text) > limit else text


def _text(value: Any, limit: int = 220) -> str:
    """Single-line, table-safe Markdown text."""
    text = _plain(value, limit)
    for char, escaped in (("\\", "\\\\"), ("|", "\\|"), ("<", "&lt;"), (">", "&gt;"), ("[", "\\["), ("]", "\\]"),
                          ("*", "\\*"), ("_", "\\_"), ("`", "\\`")):
        text = text.replace(char, escaped)
    return text or "—"


def _html(value: Any, limit: int = 220) -> str:
    """Text inside raw HTML (e.g. <summary>): entity-escaped, brackets neutralised."""
    return html.escape(_plain(value, limit)).replace("[", "&#91;").replace("]", "&#93;") or "—"


def _safe_url(url: Any) -> bool:
    text = str(url or "")
    return text.startswith(("https://", "http://")) and not any(c in text for c in "<> \n")


def _link(label: str, rel: str | None) -> str:
    return f"[{label}](<{rel}>)" if rel else label


def _num(value: Any) -> str:
    return "—" if value is None or value == "" else str(value)


def _report_md(run: dict[str, Any]) -> str | None:
    report = run.get("report") or ""
    return report[: -len(".json")] + ".md" if report.endswith(".json") else None


def _local(value: Any, tz: str, fmt: str = "%d/%m/%Y %H:%M") -> str:
    moment = parse_iso(str(value)) if value else None
    return moment.astimezone(get_tz(tz)).strftime(fmt) if moment else "—"


def _duration(run: dict[str, Any]) -> str:
    start, end = parse_iso(str(run.get("started_at") or "")), parse_iso(str(run.get("finished_at") or ""))
    if not start or not end or end < start:
        return "—"
    minutes, seconds = divmod(int((end - start).total_seconds()), 60)
    return f"{minutes}m {seconds:02d}s"


def _day(value: str) -> str:
    try:
        return datetime.strptime(value, "%Y-%m-%d").strftime("%d/%m/%Y")
    except ValueError:
        return value


def build_markdown_dashboard(config: AppConfig, index: dict[str, Any]) -> str:
    tz = index.get("timezone") or config.tz
    site = index.get("site") or {}
    stats = index.get("stats") or {}
    articles: list[dict[str, Any]] = index.get("articles") or []
    research: list[dict[str, Any]] = index.get("research") or []
    runs: list[dict[str, Any]] = index.get("runs") or []
    by_status = stats.get("by_status") or {}
    lines = [
        f"# 📊 Bảng tin biên tập — {_text(site.get('name') or 'aHí Editorial Intelligence')}",
        "",
        f"> Tự động cập nhật sau mỗi lần chạy · Cập nhật lúc **{_local(index.get('generated_at'), tz)}** (giờ Việt "
        f"Nam) · Giữ bài của {index.get('retention_days', 3)} ngày gần nhất.",
        "> Dashboard tương tác: [dashboard.html](dashboard.html) — tải về (Download raw file) rồi mở bằng trình "
        "duyệt, hoặc xem qua GitHub Pages nếu đã bật.",
        "> Mọi bài là **bản nháp**: hãy kiểm duyệt dữ kiện, số liệu, trích dẫn và code trước khi đăng lên Blogger.",
        "",
        "## Tổng quan",
        "",
        "| Bài viết | Đạt chuẩn | Cần biên tập | Bị loại | Chủ đề đã nghiên cứu | Quality trung bình |",
        "|---:|---:|---:|---:|---:|---:|",
        f"| {stats.get('articles_total', 0)} | {by_status.get('draft', 0)} | {by_status.get('needs_review', 0)} | "
        f"{by_status.get('rejected', 0)} | {stats.get('topics_researched', 0)} | "
        f"{stats.get('avg_quality') if stats.get('avg_quality') is not None else '—'} "
        f"(ngưỡng {stats.get('quality_threshold', 85)}) |",
        "",
        "## Lần chạy gần nhất",
        "",
    ]
    last = index.get("last_run")
    if last:
        providers = ", ".join(f"{_text(p.get('provider'))}: {p.get('requests', 0)} request"
                              for p in last.get("providers") or []) or "không gọi AI"
        lines += [
            f"- **Thời gian:** {_local(last.get('started_at'), tz)} → {_local(last.get('finished_at'), tz, '%H:%M')} "
            f"({_duration(last)}) · **Kích hoạt:** {_text(last.get('trigger'))} · **Trạng thái:** "
            f"{_text(last.get('status'))}",
            f"- **Ứng viên:** {last.get('candidates', 0)} ({_text(last.get('window') or '—')}) · **Cụm chủ đề:** "
            f"{last.get('clusters', 0)} · **Bài mới:** {last.get('articles', 0)} · **Chủ đề chỉ nghiên cứu:** "
            f"{last.get('researched', 0)}",
            f"- **AI:** {_text(last.get('ai_status'))} — {providers}",
            f"- **Báo cáo đầy đủ:** {_link('xem báo cáo', _report_md(last))}",
        ]
    else:
        lines.append("Chưa có lần chạy nào. Vào tab **Actions → Editorial Pipeline → Run workflow** để chạy lần đầu.")
    lines += ["", "## Bài viết", ""]
    if not articles:
        lines.append("Chưa có bài viết trong thời gian lưu trữ.")
    for day in sorted({a.get("date") or "" for a in articles}, reverse=True):
        lines += [f"### {_day(day)}", "",
                  "| Tiêu đề | Tuyến | Trạng thái | Quality | Số từ | Danh mục | Trend | Tệp |",
                  "|---|---|---|---:|---:|---|---:|---|"]
        for art in (a for a in articles if a.get("date") == day):
            files = art.get("files") or {}
            links = " · ".join(_link(label, files.get(name)) for name, label in FILE_LABELS if files.get(name))
            lines.append(
                f"| {_link(_text(art.get('title'), 120), files.get('article.md'))} | "
                f"{_text(art.get('track_name') or art.get('track'))} | "
                f"{STATUS.get(art.get('status') or '', _text(art.get('status')))} | {_num(art.get('quality_score'))} | "
                f"{_num(art.get('word_count'))} | {_text(art.get('category_name') or art.get('category'))} | "
                f"{_num(art.get('trend_score'))} | {links} |")
        lines.append("")
        for art in (a for a in articles if a.get("date") == day):
            lines += _article_details(art)
    lines += ["## Chủ đề đã nghiên cứu nhưng chưa viết", ""]
    if research:
        lines += ["| Ngày | Chủ đề | Danh mục | Trend | Kết quả | Nguồn xác minh | Lý do |",
                  "|---|---|---|---:|---|---:|---|"]
        for item in research[:40]:
            lines.append(
                f"| {_day(item.get('date') or '')} | {_link(_text(item.get('title'), 110), item.get('file'))} | "
                f"{_text(item.get('category'))} | {_num(item.get('trend_score'))} | "
                f"{RESEARCH_STATUS.get(item.get('status') or '', _text(item.get('status')))} | "
                f"{item.get('sources', 0)} | {_text(item.get('reason'), 160)} |")
    else:
        lines.append("Không có.")
    lines += ["", "## Lịch sử chạy", ""]
    if runs:
        lines += ["| Bắt đầu (giờ VN) | Thời lượng | Kích hoạt | Trạng thái | Ứng viên | Bài | AI | Báo cáo |",
                  "|---|---:|---|---|---:|---:|---|---|"]
        for run in runs[:15]:
            lines.append(
                f"| {_local(run.get('started_at'), tz)} | {_duration(run)} | {_text(run.get('trigger'))} | "
                f"{_text(run.get('status'))} | {run.get('candidates', 0)} | {run.get('articles', 0)} | "
                f"{_text(run.get('ai_status'))} | {_link('báo cáo', _report_md(run))} |")
    else:
        lines.append("Chưa có.")
    lines += ["", f"<sub>Tạo bởi aHí Editorial Intelligence · {_text(site.get('website'))}</sub>", ""]
    return "\n".join(lines)


def _article_details(art: dict[str, Any]) -> list[str]:
    quality = art.get("quality") or {}
    tags = ", ".join(_text(t, 40) for t in art.get("tags") or []) or "—"
    sources = " · ".join(f"[{_text(s.get('title') or s.get('publisher') or s.get('url'), 80)}](<{s.get('url')}>)"
                         for s in art.get("sources") or [] if _safe_url(s.get("url"))) or "—"
    lines = [
        "<details>",
        f"<summary><b>{_html(art.get('title'), 120)}</b> — thông tin đăng Blogger</summary>",
        "",
        f"- **Slug (liên kết cố định):** `{(art.get('slug') or '').replace('`', '')}`",
        f"- **Mô tả tìm kiếm ({_num(art.get('meta_description_length'))} ký tự):** "
        f"{_text(art.get('meta_description'), 300)}",
        f"- **Nhãn:** {tags}",
        f"- **Từ khóa chính:** {_text(art.get('primary_keyword'))}",
        f"- **Ảnh đại diện:** {_text(art.get('featured_image_prompt'), 300)} — alt: "
        f"{_text(art.get('featured_image_alt'), 160)}",
        f"- **AI:** {_text(art.get('ai_provider'))} / {_text(art.get('ai_model'))} · **Sửa bài:** "
        f"{quality.get('revision_count', 0)} lần",
        f"- **Nguồn tham khảo:** {sources}",
    ]
    for title, key in (("Lý do chưa đạt", "failure_reasons"), ("Cần kiểm tra thủ công", "manual_review_items")):
        items = quality.get(key) or []
        if items:
            lines.append(f"- **{title}:**")
            lines += [f"  - {_text(item, 300)}" for item in items[:8]]
    lines += ["", "</details>", ""]
    return lines


def write_markdown_dashboard(config: AppConfig, index: dict[str, Any]) -> Path:
    path = config.path("dashboard_md_file")
    atomic_write_text(path, build_markdown_dashboard(config, index))
    return path
