"""Incident regressions for v3.2.9. All provider decisions below are scripted.
No live product or Gemini verification is implied by a passing test.
"""
import json
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace
import pytest
from src.current_completion import CurrentCompletionQueue,priority_work_items,error_kind,ErrorKind,recovery_rank
from src.ai import Gemini,ProviderUnavailable
from src.storage import State,digest
from src.main import report_base,checkpoint,bounded_data
from src.schemas import WorkflowStep,EditorialPlan,RiskDecision
from src.workflow_format import normalize_literal_urls
from src.editorial import workflow_format_reason
from src.evidence_ids import normalize_article,normalized
from src.strict_release import GateAuditResponse,SEOAuditResponse,UnitAuditResponse,seo_subject_context,validate_record,units,material_spans
from src.audit_anchors import resolve,sanitize_retry_record
from src.evidence_release import inventory,errors as risk_errors
from src.risk_completion import record_contexts,reusable_records,remember_records,merge_reusable
from src.intelligence import topic_key
from test_adaptive_audit_v326 import Judge,run
from test_system_audit_v320 import production
from test_depth_v27 import deep_article
from test_ai import Fake

INC=json.loads((Path(__file__).parent/'fixtures/incidents/v329-run-52897528180-1.json').read_text())

def plan():
    return EditorialPlan(thesis='t',reader_decision='r',counterargument='c',tradeoff='t',original_contribution='o',verification_method='v',finding_assessments=[],excluded_claims=[])

def incident_review(i):
    row=INC['article_results'][i]
    return {**row,'quality_score':row['score']}


def test_actual_incident_coverage_and_queue():
    assert INC['api_requests']==100 and INC['generated_articles']==0 and INC['token_usage']==1086655
    assert INC['generation_metrics']['same_run_completion_attempts']==0
    assert INC['generation_metrics']['model_transport_successes']==92
    assert [x['score'] for x in INC['article_results']]==[93,94,90,None]
    assert INC['article_results'][0]['strict_release']['coverage']['reviewed_gates']==7
    assert INC['article_results'][1]['strict_release']['coverage']['reviewed_units']==14
    assert INC['recovery_budget']['run_wait_seconds']==392.09


def test_actual_caveman_is_repairable_not_published_duplicate():
    r=incident_review(2)
    assert recovery_rank(r,r['errors'],0)[0]==2
    assert error_kind('Risk evidence assessment missing or duplicate: section_4:test')==ErrorKind.RISK_RECORD
    for e in ('same topic identity','same product/event/intent','near-duplicate title','near-duplicate content','duplicate slug; editorial update needed'):
        assert recovery_rank(r,[e],0) is None


def test_completion_before_next_fresh_and_goal_stop(topic,deep_article,brief,evidence):
    q=CurrentCompletionQueue('current'); events=[]; ready=[False]
    other=topic.model_copy(update={'event':'Other event','title':'Other topic'})
    it=priority_work_items([(86,topic,[evidence]),(82,other,[evidence])],q,recovery_enabled=True,remaining_seconds=lambda:900,goal_met=lambda:ready[0],fresh_allowed=lambda:True,provider_admission=lambda _: (True,'ok'),events=events)
    first=next(it);assert first[1]==topic and first[3] is None
    r=incident_review(0);q.offer(86,topic,[evidence],deep_article,brief,plan(),r,r['errors'],0,'rejected/first')
    item=next(it);assert item[3] and item[1]==topic
    ready[0]=True
    assert list(it)==[] and events[0]['action']=='dispatch_completion_first'


def test_fresh_closed_does_not_discard_queue(topic,deep_article,brief,evidence):
    q=CurrentCompletionQueue('current');events=[]
    r=incident_review(1);q.offer(79,topic,[evidence],deep_article,brief,plan(),r,r['errors'],0,'rejected/first')
    # Incident shape: fresh work has been closed by a provider interruption.
    it=priority_work_items([],q,recovery_enabled=True,remaining_seconds=lambda:700,goal_met=lambda:False,fresh_allowed=lambda:False,provider_admission=lambda completion:(completion,'fresh_provider_blocked'),events=events)
    assert next(it)[3].run_id=='current';assert list(it)==[]
    assert events[0]['action']=='dispatch_completion_first'


def test_provider_no_admission_retains_queue_and_reason(topic,deep_article,brief,evidence):
    q=CurrentCompletionQueue('current');r=incident_review(0);events=[]
    q.offer(86,topic,[evidence],deep_article,brief,plan(),r,r['errors'],0,'rejected/first')
    assert list(priority_work_items([],q,recovery_enabled=True,remaining_seconds=lambda:900,goal_met=lambda:False,fresh_allowed=lambda:True,provider_admission=lambda _: (False,'no_eligible_model'),events=events))==[]
    assert q.items and not q.attempted and events[0]['reason']=='no_eligible_model'


def test_completion_wait_reserve_with_no_quota_reset(root,production,config):
    from src import ai as module
    report=report_base('wait330','full');state=State(root)
    g=Gemini(production,config[-1],state,'wait330',report,client=Fake([]));g.deadline=module.time.monotonic()+2200
    g.completion_wait_reserve=120.;g.begin_candidate('fresh-a',900);g._wait(239)
    g.end_candidate();g.begin_candidate('fresh-b',900);g._wait(120,reason='local_rate_window')
    with pytest.raises(ProviderUnavailable):g._wait(2)
    g.end_candidate();g.completion_mode=True;g.begin_candidate('near-complete',600);g._wait(120,reason='provider_recovery')
    with pytest.raises(ProviderUnavailable):g._wait(2)
    assert g.recovery_wait_seconds==479 and report['recovery_budget']['by_reason']['local_rate_window']==120
    assert report['api_requests']==0 and not g.client.calls


def workflow(value):
    return WorkflowStep(kind='command',title='Start local example',input='local test environment',prompt='docker compose up -d',expected_output='Container starts',validation=value,handoff='Inspect the result')

@pytest.mark.parametrize('url',['http://localhost:5678','http://127.0.0.1:3080','http://[::1]:5678'])
def test_lossless_local_url_format(url,evidence,article):
    w=workflow('Open '+url+' to verify.');assert workflow_format_reason(w,'validation',[evidence])
    fixed,fields=normalize_literal_urls(w,[evidence]);assert fields==['validation']
    assert fixed.validation.replace('`','')==w.validation and fixed.prompt==w.prompt
    assert not workflow_format_reason(fixed,'validation',[evidence])
    assert normalize_literal_urls(fixed,[evidence])[0]==fixed
    article.workflow_steps=[w]
    assert normalize_article(article,[evidence],canonicalize=False)[0].workflow_steps[0]==fixed

@pytest.mark.parametrize('value',['Open http://192.168.1.1:5678 to verify.','Open http://localhost@evil.example/','Open https://unknown.example/install','[Open](http://localhost:5678)','<a href="http://localhost:5678">open</a>'])
def test_normalizer_does_not_launder_unsafe_urls(value,evidence):
    w=workflow(value);assert normalize_literal_urls(w,[evidence])[0]==w
    assert workflow_format_reason(w,'validation',[evidence])


def test_gate_source_recovery_uses_current_pair_and_no_stale_token(root,production,topic,deep_article,brief,evidence):
    old=INC['article_results'][0]['strict_release']['unresolved_records']['gate_batch']['feature_scope']['record']['source_excerpt']
    seen=[]
    def modify(schema,data,r):
        if schema is GateAuditResponse:
            for g in r['gates']:
                if g['gate_id']!='feature_scope':continue
                if not seen:
                    g.update(verdict='pass',source_id=evidence.id,source_excerpt=old);seen.append('bad')
                else:
                    assert data['requested_ids']==['feature_scope']
                    assert old not in json.dumps(data['record_errors'])
                    choices=data['gate_source_choices'];assert choices
                    x=next(x for x in choices if 'preview' in x['text'].lower())
                    g.update(verdict='pass',source_id=x['source_id'],source_excerpt=x['anchor_id']);seen.append('fixed')
        return r
    j=Judge(modify);record,errs=run(root,production,topic,deep_article,evidence,brief,j)
    assert not errs,errs
    assert seen==['bad','fixed'] and record['coverage']['reviewed_gates']==8
    assert any(x.get('anchor_resolution_failures') for x in record['recovery'])
    assert not validate_record(record,deep_article,topic,brief,[evidence])


def test_wrong_gate_or_source_pair_is_not_resolved():
    old=INC['article_results'][0]['strict_release']['unresolved_records']['gate_batch']['feature_scope']['record']
    g={**old,'source_excerpt':'@gs:test'}
    r=GateAuditResponse(gates=[g]);x=r.gates[0]
    for source,gate in [('different_source','feature_scope'),(x.source_id,'privacy')]:
        resolved,diagnostics=resolve(r,({}, {'@gs:test':(source,'Real contiguous documentation text',gate)}),diagnostics=True)
        assert resolved.gates[0].source_excerpt=='@gs:test' and diagnostics
    assert sanitize_retry_record({'source_excerpt':'@s:old','reason':'Review this'})=={'source_excerpt':'','reason':'Review this'}


def test_failed_gate_remains_blocking_when_no_valid_anchor(root,production,topic,deep_article,brief,evidence):
    def modify(schema,data,r):
        if schema is GateAuditResponse:
            for g in r['gates']:
                if g['gate_id']=='feature_scope':g.update(verdict='pass',source_id=evidence.id,source_excerpt='@s:nonexistent')
        return r
    rec,errs=run(root,production,topic,deep_article,evidence,brief,Judge(modify))
    assert errs and not rec['passed'] and rec['coverage']['reviewed_gates']==7
    assert validate_record(rec,deep_article,topic,brief,[evidence])


def test_source_title_not_offered_as_nonproduct_subject(root,production,topic,deep_article,brief,evidence):
    old=INC['article_results'][1]['strict_release']['unresolved_records']['seo_only']['seo']['record']['subject_name']
    ev=replace(evidence,title=old);topic.product='GitHub Blog';topic.content_type='Technology Explained';topic.related_entities=['Niels Provos']
    deep_article.introduction+=' Niels Provos là chủ đề được nhắc đến trong ví dụ giả lập.'
    ctx=seo_subject_context(deep_article,topic,[ev]);assert old not in ctx['subject_candidates']
    assert any(x['text']==old for x in ctx['entity_registry'])
    seen=[]
    def modify(schema,data,r):
        if schema is SEOAuditResponse:
            profile=r['seo'];profile.update(product_name='',subject_kind='person',topic_kind='technical_explainer',related_entities=['Niels Provos'])
            if not seen:profile['subject_name']=old;seen.append('bad')
            else:
                assert data['seo_repair_target']=='central_subject_only_if_other_fields_valid'
                x=next(x for x in data['seo_subject_contract']['subject_registry'] if x['text']=='Niels Provos')
                profile['subject_name']=x['anchor_id'];seen.append('fixed')
        return r
    rec,errs=run(root,production,topic,deep_article,ev,brief,Judge(modify))
    assert not errs,errs
    assert seen==['bad','fixed'] and rec['batches'][0]['seo']['subject_name']=='Niels Provos'


def test_missing_material_sentence_supplied_with_exact_span(root,production,topic,deep_article,brief,evidence):
    sentence='Công cụ cho phép tổ chức ghi chú theo dự án.'
    deep_article.sections[4].markdown+='\n\n'+sentence
    target=next(r['unit_id'] for r in units(deep_article) if r['text']==sentence)
    seen=[]
    def modify(schema,data,r):
        if schema is UnitAuditResponse:
            for u in r['units']:
                if u['unit_id']!=target:continue
                u.update(verdict='pass',classification='mixed',claims=[],reason='Scripted fixture review of the exact sentence.',correction='')
                if not seen:seen.append('bad')
                else:
                    defect=next(d for f in data['record_errors'] for d in f['defects'] if d['code']=='UNMAPPED_CAPABILITY_SENTENCE')
                    assert defect['missing_span']==sentence and defect['span_start']==0 and defect['unit_id']==target
                    u['claims']=[dict(article_excerpt=sentence,kind='other',operation='none',verdict='supported',source_id=evidence.id,source_excerpt='Users can organize notes in a project.',reason='Fixture evidence supports this specific manual note organization claim.',correction='')];seen.append('fixed')
        return r
    rec,errs=run(root,production,topic,deep_article,evidence,brief,Judge(modify))
    assert not errs,errs
    assert seen==['bad','fixed'] and rec['coverage']['expected_units']==rec['coverage']['reviewed_units']


def test_risk_context_reuse_and_negative_preservation(topic,deep_article,brief,evidence,review):
    sentence=next(x['passage'] for x in INC['article_results'][2]['risk_passages'] if x['risk_id']=='section_5:03d654cc3442')
    deep_article.sections[0].markdown+='\n\n'+sentence
    row=next(x for x in inventory(deep_article,[evidence]) if x['passage']==sentence)
    rid=row['risk_id'];negative=RiskDecision(risk_id=rid,verdict='contradicted',source_id=evidence.id,excerpt='The documentation describes a manual export workflow.',rationale='This source does not establish the claimed guarantee.',correction='Narrow the claim and describe limitations.')
    review.risk_checks=[negative];ai=SimpleNamespace(run_id='current');p=plan();contexts=record_contexts(topic,deep_article,[evidence],brief,p)
    remember_records(ai,review,deep_article,[evidence],contexts)
    revised=deep_article.model_copy(deep=True);revised.sections[-1].markdown+='\n\nUnrelated example for another reader task.'
    new_contexts=record_contexts(topic,revised,[evidence],brief,p);reused=reusable_records(ai,new_contexts);assert rid in reused
    positive=review.model_copy(deep=True);positive.risk_checks=[negative.model_copy(update={'verdict':'supported'})]
    merged,kept=merge_reusable(positive,reused);assert rid in kept and merged.risk_checks[0].verdict=='contradicted'
    assert any('requires revision' in e for e in risk_errors(merged,revised,[evidence]))
    revised.sections[0].markdown+=' New local context.'
    assert rid not in reusable_records(ai,record_contexts(topic,revised,[evidence],brief,p))
    assert not reusable_records(SimpleNamespace(run_id='next',_current_risk_records=ai._current_risk_records),contexts)
    assert not reusable_records(ai,record_contexts(topic,deep_article,[replace(evidence,text=evidence.text+' changed')],brief,p))


def test_pipeline_gate_incident_and_provider_fallback_before_new_draft(root,production,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    """Replay the missing gate, followed by transport failure in its completion.
    All manuscripts, semantic verdicts and responses are synthetic fixtures."""
    import time
    import src.main as m
    from src.ai import Gemini as RealGemini
    from src.main import pipeline
    from src.drafting import Blueprint,SectionPlan,DraftBatch,DraftSection
    from test_ai import ApiFailure
    from test_depth_v27 import audit_reply
    from test_fresh_discovery_v310 import observed
    from test_recovery_v21 import ARGS
    from test_adaptive_v30 import step,plan as trial_plan,output as trial_output,verdict as trial_verdict
    from strict_release_fixtures import synthetic_release
    def client(*args,**kw):
        g=RealGemini(*args,**kw);g.deadline=time.monotonic()+2220;return g
    monkeypatch.setattr(m,'Gemini',client)
    monkeypatch.setattr(m,'collect',lambda *a,**k:[observed(evidence),observed(second_evidence)])
    monkeypatch.setattr(m,'sitemap_links',lambda *a:[])
    a=deep_article.model_copy(deep=True);a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    b=Blueprint(**a.model_dump(exclude={'sections'}),section_plans=[SectionPlan(heading=x.heading,reader_question=f'What problem is addressed by section {i}?',contribution=x.heading) for i,x in enumerate(a.sections,1)])
    old=INC['article_results'][0]['strict_release']['unresolved_records']['gate_batch']['feature_scope']['record']['source_excerpt']
    r=report_base('v330-combined-incident','full')
    class Provider(Fake):
        def __init__(self):
            super().__init__([],integrity_reply=audit_reply);self.drafts=0;self.gate_models=[];self.failed=False
        def generate_content(self,**kw):
            props=kw['config'].get('response_json_schema',{}).get('properties',{});data=json.loads(kw['contents'].rsplit('\nDATA_JSON:\n',1)[1]);item=None
            if 'section_plans' in props:item=b.model_dump_json();self.drafts+=1
            elif set(props)=={'sections'} and 'targets' in data:item=DraftBatch(sections=[DraftSection(index=i,markdown=a.sections[i-1].markdown,claims=a.sections[i-1].claims) for i in [x['index'] for x in data['targets']]]).model_dump_json()
            elif 'findings' in props and 'must_answer' in props:item=brief.model_dump_json()
            elif 'sample_input' in props and 'manual_checks' in props:item=trial_plan().model_dump_json()
            elif set(props)=={'result','capability_missing','limitations'}:item=trial_output().model_dump_json()
            elif set(props)=={'checks','failures'}:item=trial_verdict().model_dump_json()
            elif 'scores' in props and 'publication_qa' in props:item=review.model_dump_json()
            elif set(props)=={'gates'}:
                gates=synthetic_release(data)['gates'];admitted=any(x.get('action')=='admitted' for x in r.get('current_run_recovery',[]))
                for gate in gates:
                    if gate['gate_id']!='feature_scope':continue
                    if not admitted:gate.update(verdict='pass',source_id=evidence.id,source_excerpt=old)
                    else:
                        self.gate_models.append(kw['model'])
                        if not self.failed:
                            self.failed=True;self.calls.append(kw);raise ApiFailure(503,'synthetic transient provider failure')
                item=json.dumps({'gates':gates},ensure_ascii=False)
            if item is None:return super().generate_content(**kw)
            self.calls.append(kw);return SimpleNamespace(text=item,usage_metadata=SimpleNamespace(total_token_count=10,prompt_token_count=5))
    f=Provider();pipeline(root,ARGS,'v330-combined-incident',r,ai_client=f,fetcher=object())
    assert r['generated_articles']==1,(r.get('current_run_recovery'),[(x.get('score'),x.get('errors')) for x in r['quality_gate_results']],r.get('errors'),r.get('warnings'))
    assert f.failed and len(f.gate_models)>=2 and f.gate_models[0]!=f.gate_models[1]
    assert f.drafts==r['candidate_budget']['manuscripts_attempted']==1 and not r['resumed_checkpoints']
    assert [x['action'] for x in r['current_run_recovery']]==['offered','admitted','finished']
    final=r['quality_gate_results'][-1];assert final['integrity_passed'] and final['strict_release']['passed'] and final['strict_release']['coverage']['reviewed_gates']==8
    out=root/r['ready_output_paths'][0];assert (out/'article.md').is_file() and (out/'article.html').is_file()
