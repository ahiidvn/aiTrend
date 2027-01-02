"""Publication-date window: the last N hours (default 24) before the run time.

The window is anchored to the moment the pipeline runs, so changing the cron schedule in
the workflow never changes which content is eligible. Items keep their *actual*
publication timestamp; reports state the exact window used.

Date-only publication dates (``date_confidence == "date_only"``: the source gives a day but
no time, or stamps every post 00:00:00) cannot be placed inside the day. Such an item is
eligible when *its calendar day overlaps the window* — exactly the uncertainty of the date,
no more. Treating "2026-11-20T00:00Z" as an exact instant would drop every post a US
publisher dates that way before the first run after it goes live.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from src.core.models import CollectedItem
from src.utils.timeutil import DATE_ONLY

# Dung sai cho đồng hồ của nguồn lệch nhẹ (bài "xuất bản" vài phút sau thời điểm chạy).
CLOCK_SKEW = timedelta(minutes=10)
DATE_ONLY_SPAN = timedelta(days=1)


@dataclass
class WindowResult:
    items: list[CollectedItem]
    label: str  # last_{N}h
    start: datetime
    end: datetime
    hours: int
    excluded_undated: int = 0
    excluded_old: int = 0
    excluded_future: int = 0  # ngày xuất bản sau thời điểm kết thúc cửa sổ (lệch múi giờ / ngày sai)
    date_only: int = 0  # số mục được nhận chỉ dựa trên NGÀY xuất bản (nguồn không cho biết giờ)
    notes: list[str] = field(default_factory=list)


def in_window(item: CollectedItem, start: datetime, end: datetime) -> bool | None:
    """True/False for dated items; ``None`` when the item has no usable publication date."""
    published = item.published_at
    if published is None:
        return None
    if item.date_confidence == DATE_ONLY:
        # Ngày [published, published + 1 ngày) giao với cửa sổ (start, end]
        return published <= end + CLOCK_SKEW and published + DATE_ONLY_SPAN > start
    return start < published <= end + CLOCK_SKEW


def apply_window(
    items: list[CollectedItem],
    *,
    end: datetime,
    hours: int,
    observed_sources: set[str] | None = None,
) -> WindowResult:
    """Keep items published in ``(end - hours, end]`` (date-only items: their day overlaps it).

    ``observed_sources`` are list-based sources whose undated items may be admitted because
    they are trending *now* (none by default). Undated items are otherwise excluded — the
    system never guesses a publication time.
    """
    observed_sources = observed_sources or set()
    start = end - timedelta(hours=hours)
    selected: list[CollectedItem] = []
    undated = old = future = date_only = 0
    for item in items:
        verdict = in_window(item, start, end)
        if verdict is None:
            if item.source_id in observed_sources:
                selected.append(item)
            else:
                undated += 1
            continue
        item.within_window = verdict
        if verdict:
            selected.append(item)
            date_only += item.date_confidence == DATE_ONLY
        elif item.published_at and item.published_at > end + CLOCK_SKEW:
            future += 1
        else:
            old += 1
    notes: list[str] = []
    if not selected:
        notes.append(f"Không có bài nào xuất bản trong {hours} giờ trước thời điểm chạy; "
                     "không lấy bài cũ hơn (chính sách chỉ dùng nội dung mới).")
    if date_only:
        notes.append(f"{date_only} mục chỉ có ngày xuất bản (nguồn không ghi giờ): được nhận vì ngày đó "
                     f"giao với cửa sổ {hours} giờ.")
    if future:
        notes.append(f"Bỏ {future} mục có ngày xuất bản sau thời điểm chạy (nghi lệch múi giờ hoặc ngày sai).")
    return WindowResult(items=selected, label=f"last_{hours}h", start=start, end=end, hours=hours,
                        excluded_undated=undated, excluded_old=old, excluded_future=future,
                        date_only=date_only, notes=notes)
