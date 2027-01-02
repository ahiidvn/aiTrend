"""Article store with a write-ahead journal so a crash between "write article files" and
"update history index" is repaired automatically on the next run (spec §21).

Write protocol for one article:
  1. journal: phase=begun (target dir, history record)
  2. write every file into output/.staging/<article_id>/
  3. os.replace(staging -> output/articles/YYYY-MM-DD/<slug>/)   (atomic on one volume)
  4. journal: phase=files_written
  5. append the history record (idempotent by article_id)
  6. journal: entry removed (committed)
Recovery (``recover()``) completes or rolls back any unfinished entry.
"""

from __future__ import annotations

import os
import shutil
from datetime import date
from pathlib import Path
from typing import Any

from src.core.models import GeneratedArticle, TopicCluster
from src.deduplication.fingerprint import simhash64, simhash_hex
from src.exporters.json_export import metadata_json, quality_json, research_json
from src.exporters.markdown import build_markdown_document
from src.storage.history import HistoryIndex, HistoryRecord
from src.utils.fileio import atomic_write_json, atomic_write_text, read_json
from src.utils.log import get_logger
from src.utils.text import markdown_to_plain, normalize_title
from src.utils.timeutil import isoformat, utcnow
from src.utils.urls import url_key

log = get_logger(__name__)


class ArticleStore:
    def __init__(self, articles_dir: Path, staging_dir: Path, state_dir: Path, history: HistoryIndex):
        self.articles_dir = Path(articles_dir)
        self.staging_dir = Path(staging_dir)
        self.journal_path = Path(state_dir) / "journal.json"
        self.history = history

    # ------------------------------------------------------------------ journal
    def _journal(self) -> dict[str, Any]:
        return read_json(self.journal_path, default={}) or {}

    def _save_journal(self, data: dict[str, Any]) -> None:
        atomic_write_json(self.journal_path, data)

    def _journal_set(self, article_id: str, entry: dict[str, Any] | None) -> None:
        data = self._journal()
        if entry is None:
            data.pop(article_id, None)
        else:
            data[article_id] = entry
        self._save_journal(data)

    # ------------------------------------------------------------------ paths
    def article_dir(self, day: date, slug: str) -> Path:
        return self.articles_dir / day.isoformat() / slug

    @staticmethod
    def history_record(article: GeneratedArticle, day: date) -> HistoryRecord:
        meta = article.metadata
        topic_signature = sorted(set(meta.secondary_keywords[:6]) | {meta.primary_keyword} |
                                 set(meta.related_entities[:6]))
        plain = markdown_to_plain(article.markdown_body)
        return HistoryRecord(
            article_id=meta.id,
            normalized_title=normalize_title(meta.title),
            slug=meta.slug,
            canonical_source_urls=sorted({url_key(u) for u in meta.source_urls}),
            topic_signature=[t for t in topic_signature if t],
            event_fingerprint=None,
            content_fingerprint=simhash_hex(simhash64(plain)),
            content_hash=meta.content_hash,
            created_date=day.isoformat(),
            created_at=meta.created_at,
            category=meta.category,
            status=meta.status,
        )

    # ------------------------------------------------------------------ write
    def write(self, article: GeneratedArticle, day: date, *, cluster: TopicCluster | None = None,
              fail_after_files: bool = False) -> Path:
        meta = article.metadata
        final_dir = self.article_dir(day, meta.slug)
        record = self.history_record(article, day)
        if cluster is not None:
            record.event_fingerprint = cluster.event_fingerprint
            record.canonical_source_urls = sorted(set(record.canonical_source_urls)
                                                  | {url_key(u) for u in cluster.source_urls()})
            record.topic_signature = sorted(set(record.topic_signature) | set(cluster.topic_signature))
        if final_dir.exists():
            existing = read_json(final_dir / "metadata.json", default={}) or {}
            if existing.get("id") == meta.id:
                log.info("Bài %s đã tồn tại (%s) — bỏ qua ghi lại (idempotent)", meta.id, final_dir)
                self.history.append(record)
                return final_dir
            raise FileExistsError(f"Thư mục {final_dir} đã thuộc bài khác (id={existing.get('id')})")
        staging = self.staging_dir / meta.id
        self._journal_set(meta.id, {
            "phase": "begun", "final_dir": final_dir.as_posix(), "staging_dir": staging.as_posix(),
            "record": record.model_dump(mode="json"), "at": isoformat(utcnow()),
        })
        if staging.exists():
            shutil.rmtree(staging)
        staging.mkdir(parents=True, exist_ok=True)
        atomic_write_text(staging / "article.md", build_markdown_document(article))
        atomic_write_text(staging / "article.html", article.html)
        atomic_write_text(staging / "metadata.json", metadata_json(article))
        atomic_write_text(staging / "research.json", research_json(article, cluster))
        atomic_write_text(staging / "quality-report.json", quality_json(article))
        for name, content in article.code_files.items():
            atomic_write_text(staging / "code" / name, content)
        for name, content in article.prompt_files.items():
            atomic_write_text(staging / "prompts" / name, content)
        final_dir.parent.mkdir(parents=True, exist_ok=True)
        os.replace(staging, final_dir)
        self._journal_set(meta.id, {**self._journal().get(meta.id, {}), "phase": "files_written"})
        if fail_after_files:  # chỉ dùng trong kiểm thử để mô phỏng sự cố giữa hai bước
            raise RuntimeError("simulated crash between article write and history update")
        self.history.append(record)
        self._journal_set(meta.id, None)
        return final_dir

    # ------------------------------------------------------------------ recovery
    def recover(self) -> list[str]:
        """Finish or roll back unfinished writes. Returns human-readable actions."""
        actions: list[str] = []
        journal = self._journal()
        for article_id, entry in list(journal.items()):
            final_dir = Path(entry.get("final_dir", ""))
            staging = Path(entry.get("staging_dir", ""))
            record_data = entry.get("record") or {}
            final_ok = final_dir.is_dir() and (final_dir / "metadata.json").exists()
            if final_ok:
                try:
                    record = HistoryRecord.model_validate(record_data)
                except ValueError:
                    record = None
                if record is not None and self.history.append(record):
                    actions.append(f"Phục hồi: bổ sung chỉ mục lịch sử cho {article_id}")
                else:
                    actions.append(f"Phục hồi: {article_id} đã có trong chỉ mục")
            else:
                if staging.exists() and staging.is_dir() and self.staging_dir in staging.resolve().parents:
                    shutil.rmtree(staging, ignore_errors=True)
                actions.append(f"Phục hồi: hủy lần ghi dang dở của {article_id}")
            journal.pop(article_id, None)
        if actions:
            self._save_journal(journal)
        return actions
