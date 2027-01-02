"""Persistent AI usage & quota tracking (data/state/ai-usage.json).

Tracks per provider and day: requests, successes, failures, input/output tokens,
latency and estimated cost; plus "exhausted until" markers when a provider reports
quota exhaustion. Day keys follow each provider's quota-reset timezone.
"""

from __future__ import annotations

import shutil
import threading
import time
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from src.core.config import ProviderConfig
from src.utils.fileio import atomic_write_json, read_json
from src.utils.log import get_logger
from src.utils.timeutil import get_tz, isoformat, parse_iso, utcnow

KEEP_DAYS = 7
log = get_logger(__name__)


class UsageTracker:
    def __init__(self, path: Path, *, cost_timezone: str = "Asia/Ho_Chi_Minh"):
        self.path = Path(path)
        self.cost_tz = cost_timezone
        self.load_problem: str | None = None  # tệp hỏng: hạn mức/chi phí đã dùng hôm nay không còn tin được
        data = self._load()
        self.days: dict[str, dict[str, dict[str, Any]]] = data["days"]
        self.cost_days: dict[str, float] = data["cost_days"]
        self.quota: dict[str, dict[str, Any]] = data["quota"]
        self.last_status: dict[str, dict[str, Any]] = data["last_status"]
        self._minute: dict[str, deque[tuple[float, int]]] = {}
        self._run: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()
        self.last_block: str | None = None

    @property
    def backup_path(self) -> Path:
        return self.path.with_name(self.path.name + ".bak")

    @staticmethod
    def _valid(data: Any) -> bool:
        if not isinstance(data, dict) or not all(isinstance(data.get(k, {}), dict)
                                                 for k in ("days", "cost_days", "quota", "last_status")):
            return False
        days_ok = all(isinstance(per_day, dict) and all(isinstance(b, dict) for b in per_day.values())
                      for per_day in data.get("days", {}).values())
        nested_ok = all(isinstance(v, dict) for k in ("quota", "last_status") for v in data.get(k, {}).values())
        costs_ok = all(isinstance(v, int | float) for v in data.get("cost_days", {}).values())
        return days_ok and nested_ok and costs_ok

    def _load(self) -> dict[str, Any]:
        """Read the counters; a torn or mis-shaped file falls back to the last good backup and is
        reported (never silently reset — that would forget "exhausted for today" and spent cost)."""
        empty = {"days": {}, "cost_days": {}, "quota": {}, "last_status": {}}
        if not self.path.exists():
            return empty
        data = read_json(self.path)
        if self._valid(data):
            return {**empty, **{k: data.get(k, {}) for k in empty}}
        backup = read_json(self.backup_path)
        if self._valid(backup):
            self.load_problem = f"{self.path.name} hỏng — đã khôi phục từ bản sao lưu gần nhất"
            log.warning(self.load_problem)
            return {**empty, **{k: backup.get(k, {}) for k in empty}}
        self.load_problem = (f"{self.path.name} hỏng và không có bản sao lưu dùng được — không biết hạn mức/chi phí "
                             "đã dùng hôm nay; provider trả phí bị khóa trong lần chạy này")
        log.error(self.load_problem)
        return empty

    # ------------------------------------------------------------------ keys
    @staticmethod
    def day_key(provider: ProviderConfig, now: datetime | None = None) -> str:
        return (now or utcnow()).astimezone(get_tz(provider.quota_reset_timezone)).date().isoformat()

    def _cost_day(self, now: datetime | None = None) -> str:
        return (now or utcnow()).astimezone(get_tz(self.cost_tz)).date().isoformat()

    def _bucket(self, provider: ProviderConfig) -> dict[str, Any]:
        day = self.days.setdefault(self.day_key(provider), {})
        return day.setdefault(provider.id, {
            "requests": 0, "successes": 0, "failures": 0, "input_tokens": 0, "output_tokens": 0,
            "latency_ms": 0, "estimated_cost_usd": 0.0, "models": {},
        })

    def _run_bucket(self, provider_id: str) -> dict[str, Any]:
        return self._run.setdefault(provider_id, {
            "provider": provider_id, "model": None, "requests": 0, "successes": 0, "failures": 0,
            "input_tokens": 0, "output_tokens": 0, "estimated_cost_usd": 0.0, "total_latency_ms": 0,
            "last_status": None, "last_error": None,
        })

    # ------------------------------------------------------------------ queries
    def today(self, provider: ProviderConfig) -> dict[str, Any]:
        return self.days.get(self.day_key(provider), {}).get(provider.id, {})

    @staticmethod
    def quota_key(provider_id: str, model: str | None = None) -> str:
        """Exhaustion markers are per provider, or per provider+model when the provider applies
        quotas per model (Gemini: each model has its own RPM/TPM/RPD)."""
        return f"{provider_id}|{model}" if model else provider_id

    def marker(self, key: str) -> dict[str, Any] | None:
        """Active exhaustion marker stored under ``key`` (see ``quota_key``): until/daily/reason/remaining."""
        entry = self.quota.get(key) or {}
        until = parse_iso(entry.get("exhausted_until"))
        now = utcnow()
        if not until or until <= now:
            return None
        marked = parse_iso(entry.get("marked_at"))
        daily = bool(entry.get("daily")) if "daily" in entry else bool(marked and (until - marked) > timedelta(hours=1))
        return {"key": key, "until": until, "daily": daily, "reason": entry.get("reason", ""),
                "remaining": (until - now).total_seconds()}

    def exhausted_info(self, provider_id: str, model: str | None = None) -> dict[str, Any] | None:
        """Active marker (provider-level first, then model-level)."""
        info = self.marker(provider_id)
        if info is None and model:
            info = self.marker(self.quota_key(provider_id, model))
        return info

    def exhausted(self, provider_id: str, model: str | None = None) -> tuple[bool, str | None]:
        info = self.exhausted_info(provider_id, model)
        if info:
            return True, f"hết quota tới {isoformat(info['until'])} ({info['reason']})"
        return False, None

    def clear_exhausted(self, key: str) -> None:
        self.quota.pop(key, None)

    def next_cooldown(self, key: str, base: float, maximum: float) -> float:
        """Cooldown for a model overloaded again right after its previous cooldown ended: doubled each time (up to
        ``maximum``). A model that answers clears its marker (``clear_exhausted``) and starts again at ``base``.
        E2E #14: gemini-4-hydrogen/3-flash-preview stayed overloaded all night and every 10 minutes cost a
        request 1–2 minutes of retries before falling back."""
        entry = self.quota.get(key) or {}
        if entry.get("daily") or not entry.get("cooldown_s"):
            return base
        until = parse_iso(entry.get("exhausted_until"))
        previous = float(entry["cooldown_s"])
        if until is None or (utcnow() - until).total_seconds() > max(base, previous):
            return base  # lần quá tải trước đã lâu: coi như mới
        return min(maximum, max(base, previous * 2))

    def check_limits(self, provider: ProviderConfig, est_tokens: int, *,
                     tpm_tokens: int | None = None, model: str | None = None) -> tuple[bool, str | None, float]:
        """(allowed, reason, wait_seconds) against configured rpd/tpd/rpm/tpm.

        ``est_tokens`` (input + reserved output) is checked against TPD; ``tpm_tokens`` (defaults
        to ``est_tokens``) against TPM — Gemini counts only *input* tokens per minute.
        ``model`` also applies the provider's ``model_limits`` for that model (own RPD/RPM/TPM window).
        ``last_block`` tells why a request was refused: exhausted | rpd | tpd | tpm_request | model_rpd |
        model_tpm_request.
        """
        tpm_tokens = est_tokens if tpm_tokens is None else tpm_tokens
        self.last_block = None
        exhausted, reason = self.exhausted(provider.id)
        if exhausted:
            self.last_block = "exhausted"
            return False, reason, 0.0
        limits = provider.limits
        today = self.today(provider)
        if limits.rpd is not None and today.get("requests", 0) >= limits.rpd:
            self.last_block = "rpd"
            return False, f"đạt giới hạn {limits.rpd} request/ngày (theo cấu hình)", 0.0
        if limits.tpd is not None and today.get("input_tokens", 0) + today.get("output_tokens", 0) \
                + est_tokens > limits.tpd:
            self.last_block = "tpd"
            return False, f"vượt {limits.tpd} token/ngày (theo cấu hình)", 0.0
        if limits.tpm is not None and tpm_tokens > limits.tpm:
            self.last_block = "tpm_request"
            return False, f"request ước tính {tpm_tokens} token > TPM {limits.tpm}", 0.0
        wait = self._window_wait(provider.id, limits.rpm, limits.tpm, tpm_tokens)
        model_limits = provider.limits_for_model(model)
        if model_limits is not None:
            used = self.model_requests_today(provider, model)
            if model_limits.rpd is not None and used >= model_limits.rpd:
                self.last_block = "model_rpd"
                return False, f"model {model} đạt giới hạn {model_limits.rpd} request/ngày (theo cấu hình)", 0.0
            if model_limits.tpm is not None and tpm_tokens > model_limits.tpm:
                self.last_block = "model_tpm_request"
                return False, f"request ước tính {tpm_tokens} token > TPM {model_limits.tpm} của model {model}", 0.0
            wait = max(wait, self._window_wait(self.quota_key(provider.id, model), model_limits.rpm,
                                               model_limits.tpm, tpm_tokens))
        return True, None, wait

    def _window_wait(self, key: str, rpm: int | None, tpm: int | None, tpm_tokens: int) -> float:
        """Seconds to wait so that one more request stays within ``rpm``/``tpm`` over the last 60 seconds."""
        window = self._minute.setdefault(key, deque())
        now = time.monotonic()
        while window and now - window[0][0] > 60:
            window.popleft()
        wait = 0.0
        if rpm is not None and rpm > 0 and len(window) >= rpm:
            wait = max(wait, 60 - (now - window[len(window) - rpm][0]))
        if tpm is not None and window:
            # Chờ tới khi đủ số request cũ rời cửa sổ 60 giây để tổng token (kể cả request này) <= TPM.
            total = sum(t for _, t in window) + tpm_tokens
            for stamp, tokens in window:
                if total <= tpm:
                    break
                total -= tokens
                wait = max(wait, 60 - (now - stamp))
        return max(0.0, wait)

    def model_requests_today(self, provider: ProviderConfig, model: str | None) -> int:
        return int((self.today(provider).get("model_requests") or {}).get(model or "", 0))

    # ------------------------------------------------------------------ recording
    def record_attempt(self, provider: ProviderConfig, est_tokens: int, *, tpm_tokens: int | None = None,
                       model: str | None = None) -> None:
        with self._lock:
            tokens = est_tokens if tpm_tokens is None else tpm_tokens
            stamp = time.monotonic()
            self._minute.setdefault(provider.id, deque()).append((stamp, tokens))
            bucket = self._bucket(provider)
            bucket["requests"] += 1
            if model:
                self._minute.setdefault(self.quota_key(provider.id, model), deque()).append((stamp, tokens))
                per_model = bucket.setdefault("model_requests", {})
                per_model[model] = int(per_model.get(model, 0)) + 1
            self._run_bucket(provider.id)["requests"] += 1

    def record_success(self, provider: ProviderConfig, model: str, input_tokens: int, output_tokens: int,
                       latency_ms: int, cost: float) -> None:
        with self._lock:
            bucket = self._bucket(provider)
            bucket["successes"] += 1
            bucket["input_tokens"] += input_tokens
            bucket["output_tokens"] += output_tokens
            bucket["latency_ms"] += latency_ms
            bucket["estimated_cost_usd"] = round(bucket["estimated_cost_usd"] + cost, 6)
            bucket["models"][model] = bucket["models"].get(model, 0) + 1
            day = self._cost_day()
            self.cost_days[day] = round(float(self.cost_days.get(day, 0.0)) + cost, 6)
            run = self._run_bucket(provider.id)
            run.update(model=model, last_status="ok", last_error=None)
            run["successes"] += 1
            run["input_tokens"] += input_tokens
            run["output_tokens"] += output_tokens
            run["total_latency_ms"] += latency_ms
            run["estimated_cost_usd"] = round(run["estimated_cost_usd"] + cost, 6)
            self.last_status[provider.id] = {"status": "ok", "at": isoformat(utcnow()), "model": model}

    def record_failure(self, provider: ProviderConfig, error: str, *, status: str = "error") -> None:
        with self._lock:
            self._bucket(provider)["failures"] += 1
            run = self._run_bucket(provider.id)
            run["failures"] += 1
            run["last_status"] = status
            run["last_error"] = error[:300]
            self.last_status[provider.id] = {"status": status, "at": isoformat(utcnow()), "error": error[:300]}

    def mark_exhausted(self, provider: ProviderConfig, *, reason: str, retry_after: float | None,
                       daily: bool, model: str | None = None) -> None:
        """Record "do not call until": next quota reset (00:05 provider time) for daily quotas,
        otherwise ``retry_after`` (min 30s; 60s when the provider gave no hint — a short marker the
        router waits out instead of abandoning the provider for the whole run)."""
        now = utcnow()
        if daily:
            local = now.astimezone(get_tz(provider.quota_reset_timezone))
            reset_local = (local + timedelta(days=1)).replace(hour=0, minute=5, second=0, microsecond=0)
            until = reset_local.astimezone(now.tzinfo)
        else:
            until = now + timedelta(seconds=max(30.0, retry_after if retry_after is not None else 60.0))
        self.quota[self.quota_key(provider.id, model)] = {
            "exhausted_until": isoformat(until), "reason": reason[:200], "marked_at": isoformat(now),
            "daily": bool(daily),
            **({"cooldown_s": float(retry_after)} if not daily and retry_after else {}),
        }

    def run_usage(self) -> list[dict[str, Any]]:
        return list(self._run.values())

    def save(self) -> None:
        cutoff = (utcnow() - timedelta(days=KEEP_DAYS)).date().isoformat()
        self.days = {d: v for d, v in self.days.items() if d >= cutoff}
        self.cost_days = {d: v for d, v in self.cost_days.items() if d >= cutoff}
        atomic_write_json(self.path, {
            "updated_at": isoformat(utcnow()),
            "note": "Bộ đếm nội bộ để kiểm soát quota/chi phí; không thay thế trang quota/billing của provider.",
            "days": self.days, "cost_days": self.cost_days, "quota": self.quota, "last_status": self.last_status,
        })
        # Bản sao lưu = trạng thái tốt mới nhất (kể cả sau lần ghi đầu tiên): tệp chính bị hỏng (sửa tay, xung đột
        # git…) vẫn khôi phục được dấu "hết quota ngày" và chi phí đã dùng.
        shutil.copyfile(self.path, self.backup_path)
