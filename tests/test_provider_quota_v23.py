"""Provider quota regressions; no Google API or production state required."""
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import json
import yaml
import pytest
from src.ai import (Gemini, QuotaExhausted, RateLimited, budget_snapshot,
                    retry_after, provider_error_text)
from src.config import load_config, allowed_models, ConfigError, ModelRateLimit
from src.main import report_base, main
from src.model_quota import model_row, wait_seconds
from src.storage import State
from test_ai import Fake, ApiFailure, Reply


@pytest.fixture
def clock(monkeypatch):
    # Same Pacific day as the actual incident: 12:41:45 ICT, before 15:00.
    current = [datetime(2026, 12, 29, 5, 41, 45, tzinfo=timezone.utc)]
    waits = []
    monkeypatch.setattr('src.ai.now', lambda: current[0])
    monkeypatch.setattr('src.storage.now', lambda: current[0])
    def sleep(seconds):
        assert 0 <= seconds <= 120
        waits.append(seconds)
        current[0] += timedelta(seconds=seconds)
    monkeypatch.setattr('src.ai.time.sleep', sleep)
    return current, waits


def adapter(root, config, results, state=None):
    s, *_, models = config
    state = state or State(root)
    fake = Fake(results)
    report = report_base('test-provider-quota', 'full')
    return Gemini(s, models, state, 'test-provider-quota', report, client=fake), fake, state, report


def test_old_env_and_yaml_caps_ignored(root, monkeypatch):
    path = root/'config/settings.yaml'
    legacy = {'max_requests_per_run': 1, 'max_requests_per_day': 24,
              'max_requests_per_minute': 1, 'max_input_tokens_per_minute': 1000,
              'request_interval_seconds': 120}
    cfg = yaml.safe_load(path.read_text()); cfg.update(legacy)
    path.write_text(yaml.safe_dump(cfg))
    for key in legacy:
        monkeypatch.setenv(key.upper(), 'invalid obsolete value')
    s, *_, models = load_config(root)
    assert all(not hasattr(s, key) for key in legacy)
    assert len(allowed_models(models,s)) == 7


def test_real_profile_no_aggregate_cap(root, config, clock):
    current, waits = clock
    state = State(root)
    # Exact legacy total; the old reservations remain intact.
    reservations = {f'run-{i}': {'reserved':n, 'used':n, 'closed':True}
                    for i,n in enumerate([10,9,5])}
    state.quota().update(requests=24, tokens=88256, reservations=reservations)
    state.save()
    g, fake, state, r = adapter(root,config,['{"ok":true}']*26,state)
    assert g.models[:2] == ['gemini-3.5-flash-lite','gemini-3.1-flash-lite']
    for i in range(26):
        assert g.ask(f'unique prompt {i}',{},Reply).ok
    assert len(fake.calls)==26 and r['api_requests']==26
    assert {c['model'] for c in fake.calls} == {g.models[0]}
    q = State(root).quota()
    assert q['requests']==50 and q['reservations']==reservations
    assert q['model_usage'][g.models[0]]['responses']==26
    assert len(waits)==1 and 60 <= waits[0] <= 61
    assert current[0].hour==5  # no need to wait for Pacific midnight
    b = budget_snapshot(state,config[0],models=config[-1])
    assert b['aggregate_request_cap'] is None and b['per_run_request_cap'] is None
    assert b['models'][0]['rpd']==500 and b['models'][0]['remaining_rpd_upper_bound']==474


@pytest.mark.parametrize('model,limit,next_model', [
    ('gemini-helium',20,'gemini-3.5-flash-lite'),
    ('gemini-3.5-flash-lite',500,'gemini-3.1-flash-lite'),
])
def test_observed_model_rpd_rotates_to_other_quota(root,config,clock,monkeypatch,model,limit,next_model):
    monkeypatch.setenv('GEMINI_MODELS',f'{model},{next_model}')
    state=State(root)
    model_row(state.quota(),model).update(attempts=limit,responses=limit)
    state.save()
    g,fake,state,r=adapter(root,config,['{"ok":true}'],state)
    assert g.ask('still available',{},Reply).ok
    assert fake.calls[0]['model']==next_model
    assert r['model_skip_details'][0]['reason']=='observed_responses_reached_provider_rpd'
    assert not state.quota()['blocked']


def test_failed_attempts_are_not_assumed_provider_rpd(root,config,clock,monkeypatch):
    monkeypatch.setenv('GEMINI_MODELS','gemini-helium')
    state=State(root); model_row(state.quota(),'gemini-helium').update(attempts=24,responses=2); state.save()
    g,fake,state,r=adapter(root,config,['{"ok":true}'],state)
    assert g.ask('provider decides',{},Reply).ok
    assert state.quota()['model_usage']['gemini-helium']['attempts']==25


def test_rolling_tpm_calculation_and_exact_rpm_boundaries(clock):
    now=clock[0][0]; ts=now.timestamp(); limit=ModelRateLimit(rpm=5,tpm=250000,rpd=20)
    # A sixth request cannot enter the same minute. A separate model has no such history.
    rows=[{'at':ts-10,'input_tokens':100} for _ in range(5)]
    assert wait_seconds(rows,limit,1,now)==pytest.approx(50.05,abs=.001)
    assert wait_seconds([],limit,1,now)==0
    rows=[{'at':ts-25,'input_tokens':120000},{'at':ts-5,'input_tokens':120000}]
    assert wait_seconds(rows,limit,10000,now)==0  # equality allowed
    assert wait_seconds(rows,limit,10001,now)==pytest.approx(35.05,abs=.001)


def test_minute_window_persists_across_reloaded_runs(root,config,clock,monkeypatch):
    monkeypatch.setenv('GEMINI_MODELS','gemini-helium')
    g,fake,state,r=adapter(root,config,['{"ok":true}']*5)
    for i in range(5): assert g.ask(f'p{i}',{},Reply).ok
    assert clock[1]==[]
    # New run still respects the same model's recent calls, not a global 16s pause.
    g2,fake2,state2,r2=adapter(root,config,['{"ok":true}'],State(root))
    assert g2.ask('sixth',{},Reply).ok
    assert clock[1]==[pytest.approx(60.05,abs=.001)]
    assert State(root).quota()['model_usage']['gemini-helium']['responses']==6


def test_provider_structured_model_daily_quota(root,config,clock):
    model=config[-1]['order'][0]
    exc=ApiFailure(429,'Resource exhausted')
    exc.details=[{'@type':'type.googleapis.com/google.rpc.QuotaFailure','violations':[
        {'quotaId':'GenerateRequestsPerDayPerProjectPerModel-FreeTier', 'quotaDimensions':{'model':model}}]}]
    g,fake,state,r=adapter(root,config,[exc,'{"ok":true}'])
    assert g.ask('per-model quota',{},Reply).ok
    assert fake.calls[-1]['model']==g.models[1]
    assert model in state.quota()['model_blocks'] and not state.quota()['blocked']
    b=budget_snapshot(state,config[0],models=config[-1]); assert b['models'][0]['remaining_rpd_upper_bound']==0


def test_shared_provider_rate_limit_is_not_bypassed(root,config,clock):
    g,fake,state,r=adapter(root,config,[ApiFailure(429,'Project-wide RPM shared quota')])
    with pytest.raises(RateLimited,match='shared rate limit'):
        g.ask('shared',{},Reply)
    assert len(fake.calls)==1 and not state.quota()['blocked']


def test_retry_info_and_temporary_model_cooldown(root,config,clock):
    exc=ApiFailure(429,'Per-model requests per minute')
    exc.details=[{'@type':'type.googleapis.com/google.rpc.RetryInfo','retryDelay':'75s'}]
    assert retry_after(exc)==75
    g,fake,state,r=adapter(root,config,[exc,'{"ok":true}'])
    assert g.ask('rpm',{},Reply).ok
    until=datetime.fromisoformat(state.data['model_health'][g.models[0]]['until'])
    assert (until-clock[0][0]).total_seconds()==75
    assert not state.quota()['blocked']


def test_pacific_rollover_clears_only_daily_limit(root,config,clock,monkeypatch):
    monkeypatch.setenv('GEMINI_MODELS','gemini-helium')
    state=State(root); q=state.quota(); q['model_blocks']={'gemini-helium':'daily quota'}; state.save()
    g,fake,state,r=adapter(root,config,['{"ok":true}'],state)
    with pytest.raises(QuotaExhausted): g.ask('blocked',{},Reply)
    assert not fake.calls
    clock[0][0]=datetime(2026,12,29,8,1,tzinfo=timezone.utc)
    assert g.ask('next day',{},Reply).ok
    assert 'gemini-helium' in State(root).data['quota']['2026-12-28']['model_blocks']
    assert State(root).quota()['model_usage']['gemini-helium']['responses']==1


def test_zero_quota_model_skipped_and_missing_profile_rejected(root,config,clock):
    s,*_,models=config; first=models['order'][0]
    models['rate_limits'][first]={'rpm':0,'tpm':0,'rpd':0}
    g,fake,state,r=adapter(root,config,['{"ok":true}'])
    assert g.ask('skip zero',{},Reply).ok and fake.calls[0]['model']==g.models[1]
    models['rate_limits'].pop(first)
    with pytest.raises(ConfigError,match='rate profile'): allowed_models(models,s)


def test_legacy_cli_does_not_modify_or_reserve_state(root,clock,monkeypatch,capsys):
    state=State(root); state.quota().update(requests=24,blocked=False); state.save()
    before=state.path.read_bytes()
    monkeypatch.setenv('GEMINI_API_KEY','dummy-key-test-only')
    monkeypatch.setenv('FREE_TIER_CONFIRMED','true')
    assert main(['--mode','reserve'],root=root)==0
    assert 'no reservation required' in capsys.readouterr().out
    assert state.path.read_bytes()==before
