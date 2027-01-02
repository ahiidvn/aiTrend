"""Inter-process run lock so two pipeline runs never write data concurrently.

GitHub Actions already serialises runs through a ``concurrency`` group; this lock
protects local runs and manual invocations sharing the same working tree.
"""

from __future__ import annotations

import json
import os
import socket
import time
from pathlib import Path

from src.core.errors import LockHeldError
from src.utils.timeutil import isoformat, parse_iso, utcnow


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        process_query_limited_information = 0x1000
        handle = ctypes.windll.kernel32.OpenProcess(process_query_limited_information, False, pid)
        if not handle:
            return False
        exit_code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
        ctypes.windll.kernel32.CloseHandle(handle)
        return exit_code.value == 259  # STILL_ACTIVE
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


class RunLock:
    """Exclusive lock file created atomically with O_CREAT | O_EXCL."""

    def __init__(self, path: Path, run_id: str, *, stale_minutes: int = 120):
        self.path = Path(path)
        self.run_id = run_id
        self.stale_seconds = stale_minutes * 60
        self.acquired = False

    def _read(self) -> dict:
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _is_stale(self, info: dict) -> bool:
        started = parse_iso(info.get("started_at"))
        if started is None:
            # Unreadable lock: fall back to file age.
            try:
                age = time.time() - self.path.stat().st_mtime
            except OSError:
                return True
            return age > self.stale_seconds
        if (utcnow() - started).total_seconds() > self.stale_seconds:
            return True
        same_host = info.get("host") == socket.gethostname()
        return bool(same_host and not _pid_alive(int(info.get("pid") or 0)))

    def acquire(self) -> RunLock:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(
            {
                "run_id": self.run_id,
                "pid": os.getpid(),
                "host": socket.gethostname(),
                "started_at": isoformat(utcnow()),
            }
        )
        for _ in range(2):
            try:
                fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            except FileExistsError:
                info = self._read()
                if self._is_stale(info):
                    self.path.unlink(missing_ok=True)
                    continue
                raise LockHeldError(
                    f"Pipeline đang được chạy bởi run_id={info.get('run_id')} "
                    f"(pid={info.get('pid')}, host={info.get('host')}, từ {info.get('started_at')})"
                ) from None
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(payload)
            self.acquired = True
            return self
        raise LockHeldError("Không thể lấy khóa pipeline")

    def release(self) -> None:
        if not self.acquired:
            return
        info = self._read()
        if info.get("run_id") == self.run_id:
            self.path.unlink(missing_ok=True)
        self.acquired = False

    def __enter__(self) -> RunLock:
        return self.acquire()

    def __exit__(self, *exc) -> None:
        self.release()
