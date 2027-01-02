"""Free-tier provider router with quota awareness, retries and automatic model fallback.

The project only uses the Gemini API free tier, but the router stays provider-agnostic. For every
request it walks providers in priority order and, for each one:
  1. skips it if the free-only policy forbids it (anything that is not ``cost_model: free_tier``);
  2. resolves the model (discovery + preferences) — when the provider applies quotas per
     model and the chosen model is exhausted, the next preferred model is used — and checks
     the request fits the model's context window / output limit;
  3. re-checks the free-only policy for the chosen model;
  4. checks local quota counters (rpd/tpd/rpm/tpm) and "exhausted" markers; markers that
     expire within ``routing.rpm_wait_max_seconds`` are waited out instead of skipped;
  5. sends the request with bounded retries: transient errors (~1 min of backoff; when the
     provider has per-model quotas and a spare model, the overloaded model is retried
     ``routing.overload_retries_with_fallback`` times, then avoided for
     ``routing.overload_cooldown_seconds`` and the spare model is used), short
     rate limits (provider delay or exponential backoff when none is given) and one retry
     with a doubled output budget after MAX_TOKENS/length;
  6. on quota exhaustion, auth errors, refusals or repeated failures, moves on.

Error contract (the editorial pipeline relies on it):
  * ``NoProviderAvailable`` is raised ONLY when no provider can serve the request because
    every provider is unavailable (unconfigured, policy-blocked, exhausted, circuit-open or
    too small). It carries ``capacity`` (every usable provider was too small for this request
    — shrinking it may help) and ``exhausted`` (every provider is unavailable for the rest of
    the day/run — stop generating).
  * Failures specific to this request (safety/recitation block, output still truncated after
    the retry, 400 bad request, transient errors after all retries) re-raise that
    ``AIProviderError`` subclass so the caller can fail just this topic and continue.
Never a fake output.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable
from dataclasses import dataclass, replace

from src.ai_providers.base import AIProvider, AIRequest, AIResponse, model_matches
from src.ai_providers.cost import CostGuard
from src.ai_providers.usage import UsageTracker
from src.core.config import AppConfig
from src.core.errors import (
    AIAuthError,
    AIBadRequest,
    AIContentBlocked,
    AIOutputTruncated,
    AIProviderError,
    AIQuotaExceeded,
    AITransientError,
    CostPolicyViolation,
    NoProviderAvailable,
)
from src.utils.log import get_logger

log = get_logger(__name__)

# Lỗi tạm thời (503 quá tải, mạng...): ~55 giây chờ tổng cộng trước khi bỏ provider cho request này.
TRANSIENT_BACKOFF = (8.0, 16.0, 30.0)
# 429 không kèm thời gian chờ: 15s, 30s, 60s... (trần rpm_wait_max_seconds).
QUOTA_BACKOFF_BASE = 15.0
TRUNCATION_SCALE = 2.0
OVERLOAD_REASON = "model quá tải"  # tiền tố lý do của dấu tạm tránh model quá tải (không phải hết quota)
OVERLOAD_MAX_COOLDOWN = 3600.0  # quá tải liên tiếp: thời gian tạm tránh nhân đôi mỗi lần, tối đa 1 giờ


def _is_overload(marker: dict | None) -> bool:
    return bool(marker) and not marker["daily"] and str(marker.get("reason", "")).startswith(OVERLOAD_REASON)


def _preference_index(provider: AIProvider, model: str) -> int | None:
    """Index of the first ``model_preferences`` entry matching the model (its "family")."""
    return next((i for i, pref in enumerate(provider.cfg.model_preferences) if model_matches(model, [pref])), None)


@dataclass
class _Failure:
    """Why one provider could not serve this request.

    kind: ``error`` (request-specific failure — re-raised if nothing else succeeds), ``capacity``
    (request too large for this provider), ``day`` (unavailable for the rest of the day/run) or
    ``temporary`` (rate limited / waiting longer than allowed).
    """

    kind: str
    message: str
    error: AIProviderError | None = None


class ProviderRouter:
    def __init__(
        self,
        config: AppConfig,
        providers: list[AIProvider],
        usage: UsageTracker,
        *,
        preferred: str | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.config = config
        self.ai = config.settings.ai
        self.routing = config.providers.routing
        self.usage = usage
        self.guard = CostGuard()
        self.sleep = sleep
        ordered = sorted(providers, key=lambda p: p.cfg.priority)
        if preferred:
            # "gemini" = ưu tiên gemini rồi fallback như thường; "gemini!" = CHỈ dùng gemini.
            only = preferred.endswith("!")
            preferred = preferred.rstrip("!")
            if only:
                ordered = [p for p in ordered if p.id == preferred]
            ordered.sort(key=lambda p: (p.id != preferred, p.cfg.priority))
        self.providers = ordered
        self.preferred = preferred
        self._consecutive_failures: dict[str, int] = {}
        self.last_errors: list[str] = []
        self._skip_logged: set[tuple[str, str]] = set()

    # ------------------------------------------------------------------ helpers
    @property
    def wait_max(self) -> float:
        return float(self.routing.rpm_wait_max_seconds)

    def estimate_tokens(self, text: str) -> int:
        return int(len(text) / max(1.0, self.ai.chars_per_token)) + 16

    def _circuit_open(self, pid: str) -> bool:
        return self._consecutive_failures.get(pid, 0) >= self.routing.circuit_breaker_failures

    def _fail(self, pid: str) -> None:
        self._consecutive_failures[pid] = self._consecutive_failures.get(pid, 0) + 1

    @staticmethod
    def _per_model(provider: AIProvider) -> bool:
        return bool(provider.options.get("quota_per_model"))

    def _marker_model(self, provider: AIProvider, model: str) -> str | None:
        return model if self._per_model(provider) else None

    def _wait_marker(self, marker: dict) -> None:
        remaining = max(0.0, float(marker["remaining"]))
        log.info("Chờ %.0fs tới khi hạn mức tạm thời (%s) hồi lại", remaining, marker["key"])
        self.sleep(remaining + 0.5)
        self.usage.clear_exhausted(marker["key"])

    def _exhausted_models(self, provider: AIProvider, *, hard_only: bool = False) -> set[str]:
        """Models of a per-model provider with an active marker longer than ``wait_max``; ``hard_only`` ignores
        overload cooldowns (a temporarily overloaded model is not an exhausted one)."""
        prefix = f"{provider.id}|"
        models = set()
        for key in list(self.usage.quota):
            if key.startswith(prefix):
                marker = self.usage.marker(key)
                if marker and marker["remaining"] > self.wait_max and not (hard_only and _is_overload(marker)):
                    models.add(key[len(prefix):])
        return models

    def _overloaded_fallback(self, provider: AIProvider, tried: set[str]) -> str | None:
        """Every usable model of the provider is in overload cooldown: retry the one whose cooldown ends first
        instead of failing the request (an overload is temporary; the model may already answer again)."""
        prefix = f"{provider.id}|"
        best: tuple[str, float] | None = None
        for key in list(self.usage.quota):
            if not key.startswith(prefix):
                continue
            model = key[len(prefix):]
            marker = self.usage.marker(key)
            if model in tried or not _is_overload(marker):
                continue
            if best is None or marker["remaining"] < best[1]:  # type: ignore[index]
                best = (model, marker["remaining"])  # type: ignore[index]
        return best[0] if best else None

    def _log_skip(self, pid: str, model: str, alternative: str, reason: str) -> None:
        key = (pid, model)
        if key in self._skip_logged:
            return
        self._skip_logged.add(key)
        log.info("%s: bỏ qua model %s (%s) -> dùng model dự phòng %s", pid, model, reason[:120], alternative)

    # ------------------------------------------------------------------ status
    def _availability(self, provider: AIProvider) -> tuple[str | None, bool]:
        """(reason, day_level) using only local state — reason None = usable now or after a short wait."""
        pid = provider.id
        policy = self.guard.policy_block(provider)
        if policy:
            return f"{pid}: {policy}", True
        if self._circuit_open(pid):
            return f"{pid}: tạm ngưng trong lần chạy (lỗi liên tiếp)", True
        marker = self.usage.marker(pid)
        if marker and marker["remaining"] > self.wait_max:
            return f"{pid}: hết quota tới {marker['until'].isoformat()} ({marker['reason']})", marker["daily"]
        if self._per_model(provider) and provider._model:
            marker = self.usage.marker(self.usage.quota_key(pid, provider._model))
            # Chỉ coi là không dùng được khi model chính và mọi model dự phòng đều hết quota THẬT (model đang quá tải
            # tạm thời vẫn được thử lại — xem _overloaded_fallback).
            hard = self._exhausted_models(provider, hard_only=True)
            if marker and provider._models is not None and provider._model in hard \
                    and provider.alternative_model(hard) is None:
                return (f"{pid}: model {provider._model} hết quota tới {marker['until'].isoformat()}",
                        marker["daily"])
        limits = provider.cfg.limits
        today = self.usage.today(provider.cfg)
        if limits.rpd is not None and today.get("requests", 0) >= limits.rpd:
            return f"{pid}: đạt giới hạn {limits.rpd} request/ngày (theo cấu hình)", True
        if limits.tpd is not None and today.get("input_tokens", 0) + today.get("output_tokens", 0) >= limits.tpd:
            return f"{pid}: đạt giới hạn {limits.tpd} token/ngày (theo cấu hình)", True
        return None, False

    def eligible(self) -> list[tuple[AIProvider, str | None]]:
        return [(provider, self._availability(provider)[0]) for provider in self.providers]

    def available(self) -> bool:
        return any(reason is None for _, reason in self.eligible())

    def _pick_model(self, provider: AIProvider, *, wait: bool = True,
                    skip: set[str] | frozenset[str] = frozenset()) -> tuple[str | None, str | None, bool]:
        """(model, skip_reason, day_level). Short markers are waited out (``wait``); per-model
        quotas fall back to the next preferred model of the same provider; ``skip`` = models this request
        must not use (a whole overloaded model family)."""
        pid = provider.id
        try:
            model = provider.resolve_model()
        except Exception as exc:
            return None, f"{pid}: không chọn được model ({exc})", True
        if self._per_model(provider):
            excluded: set[str] = set()
            for _ in range(max(8, len(provider.models()) + 1)):
                if model in skip:
                    excluded.add(model)
                    alternative = provider.alternative_model(excluded | set(skip))
                    if not alternative:
                        return None, f"{pid}: các model còn lại cùng nhóm đang quá tải", False
                    model = alternative
                    continue
                marker = self.usage.marker(self.usage.quota_key(pid, model))
                if not marker:
                    break
                if marker["remaining"] <= self.wait_max and not _is_overload(marker):
                    if wait:
                        self._wait_marker(marker)
                    break
                excluded.add(model)
                alternative = provider.alternative_model(excluded | set(skip))
                if not alternative and _is_overload(marker) and marker["remaining"] <= self.wait_max:
                    break  # dấu tạm tránh sắp hết và không còn model khác: dùng luôn, không ngồi chờ
                if not alternative:
                    what = "đang quá tải" if _is_overload(marker) else "hết quota"
                    return None, f"{pid}: model {model} {what} ({marker['reason']})", marker["daily"]
                self._log_skip(pid, model, alternative, marker["reason"])
                model = alternative
        marker = self.usage.marker(pid)
        if marker:
            if marker["remaining"] > self.wait_max:
                return None, f"{pid}: hết quota tới {marker['until'].isoformat()} ({marker['reason']})", \
                    marker["daily"]
            if wait:
                self._wait_marker(marker)
        return model, None, False

    def max_output_capacity(self) -> int:
        """Largest output budget among currently usable providers (0 if none)."""
        best = 0
        for provider, reason in self.eligible():
            if reason:
                continue
            model, why, _ = self._pick_model(provider, wait=False)
            if model is None and self._per_model(provider):
                model = self._overloaded_fallback(provider, set())
            if model is None:
                log.debug("Bỏ qua %s khi ước lượng dung lượng đầu ra: %s", provider.id, why)
                continue
            best = max(best, provider.limits_for(model)[1])
        return best

    def remaining_requests_estimate(self) -> int | None:
        """Sum of remaining configured daily requests for usable providers (None = unbounded). A provider with
        per-model limits counts the remaining RPD of every model it may still use (preferred model + fallbacks)."""
        total = 0
        for provider, reason in self.eligible():
            if reason:
                continue
            rpd = provider.cfg.limits.rpd
            remaining = None if rpd is None else max(0, rpd - int(self.usage.today(provider.cfg).get("requests", 0)))
            if provider.cfg.model_limits:
                per_model = self._model_rpd_remaining(provider)
                if per_model is not None:
                    remaining = per_model if remaining is None else min(remaining, per_model)
            if remaining is None:
                return None
            total += remaining
        return total

    def _model_rpd_remaining(self, provider: AIProvider) -> int | None:
        """Remaining requests today over the provider's usable models according to ``model_limits``;
        None when one of them has no configured RPD (unbounded)."""
        try:
            first = provider.resolve_model()
        except Exception:
            return None
        candidates = [first]
        exclude = self._exhausted_models(provider, hard_only=True) | {first}
        for _ in range(len(provider.models()) + 1):
            alternative = provider.alternative_model(exclude)
            if alternative is None:
                break
            candidates.append(alternative)
            exclude.add(alternative)
        hard = self._exhausted_models(provider, hard_only=True)
        total = 0
        for model in candidates:
            if model in hard:
                continue
            limits = provider.cfg.limits_for_model(model)
            if limits is None or limits.rpd is None:
                return None
            total += max(0, limits.rpd - self.usage.model_requests_today(provider.cfg, model))
        return total

    # ------------------------------------------------------------------ generation
    def generate(self, request: AIRequest) -> AIResponse:
        self.last_errors = []
        prompt_tokens = self.estimate_tokens(request.system + request.user)
        capacity_skips = 0
        considered = 0
        day_unavailable = 0
        first_error: AIProviderError | None = None
        for provider in self.providers:
            pid = provider.id
            reason, day_level = self._availability(provider)
            if reason:
                self.last_errors.append(reason)
                day_unavailable += int(day_level)
                continue
            tried_models: set[str] = set()
            family_skip: set[str] = set()  # cả nhóm model (cùng mẫu model_preferences) đang quá tải
            family_overloads: dict[int, int] = {}
            outcome = "skip"
            while True:
                # Lần đầu: chờ hết các đánh dấu ngắn hạn; lần sau (model dự phòng): không chờ.
                model, reason, day_level = self._pick_model(provider, wait=not tried_models, skip=family_skip)
                if model is None and self._per_model(provider):
                    retry = self._overloaded_fallback(provider, tried_models)
                    if retry is not None:
                        log.info("%s: mọi model đều đang quá tải -> thử lại %s", pid, retry)
                        model, reason, day_level = retry, None, False
                if model is None or model in tried_models:
                    if model is None:
                        self.last_errors.append(reason or f"{pid}: không có model")
                        day_unavailable += int(day_level) if not tried_models else 0
                    break
                tried_models.add(model)
                if len(tried_models) == 1:
                    considered += 1
                context, max_out = provider.limits_for(model)
                if request.max_output_tokens > max_out:
                    outcome = "capacity"
                    self.last_errors.append(f"{pid}: cần {request.max_output_tokens} token đầu ra > giới hạn {max_out}")
                    break
                if prompt_tokens + request.max_output_tokens > context:
                    outcome = "capacity"
                    self.last_errors.append(f"{pid}: request ~{prompt_tokens} token vượt context {context}")
                    break
                try:
                    est_cost = self.guard.check(provider, model, prompt_tokens, request.max_output_tokens)
                except CostPolicyViolation as exc:
                    self.last_errors.append(str(exc))
                    outcome = "day"
                    break
                result = self._try_provider(provider, model, request, prompt_tokens, est_cost)
                if isinstance(result, AIResponse):
                    return result
                self.last_errors.append(result.message)
                outcome = result.kind
                if result.kind == "error" and first_error is None:
                    first_error = result.error
                if not (self._per_model(provider) and result.kind in ("day", "temporary")):
                    break
                if result.kind == "temporary" and isinstance(result.error, AITransientError):
                    # Model cùng nhóm (vd. mọi bản *-flash) thường quá tải cùng lúc: sau 2 model quá tải của một
                    # nhóm, bỏ cả nhóm cho request này và chuyển sang nhóm kế tiếp (flash-lite) — E2E 30/11/2026
                    # mất ~6 phút đi qua lần lượt 3.8/3.7/3.6/3.5-flash (có lần treo tới timeout 180s).
                    family = _preference_index(provider, model)
                    family_overloads[family] = family_overloads.get(family, 0) + 1
                    if family is not None and family_overloads[family] >= 2:
                        siblings = {m.id for m in provider.models() if _preference_index(provider, m.id) == family}
                        family_skip |= siblings
                        for sibling in siblings - tried_models:  # các request sau cũng bỏ qua cả nhóm (tạm tránh)
                            if not self.usage.marker(self.usage.quota_key(pid, sibling)):
                                self.usage.mark_exhausted(provider.cfg, daily=False, model=sibling,
                                                          reason=f"{OVERLOAD_REASON} (cùng nhóm với {model})",
                                                          retry_after=self.routing.overload_cooldown_seconds)
                # Quota tính theo model (Gemini): thử model dự phòng của cùng provider nếu còn.
            if outcome == "capacity":
                capacity_skips += 1
            elif outcome == "day":
                day_unavailable += 1
        self.usage.save()
        if first_error is not None:
            # Lỗi riêng của request này (bị chặn nội dung, vẫn cắt cụt sau khi thử lại, 400, lỗi tạm thời
            # kéo dài) — KHÔNG phải "hết provider": pipeline chỉ đánh dấu chủ đề này thất bại.
            raise first_error
        error = NoProviderAvailable(
            "Không có AI provider khả dụng: " + " | ".join(self.last_errors[-12:]) if self.last_errors
            else "Không có AI provider nào được cấu hình (thiếu API key)."
        )
        # capacity=True: có provider khả dụng nhưng request quá lớn -> có thể thu gọn rồi thử lại.
        error.capacity = considered > 0 and capacity_skips == considered  # type: ignore[attr-defined]
        # exhausted=True: mọi provider đều không dùng được tới hết ngày/lần chạy -> dừng tạo bài.
        error.exhausted = day_unavailable >= len(self.providers)  # type: ignore[attr-defined]
        raise error

    def _respect_limits(self, provider: AIProvider, est_total: int, tpm_tokens: int,
                        model: str | None = None) -> _Failure | None:
        cfg = provider.cfg
        for _ in range(3):
            allowed, reason, wait = self.usage.check_limits(cfg, est_total, tpm_tokens=tpm_tokens, model=model)
            if not allowed:
                block = self.usage.last_block or ""
                if block == "model_rpd":
                    # Hết hạn mức ngày của RIÊNG model này (theo model_limits): đánh dấu tới kỳ reset để router chọn
                    # model kế tiếp của cùng provider thay vì gửi request chắc chắn bị 429.
                    self.usage.mark_exhausted(cfg, reason=str(reason), retry_after=None, daily=True, model=model)
                    log.info("%s: %s -> bỏ qua model này tới kỳ reset quota", provider.id, reason)
                kind = {"tpm_request": "capacity", "model_tpm_request": "capacity", "rpd": "day", "tpd": "day",
                        "model_rpd": "day"}.get(block, "temporary")
                return _Failure(kind, f"{provider.id}: {reason}")
            if wait <= 0:
                return None
            if wait > self.wait_max:
                return _Failure("temporary", f"{provider.id}: cần chờ {wait:.0f}s cho RPM/TPM")
            log.info("Chờ %.1fs để tôn trọng giới hạn RPM/TPM của %s", wait, f"{provider.id}/{model}" if model
                     else provider.id)
            self.sleep(wait + 0.5)
        return None

    def _try_provider(self, provider: AIProvider, model: str, request: AIRequest,
                      prompt_tokens: int, est_cost: float) -> AIResponse | _Failure:
        cfg = provider.cfg
        pid = provider.id
        max_retries = max(0, self.ai.max_retries)
        transient_retries = quota_retries = 0
        truncation_retried = False
        tpm_input_only = str(provider.options.get("tpm_counts", "")).lower() == "input"
        while True:
            est_total = prompt_tokens + int(request.max_output_tokens * max(1.0, request.budget_scale))
            tpm_tokens = prompt_tokens if tpm_input_only else est_total
            blocked = self._respect_limits(provider, est_total, tpm_tokens, model)
            if blocked is not None:
                return blocked
            self.usage.record_attempt(cfg, est_total, tpm_tokens=tpm_tokens, model=model)
            try:
                response = provider.generate(request, model)
            except AIQuotaExceeded as exc:
                self.usage.record_failure(cfg, str(exc), status="quota")
                marker_model = self._marker_model(provider, model)
                if exc.daily:
                    self.usage.mark_exhausted(cfg, reason=str(exc), retry_after=exc.retry_after, daily=True,
                                              model=marker_model)
                    log.warning("%s hết quota ngày -> chuyển provider/model kế tiếp", pid)
                    return _Failure("day", str(exc))
                delay = exc.retry_after if exc.retry_after is not None else \
                    min(self.wait_max, QUOTA_BACKOFF_BASE * (2 ** quota_retries))
                if delay <= self.wait_max and quota_retries < max_retries:
                    quota_retries += 1
                    log.info("%s giới hạn tốc độ -> chờ %.0fs rồi thử lại (%d/%d)", pid, delay, quota_retries,
                             max_retries)
                    self.sleep(max(1.0, delay))
                    continue
                # Không hết quota ngày: chỉ đánh dấu ngắn hạn (router sẽ chờ nếu <= rpm_wait_max_seconds).
                self.usage.mark_exhausted(cfg, reason=str(exc), daily=False, model=marker_model,
                                          retry_after=exc.retry_after if exc.retry_after is not None
                                          else self.wait_max)
                self._fail(pid)
                log.warning("%s vẫn bị giới hạn tốc độ sau %d lần chờ -> tạm bỏ qua", pid, quota_retries)
                return _Failure("temporary", str(exc))
            except AITransientError as exc:
                self.usage.record_failure(cfg, str(exc), status="transient")
                # Quota theo model (Gemini) và còn model dự phòng: model đang quá tải (503 "high demand", timeout)
                # chỉ được thử lại ít lần rồi tạm tránh — chờ ~1 phút/request (hoặc nhiều lần timeout 180s) trên một
                # model quá tải làm hỏng cả lần chạy trong khi model dự phòng vẫn trả lời bình thường.
                fallback = self._per_model(provider) and provider.alternative_model(
                    self._exhausted_models(provider) | {model}) is not None
                # 503 trả về ngay: thử lại nhanh N lần; timeout/lỗi mạng (một lần chờ có thể tới timeout_seconds):
                # chuyển model dự phòng luôn.
                quick = exc.status is not None
                limit = (min(max_retries, max(0, self.routing.overload_retries_with_fallback)) if quick else 0) \
                    if fallback else max_retries
                if transient_retries < limit:
                    delay = TRANSIENT_BACKOFF[min(transient_retries, len(TRANSIENT_BACKOFF) - 1)]
                    transient_retries += 1
                    self.sleep(delay + random.uniform(0, 1))
                    continue
                if fallback:
                    cooldown = self.usage.next_cooldown(self.usage.quota_key(pid, model),
                                                        self.routing.overload_cooldown_seconds, OVERLOAD_MAX_COOLDOWN)
                    self.usage.mark_exhausted(cfg, reason=f"{OVERLOAD_REASON}: {exc}", daily=False, model=model,
                                              retry_after=cooldown)
                    log.warning("%s: model %s quá tải sau %d lần thử -> tạm tránh %.0f phút, dùng model dự phòng",
                                pid, model, transient_retries + 1, cooldown / 60)
                    return _Failure("temporary", str(exc), exc)
                self._fail(pid)
                return _Failure("error", str(exc), exc)
            except AIOutputTruncated as exc:
                self.usage.record_failure(cfg, str(exc), status="truncated")
                if not truncation_retried:
                    bigger = replace(request, budget_scale=max(1.0, request.budget_scale) * TRUNCATION_SCALE)
                    old_budget, new_budget = provider.output_budget(request, model), \
                        provider.output_budget(bigger, model)
                    if new_budget > old_budget:
                        truncation_retried = True
                        log.info("%s cắt cụt đầu ra ở %d token -> thử lại một lần với %d token", pid, old_budget,
                                 new_budget)
                        request = bigger
                        continue
                return _Failure("error", str(exc), exc)
            except AIAuthError as exc:
                self.usage.record_failure(cfg, str(exc), status=type(exc).__name__)
                self._consecutive_failures[pid] = self.routing.circuit_breaker_failures
                return _Failure("day", str(exc))
            except AIBadRequest as exc:
                self.usage.record_failure(cfg, str(exc), status=type(exc).__name__)
                if exc.status == 404 and self._per_model(provider):
                    # Model có trong danh sách nhưng không dùng được với key này (vd. Gemini "no longer available
                    # to new users"): bỏ model tới kỳ reset quota, thử model kế tiếp thay vì hỏng request.
                    self.usage.mark_exhausted(cfg, reason=f"model không dùng được: {exc}", retry_after=None,
                                              daily=True, model=model)
                    log.warning("%s: model %s trả 404 -> bỏ qua model này, dùng model dự phòng", pid, model)
                    return _Failure("day", str(exc))
                # 400 lặp lại (model không tồn tại, vùng không hỗ trợ...) -> ngắt mạch sau N lần liên tiếp.
                self._fail(pid)
                return _Failure("error", str(exc), exc)
            except AIContentBlocked as exc:
                self.usage.record_failure(cfg, str(exc), status=type(exc).__name__)
                return _Failure("error", str(exc), exc)
            except AIProviderError as exc:  # pragma: no cover - defensive
                self.usage.record_failure(cfg, str(exc))
                return _Failure("error", str(exc), exc)
            cost = self.guard.actual_cost(provider, response.model, response.input_tokens, response.output_tokens)
            response.estimated_cost_usd = round(cost or est_cost, 6)
            self.usage.record_success(cfg, response.model, response.input_tokens, response.output_tokens,
                                      response.latency_ms, response.estimated_cost_usd)
            self._consecutive_failures[pid] = 0
            key = self.usage.quota_key(pid, self._marker_model(provider, model))
            if _is_overload(self.usage.marker(key)):
                self.usage.clear_exhausted(key)  # model đã trả lời lại -> hết tạm tránh
            return response
