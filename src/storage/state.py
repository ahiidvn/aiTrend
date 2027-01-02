"""Run state: per-run step hand-off files, pending topics, schedule tracking, last run."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from src.utils.fileio import atomic_write_json, read_json
from src.utils.timeutil import isoformat, parse_iso, utcnow


class RunStateStore:
    """data/state/runs/<run_id>/ — intermediate outputs shared by separate workflow steps."""

    def __init__(self, state_dir: Path, run_id: str):
        self.dir = Path(state_dir) / "runs" / run_id
        self.run_id = run_id

    def path(self, name: str) -> Path:
        return self.dir / name

    def save(self, name: str, data: Any) -> Path:
        path = self.path(name)
        atomic_write_json(path, data)
        return path

    def load(self, name: str, default: Any = None) -> Any:
        return read_json(self.path(name), default=default)

    def exists(self, name: str) -> bool:
        return self.path(name).exists()


class PendingTopics:
    """Topics researched but not written because no AI provider was available."""

    def __init__(self, state_dir: Path):
        self.path = Path(state_dir) / "pending-topics.json"

    def load(self) -> list[dict[str, Any]]:
        data = read_json(self.path, default=[])
        return data if isinstance(data, list) else []

    def save(self, items: list[dict[str, Any]]) -> None:
        cutoff = utcnow() - timedelta(days=3)
        fresh = [i for i in items if (parse_iso(i.get("saved_at")) or utcnow()) >= cutoff]
        atomic_write_json(self.path, fresh[-30:])

    def add(self, entry: dict[str, Any]) -> None:
        items = [i for i in self.load() if i.get("cluster_id") != entry.get("cluster_id")]
        items.append({**entry, "saved_at": isoformat(utcnow())})
        self.save(items)

    def remove(self, cluster_ids: set[str]) -> None:
        self.save([i for i in self.load() if i.get("cluster_id") not in cluster_ids])


class CronSchedule:
    """Minimal POSIX cron (5 fields, UTC) — enough to know when GitHub Actions *should* have run.

    Read from the cron string that triggered the run (``github.event.schedule``), so editing the
    schedule in the workflow file needs no matching change anywhere else.
    """

    _RANGES = ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7))
    # GitHub Actions chấp nhận tên tháng/thứ (JAN-DEC, SUN-SAT) ở trường 4 và 5.
    _NAMES = (
        {},
        {},
        {},
        {name: index for index, name in enumerate(
            ("JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"), start=1)},
        {name: index for index, name in enumerate(("SUN", "MON", "TUE", "WED", "THU", "FRI", "SAT"))},
    )

    def __init__(self, expression: str):
        fields = expression.split()
        if len(fields) != 5:
            raise ValueError(f"biểu thức cron không hợp lệ: {expression!r}")
        self.expression = expression
        fields = [self._replace_names(text, names) for text, names in zip(fields, self._NAMES, strict=True)]
        sets = [self._parse(text, low, high) for text, (low, high) in zip(fields, self._RANGES, strict=True)]
        self.minutes, self.hours, self.days, self.months, dows = sets
        self.weekdays = {d % 7 for d in dows}  # 0 và 7 đều là Chủ nhật
        self.dom_any, self.dow_any = fields[2] == "*", fields[4] == "*"

    @staticmethod
    def _replace_names(text: str, names: dict[str, int]) -> str:
        if not names:
            return text
        return re.sub(r"[A-Za-z]{3}", lambda m: str(names[m.group(0).upper()]) if m.group(0).upper() in names
                      else m.group(0), text)

    @staticmethod
    def _parse(text: str, low: int, high: int) -> set[int]:
        values: set[int] = set()
        for part in text.split(","):
            base, _, step_text = part.partition("/")
            step = int(step_text) if step_text else 1
            if base == "*":
                first, last = low, high
            elif "-" in base:
                first, last = (int(x) for x in base.split("-", 1))
            else:
                first = int(base)
                last = high if step_text else first
            if step < 1 or not (low <= first <= last <= high):
                raise ValueError(f"trường cron ngoài phạm vi: {part!r}")
            values.update(range(first, last + 1, step))
        return values

    def _day_matches(self, day: datetime) -> bool:
        if day.month not in self.months:
            return False
        dom = day.day in self.days
        dow = (day.weekday() + 1) % 7 in self.weekdays  # cron: 0 = Chủ nhật
        if self.dom_any or self.dow_any:
            return dom and dow
        return dom or dow  # POSIX: cả hai bị giới hạn -> khớp một trong hai

    def times_between(self, start: datetime, end: datetime, limit: int = 500) -> list[datetime]:
        """Scheduled times t with start < t <= end (UTC), oldest first."""
        found: list[datetime] = []
        day = start.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        while day <= end and len(found) < limit:
            if self._day_matches(day):
                for hour in sorted(self.hours):
                    for minute in sorted(self.minutes):
                        slot = day.replace(hour=hour, minute=minute)
                        if start < slot <= end:
                            found.append(slot)
            day += timedelta(days=1)
        return found[:limit]

    def previous(self, now: datetime, lookback_days: int = 31) -> datetime | None:
        slots = self.times_between(now - timedelta(days=lookback_days), now, limit=100_000)
        return slots[-1] if slots else None


class ScheduleTracker:
    """Records delays and missed slots — GitHub Actions does not guarantee exact start times."""

    def __init__(self, state_dir: Path, warn_minutes: int = 30):
        self.path = Path(state_dir) / "schedule.json"
        self.warn_minutes = warn_minutes

    def record(self, *, trigger: str, now: datetime | None = None, cron: str | None = None,
               attempt: int = 1) -> dict[str, Any]:
        """Record one run. ``attempt`` is ``github.run_attempt``: a re-run (attempt > 1) keeps the
        original event name ("schedule") but is not a late start of the schedule, so no delay or
        missed-slot computation is done for it (it is still recorded)."""
        now = now or utcnow()
        data = read_json(self.path, default={}) or {}
        info: dict[str, Any] = {"trigger": trigger, "started_at": isoformat(now), "cron": cron}
        if attempt > 1:
            info.update(attempt=attempt, rerun=True)
        schedule = None
        if trigger == "schedule" and cron and attempt <= 1:
            try:
                schedule = CronSchedule(cron)
            except ValueError as exc:
                info["note"] = f"Không phân tích được cron để đo độ trễ: {exc}"
        slot = schedule.previous(now) if schedule else None
        if slot is not None:
            delay = int((now - slot).total_seconds() // 60)
            info.update(expected_slot=isoformat(slot), delay_minutes=delay, delayed=delay > self.warn_minutes)
            last_slot = parse_iso(data.get("last_scheduled_slot"))
            missed: list[str] = []
            # Chỉ so với lần chạy trước của CÙNG lịch; đổi cron thì bắt đầu theo dõi lại.
            if last_slot and data.get("last_cron") == cron:
                missed = [isoformat(s) for s in schedule.times_between(last_slot, slot) if s != slot]  # type: ignore[union-attr]
            info["missed_slots"] = missed
            data["last_scheduled_slot"] = isoformat(slot)
            data["last_cron"] = cron
        history = data.get("runs", [])
        history.append(info)
        data["runs"] = history[-30:]
        data["last_run"] = info
        atomic_write_json(self.path, data)
        return info
