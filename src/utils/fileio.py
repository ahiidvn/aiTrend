"""Crash-safe file IO helpers (atomic writes, tolerant JSONL)."""

from __future__ import annotations

import json
import os
import tempfile
from collections.abc import Iterable, Iterator
from pathlib import Path
from typing import Any

from pydantic import BaseModel


def _default(obj: Any) -> Any:
    if isinstance(obj, BaseModel):
        return obj.model_dump(mode="json")
    if isinstance(obj, set | frozenset):
        return sorted(obj)
    if isinstance(obj, Path):
        return obj.as_posix()
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def dumps(obj: Any, *, indent: int | None = 2) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=indent, default=_default)


def atomic_write_text(path: Path, text: str, *, encoding: str = "utf-8") -> None:
    """Write via temp file + fsync + os.replace so readers never see partial files."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def atomic_write_bytes(path: Path, data: bytes) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def atomic_write_json(path: Path, obj: Any, *, indent: int | None = 2) -> None:
    atomic_write_text(path, dumps(obj, indent=indent) + "\n")


def read_json(path: Path, default: Any = None) -> Any:
    try:
        # utf-8-sig: tệp sửa tay bằng Notepad/Excel thường có BOM — không được coi là tệp hỏng.
        with open(path, encoding="utf-8-sig") as handle:
            return json.load(handle)
    except FileNotFoundError:
        return default
    except (json.JSONDecodeError, UnicodeDecodeError):
        return default


def _ends_without_newline(path: Path) -> bool:
    """True when the file exists, is non-empty and its last byte is not a newline (torn last line)."""
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                return False
            handle.seek(-1, os.SEEK_END)
            return handle.read(1) != b"\n"
    except FileNotFoundError:
        return False


def append_jsonl(path: Path, records: Iterable[Any]) -> int:
    """Append records durably. Each line is a complete JSON document.

    If a previous write was interrupted mid-line (no trailing newline), a newline is written
    first so the torn fragment stays an isolated invalid line (skipped by ``iter_jsonl``)
    instead of swallowing the next record.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    torn = _ends_without_newline(path)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        if torn:
            handle.write("\n")
        for record in records:
            handle.write(dumps(record, indent=None) + "\n")
            count += 1
        handle.flush()
        os.fsync(handle.fileno())
    return count


def iter_jsonl(path: Path) -> Iterator[dict]:
    """Yield valid JSON objects; silently skips a torn/partial trailing line."""
    try:
        # errors="replace": một byte không phải UTF-8 (sửa tay, xung đột git) không được làm hỏng cả bước rank.
        with open(path, encoding="utf-8-sig", errors="replace") as handle:
            for line in handle:
                line = line.strip().lstrip("﻿")
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if isinstance(obj, dict):
                    yield obj
    except FileNotFoundError:
        return
