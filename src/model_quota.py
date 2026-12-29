"""Per-model provider quota mirror. No project-wide or per-run request cap.

AI Studio's project limits are operator-maintained. Local counts are lower-bound
observations, not provider usage. Provider 429s always override our observations.
Old aggregate reservations are retained for audit only; never block a new run.
"""
from datetime import datetime, timedelta, time as clock_time, timezone
from zoneinfo import ZoneInfo

PACIFIC = ZoneInfo('America/Los_Angeles')


def day_key(at):
    return at.astimezone(PACIFIC).date().isoformat()


def next_reset(at):
    local = at.astimezone(PACIFIC)
    return datetime.combine(local.date()+timedelta(days=1), clock_time.min, tzinfo=PACIFIC)


def day_row(state, at):
    return state.data['quota'].setdefault(day_key(at), {'requests': 0, 'tokens': 0, 'blocked': False})


def model_row(q, model):
    return q.setdefault('model_usage', {}).setdefault(model, {
        'attempts': 0, 'responses': 0, 'input_tokens_reported': 0,
        'total_tokens': 0,
    })


def disabled(limit):
    return not (limit.rpm and limit.tpm and limit.rpd)


def daily_reason(q, model, limit):
    if disabled(limit): return 'model_has_zero_free_tier_limit'
    if model in q.get('model_blocks', {}): return 'provider_model_daily_quota'
    # Only actual returned responses (including invalid editorial JSON) are
    # a known lower bound on usage. Failed/timeout calls may count at Google,
    # but cannot by themselves prove the provider RPD has been exhausted.
    if q.get('model_usage', {}).get(model, {}).get('responses', 0) >= limit.rpd:
        return 'observed_responses_reached_provider_rpd'
    return None


def windows(state, model, at):
    table = state.data.setdefault('model_rate_windows', {})
    cutoff = at.timestamp()-60
    rows = [r for r in table.get(model, []) if float(r['at']) > cutoff]
    table[model] = rows
    return rows


def wait_seconds(rows, limit, estimate, at):
    """Earliest time a request can fit in this model's rolling minute."""
    active = sorted(rows, key=lambda r: r['at'])
    wait = 0.0
    total = sum(r['input_tokens'] for r in active)
    while active and (len(active) >= limit.rpm or total+estimate > limit.tpm):
        expired = active.pop(0)
        total -= expired['input_tokens']
        wait = max(wait, expired['at']+60.05-at.timestamp())
    return max(0., wait)


def record_attempt(state, model, at, estimate):
    q = day_row(state, at)
    r = model_row(q, model)
    r['attempts'] += 1
    q['requests'] = q.get('requests', 0)+1  # telemetry only; includes old history
    entry = {'at': at.timestamp(), 'input_tokens': estimate}
    windows(state, model, at).append(entry)
    state.save()
    return q, r, entry


def record_response(state, q, r, entry, usage):
    r['responses'] += 1
    actual = getattr(usage, 'prompt_token_count', None)
    total = int(getattr(usage, 'total_token_count', 0) or 0)
    if isinstance(actual, int) and actual >= 0:
        entry['input_tokens'] = actual
        r['input_tokens_reported'] += actual
    r['total_tokens'] += total
    q['tokens'] = q.get('tokens', 0)+total
    state.save()
    return total


def snapshot(state, settings, limits, at):
    q = state.data['quota'].get(day_key(at), {})
    reset = next_reset(at)
    model_usage = q.get('model_usage', {})
    return {
        'policy': 'provider_per_model',
        'pacific_day': day_key(at),
        'aggregate_request_cap': None,
        'per_run_request_cap': None,
        'accounted_requests': q.get('requests', 0),
        'provider_daily_blocked': bool(q.get('blocked')),
        'next_reset_local': reset.astimezone(ZoneInfo(settings.timezone)).isoformat(),
        'next_reset_utc': reset.astimezone(timezone.utc).isoformat(),
        'usage_note': 'Local observations since upgrade, not live AI Studio counters; failed attempts may also count at Google. Legacy aggregate reservations are audit only.',
        'models': [{
            'model': model, 'rpm': limit.rpm, 'tpm': limit.tpm, 'rpd': limit.rpd,
            'local_attempts': model_usage.get(model, {}).get('attempts', 0),
            'local_responses': model_usage.get(model, {}).get('responses', 0),
            'remaining_rpd_upper_bound': 0 if q.get('blocked') or daily_reason(q,model,limit) else max(0, limit.rpd-model_usage.get(model, {}).get('responses', 0)),
            'input_tokens_reported': model_usage.get(model, {}).get('input_tokens_reported', 0),
            'total_tokens_reported': model_usage.get(model, {}).get('total_tokens', 0),
            'provider_daily_blocked': model in q.get('model_blocks', {}),
            'daily_skip_reason': daily_reason(q, model, limit),
            'cooldown_until': state.data.get('model_health', {}).get(model, {}).get('until'),
        } for model, limit in limits.items()],
    }
