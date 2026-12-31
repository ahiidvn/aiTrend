"""Production incident replay with virtual clock and synthetic provider outputs.

No Google API calls; real scheduler, quota ledger, writer and release validators.
The recorded failures are exact; successful retry responses are counterfactual.
"""
import json
from copy import deepcopy
from datetime import datetime,timedelta
from pathlib import Path
from types import SimpleNamespace
import pytest
from src import ai as adapter, storage, model_quota as quota
from src.ai import Gemini,ProviderUnavailable,RateLimited,QuotaExhausted,InvalidRequest,RequestBudget,CandidateBudget
from src.main import report_base
from src.storage import State,digest
from test_ai import Fake,Reply,ApiFailure
from test_system_audit_v320 import production
from test_depth_v27 import deep_article,audit_reply

INC=json.loads((Path(__file__).parent/'fixtures/incidents/v331-run-52911191222-1.json').read_text())
LITE='gemini-3.5-flash-lite'

class Clock:
    def __init__(self,at): self.at=at;self.elapsed=0.;self.waits=[]
    def now(self):return self.at+timedelta(seconds=self.elapsed)
    def monotonic(self):return self.elapsed
    def sleep(self,seconds):
        assert seconds>=0
        self.waits.append(seconds);self.elapsed+=seconds

def virtual(monkeypatch,at=None):
    c=Clock(at or datetime.fromisoformat(INC['started_at']))
    monkeypatch.setattr(adapter,'now',c.now);monkeypatch.setattr(storage,'now',c.now)
    monkeypatch.setattr(adapter,'time',SimpleNamespace(sleep=c.sleep,monotonic=c.monotonic))
    monkeypatch.setattr(adapter.random,'random',lambda:0.75)
    return c

def incident_adapter(root,production,config,monkeypatch,results,**settings):
    c=virtual(monkeypatch);st=State(root)
    st.data.update(deepcopy(INC['state_before']));st.save()
    fake=Fake(results);rep=report_base('incident-v332','full')
    settings.setdefault('transient_recovery_rounds',2)
    g=Gemini(production.model_copy(update=settings),config[-1],st,'incident-v332',rep,client=fake)
    g.deadline=2220.;g.begin_candidate(INC['candidate_deferrals'][0]['topic_id'],1050.)
    assert [m for m in g.models if g.availability(m)[0]]==[LITE]
    return g,fake,st,rep,c

def test_actual_incident_excerpts_are_preserved():
    assert INC['status']=='DEFERRED' and len(INC['model_attempts'])==8
    assert [x['stage'] for x in INC['model_attempts'] if x['outcome']=='HTTP_503']==['research_brief','draft_sections_1_2_a1','prewrite_integrity']
    assert INC['recovery_budget']['run_wait_seconds']==241.03
    assert INC['state_before']['quota']['2026-12-30']['model_usage']['gemini-3.1-flash-lite']['responses']==500

def test_replay_deepseek_stage_interruption_continues_exact_request(root,production,config,monkeypatch):
    # First five actual production calls, followed by a synthetic success at
    # the interrupted draft stage. No restart/research or provider switching.
    g,f,st,r,c=incident_adapter(root,production,config,monkeypatch,[ApiFailure(503),'{"ok":true}','{"ok":true}','{"ok":true}',ApiFailure(503),'{"ok":true}'])
    for name in ['research_brief','prewrite_integrity','draft_blueprint','draft_sections_1_2_a1']:
        g.stage=name;assert g.ask(name,{'fixture':name},Reply).ok
    assert [x['stage'] for x in r['model_attempts'][:5]]==[x['stage'] for x in INC['model_attempts'][:5]]
    assert [x['outcome'] for x in r['model_attempts'][:5]]==[x['outcome'] for x in INC['model_attempts'][:5]]
    assert f.calls[0]['contents']==f.calls[1]['contents'] and f.calls[4]['contents']==f.calls[5]['contents']
    assert {x['model'] for x in f.calls}=={LITE}
    assert len(r['stage_continuations'])==2 and g.candidate_progress==4
    assert [x['consecutive_failures'] for x in r['provider_backoff_events']]==[1,1]
    assert sum(c.waits)==pytest.approx(11.5) and g.recovery_wait_seconds<12
    q=st.quota();assert q['requests']==952 and q['model_usage'][LITE]['responses']==262
    assert q['model_blocks']==INC['state_before']['quota']['2026-12-30']['model_blocks']
    assert not st.data['pending'] and not st.data['history']

@pytest.mark.parametrize('event_index',[0,1])
def test_exact_old_wait_deferrals_reallocated_without_shortening(root,production,config,monkeypatch,event_index):
    g,f,st,r,c=incident_adapter(root,production,config,monkeypatch,[])
    event=INC['recovery_budget_events'][event_index];g.stage=event['stage'];g.candidate_key=event['candidate']
    g.recovery_wait_seconds=event['run_wait_seconds'];g.candidate_wait_seconds=event['candidate_wait_seconds'];g.candidate_progress=3 if event_index==0 else 2
    g.completion_wait_reserve=120.
    assert g.wait_capacity()==pytest.approx(event['remaining_wait_capacity'])
    assert g.rebalance_completion_reserve({},set(),3)==0
    before=g.recovery_wait_seconds;g._wait(event['requested_wait_seconds'])
    assert c.waits==[event['requested_wait_seconds']]
    assert g.recovery_wait_seconds==pytest.approx(before+event['requested_wait_seconds'])
    assert g.recovery_wait_seconds<=480 and not f.calls
    if event_index==0:assert g.candidate_wait_limit>240 and r['wait_allocation_events']
    else:assert g.recovery_wait_seconds==pytest.approx(361.67)

@pytest.mark.parametrize('code',[503,504,500,502,408])
def test_transient_retry_after_is_hard_minimum(root,production,config,monkeypatch,code):
    exc=ApiFailure(code);exc.response=SimpleNamespace(headers={'Retry-After':'180'})
    g,f,st,r,c=incident_adapter(root,production,config,monkeypatch,[exc,'{"ok":true}'],transient_wait_seconds=300)
    assert g.ask('same',{},Reply).ok and len(f.calls)==2
    assert sum(c.waits)>=180
    assert r['provider_backoff_events'][0]['provider_retry_after_seconds']==180
    assert r['stage_continuations'][0]['outcome']=='resumed_same_stage'

def test_long_mandatory_wait_deferred_not_clamped(root,production,config,monkeypatch):
    exc=ApiFailure(503);exc.details={'retryDelay':'180s'}
    g,f,st,r,c=incident_adapter(root,production,config,monkeypatch,[exc],transient_wait_seconds=150)
    with pytest.raises(ProviderUnavailable):g.ask('same',{},Reply)
    assert len(f.calls)==1 and not c.waits
    health=State(root).data['model_health'][LITE]
    assert (datetime.fromisoformat(health['until'])-c.now()).total_seconds()==180
    assert health['provider_retry_after_seconds']==180
    # Next invocation does not discard the previous provider-mandated delay.
    g2=Gemini(production,config[-1],State(root),'different-run',report_base('different-run','full'),client=Fake([]))
    assert g2.availability(LITE)[1]==180


def test_circuit_breaker_bounds_consecutive_failures(root,production,config,monkeypatch):
    g,f,st,r,c=incident_adapter(root,production,config,monkeypatch,[ApiFailure(503)]*6)
    with pytest.raises(ProviderUnavailable):g.ask('outage',{},Reply)
    assert len(f.calls)==5 and g.circuit_open=={LITE}
    assert [e['cooldown_seconds'] for e in r['provider_backoff_events']]==[5,10,20,40,60]
    assert sum(c.waits)==pytest.approx(78)
    assert g.candidate_switch_decision()==(False,'no_distinct_immediately_available_model')
    assert g.work_admission()==(False,'no_eligible_model')
    assert not r.get('stage_continuations')


def test_reserved_queue_and_total_deadline_cannot_be_bypassed(root,production,config,monkeypatch):
    g,f,st,r,c=incident_adapter(root,production,config,monkeypatch,[])
    g.candidate_progress=3;g.recovery_wait_seconds=359.;g.candidate_wait_seconds=239.
    assert g.rebalance_completion_reserve({'near-ready':object()},set(),3)==120
    with pytest.raises(ProviderUnavailable):g._wait(2)
    assert not c.waits
    g.rebalance_completion_reserve({},set(),3)
    with pytest.raises(ProviderUnavailable):g._wait(122)
    g.deadline=1
    with pytest.raises(RequestBudget):g._wait(2)
    assert not c.waits and not f.calls


def test_admission_with_zero_wait_budget_but_live_model(root,production,config,monkeypatch):
    g,f,st,r,c=incident_adapter(root,production,config,monkeypatch,[])
    g.recovery_wait_seconds=480.;g.end_candidate()
    assert g.work_admission()[0]


def test_shared_rate_window_survives_new_run(root,production,config,monkeypatch):
    exc=ApiFailure(429,'project-wide shared quota RPM');exc.response=SimpleNamespace(headers={'retry-after':'180'})
    g,f,st,r,c=incident_adapter(root,production,config,monkeypatch,[exc],transient_wait_seconds=150)
    with pytest.raises(RateLimited):g.ask('same',{},Reply)
    assert len(f.calls)==1
    st2=State(root);f2=Fake([]);g2=Gemini(production,config[-1],st2,'fresh',report_base('fresh','full'),client=f2);g2.deadline=2220
    with pytest.raises(RateLimited):g2.ask('different',{},Reply)
    assert not f2.calls and g2.availability(LITE)[1]==180


def test_daily_and_invalid_request_unchanged(root,production,config,monkeypatch):
    g,f,st,r,c=incident_adapter(root,production,config,monkeypatch,[ApiFailure(400,'invalid argument'),ApiFailure(429,'RequestsPerDay exceeded')])
    with pytest.raises(InvalidRequest):g.ask('same',{},Reply)
    with pytest.raises(InvalidRequest):g.ask('same',{},Reply)
    assert len(f.calls)==1
    with pytest.raises(QuotaExhausted):g.ask('different',{},Reply)
    assert len(f.calls)==2 and st.quota()['blocked'] and not c.waits


def test_full_pipeline_single_model_three_interruptions_and_ready(root,production,config,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    """Run real bounded production pipeline through strict QA and export.

    Synthetic article/evidence/judgments, scripted failures at the first
    research, prewrite and first section batch; no mocked validation gates.
    """
    import src.main as m
    from src.drafting import Blueprint,SectionPlan,DraftBatch,DraftSection
    from test_fresh_discovery_v310 import observed
    from test_recovery_v21 import ARGS
    from test_adaptive_v30 import step,plan as trial_plan,output as trial_output,verdict as trial_verdict
    from src.qa_acceptance import assess
    import yaml
    path=root/'config/settings.yaml';cfg=yaml.safe_load(path.read_text());cfg['transient_recovery_rounds']=2;path.write_text(yaml.safe_dump(cfg))
    c=virtual(monkeypatch,storage.now())
    monkeypatch.setattr(m,'time',SimpleNamespace(monotonic=c.monotonic))
    st=State(root);q=st.quota();q['model_blocks']={x:'daily quota' for x in config[-1]['order'] if x!=LITE};st.save()
    # Force the mock path to use exactly the production runtime policy; no
    # changes to validators, candidate code, or production configuration.
    class DeadlineGemini(Gemini):
        def __init__(self,*a,**kw):super().__init__(*a,**kw);self.deadline=c.monotonic()+2220
    monkeypatch.setattr(m,'Gemini',DeadlineGemini)
    ev=[observed(evidence),observed(second_evidence)]
    monkeypatch.setattr(m,'collect',lambda *a,**k:ev)
    monkeypatch.setattr(m,'sitemap_links',lambda *a:[])
    a=deep_article.model_copy(deep=True);a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    b=Blueprint(**a.model_dump(exclude={'sections'}),section_plans=[SectionPlan(heading=x.heading,reader_question=f'What problem is addressed by section {i}?',contribution=x.heading) for i,x in enumerate(a.sections,1)])
    class Provider(Fake):
        def __init__(self):super().__init__([],integrity_reply=audit_reply);self.failed=set();self.successes={};self.attempts=[]
        def generate_content(self,**kw):
            props=kw['config'].get('response_json_schema',{}).get('properties',{});data=json.loads(kw['contents'].rsplit('\nDATA_JSON:\n',1)[1]);item=None;stage=None
            if 'section_plans' in props:item=b.model_dump_json();stage='blueprint'
            elif set(props)=={'sections'} and 'targets' in data:
                ids=[x['index'] for x in data['targets']];stage='sections_'+str(ids)
                item=DraftBatch(sections=[DraftSection(index=i,markdown=a.sections[i-1].markdown,claims=a.sections[i-1].claims) for i in ids]).model_dump_json()
            elif 'findings' in props and 'must_answer' in props:item=brief.model_dump_json();stage='research'
            elif 'finding_assessments' in props:stage='prewrite'
            elif 'sample_input' in props and 'manual_checks' in props:item=trial_plan().model_dump_json()
            elif set(props)=={'result','capability_missing','limitations'}:item=trial_output().model_dump_json()
            elif set(props)=={'checks','failures'}:item=trial_verdict().model_dump_json()
            elif 'scores' in props and 'publication_qa' in props:item=review.model_dump_json()
            self.attempts.append((stage,kw['contents'],kw['model']))
            if stage in ('research','prewrite','sections_[1, 2]') and stage not in self.failed:
                self.failed.add(stage);self.calls.append(kw);raise ApiFailure(503)
            if stage:self.successes[stage]=self.successes.get(stage,0)+1
            if item is None:return super().generate_content(**kw)
            self.calls.append(kw);return SimpleNamespace(text=item,usage_metadata=SimpleNamespace(total_token_count=10,prompt_token_count=5))
    provider=Provider();r=report_base('v332-integrated','full')
    m.pipeline(root,ARGS,'v332-integrated',r,ai_client=provider,fetcher=object())
    assert r['generated_articles']==1,(r.get('quality_gate_results'),r.get('errors'),r.get('warnings'))
    assert provider.failed=={'research','prewrite','sections_[1, 2]'}
    assert provider.successes['research']==provider.successes['prewrite']==provider.successes['blueprint']==1
    assert provider.successes['sections_[1, 2]']==1 and {x[2] for x in provider.attempts}=={LITE}
    for target in provider.failed:
        calls=[x[1] for x in provider.attempts if x[0]==target];assert len(calls)==2 and calls[0]==calls[1]
    assert len(r['stage_continuations'])==3 and not r.get('candidate_deferrals') and not r.get('provider_candidate_switches')
    assert r['generation_metrics']['strict_audits_passed']>=1 and not r['resumed_checkpoints']
    out=root/r['ready_output_paths'][0];assert (out/'article.md').is_file() and (out/'article.html').is_file()
    assert assess(r,root)['machine_output_acceptance'],assess(r,root)
    assert len(State(root).data['history'])==1 and not State(root).data['pending']


def test_ambiguous_429_not_rotated_in_production(root,production,config,monkeypatch):
    c=virtual(monkeypatch);st=State(root);r=report_base('unknown-429','full')
    exc=ApiFailure(429,'Resource exhausted');exc.response=SimpleNamespace(headers={'Retry-After':'180'})
    f=Fake([exc]);g=Gemini(production.model_copy(update={'transient_recovery_rounds':2}),config[-1],st,'unknown-429',r,client=f);g.deadline=2220;g.begin_candidate('current',1050)
    assert len([m for m in g.models if g.availability(m)[0]])>1
    with pytest.raises(RateLimited):g.ask('current',{},Reply)
    assert len(f.calls)==1 and not c.waits
    assert st.data['provider_shared_rate_until'] and g.candidate_switch_decision()==(False,'shared_rate_window')


def test_503_explicit_provider_wait_legacy_not_shortened(root,config,monkeypatch):
    c=virtual(monkeypatch);st=State(root);r=report_base('legacy-retry-after','full')
    exc=ApiFailure(503);exc.response=SimpleNamespace(headers={'Retry-After':'180'})
    s=config[0].model_copy(update={'transient_wait_seconds':300,'transient_recovery_rounds':2})
    f=Fake([exc,'{"ok":true}']);g=Gemini(s,config[-1],st,'legacy-retry-after',r,client=f);g.models=[LITE]
    assert g.ask('current',{},Reply).ok and sum(c.waits)>=180


def test_no_provider_wait_with_zero_recovery_rounds(root,production,config,monkeypatch):
    g,f,st,r,c=incident_adapter(root,production,config,monkeypatch,[ApiFailure(503)],transient_recovery_rounds=0)
    with pytest.raises(ProviderUnavailable):g.ask('no retry',{},Reply)
    assert len(f.calls)==1 and not c.waits


def test_candidate_switch_does_not_consume_cooldown_wait(root,production,config,monkeypatch):
    g,f,st,r,c=incident_adapter(root,production,config,monkeypatch,[ApiFailure(503)],transient_recovery_rounds=0)
    with pytest.raises(ProviderUnavailable):g.ask('interrupted',{},Reply)
    assert g.candidate_switch_decision()==(False,'no_distinct_immediately_available_model')
    # A genuinely distinct available model may justify an alternative subject
    # after the bounded stage retry; the policy must not sleep on switch.
    other='gemini-3.1-flash-lite';q=st.quota();q['model_usage'][other]['responses']=499
    assert g.candidate_switch_decision()==(True,'different_model_immediately_available') and not c.waits
