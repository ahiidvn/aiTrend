"""Long-term content memory (data/history/topics.jsonl).

Small, append-only index that survives the 3-day retention of article files so the
system never re-creates an article or topic it already processed. Only the fields
required by the specification are stored — never the article body.
"""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, field_validator

from src.utils.fileio import append_jsonl, iter_jsonl
from src.utils.log import get_logger

log = get_logger(__name__)

HistoryStatus = Literal["draft", "needs_review", "rejected", "researched", "published"]
# Trạng thái được coi là "đã xử lý" (không tạo lại). "researched" (chế độ research-only)
# không chặn việc viết bài ở lần chạy sau.
PROCESSED_STATUSES = {"draft", "needs_review", "rejected", "published"}


class HistoryRecord(BaseModel):
    model_config = ConfigDict(extra="ignore")

    article_id: str
    normalized_title: str
    slug: str
    canonical_source_urls: list[str] = []
    topic_signature: list[str] = []
    event_fingerprint: str | None = None
    content_fingerprint: str | None = None  # SimHash 64-bit (hex)
    content_hash: str | None = None  # SHA-256 của nội dung chính
    created_date: str = ""  # YYYY-MM-DD (Asia/Ho_Chi_Minh); "" nếu bản ghi cũ/sửa tay thiếu ngày
    created_at: datetime | None = None
    category: str | None = None
    status: HistoryStatus = "draft"

    @field_validator("canonical_source_urls", "topic_signature", mode="before")
    @classmethod
    def _lists(cls, value: Any) -> Any:
        # null / chuỗi đơn trong bản ghi sửa tay: trước đây làm hỏng cả dòng -> chủ đề bị coi là CHƯA xử lý.
        if value is None:
            return []
        if isinstance(value, str):
            return [value]
        return [str(v) for v in value if v is not None] if isinstance(value, list) else value

    @field_validator("slug", "normalized_title", mode="before")
    @classmethod
    def _text(cls, value: Any) -> Any:
        return "" if value is None else str(value)

    @field_validator("category", mode="before")
    @classmethod
    def _category(cls, value: Any) -> Any:
        return None if value is None else str(value)

    @field_validator("created_at", mode="before")
    @classmethod
    def _created_at(cls, value: Any) -> Any:
        if value is None or isinstance(value, datetime):
            return value
        try:
            return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return None  # "30/11/2026": giữ bản ghi (vẫn chặn trùng), bỏ thông tin giờ

    @field_validator("status", mode="before")
    @classmethod
    def _status(cls, value: Any) -> Any:
        # Bản ghi sửa tay ("Draft", " published ") hoặc trạng thái lạ vẫn phải CHẶN viết lại:
        # trạng thái không nhận ra được coi là đã xử lý ("needs_review"), không bị bỏ qua.
        text = str(value or "draft").strip().lower().replace("-", "_").replace(" ", "_")
        return text if text in _STATUSES else "needs_review"

    @field_validator("created_date", mode="before")
    @classmethod
    def _created(cls, value: Any) -> Any:
        text = str(value or "")[:10]
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            return ""  # ngày sai định dạng: giữ bản ghi (vẫn chặn trùng), chỉ bỏ thông tin ngày


_STATUSES = {"draft", "needs_review", "rejected", "researched", "published"}


class HistoryIndex:
    def __init__(self, history_dir: Path):
        self.path = Path(history_dir) / "topics.jsonl"
        self._records: list[HistoryRecord] | None = None
        self.skipped = 0  # số dòng không đọc được (được ghi cảnh báo, không bỏ qua âm thầm)

    def records(self) -> list[HistoryRecord]:
        if self._records is None:
            latest: dict[str, HistoryRecord] = {}
            self.skipped = 0
            for raw in iter_jsonl(self.path):
                try:
                    record = HistoryRecord.model_validate(raw)
                except ValueError as exc:
                    self.skipped += 1
                    log.warning("Bỏ qua bản ghi lịch sử không hợp lệ (%s): %s", exc.__class__.__name__,
                                str(raw)[:160])
                    continue
                latest[record.article_id] = record  # bản ghi sau (cập nhật trạng thái) thắng
            self._records = list(latest.values())
        return self._records

    def processed(self) -> list[HistoryRecord]:
        return [r for r in self.records() if r.status in PROCESSED_STATUSES]

    def contains(self, article_id: str) -> bool:
        return any(r.article_id == article_id for r in self.records())

    def get(self, article_id: str) -> HistoryRecord | None:
        for record in self.records():
            if record.article_id == article_id:
                return record
        return None

    def append(self, record: HistoryRecord) -> bool:
        """Idempotent append: identical (article_id, status) is written once."""
        existing = self.get(record.article_id)
        if existing and existing.status == record.status:
            return False
        append_jsonl(self.path, [record.model_dump(mode="json")])
        records = [r for r in self.records() if r.article_id != record.article_id]
        records.append(record)
        self._records = records
        return True

    def slugs(self) -> set[str]:
        return {r.slug for r in self.records() if r.slug}
