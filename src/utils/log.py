"""Logging setup with secret redaction and GitHub Actions annotations."""

from __future__ import annotations

import logging
import os
import re
import sys
import warnings

_SECRET_NAME = re.compile(r"(KEY|TOKEN|SECRET|PASSWORD|CREDENTIAL)", re.I)
# (pattern, replacement) — prefixes such as "Bearer " or "key=" are preserved.
_SECRET_PATTERNS = [
    (re.compile(r"(Bearer\s+)[A-Za-z0-9._\-~+/=]{8,}"), r"\1***"),
    (re.compile(r"((?:api[_-]?key|access[_-]?token|token|key)=)[^&\s\"']{8,}", re.I), r"\1***"),
    (re.compile(r"\b(?:sk-[A-Za-z0-9_\-]{8,}|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
                r"|hf_[A-Za-z0-9]{20,}|gsk_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_\-]{20,})"), "***"),
    # Khóa Google định dạng mới (AI Studio/Vertex express) bắt đầu bằng "AQ." — không có \b trước dấu chấm.
    (re.compile(r"(?<![A-Za-z0-9])AQ\.[A-Za-z0-9_\-]{30,}"), "***"),
]


def _secret_values() -> list[str]:
    values = []
    for name, value in os.environ.items():
        if value and len(value) >= 8 and _SECRET_NAME.search(name):
            values.append(value)
    return sorted(values, key=len, reverse=True)


def redact(text: str, secrets: list[str] | None = None) -> str:
    for value in secrets if secrets is not None else _secret_values():
        text = text.replace(value, "***")
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


class RedactingFilter(logging.Filter):
    """Replace secret env values and token-like strings in every log record."""

    def __init__(self) -> None:
        super().__init__()
        self._secrets = _secret_values()

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:  # pragma: no cover - malformed log call
            return True
        record.msg = redact(message, self._secrets)
        record.args = ()
        return True


class RedactingFormatter(logging.Formatter):
    """Redact the *formatted* record, so tracebacks from ``log.exception`` (exception messages may embed
    request URLs or provider responses) are covered too — the filter alone only sees the message."""

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._secrets = _secret_values()

    def format(self, record: logging.LogRecord) -> str:
        return redact(super().format(record), self._secrets)


class GitHubActionsFormatter(RedactingFormatter):
    """Emit ::warning:: / ::error:: annotations when running on GitHub Actions."""

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        if record.levelno >= logging.ERROR:
            return "::error::" + text.replace("\n", "%0A")
        if record.levelno >= logging.WARNING:
            return "::warning::" + text.replace("\n", "%0A")
        return text


def setup_logging(level: str | None = None) -> None:
    level_name = (level or os.environ.get("LOG_LEVEL") or "INFO").upper()
    root = logging.getLogger()
    for handler in list(root.handlers):
        root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stderr)
    fmt = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
    if os.environ.get("GITHUB_ACTIONS") == "true":
        handler.setFormatter(GitHubActionsFormatter(fmt, datefmt="%H:%M:%S"))
    else:
        handler.setFormatter(RedactingFormatter(fmt, datefmt="%H:%M:%S"))
    handler.addFilter(RedactingFilter())
    root.addHandler(handler)
    root.setLevel(getattr(logging, level_name, logging.INFO))
    # Third-party loggers may print request headers/URLs at DEBUG level.
    for noisy in ("httpx", "httpcore", "urllib3", "charset_normalizer"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    # Trang rỗng/không trích xuất được là chuyện bình thường (đã xử lý trong extractors) — không để thư viện
    # biến nó thành chú thích ::error:: đỏ trên GitHub Actions.
    for extractor in ("trafilatura", "htmldate", "courlan", "justext"):
        logging.getLogger(extractor).setLevel(logging.CRITICAL)
    warnings.filterwarnings("ignore", message=".*SOCKS support.*")
    warnings.filterwarnings("ignore", category=DeprecationWarning, module="dateparser")


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
