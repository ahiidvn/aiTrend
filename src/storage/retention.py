"""Retention policy: keep today + (keep_days - 1) previous days (Asia/Ho_Chi_Minh).

Deletes only inside managed directories, validates every path (no symlinks, must be a
descendant of a managed root, never the long-term history index) and supports dry-run.
Deleting files from the working tree does NOT erase them from Git history — see README.
"""

from __future__ import annotations

import re
import shutil
import time
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from src.core.config import AppConfig
from src.utils.log import get_logger
from src.utils.timeutil import today_local

log = get_logger(__name__)
DATE_DIR = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Tệp tạm của atomic_write_* (tempfile.mkstemp(prefix=".<tên>.", suffix=".tmp")) bị bỏ lại khi tiến trình bị dừng.
TEMP_FILE = re.compile(r"^\..+\.tmp$")


@dataclass
class RetentionAction:
    path: Path
    kind: str
    reason: str


@dataclass
class RetentionResult:
    keep_dates: list[str]
    actions: list[RetentionAction] = field(default_factory=list)
    deleted: int = 0
    skipped: list[str] = field(default_factory=list)
    dry_run: bool = False

    def summary(self) -> dict:
        by_kind: dict[str, int] = {}
        for action in self.actions:
            by_kind[action.kind] = by_kind.get(action.kind, 0) + 1
        return {"keep_dates": self.keep_dates, "planned": len(self.actions), "deleted": self.deleted,
                "by_kind": by_kind, "dry_run": self.dry_run, "skipped": self.skipped[:20]}


class RetentionManager:
    def __init__(self, config: AppConfig):
        self.config = config
        s = config.settings
        self.keep_days = s.retention.keep_days
        self.date_roots = {
            "article": config.path("articles_dir"),
            "research": config.path("research_dir"),
            "report": config.path("reports_dir"),
        }
        self.cache_dir = config.path("cache_dir")
        self.staging_dir = config.path("staging_dir")
        self.state_dir = config.path("state_dir")
        self.runs_dir = self.state_dir / "runs"
        self.history_dir = config.path("history_dir")
        self.output_dir = config.path("output_dir")
        self.managed_roots = [*self.date_roots.values(), self.cache_dir, self.staging_dir, self.runs_dir]
        # Thư mục được quét tìm tệp tạm bị bỏ dở (chỉ tệp khớp TEMP_FILE, không bao giờ tệp dữ liệu).
        self.temp_roots = [self.output_dir, self.state_dir, self.history_dir]

    def keep_dates(self, today: date | None = None) -> list[date]:
        today = today or today_local(self.config.tz)
        return [today - timedelta(days=offset) for offset in range(self.keep_days)]

    def _is_safe(self, path: Path) -> bool:
        if path.is_symlink():
            return False
        try:
            resolved = path.resolve()
        except OSError:
            return False
        if self._is_temp_file(path, resolved):
            return True
        history = self.history_dir.resolve()
        if resolved == history or history in resolved.parents:
            return False
        for root in self.managed_roots:
            root_resolved = root.resolve()
            if resolved != root_resolved and root_resolved in resolved.parents:
                return True
        return False

    def _is_temp_file(self, path: Path, resolved: Path) -> bool:
        """A leftover atomic-write temp file inside a scanned root (never a real data file)."""
        if not TEMP_FILE.match(path.name) or not path.is_file():
            return False
        return any(root.resolve() in resolved.parents for root in self.temp_roots)

    def _temp_files(self) -> list[Path]:
        skip = [self.staging_dir.resolve(), self.runs_dir.resolve(), self.cache_dir.resolve()]
        found: dict[Path, Path] = {}
        for root in self.temp_roots:
            if not root.exists():
                continue
            for file in root.rglob(".*.tmp"):
                resolved = file.resolve()
                if any(s == resolved or s in resolved.parents for s in skip):
                    continue  # đã có quy tắc dọn riêng (staging/run state/cache)
                if TEMP_FILE.match(file.name) and file.is_file() and not file.is_symlink():
                    found.setdefault(resolved, file)
        return sorted(found.values())

    def plan(self, today: date | None = None, *, protect: date | None = None) -> RetentionResult:
        """``protect``: target date of the running job — never deleted even when it falls out of the window
        (a run for --date D-2 that crosses midnight would delete the articles it just wrote and recorded)."""
        keep = self.keep_dates(today)
        oldest = min(keep)
        result = RetentionResult(keep_dates=[d.isoformat() for d in sorted(keep)])
        for kind, root in self.date_roots.items():
            if not root.exists():
                continue
            for child in sorted(root.iterdir()):
                if not child.is_dir() or not DATE_DIR.match(child.name):
                    continue
                try:
                    day = date.fromisoformat(child.name)
                except ValueError:
                    result.skipped.append(f"{child} (tên thư mục không phải ngày hợp lệ)")
                    continue
                if day < oldest and day != protect:
                    result.actions.append(RetentionAction(child, kind, f"{child.name} < {oldest.isoformat()}"))
        now = time.time()
        cache_age = self.config.settings.http.cache_max_age_hours * 3600
        if self.cache_dir.exists():
            for file in self.cache_dir.rglob("*"):
                if file.is_file() and file.name != ".gitkeep" and now - file.stat().st_mtime > cache_age:
                    result.actions.append(RetentionAction(file, "cache", "cache hết hạn"))
        staging_age = self.config.settings.retention.staging_max_age_minutes * 60
        if self.staging_dir.exists():
            for child in self.staging_dir.iterdir():
                if now - child.stat().st_mtime > staging_age:
                    result.actions.append(RetentionAction(child, "temp", "tệp tạm staging bị bỏ dở"))
        if self.runs_dir.exists():
            for child in self.runs_dir.iterdir():
                if child.is_dir() and now - child.stat().st_mtime > self.keep_days * 86400:
                    result.actions.append(RetentionAction(child, "run_state", "trạng thái lần chạy cũ"))
        planned_dirs = {a.path.resolve() for a in result.actions if a.path.is_dir()}
        for file in self._temp_files():
            if any(d in file.resolve().parents for d in planned_dirs):
                continue  # nằm trong thư mục đã được lên kế hoạch xóa
            if now - file.stat().st_mtime > staging_age:
                result.actions.append(RetentionAction(file, "temp", "tệp tạm của lần ghi bị gián đoạn"))
        return result

    def run(self, *, dry_run: bool = False, today: date | None = None,
            protect: date | None = None) -> RetentionResult:
        result = self.plan(today, protect=protect)
        result.dry_run = dry_run
        for action in result.actions:
            if not self._is_safe(action.path):
                result.skipped.append(f"{action.path} (đường dẫn không an toàn — bỏ qua)")
                continue
            if dry_run:
                log.info("[dry-run] sẽ xóa %s (%s)", action.path, action.reason)
                continue
            try:
                if action.path.is_dir():
                    shutil.rmtree(action.path)
                else:
                    action.path.unlink(missing_ok=True)
                result.deleted += 1
            except OSError as exc:
                result.skipped.append(f"{action.path} ({exc})")
        if not dry_run and self.cache_dir.exists():
            for folder in sorted(self.cache_dir.rglob("*"), reverse=True):
                if folder.is_dir() and not any(folder.iterdir()) and self._is_safe(folder):
                    folder.rmdir()
        return result
