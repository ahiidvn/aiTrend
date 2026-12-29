"""Fresh-only production policy; all provider and HTTP responses synthetic."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
import pytest
import yaml
from src.config import load_config, fresh_only
from src.collect import collect
from src.selection import make_topic, select_candidates
from src.intelligence import topic_key
from src.storage import State, now
from src.main import pipeline, report_base, checkpoint
from src.ai import Gemini, ProviderUnavailable
from src.completion import recover_revision
from src.trends import current_signal_band
from test_ai import Fake, Reply
from test_recovery_v21 import ARGS
from test_integrity_recovery_v301 import case, AuditAI, run
from test_depth_v27 import analyzed_topic, deep_article


def enable_fresh(root,**overrides):
    path=root/'config/settings.yaml'; data=yaml.safe_load(path.read_text())
    data.pop('editorial_run_policy',None); data.update(overrides)
    path.write_text(yaml.safe_dump(data))
    return load_config(root)


def observed(e):
    return replace(e,signal_details={**e.signal_details,'fresh_observation':True})


@pytest.fixture
def clock(monkeypatch):
    at=[now()]
    monkeypatch.setattr('src.ai.now',lambda:at[0])
    monkeypatch.setattr('src.storage.now',lambda:at[0])
    monkeypatch.setattr('src.ai.time.sleep',lambda seconds:at.__setitem__(0,at[0]+timedelta(seconds=seconds)))
    return at


def test_fresh_default_overrides_old_refresh_setting(root):
    s,*_=enable_fresh(root,fresh_discovery=False)
    assert fresh_only(s) and s.fresh_discovery


def test_collect_ignores_pending_and_old_registry_even_on_source_failure(root,monkeypatch):
    s,sources,*_=enable_fresh(root)
    source=sources[0].model_copy(update={'interval_hours':168,'category':'platforms','enabled':True})
    stale='https://example.com/stale-registry'; old='https://example.com/pending-old'; new='https://example.com/fresh-release'
    state=State(root); state.data['sources'][source.id]={'at':now().isoformat(),'rows':[{'title':'Cached topic','url':stale}]}
    state.data['pending']=[{'urls':[old],'refs':[{'source_id':source.id,'url':old,'title':'Pending topic'}]}]
    rows=[]
    def items(*args):
        rows.append(1)
        if len(rows)==2: raise OSError('synthetic unavailable feed')
        return [{'title':'Freshly observed release','url':new,'published':now().isoformat()}]
    monkeypatch.setattr('src.collect.items_for',items)
    class Fetch:
        def __init__(self): self.urls=[]
        def get(self,url):
            self.urls.append(url)
            return url,('<html><title>Freshly observed release</title><article><p>'+('Current documentation for a distinct feature. '*30)+'</p></article></html>').encode(),{}
    fetch=Fetch(); first=collect(s,[source],fetch,state,report_base('one','discovery-only'))
    second=collect(s,[source],fetch,state,report_base('two','discovery-only'))
    assert len(rows)==2 and fetch.urls==[new]
    assert len(first)==1 and first[0].signal_details['fresh_observation'] is True and not second


def test_rank_current_attention_above_previous_pending(root,evidence,second_evidence):
    s,_,cats,scoring,_=enable_fresh(root)
    ev=[observed(evidence),observed(second_evidence)]
    old=make_topic(ev[0],ARGS,cats); old.title='PREVIOUS DRAFT MUST NOT BE RESTORED'; old.evidence_ids=[e.id for e in ev]
    state=State(root); state.data['pending']=[{'topic':old.model_dump(),'urls':[e.url for e in ev]}]
    ev[1]=replace(ev[1],signal_type='hacker_news_points',signal=20,signal_details={'fresh_observation':True,'comments':5})
    r=report_base('fresh','discovery-only'); ranked=select_candidates(ev,state,s,cats,scoring,ARGS,r)
    assert ranked and ranked[0][2][0].id==ev[1].id
    assert all(not x['resumed'] for x in r['topic_decisions'])
    assert all(t.title!=old.title for _,t,_ in ranked)
    row=next(x for x in r['topic_decisions'] if x['anchor_url']==ev[1].url)
    assert row['current_signal_band']=='current_attention' and row['discovery_rank']==1


def test_cumulative_stars_not_a_hot_signal(root,evidence):
    s,*_=enable_fresh(root); old=(now()-timedelta(days=90)).isoformat()
    e=replace(evidence,published=old,updated=now().isoformat(),signal=100000,signal_type='github_repository_stars',signal_details={'fresh_observation':True,'activity_at':old})
    assert current_signal_band(e,s)[0]=='established'
    e.signal_details.update(star_change=10,observation_hours=2)
    assert current_signal_band(e,s)[0]=='current_attention'
    e.signal_details['fresh_observation']=False
    assert current_signal_band(e,s)[0]=='unconfirmed'


def test_stale_anchor_and_related_source_not_used(root,evidence,second_evidence):
    s,_,cats,scoring,_=enable_fresh(root); r=report_base('fresh','discovery-only')
    ev=[observed(evidence),replace(second_evidence,signal_details={'fresh_observation':False})]
    assert not select_candidates(ev,State(root),s,cats,scoring,ARGS,r)
    assert any(x['reason']=='not observed in current discovery scan' for x in r['topic_decisions'])


def test_persistent_cache_ignored_but_same_execution_cache_works(root,config,clock):
    old_s,*_,models=config; state=State(root)
    old=Gemini(old_s,models,state,'old',report_base('old','full'),client=Fake(['{"ok":false}']))
    assert not old.ask('same prompt',{},Reply).ok and state.data['cache']
    prior_cache=dict(state.data['cache']); before=state.quota()['requests']
    s=old_s.model_copy(update={'editorial_run_policy':'fresh_only'})
    r=report_base('fresh','full'); fake=Fake(['{"ok":true}']); new=Gemini(s,models,state,'fresh',r,client=fake)
    assert new.ask('same prompt',{},Reply).ok and new.ask('same prompt',{},Reply).ok
    assert len(fake.calls)==1 and r['cache_hits']==1 and state.data['cache']==prior_cache
    newer=Gemini(s,models,state,'another',report_base('another','full'),client=Fake(['{"ok":false}']))
    assert not newer.ask('same prompt',{},Reply).ok
    assert state.quota()['requests']==before+2


def test_ignores_saved_audit_even_when_context_identical(case):
    old=AuditAI('old-audit'); result,errs=run(case,old)
    assert not errs and result['passed']
    new_case=list(case); new_case[1]=case[1].model_copy(update={'editorial_run_policy':'fresh_only'})
    fresh=AuditAI('fresh-audit'); result,errs=run(new_case,fresh)
    assert not errs and result['passed'] and fresh.calls[0][0]=='IntegrityReview'
    assert not fresh.report.get('integrity_recovery_resumed')


def test_new_article_not_matching_old_checkpoint(root,evidence,second_evidence,brief,long_article,review,monkeypatch,clock):
    s,_,cats,_,_=enable_fresh(root)
    ev=[observed(evidence),observed(second_evidence)]
    t=make_topic(ev[0],ARGS,cats); t.evidence_ids=[e.id for e in ev]
    prior=report_base('123-1','full'); checkpoint(root,'123-1',t,ev,'research_brief',brief,prior)
    checkpoint(root,'123-1',t,ev,'revision',long_article.model_copy(update={'title':'OLD CACHED DRAFT'}),prior)
    state=State(root); state.data['pending']=[{'id':topic_key(t),'topic':t.model_dump(),'urls':[e.url for e in ev]}]
    state.data['cache']={'archive':{'data':{'old':'retained not used'},'model':'archive'}}; state.save()
    assert recover_revision(root,t,ev,s,'124-1',{}) is None
    monkeypatch.setattr('src.main.recover_revision',lambda *a,**k:pytest.fail('Old checkpoints must not be queried'))
    def scan(*args,**kwargs):
        assert kwargs['force'] is True and not args[3].data['pending']
        return ev
    monkeypatch.setattr('src.main.collect',scan)
    monkeypatch.setattr('src.main.sitemap_links',lambda *a:[])
    fake=Fake([brief.model_dump_json(),long_article.model_dump_json(),review.model_dump_json(),long_article.model_dump_json(),review.model_dump_json()])
    r=report_base('124-1','full'); pipeline(root,ARGS,'124-1',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1,r['quality_gate_results']
    assert r['stage_progress'][0]['stage']=='research_brief' and any(x['stage']=='draft' and x['status']=='completed' for x in r['stage_progress'])
    assert r['editorial_run_policy']=='fresh_only' and r['previous_work_ignored']['pending_topics']==1
    assert not r['resumed_checkpoints'] and not r['pending_topics'] and not any(x['resumed'] for x in r['topic_decisions'])
    assert State(root).data['cache']==state.data['cache'] and State(root).data['history']
    path=root/r['ready_output_paths'][0]; assert (path/'article.md').is_file() and (path/'article.html').is_file()
    assert 'OLD CACHED DRAFT' not in (path/'article.md').read_text()
    assert (root/prior['checkpoint_paths'][-1]).is_file()
    again=report_base('125-1','discovery-only'); pipeline(root,SimpleNamespace(**{**vars(ARGS),'mode':'discovery-only'}),'125-1',again,fetcher=object())
    assert again['duplicate_topics']>=1 and not again['resumed_checkpoints']


def test_interrupted_execution_does_not_queue_old_topic(root,evidence,second_evidence,brief,monkeypatch,clock):
    enable_fresh(root); ev=[observed(evidence),observed(second_evidence)]
    monkeypatch.setattr('src.main.collect',lambda *a,**k:ev)
    monkeypatch.setattr('src.main.sitemap_links',lambda *a:[])
    original=Gemini.ask
    def fail(self,*args,**kwargs):
        if self.stage=='draft': raise ProviderUnavailable('synthetic 503')
        return original(self,*args,**kwargs)
    monkeypatch.setattr(Gemini,'ask',fail)
    r=report_base('interrupt','full')
    with pytest.raises(ProviderUnavailable):
        pipeline(root,ARGS,'interrupt',r,ai_client=Fake([brief.model_dump_json()]),fetcher=object())
    assert not State(root).data['pending'] and r['checkpoint_paths'] and not r['generated_articles']
    assert not State(root).data['cache']


def test_fresh_production_profile_runs_new_prompt_trial_and_exports(root,deep_article,brief,evidence,second_evidence,review,monkeypatch,clock):
    from test_adaptive_v30 import step, plan as trial_plan, output as trial_output, verdict as trial_verdict
    from test_depth_v27 import audit_reply
    s,*_=enable_fresh(root,editorial_depth_profile='deep',prompt_format_policy='adaptive',prompt_runtime_tests=True)
    ev=[observed(evidence),observed(second_evidence)]
    monkeypatch.setattr('src.main.collect',lambda *a,**k:ev)
    monkeypatch.setattr('src.main.sitemap_links',lambda *a:[])
    a=deep_article.model_copy(deep=True); a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    fake=Fake([brief.model_dump_json(),a.model_dump_json(),review.model_dump_json(),trial_plan().model_dump_json(),trial_output().model_dump_json(),trial_verdict().model_dump_json()],integrity_reply=audit_reply)
    r=report_base('production-fresh','full')
    pipeline(root,ARGS,'production-fresh',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1,r['quality_gate_results']
    assert r['stage_progress'][0]['stage']=='research_brief' and not r['resumed_checkpoints']
    assert r['prompt_trial_results'][0]['status']=='text_trial_passed' and r['integrity_reviews'][0]['passed']
    dest=root/r['ready_output_paths'][0]
    assert all((dest/name).is_file() for name in ('article.md','article.html','prompt-test-report.json'))
