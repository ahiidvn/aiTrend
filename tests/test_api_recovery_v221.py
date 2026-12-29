"""Regressions for 24-request exhaustion and invalid/empty API responses.
No production keys, provider calls, or production state mutations.
"""
from datetime import datetime, timezone
from types import SimpleNamespace
from pathlib import Path
import json
import pytest
from pydantic import ValidationError
from src.ai import Gemini, reserve, finish_reservation, budget_snapshot, QuotaExhausted, RequestBudget
from src.main import pipeline, report_base, summary
from src.response_json import read_response, wire_schema, ResponseError
from src.storage import State
from src.schemas import Article
from test_ai import Fake, Reply, ApiFailure, setup
from test_recovery_v21 import configure, ARGS


def test_complete_json_fence():
    diagnostic = {}
    result = read_response(SimpleNamespace(text='```json\n{"ok": true}\n```'), Reply, diagnostic)
    assert result.ok and diagnostic['response_format'] == 'complete_json_fence'


def test_sdk_parsed_without_text():
    diagnostic = {}
    assert read_response(SimpleNamespace(parsed=Reply(ok=True)), Reply, diagnostic).ok
    assert diagnostic['response_format'] == 'sdk_parsed'


def test_parts_when_sdk_text_raises():
    class Response:
        candidates = [SimpleNamespace(finish_reason='STOP', content=SimpleNamespace(parts=[
            SimpleNamespace(text='not response', thought=True),
            SimpleNamespace(text='{"ok":'), SimpleNamespace(text='true}')]))]
        @property
        def text(self):
            raise ValueError('provider-private detail')
    d = {}
    assert read_response(Response(), Reply, d).ok
    assert d['response_format'] == 'candidate_text_parts' and d['finish_reason'] == 'STOP'
    assert 'provider-private detail' not in str(d)


@pytest.mark.parametrize('reason,expected', [('MAX_TOKENS','truncated_output'),('SAFETY','nonstop_finish')])
def test_incomplete_or_blocked_candidate_never_accepted(reason, expected):
    with pytest.raises(ResponseError, match=expected):
        read_response(SimpleNamespace(text='{"ok":true}', candidates=[SimpleNamespace(finish_reason=reason)]), Reply, {})


def test_malformed_json_not_invented():
    with pytest.raises(ValidationError):
        read_response(SimpleNamespace(text='{"ok":'), Reply, {})


def test_wire_schema_preserves_required_fields_and_title_property():
    s = wire_schema(Article)
    original = Article.model_json_schema()
    assert s['required'] == original['required'] and 'title' in s['properties']
    assert 'title' not in s and s['additionalProperties'] is False
    assert s['$defs']['Claim']['required'] == original['$defs']['Claim']['required']


def test_404_and_invalid_json_cooldown_survives_run(root, config, monkeypatch):
    ai, fake, state, report = setup(root, config, [ApiFailure(404), '{broken', '{broken', '{"ok":true}'])
    monkeypatch.setattr('src.ai.time.sleep', lambda _: None)
    assert ai.ask('p',{},Reply).ok
    first, second, third = ai.models[:3]
    saved=State(root).data['model_health']
    assert saved[first]['reason']=='HTTP_404' and saved[second]['reason']=='invalid_json_or_schema'
    finish_reservation(state,'run')
    s,_,_,_,models=config
    s.max_requests_per_run=6
    state=State(root); reserve(state,s,'next')
    r=report_base('next','full'); client=Fake(['{"ok":true}']); g=Gemini(s,models,state,'next',r,client=client)
    assert g.ask('other',{},Reply).ok and client.calls[0]['model']==third
    assert {v['model'] for v in r['model_skip_details']} >= {first,second}


def test_smoke_check_never_returns_cached_success(root,config):
    ai,fake,state,r=setup(root,config,['{"ok":true}','{"ok":true}'])
    ai.ask('same',{},Reply)
    ai.stage='smoke_test'
    assert ai.ask('same',{},Reply).ok and len(fake.calls)==2
    assert r['cache_hits']==0


def test_report_exact_budget_exhaustion_and_rollover(root,config,monkeypatch):
    t=[datetime(2026,12,29,4,52,tzinfo=timezone.utc)]
    monkeypatch.setattr('src.ai.now',lambda:t[0]); monkeypatch.setattr('src.storage.now',lambda:t[0])
    s=config[0]; state=State(root)
    q=state.quota(); q['requests']=24; q['reservations']={str(i):{'reserved':n,'used':n,'closed':True} for i,n in enumerate([10,9,5])}; state.save()
    old=state.path.read_bytes()
    with pytest.raises(QuotaExhausted,match='2026-12-29T15:00:00'):
        reserve(state,s,'blocked')
    assert state.path.read_bytes()==old
    b=budget_snapshot(state,s)
    assert b['pacific_day']=='2026-12-28' and b['configured_daily_remaining']==0
    assert b['next_reset_local']=='2026-12-29T15:00:00+07:00'
    t[0]=datetime(2026,12,29,8,1,tzinfo=timezone.utc)
    assert reserve(state,s,'nextday')==18
    assert state.data['quota']['2026-12-28']['requests']==24
    assert budget_snapshot(state,s)['pacific_day']=='2026-12-29'


def test_five_failed_attempts_then_next_day_resume(root,config,evidence,second_evidence,brief,long_article,review,monkeypatch):
    t=[datetime(2026,12,29,4,47,tzinfo=timezone.utc)]
    monkeypatch.setattr('src.ai.now',lambda:t[0]); monkeypatch.setattr('src.storage.now',lambda:t[0])
    ev=[evidence,second_evidence]; configure(monkeypatch,ev)
    state=State(root); state.quota()['requests']=19; state.save()
    r=report_base('incident','full')
    responses=[ValueError('private provider text'),ApiFailure(504),ApiFailure(503),'{"partial":',ApiFailure(404)]
    with pytest.raises(RequestBudget):
        pipeline(root,ARGS,'incident',r,ai_client=Fake(responses),fetcher=object())
    assert r['api_requests']==5 and r['generated_articles']==0
    assert r['budget']['configured_daily_remaining']==0 and r['pending_topics']==1
    assert len(State(root).data['model_health'])==5
    assert not list((root/'output').rglob('article.html'))
    assert 'private provider text' not in json.dumps(r)
    t[0]=datetime(2026,12,29,8,5,tzinfo=timezone.utc)
    # Operator-selected order; no model priority silently changed by the patch.
    monkeypatch.setenv('GEMINI_MODELS','gemini-3.5-flash-lite,gemini-3.1-flash-lite')
    r2=report_base('recovery','full'); client=Fake(['```json\n'+brief.model_dump_json()+'\n```',long_article.model_dump_json(),review.model_dump_json(),long_article.model_dump_json(),review.model_dump_json()])
    pipeline(root,ARGS,'recovery',r2,ai_client=client,fetcher=object())
    assert r2['generated_articles']==1 and r2['api_requests']==5,r2
    assert r2['topic_decisions'][0]['resumed'] and r2['pending_topics']==0
    dest=root/r2['output_paths'][0]
    assert (dest/'article.md').exists() and (dest/'article.html').exists()
    assert json.loads((dest/'quality-report.json').read_text())['quality_score']>=90
    assert State(root).data['quota']['2026-12-28']['requests']==24
    assert 'Next Pacific midnight' in summary(r2)
