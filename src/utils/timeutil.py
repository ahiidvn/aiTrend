"""Time helpers anchored to the editorial timezone (Asia/Ho_Chi_Minh).

All internal timestamps are timezone-aware UTC datetimes. The clock is injectable so
tests can freeze "now" (e.g. to verify retention exactly at the day boundary).
"""

from __future__ import annotations

import re
import time
import warnings
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta, tzinfo
from functools import lru_cache
from zoneinfo import ZoneInfo

from dateutil import parser as dateutil_parser

DEFAULT_TZ_NAME = "Asia/Ho_Chi_Minh"

_now_provider: Callable[[], datetime] = lambda: datetime.now(UTC)  # noqa: E731


def set_now_provider(provider: Callable[[], datetime] | None) -> None:
    """Override the clock (tests). ``None`` restores the system clock."""
    global _now_provider
    _now_provider = provider or (lambda: datetime.now(UTC))


def utcnow() -> datetime:
    value = _now_provider()
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


@lru_cache(maxsize=16)
def get_tz(name: str = DEFAULT_TZ_NAME) -> ZoneInfo:
    return ZoneInfo(name)


def now_in(tz_name: str = DEFAULT_TZ_NAME) -> datetime:
    return utcnow().astimezone(get_tz(tz_name))


def today_local(tz_name: str = DEFAULT_TZ_NAME) -> date:
    return now_in(tz_name).date()


def local_date(dt: datetime, tz_name: str = DEFAULT_TZ_NAME) -> date:
    return ensure_aware(dt).astimezone(get_tz(tz_name)).date()


def local_day_bounds(day: date, tz_name: str = DEFAULT_TZ_NAME) -> tuple[datetime, datetime]:
    """Return [start, end) of a local calendar day as UTC datetimes."""
    tz = get_tz(tz_name)
    start = datetime(day.year, day.month, day.day, tzinfo=tz)
    end = start + timedelta(days=1)
    return start.astimezone(UTC), end.astimezone(UTC)


def ensure_aware(dt: datetime, default_tz: tzinfo = UTC) -> datetime:
    if dt.tzinfo is None or dt.tzinfo.utcoffset(dt) is None:
        dt = dt.replace(tzinfo=default_tz)
    return dt.astimezone(UTC)


def isoformat(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return ensure_aware(dt).isoformat().replace("+00:00", "Z")


def parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return ensure_aware(datetime.fromisoformat(value.replace("Z", "+00:00")))
    except ValueError:
        return None


_TZ_ABBREVIATIONS = {
    "ICT": 7 * 3600,  # Indochina Time (Việt Nam)
    "GMT": 0,
    "UTC": 0,
    "UT": 0,
    "Z": 0,
    "WET": 0,
    "WEST": 1 * 3600,
    "BST": 1 * 3600,
    "CET": 1 * 3600,
    "CEST": 2 * 3600,
    "EET": 2 * 3600,
    "EEST": 3 * 3600,
    "MSK": 3 * 3600,
    "WIB": 7 * 3600,
    "SGT": 8 * 3600,
    "HKT": 8 * 3600,
    "JST": 9 * 3600,
    "KST": 9 * 3600,
    "AEST": 10 * 3600,
    "AEDT": 11 * 3600,
    "EST": -5 * 3600,
    "EDT": -4 * 3600,
    "CST": -6 * 3600,
    "CDT": -5 * 3600,
    "MST": -7 * 3600,
    "MDT": -6 * 3600,
    "PST": -8 * 3600,
    "PDT": -7 * 3600,
}
# "+07" chỉ được hiểu là độ lệch múi giờ khi đứng ngay sau giờ:phút — không được ăn mất phần
# "-DD" của ngày ISO ("2026-11-05" từng bị biến thành "2026-11-0500" rồi parse mờ ra ngày hôm nay).
_BARE_OFFSET = re.compile(r"(\d{1,2}:\d{2}(?::\d{2})?(?:[.,]\d+)?)\s*([+-])(\d{2})$")
# "GMT+7" / "UTC-05:30": dateutil hiểu theo kiểu POSIX (GMT+7 = UTC-7) -> chuẩn hóa thành "+0700".
_GMT_OFFSET = re.compile(r"\b(?:GMT|UTC)\s*([+-])\s*(\d{1,2})(?::?(\d{2}))?(?!\d)", re.I)
_ISO_SHAPED = re.compile(r"^\d{4}-\d{1,2}-\d{1,2}")
_HAS_LETTER = re.compile(r"[^\W\d_]")
# Hai giá trị mặc định khác nhau ở mọi trường: trường nào thay đổi giữa hai lần parse là trường
# KHÔNG có trong chuỗi gốc (dateutil tự điền từ ngày hiện tại nếu không chặn).
_DEFAULT_A = datetime(2000, 1, 1, 0, 0, 0)
_DEFAULT_B = datetime(2001, 2, 2, 1, 1, 0)

DATE_ONLY = "date_only"


class DateParseResult:
    """Outcome of parsing a source-provided date string."""

    __slots__ = ("confidence", "raw", "value")

    def __init__(self, value: datetime | None, confidence: str, raw: str | None):
        self.value = value
        # exact: có múi giờ; assumed_tz: không có múi giờ (gán múi giờ mặc định của nguồn);
        # date_only: nguồn chỉ cho biết NGÀY (không có giờ, hoặc đóng dấu đúng 00:00:00) — value là
        #   đầu ngày đó, thời điểm thật nằm đâu đó trong [value, value + 1 ngày);
        # fuzzy: parse bằng dateparser (ngôn ngữ tự nhiên); missing; invalid
        self.confidence = confidence
        self.raw = raw

    @property
    def date_only(self) -> bool:
        return self.confidence == DATE_ONLY

    def __repr__(self) -> str:  # pragma: no cover - debug helper
        return f"DateParseResult({self.value!r}, {self.confidence!r})"


def parse_datetime(
    value: object,
    *,
    default_tz: str | None = None,
    dayfirst: bool = False,
    max_future: timedelta = timedelta(days=1),
    min_year: int = 1995,
) -> DateParseResult:
    """Parse dates from feeds/APIs/HTML defensively.

    Accepts ``datetime``, ``time.struct_time`` (feedparser) or strings in RFC 822,
    ISO 8601, US-style ``MM/DD/YYYY h:mm:ss AM`` (``dayfirst=False``), Vietnamese
    ``DD/MM/YYYY`` (``dayfirst=True``) and relative formats ("3 giờ trước").
    Never raises: malformed values yield ``confidence="invalid"`` with ``value=None``.
    Never invents missing parts: a string without day/month/year is ``invalid`` (no
    "today" filling); a string without a time of day — or stamped exactly 00:00:00, the
    usual convention of feeds that only know the date — is ``date_only``.
    """
    raw = None if value is None else str(value)
    if value is None or (isinstance(value, str) and not value.strip()):
        return DateParseResult(None, "missing", raw)

    tz_default = get_tz(default_tz) if default_tz else UTC
    parsed: datetime | None = None
    confidence = "invalid"

    if isinstance(value, datetime):
        confidence = "exact" if value.tzinfo else "assumed_tz"
        parsed = ensure_aware(value, tz_default)
    elif isinstance(value, time.struct_time):
        try:
            parsed = datetime(*value[:6], tzinfo=UTC)
            confidence = DATE_ONLY if tuple(value[3:6]) == (0, 0, 0) else "exact"
        except (TypeError, ValueError):
            parsed = None
    elif isinstance(value, str):
        text = normalize_offsets(value.strip())
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")  # UnknownTimezoneWarning: kết quả naive -> assumed_tz
                dt = dateutil_parser.parse(text, tzinfos=_TZ_ABBREVIATIONS, dayfirst=dayfirst, default=_DEFAULT_A)
                probe = dateutil_parser.parse(text, tzinfos=_TZ_ABBREVIATIONS, dayfirst=dayfirst, default=_DEFAULT_B)
        except (ValueError, OverflowError, TypeError):
            dt = probe = None
        if dt is not None and probe is not None:
            if (dt.year, dt.month, dt.day) != (probe.year, probe.month, probe.day):
                return DateParseResult(None, "invalid", raw)  # thiếu ngày/tháng/năm: không tự điền
            has_time = (dt.hour, dt.minute) == (probe.hour, probe.minute)
            if not has_time or (dt.hour, dt.minute, dt.second, dt.microsecond) == (0, 0, 0, 0):
                confidence = DATE_ONLY
            else:
                confidence = "exact" if dt.tzinfo else "assumed_tz"
            parsed = ensure_aware(dt, tz_default)
        elif not _ISO_SHAPED.match(text) and _HAS_LETTER.search(text):
            # Chỉ chuỗi ngôn ngữ tự nhiên ("3 giờ trước") mới đi đường parse mờ; chuỗi dạng số/ISO
            # hỏng thì là invalid — không để dateparser "đoán" ra một ngày.
            parsed = _parse_fuzzy(text, default_tz or "UTC")
            confidence = "fuzzy" if parsed else "invalid"

    if parsed is None:
        return DateParseResult(None, "invalid", raw)
    now = utcnow()
    if parsed > now + max_future or parsed.year < min_year:
        return DateParseResult(None, "invalid", raw)
    return DateParseResult(parsed, confidence, raw)


def normalize_offsets(text: str) -> str:
    """Rewrite offsets dateutil gets wrong: ``GMT+7`` -> ``+0700``; bare ``+07`` after a time."""
    def gmt(match: re.Match[str]) -> str:
        sign, hours, minutes = match.group(1), int(match.group(2)), match.group(3) or "00"
        return f"{sign}{hours:02d}{minutes}"

    text = _GMT_OFFSET.sub(gmt, text)
    return _BARE_OFFSET.sub(lambda m: f"{m.group(1)}{m.group(2)}{m.group(3)}00", text)


def _parse_fuzzy(text: str, tz_name: str) -> datetime | None:
    try:
        import dateparser  # imported lazily: noticeably slow to import
    except ImportError:  # pragma: no cover - dependency is pinned
        return None
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        dt = dateparser.parse(
            text,
            languages=["vi", "en"],
            settings={
                "TIMEZONE": tz_name,
                "RETURN_AS_TIMEZONE_AWARE": True,
                "DATE_ORDER": "DMY",
                "RELATIVE_BASE": utcnow().astimezone(get_tz(tz_name)).replace(tzinfo=None),
                # "Tháng 11 2026" không có ngày -> None thay vì tự điền ngày hôm nay
                "REQUIRE_PARTS": ["day", "month", "year"],
            },
        )
    return ensure_aware(dt) if dt else None


def hours_since(dt: datetime, now: datetime | None = None) -> float:
    now = now or utcnow()
    return max(0.0, (now - ensure_aware(dt)).total_seconds() / 3600.0)
