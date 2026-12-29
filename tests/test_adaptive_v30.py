"""Tests of v3 production policies with synthetic inputs and mock providers."""
import json
from datetime import timedelta
from dataclasses import replace
from types import SimpleNamespace
import pytest
from src.config import Settings, load_config
from src.depth import profile, measure, prompt_metrics
from src.schemas import WorkflowStep
from src.prompt_trials import TrialPlan, TrialOutput, TrialVerdict, TrialCheck, test_article_prompts as run_trials, validate_trial_records
from src.main import report_base, checkpoint, pipeline
from src.storage import State
from src.ai import Gemini, ProviderUnavailable, QuotaExhausted
from src.trends import refresh_signals, discovery_sources, rank_signals
from src.collect import collect
from test_ai import Fake, Reply, ApiFailure
from test_recovery_v21 import configure, ARGS
from test_depth_v27 import deep_article, analyzed_topic, audit_reply

@pytest.fixture
def adaptive(config):
    return config[0].model_copy(update={'editorial_depth_profile':'deep','prompt_format_policy':'adaptive','prompt_runtime_tests':True,'fresh_discovery':True,'transient_recovery_rounds':2})

def step():
    return WorkflowStep(kind='ai_prompt',title='Tạo bảng quyết định',input='Danh sách yêu cầu với mã và trạng thái',prompt='Từ danh sách được cung cấp, tạo bảng mã, trạng thái và câu hỏi còn mở. Không suy ra trạng thái chưa được cung cấp.',expected_output='Bảng ba cột, giữ nguyên mã',validation='Đối chiếu mã và trạng thái; không điền dữ liệu còn thiếu',handoff='Dùng bảng để rà soát hồ sơ')

def plan():
    return TrialPlan(mode='text',sample_input='A1: chưa xác nhận; A2: hoàn tất',criteria=['Giữ mã A1','Ghi đúng trạng thái A2'],required_capability='',manual_checks=[])

def output():
    return TrialOutput(result='| A1 | chưa xác nhận | hỏi lại |\n| A2 | hoàn tất | không |',capability_missing=False,limitations=[])

def verdict():
    return TrialVerdict(checks=[TrialCheck(index=0,verdict='pass',excerpt='A1',reason='Mã còn nguyên'),TrialCheck(index=1,verdict='pass',excerpt='A2 | hoàn tất',reason='Trạng thái đúng')],failures=[])

def test_defaults_and_short_flexible_prompt(config,adaptive,analyzed_topic,deep_article):
    d=config[0].model_dump(); [d.pop(k) for k in ('prompt_format_policy','prompt_runtime_tests','fresh_discovery','transient_recovery_rounds','editorial_run_policy')]
    defaults=Settings.model_validate(d)
    assert defaults.prompt_format_policy=='adaptive' and defaults.prompt_runtime_tests and defaults.fresh_discovery and defaults.transient_recovery_rounds==2 and defaults.editorial_run_policy=='fresh_only'
    deep_article.workflow_steps=[step()]; c=profile(analyzed_topic,adaptive)
    assert prompt_metrics(step().prompt,c)['deficit']==0 and prompt_metrics('',c)['deficit']>0
    assert not measure(deep_article,analyzed_topic,adaptive)['errors']

def test_prompt_trial_actual_output_and_hash(root,adaptive,config,analyzed_topic,deep_article,evidence,second_evidence):
    deep_article.workflow_steps=[step()]; ev=[evidence,second_evidence]
    fake=Fake([x.model_dump_json() for x in (plan(),output(),verdict())]); r=report_base('trial-1','full'); g=Gemini(adaptive,config[-1],State(root),'trial-1',r,client=fake)
    rows,errs=run_trials(root,adaptive,analyzed_topic,deep_article,ev,g,checkpoint)
    assert not errs and rows[0]['actual_output']['result']==output().result and rows[0]['status']=='text_trial_passed'
    assert len(fake.calls)==3 and 'Follow the authored prompt_under_test ONLY' in fake.calls[1]['contents'] and 'tools' not in fake.calls[1]['config']
    assert not validate_trial_records(deep_article,rows)
    deep_article.workflow_steps[0].prompt+=' Thêm cột ghi chú.'
    assert validate_trial_records(deep_article,rows)

@pytest.mark.parametrize('bad', ['missing_criterion','fabricated_excerpt'])
def test_failed_trial_not_ready(root,adaptive,config,analyzed_topic,deep_article,evidence,bad):
    deep_article.workflow_steps=[step()]; v=verdict()
    if bad=='missing_criterion': v.checks=v.checks[:1]
    else: v.checks[0].excerpt='Not in actual output'
    r=report_base('trial-bad','full'); g=Gemini(adaptive,config[-1],State(root),'trial-bad',r,client=Fake([x.model_dump_json() for x in (plan(),output(),v)]))
    rows,errs=run_trials(root,adaptive,analyzed_topic,deep_article,[evidence],g,checkpoint)
    assert errs and rows[0]['status']=='failed' and validate_trial_records(deep_article,rows)

def test_external_trial_not_execution_claim(root,adaptive,config,analyzed_topic,deep_article,evidence):
    deep_article.workflow_steps=[step()]; deep_article.workflow_steps[0].prompt='Tạo video từ storyboard.'
    p=TrialPlan(mode='external',sample_input='',criteria=[],required_capability='Video generation',manual_checks=['Kiểm tra bố cục từng khung hình với storyboard'])
    fake=Fake([p.model_dump_json()]); r=report_base('trial-ext','full'); g=Gemini(adaptive,config[-1],State(root),'trial-ext',r,client=fake)
    rows,errs=run_trials(root,adaptive,analyzed_topic,deep_article,[evidence],g,checkpoint)
    assert not errs and len(fake.calls)==1 and rows[0]['status']=='external_not_tested' and 'actual_output' not in rows[0]
    assert not validate_trial_records(deep_article,rows)

def test_transient_wave_and_no_daily_bypass(root,adaptive,config,monkeypatch):
    from src.storage import now
    clock=[now()]; waits=[]
    def sleep(seconds): waits.append(seconds); clock[0]+=timedelta(seconds=seconds)
    monkeypatch.setattr('src.ai.now',lambda:clock[0]); monkeypatch.setattr('src.ai.time.sleep',sleep); monkeypatch.setattr('src.storage.now',lambda:clock[0])
    r=report_base('retry','full'); fake=Fake([ApiFailure(503),' {"ok":true}']); g=Gemini(adaptive,config[-1],State(root),'retry',r,client=fake); g.models=g.models[:1]; g.stage='draft'
    assert g.ask('p',{},Reply).ok and len(fake.calls)==2 and r['recovery_retries'][0]['stage']=='draft' and 119<=waits[0]<=122
    r2=report_base('daily','full'); f2=Fake([ApiFailure(429,'RequestsPerDay exceeded')]); g2=Gemini(adaptive,config[-1],State(root),'daily',r2,client=f2)
    with pytest.raises(QuotaExhausted): g2.ask('distinct',{},Reply)
    assert len(f2.calls)==1 and not r2.get('recovery_retries')

def test_fresh_signals_and_regional_matching(root,adaptive,evidence):
    from src.storage import now
    ev=replace(evidence,title='Example AI Workflow',signal=125,signal_type='github_repository_stars',signal_details={'fresh_observation':True,'activity_at':now().isoformat()})
    state=State(root); state.data['trend_observations']={ev.url:{'stars':100,'at':(now()-timedelta(hours=2)).isoformat()}}
    class Fetch:
        def get(self,url): return url,b'<rss><channel><item><title>Example AI Workflow</title><approx_traffic>100+</approx_traffic></item><item><title>AI</title></item></channel></rss>',{}
    r={}; out=refresh_signals([ev],state,Fetch(),r,adaptive)[0]
    assert out.signal_details['star_change']==25 and len(out.signal_details['regional_search_matches'])==2
    assert all(x['query']=='Example AI Workflow' for x in out.signal_details['regional_search_matches'])
    assert len(r['search_trends_sources'])==2 and rank_signals(out,[out],adaptive)[1]>rank_signals(replace(ev,signal_details={}),[ev],adaptive)[1]
    assert any('n8n' in x.id for x in discovery_sources(['prompts','coding','emerging','general','productivity']))

def test_fresh_collect_refreshes_cached_registry(root,adaptive,config,evidence,monkeypatch):
    from src.config import Source
    source=Source(id='test_fresh',name='Test',url='https://example.org/feed',type='feed',category='general',language='en',reliability=90,priority=9,official=True,enabled=True,interval_hours=24,evergreen=True)
    calls=[]
    def rows(*args): calls.append(1); return [{'url':evidence.url,'title':evidence.title,'published':None}]
    monkeypatch.setattr('src.collect.items_for',rows)
    class Fetch:
        def get(self,url): return url,('<html><title>Test article</title><article><p>'+('A substantive example of public technical information. '*15)+'</p></article></html>').encode(),{}
    state=State(root)
    for i in range(2):
        r=report_base(str(i),'discovery-only'); collect(adaptive,[source],Fetch(),state,r,force=True)
    assert len(calls)==2

def test_adaptive_full_export_resumes_interrupted_trial(root,config,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    import yaml
    from src.selection import make_topic
    path=root/'config/settings.yaml'; settings=yaml.safe_load(path.read_text())
    settings.update(editorial_depth_profile='deep',prompt_format_policy='adaptive',prompt_runtime_tests=True,fresh_discovery=True,transient_recovery_rounds=2)
    path.write_text(yaml.safe_dump(settings)); ev=[evidence,second_evidence]; configure(monkeypatch,ev)
    class Fetch:
        def get(self,url): return url,b'<rss><channel></channel></rss>',{}
    t=make_topic(evidence,ARGS,config[2]); t.evidence_ids=[e.id for e in ev]
    a=deep_article.model_copy(deep=True); a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    r0=report_base('300-1','full'); checkpoint(root,'300-1',t,ev,'research_brief',brief,r0); checkpoint(root,'300-1',t,ev,'revision',a,r0)
    ask=Gemini.ask
    def interrupt(self,*args,**kw):
        if self.stage.startswith('prompt_trial_judge_'): raise ProviderUnavailable('Simulated interrupted trial')
        return ask(self,*args,**kw)
    monkeypatch.setattr(Gemini,'ask',interrupt)
    r=report_base('301-1','full')
    with pytest.raises(ProviderUnavailable): pipeline(root,ARGS,'301-1',r,ai_client=Fake([review.model_dump_json(),plan().model_dump_json(),output().model_dump_json()],integrity_reply=audit_reply),fetcher=Fetch())
    assert r['generated_articles']==0 and State(root).data['pending'] and not list((root/'output').rglob('article.html'))
    monkeypatch.setattr(Gemini,'ask',ask)
    r2=report_base('302-1','full')
    # Topic ranking may change the review context across runs, but the text
    # trial inputs are identical: never repeat the completed trial execution.
    class JudgeFake(Fake):
        def generate_content(self,**kw):
            props=kw['config'].get('response_json_schema',{}).get('properties',{})
            if 'checks' in props and 'failures' in props: self.calls.append(kw); return SimpleNamespace(text=verdict().model_dump_json(),usage_metadata=None)
            if 'scores' in props: self.calls.append(kw); return SimpleNamespace(text=review.model_dump_json(),usage_metadata=None)
            return super().generate_content(**kw)
    pipeline(root,ARGS,'302-1',r2,ai_client=JudgeFake([],integrity_reply=audit_reply),fetcher=Fetch())
    assert r2['generated_articles']==1,r2['quality_gate_results']
    assert any(x['stage'].startswith('prompt_trial_run_') and x['status']=='cached' for x in r2['stage_progress'])
    dest=root/r2['ready_output_paths'][0]; assert (dest/'article.md').is_file() and (dest/'article.html').is_file()
    assert json.loads((dest/'prompt-test-report.json').read_text())['trials'][0]['actual_output']['result']==output().result
