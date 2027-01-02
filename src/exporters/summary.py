"""Markdown run summary for the GitHub Actions Job Summary ($GITHUB_STEP_SUMMARY)."""

from __future__ import annotations

from typing import Any

from src.utils.log import redact
from src.utils.timeutil import parse_iso

STATUS_ICON = {"draft": "✅", "needs_review": "📝", "rejected": "⛔", "researched": "🔎", "pending_ai": "⏳",
               "insufficient_research": "📉", "skipped": "⏭️", "failed": "❌"}


def _cell(value: Any) -> str:
    return redact(str(value if value is not None else "—")).replace("|", "\\|").replace("\n", " ")[:160]


def run_summary_markdown(report: dict[str, Any]) -> str:
    lines = [f"# aHí Editorial Intelligence — lần chạy `{report.get('run_id')}`", ""]
    schedule = report.get("schedule") or {}
    lines.append(f"- **Trạng thái:** {report.get('status')} · **Trigger:** {report.get('trigger')} · "
                 f"**Ngày mục tiêu:** {report.get('target_date')}")
    lines.append(f"- **Bắt đầu:** {report.get('started_at')} · **Kết thúc:** {report.get('finished_at')}")
    if schedule.get("expected_slot"):
        delayed = " ⚠️ chạy trễ" if schedule.get("delayed") else ""
        lines.append(f"- **Lịch dự kiến:** {schedule.get('expected_slot')} · trễ {schedule.get('delay_minutes')} phút"
                     f"{delayed}")
    if schedule.get("missed_slots"):
        lines.append(f"- ⚠️ **Bỏ lỡ lịch:** {', '.join(schedule['missed_slots'])}")
    if schedule.get("rerun"):
        lines.append(f"- **Chạy lại** (lần thử {schedule.get('attempt')}) — không tính độ trễ so với lịch cron")
    if schedule.get("note"):
        lines.append(f"- ⚠️ {_cell(schedule.get('note'))}")
    options = report.get("options") or {}
    opts = ", ".join(f"{k}={v}" for k, v in options.items() if v not in (None, "", False))
    lines.append(f"- **Tùy chọn:** {opts or 'mặc định'}")
    lines.append(f"- **AI:** {report.get('ai_status')}")
    lines.append("")
    sources = report.get("sources") or []
    counts: dict[str, int] = {}
    for src in sources:
        counts[src.get("status", "?")] = counts.get(src.get("status", "?"), 0) + 1
    lines.append(f"## Thu thập: {report.get('candidates', 0)} ứng viên ({report.get('candidates_window')}), "
                 f"{report.get('clusters', 0)} cụm chủ đề")
    lines.append("")
    lines.append("Nguồn: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    failed = [s for s in sources if s.get("status") in ("failed", "blocked")]
    if failed:
        lines += ["", "<details><summary>Nguồn lỗi</summary>", ""]
        lines += [f"- `{s.get('source_id')}`: {_cell(s.get('message'))}" for s in failed]
        lines += ["", "</details>"]
    lines += ["", "## Chủ đề được chọn", ""]
    plan = report.get("track_plan") or {}
    if plan.get("order"):
        names = plan.get("names") or {}
        written = plan.get("written_today") or {}
        quotas = plan.get("quotas") or {}
        chosen = plan.get("selection") or {}
        mode = (f"chạy riêng tuyến `{plan['forced']}`" if plan.get("forced") else
                f"chia suất theo tuyến, nhường suất: {'bật' if plan.get('fallback') else 'tắt'}")
        lines += [f"Tuyến nội dung ({mode}):", "",
                  "| Tuyến | Đã viết hôm nay | Suất lần này | Chủ đề chính | Dự phòng |",
                  "|---|---:|---:|---:|---:|"]
        for tid in plan["order"]:
            stats = chosen.get(tid) or {}
            lines.append(f"| {_cell(names.get(tid, tid))} | {written.get(tid, 0)} | {quotas.get(tid, 0)} | "
                         f"{stats.get('selected', 0)} | {stats.get('reserve', 0)} |")
        lines.append("")
    selected = report.get("selected_topics") or []
    if selected:
        lines += ["| Chủ đề | Danh mục | Trend | Đầy đủ dữ liệu | Kết quả | Thời gian |",
                  "|---|---|---:|---:|---|---:|"]
        for topic in selected:
            icon = STATUS_ICON.get(topic.get("outcome", ""), "")
            category = _cell(topic.get("category"))
            if topic.get("track_name"):
                category = f"{_cell(topic.get('track_name'))} · {category}"
            lines.append(f"| {_cell(topic.get('title'))} | {category} | "
                         f"{topic.get('trend_score')} | {topic.get('data_completeness')} | "
                         f"{icon} {_cell(topic.get('outcome'))} {_cell(topic.get('reason') or '')} | "
                         f"{_duration(topic.get('elapsed_s'))} |")
    else:
        lines.append("Không có chủ đề đạt ngưỡng chất lượng — không tạo bài để đủ chỉ tiêu.")
    articles = report.get("articles") or []
    lines += ["", "## Bài viết", ""]
    if articles:
        lines += ["| Tiêu đề | Tuyến | Trạng thái | Quality | Số từ | Meta | Provider |",
                  "|---|---|---|---:|---:|---:|---|"]
        for art in articles:
            status = f"{STATUS_ICON.get(art.get('status'), '')} {art.get('status')}"
            lines.append(f"| {_cell(art.get('title'))} | {_cell(art.get('track_name'))} | {status} | "
                         f"{art.get('quality_score')} | "
                         f"{art.get('word_count')} | {art.get('meta_description_length')} | "
                         f"{_cell(art.get('ai_provider'))}/{_cell(art.get('ai_model'))} |")
    else:
        lines.append("Không có bài viết mới trong lần chạy này.")
    usage = report.get("provider_usage") or []
    if usage:
        lines += ["", "## AI provider", "",
                  "| Provider | Model | Requests | OK | Lỗi | Token vào | Token ra | Thời gian AI | Chi phí ước tính "
                  "| Trạng thái cuối |",
                  "|---|---|---:|---:|---:|---:|---:|---:|---:|---|"]
        for u in usage:
            lines.append(f"| {u.get('provider')} | {_cell(u.get('model'))} | {u.get('requests')} | "
                         f"{u.get('successes')} | "
                         f"{u.get('failures')} | {u.get('input_tokens')} | {u.get('output_tokens')} | "
                         f"{_duration((u.get('total_latency_ms') or 0) / 1000)} | "
                         f"${u.get('estimated_cost_usd', 0):.4f} | {_cell(u.get('last_status'))} |")
    retention = report.get("retention") or {}
    if retention:
        lines += ["", f"## Retention: giữ {', '.join(retention.get('keep_dates', []))} — đã xóa "
                      f"{retention.get('deleted', 0)}/{retention.get('planned', 0)} mục"
                      f"{' (dry-run)' if retention.get('dry_run') else ''}"]
    for title, key in (("Cảnh báo", "warnings"), ("Lỗi", "errors")):
        items = report.get(key) or []
        if items:
            lines += ["", f"## {title}", ""] + [f"- {_cell(item)}" for item in items[:20]]
    phases = report.get("phases_ms") or {}
    if phases:
        lines += ["", "## Thời gian", "", "| Pha | Thời gian |", "|---|---:|"]
        lines += [f"| {k} | {_duration(v / 1000)} |" for k, v in phases.items()]
        lines.append(f"| **Tổng các pha** | **{_duration(sum(phases.values()) / 1000)}** |")
        wall = _wall_seconds(report.get("started_at"), report.get("finished_at"))
        if wall is not None:
            lines.append(f"| Từ lúc bắt đầu thu thập đến khi hoàn tất | {_duration(wall)} |")
        lines += ["", "_Chưa gồm thời gian khởi động job (checkout, cài Python & thư viện, commit) — xem tổng thời "
                      "gian của job trên trang Actions._"]
    return "\n".join(lines) + "\n"


def _duration(seconds: Any) -> str:
    if seconds is None:
        return "—"
    seconds = float(seconds)
    if seconds < 60:
        return f"{seconds:.1f}s"
    minutes, rest = divmod(int(round(seconds)), 60)
    return f"{minutes}m {rest:02d}s"


def _wall_seconds(started: Any, finished: Any) -> float | None:
    if not started or not finished:
        return None
    start, end = parse_iso(str(started)), parse_iso(str(finished))
    if start is None or end is None or end < start:
        return None
    return (end - start).total_seconds()
