"""v3.2.8 incident excerpts + synthetic regressions. No provider/network calls."""
import json
from pathlib import Path
from dataclasses import replace
from types import SimpleNamespace
import pytest
from src.technical_qa import shell_like, source_commands, supported_by, argv, technical_checks
from src.claim_evidence import action_defects, write_action_present, write_supports_claim
from src.editorial import workflow_format_reason, _code_urls_allowed
from src.schemas import WorkflowStep, PublicationQA, EditorialPlan
from src.release_recovery import repair_publication, QARecordResponse
from src.release_qa import invalid_decisions
from src.main import report_base, bounded_data, checkpoint, pipeline
from src.storage import digest, State
from src.strict_release import GateAuditResponse, UnitAuditResponse, FeatureAuditResponse, SEOAuditResponse, SEOEntityResponse, validate_record
from src.current_completion import CurrentCompletionQueue, recovery_rank
from src.intelligence import topic_key
from src.drafting import restore_missing_slots, DraftSingle, Blueprint, SectionPlan, DraftBatch, DraftSection
from test_adaptive_audit_v326 import Judge, run
from test_system_audit_v320 import production
from test_depth_v27 import deep_article, audit_reply
from test_ai import Fake
from test_fresh_discovery_v310 import observed
from test_recovery_v21 import ARGS
from test_adaptive_v30 import step, plan as trial_plan, output as trial_output, verdict as trial_verdict

INC=json.loads((Path(__file__).parent/'fixtures/incidents/v328-run-52887394038-1.json').read_text())


def test_actual_incident_shape():
    assert INC['generated_articles']==0 and INC['api_requests']==164
    assert INC['token_usage']==1860852 and INC['candidate_budget']['manuscripts_attempted']==6
    assert [x['score'] for x in INC['article_results']]==[96,94,None,None,94,None]
    assert set(x['block_id'] for x in INC['article_results'][4]['publication_qa'].values())=={'none'}
    assert INC['autogpt_slots']['missing_slot_ids']==[4]

@pytest.mark.parametrize('line',['docker volume create n8n_data','docker volume create autogpt-data','docker volume ls','mkdir workspace','pnpm install','pnpm run build','git clone https://github.com/example/repo.git','git status','docker compose up -d'])
def test_cli_grammar(line):
    assert shell_like(line)

@pytest.mark.parametrize('line',['Create a volume before launching the application.','Cai dat cac thanh phan can thiet.','Docker supports volumes for persistent storage.','docker volume storage can be useful'])
def test_prose_not_cli(line):
    assert not shell_like(line)


def test_source_catalog_exact_inline_invocation(evidence):
    e=replace(evidence,text=evidence.text+' Run `npx @example-ai/cli init --local` to initialize. ')
    cat=source_commands([e],{'example-ai'})
    assert any(supported_by(argv('npx @example-ai/cli init --local'),tokens) for _,_,tokens in cat)
    assert not any(supported_by(argv('npx @example-ai/cli init --cloud'),tokens) for _,_,tokens in cat)


def test_deepseek_setup_action_and_negative_controls():
    c=INC['deepseek_duplicate_unit']['claims'][0]; q=c['source_excerpt']
    assert write_action_present(q)
    assert not action_defects(c['article_excerpt'],q)
    assert write_supports_claim(c['article_excerpt'],q,'documented_instruction')
    assert not write_supports_claim('The product automatically sends email and updates user data.',q,'factual_claim')
    assert not write_supports_claim('Edit user records.','Read records and display results.','factual_claim')
    # Do not equate a documented installation with a product capability.
    assert not write_supports_claim('This tool can edit arbitrary project files.',q,'factual_claim')


def test_caveman_literal_url_is_not_execution_approval(article,evidence):
    cmd=INC['caveman_format_locations'][0]['text']; url=cmd.split()[2]
    ev=[replace(evidence,text=evidence.text+' Example installation: `'+cmd+'`.')]
    w=WorkflowStep(kind='command',title='Install example',input=cmd,prompt=cmd,expected_output='Output',validation='Check `http://127.0.0.1:3080`',handoff='Inspect result')
    for field in ('input','prompt','validation'): assert not workflow_format_reason(w,field,ev)
    assert not _code_urls_allowed(url.replace('v5.1.0','v9.0.0'),ev)
    assert not _code_urls_allowed('http://192.168.0.1:3080',ev,allow_loopback=True)
    assert workflow_format_reason(w.model_copy(update={'validation':'http://127.0.0.1:3080'}),'validation',ev)
    a=article.model_copy(update={'workflow_steps':[w]})
    check=technical_checks(a,ev)
    assert any('Remote script execution' in e for e in check['errors'])
    assert any(x['block_id']=='workflow_1' and x['field']=='command' and x['text']==cmd for x in check['locations'])


def test_repair_actual_six_none_records(root,production,topic,deep_article,brief,evidence,review):
    original=review.model_copy(deep=True); original.publication_qa=PublicationQA.model_validate(INC['article_results'][4]['publication_qa'])
    a=deep_article; before=digest(a.model_dump()); seen=[]
    class Reviewer:
        run_id='qa-records'; stage='final_review'; report={}
        def ask(self,p,data,schema,**kw):
            assert schema is QARecordResponse
            assert set(data['requested_ids'])<=set(invalid_decisions(original,a))
            seen.extend(data['requested_ids'])
            return schema.model_validate({'decisions':[{'criterion_id':k,'decision':getattr(review.publication_qa,k).model_dump()} for k in data['requested_ids']]})
    out,errors=repair_publication(root,production,topic,a,[evidence],original,Reviewer(),bounded_data,checkpoint)
    assert not errors and not invalid_decisions(out,a)
    assert len(seen)==6 and out.scores==original.scores and digest(a.model_dump())==before
    assert len(invalid_decisions(original,a))==6


def test_qa_negative_cannot_be_flipped_on_unchanged_manuscript(root,production,topic,deep_article,evidence,review):
    old=review.model_copy(deep=True); old.publication_qa.technical_accuracy.block_id='none'; old.publication_qa.technical_accuracy.verdict='revise'
    class Reviewer:
        run_id='negative-qa';stage='final_review';report={}
        def ask(self,p,data,schema,**kw):
            assert data['requested_ids']==['technical_accuracy']
            return schema.model_validate({'decisions':[{'criterion_id':'technical_accuracy','decision':review.publication_qa.technical_accuracy.model_dump()}]})
    out,_=repair_publication(root,production,topic,deep_article,[evidence],old,Reviewer(),bounded_data,checkpoint)
    assert out.publication_qa.technical_accuracy.verdict=='revise'
    assert invalid_decisions(out,deep_article)==['technical_accuracy']
    assert out.publication_qa.reader_journey==old.publication_qa.reader_journey


def test_same_digest_gate_recovery_retains_all_other_records(root,production,topic,deep_article,brief,evidence):
    fail=[True]
    def modify(schema,data,r):
        if schema is GateAuditResponse:
            for g in r['gates']:
                if g['gate_id']=='practical_validation':
                    if fail[0]:g['article_excerpt']='Fabricated passage not in the manuscript.'
                    else:
                        x=next(x for x in data['gate_anchor_registry'] if x['block_id']==g['block_id']);g['article_excerpt']=x['anchor_id']
        return r
    j=Judge(modify); first,errors=run(root,production,topic,deep_article,evidence,brief,j)
    assert errors and first['coverage']['reviewed_gates']==7
    n=len(j.calls);fail[0]=False
    final,errors=run(root,production,topic,deep_article,evidence,brief,j)
    assert not errors,errors
    assert [(sc,d['requested_ids']) for sc,d in j.calls[n:]]==[(GateAuditResponse,['practical_validation'])]
    assert first['batches'][0]['units']==final['batches'][0]['units']
    assert not validate_record(final,deep_article,topic,brief,[evidence])


def test_changed_block_reaudits_holistic_gates(root,production,topic,deep_article,brief,evidence):
    j=Judge(); first,errors=run(root,production,topic,deep_article,evidence,brief,j);assert not errors,errors
    n=len(j.calls); a=deep_article.model_copy(deep=True)
    a.conclusion+='\n\nKhi bàn giao hồ sơ, nhóm cần thống nhất tiêu chí kiểm tra và người chịu trách nhiệm cho phần rà soát cuối cùng.'
    second,errors=run(root,production,topic,a,evidence,brief,j); assert not errors,errors
    assert second['article_digest']!=first['article_digest']
    calls=j.calls[n:]; assert any(sc is GateAuditResponse for sc,d in calls) and any(sc is SEOAuditResponse for sc,d in calls) and any(sc is FeatureAuditResponse for sc,d in calls)
    assert all(x.startswith('conclusion:') for sc,d in calls if sc is UnitAuditResponse for x in d['requested_ids'])
    assert any(sc is UnitAuditResponse for sc,d in calls)


def test_seo_repair_only_invalid_entity(root,production,topic,deep_article,brief,evidence):
    class SEOJudge(Judge):
        def ask(self,p,data,schema,**kw):
            if schema is SEOEntityResponse:
                self.calls.append((schema,data)); assert data['targets']==[{'index':1,'invalid_value':'Imaginary entity not in any source'}]
                ent=next(x for x in data['entity_registry'] if x['text']==deep_article.sections[0].heading)
                return schema.model_validate({'entities':[{'index':1,'anchor_id':ent['anchor_id'],'rationale':'The selected heading is literally present in the manuscript.'}]})
            return super().ask(p,data,schema,**kw)
    def modify(schema,data,r):
        if schema is SEOAuditResponse:r['seo']['related_entities']=['Example AI','Imaginary entity not in any source']
        return r
    j=SEOJudge(modify); rec,errors=run(root,production,topic,deep_article,evidence,brief,j)
    assert not errors,errors
    assert sum(sc is SEOAuditResponse for sc,d in j.calls)==1
    assert rec['batches'][0]['seo']['related_entities']==['Example AI',deep_article.sections[0].heading]
    assert rec['batches'][0]['seo']['semantic_keywords']==['ghi chú nghiên cứu']


def test_restore_missing_blueprint_slot(root,production,topic,deep_article,brief,evidence,second_evidence):
    a=deep_article.model_copy(deep=True); a.sections=a.sections[:4]
    original=a.model_copy(deep=True); missing=a.sections.pop(1); key=topic_key(topic)
    plans=[{'index':i,'heading':x.heading,'reader_question':x.heading,'contribution':x.heading} for i,x in enumerate(original.sections,1)]
    class Writer:
        run_id='slot-test';stage='draft';report={'drafting_slots':{key:{'accepted':[1,3,4],'missing':[2]}},'section_plans':{key:plans}}
        def ask(self,p,data,schema,**kw):
            assert schema is DraftSingle and data['requested_slot']['index']==2
            return DraftSingle(markdown=missing.markdown,claims=missing.claims)
    w=Writer(); out=restore_missing_slots(root,production,topic,a,[evidence,second_evidence],brief,None,w,[],bounded_data,checkpoint)
    assert out.sections==original.sections, w.report.get('missing_slot_recovery')
    assert w.report['drafting_slots'][key]['position_to_slot']=={'1':1,'2':2,'3':3,'4':4}


def test_incident_priority_and_run_local_bounds(topic,deep_article,brief,evidence):
    def rank(i):
        r=INC['article_results'][i];return recovery_rank({**r,'quality_score':r['score']},r['errors'],0)
    assert rank(4)[0]==0 and rank(4)<rank(2) and rank(4)<rank(0)
    assert recovery_rank({'quality_score':87},['Quality score below threshold'],0) is None
    q=CurrentCompletionQueue('current',limit=1); plan=EditorialPlan(thesis='t',reader_decision='r',counterargument='c',tradeoff='t',original_contribution='o',verification_method='v',finding_assessments=[],excluded_claims=[])
    r=INC['article_results'][4]; review={**r,'quality_score':r['score']}
    assert q.offer(80,topic,[evidence],deep_article,brief,plan,review,r['errors'],0,'rejected/one')
    assert q.take(179) is None
    item=q.take(600);assert item.run_id=='current' and item.article==deep_article
    assert not q.offer(80,topic,[evidence],deep_article,brief,plan,review,r['errors'],0,'rejected/two')
    assert q.take(600) is None and not CurrentCompletionQueue('next').items


def test_current_run_pipeline_repairs_publication_contract_and_exports(root,production,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    # Real application pipeline with scripted provider, not a production run.
    import time
    import src.main as m
    from src.ai import Gemini as RealGemini
    def client(*args,**kw):
        g=RealGemini(*args,**kw);g.deadline=time.monotonic()+2220; return g
    monkeypatch.setattr(m,'Gemini',client)
    ev=[observed(evidence),observed(second_evidence)]
    monkeypatch.setattr(m,'collect',lambda *a,**k:ev)
    monkeypatch.setattr(m,'sitemap_links',lambda *a:[])
    a=deep_article.model_copy(deep=True);a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    b=Blueprint(**a.model_dump(exclude={'sections'}),section_plans=[SectionPlan(heading=x.heading,reader_question=f'What problem is addressed by section {i}?',contribution=x.heading) for i,x in enumerate(a.sections,1)])
    bad=review.model_copy(deep=True);bad.publication_qa=PublicationQA.model_validate(INC['article_results'][4]['publication_qa'])
    r=report_base('v329-integration','full')
    class Provider(Fake):
        def __init__(self):
            super().__init__([brief.model_dump_json(),trial_plan().model_dump_json(),trial_output().model_dump_json(),trial_verdict().model_dump_json()],integrity_reply=audit_reply);self.core=0;self.drafts=0
        def generate_content(self,**kw):
            props=kw['config'].get('response_json_schema',{}).get('properties',{}); data=json.loads(kw['contents'].rsplit('\nDATA_JSON:\n',1)[1]);item=None
            if 'section_plans' in props:item=b.model_dump_json();self.drafts+=1
            elif set(props)=={'sections'} and 'targets' in data:
                item=DraftBatch(sections=[DraftSection(index=i,markdown=a.sections[i-1].markdown,claims=a.sections[i-1].claims) for i in [x['index'] for x in data['targets']]]).model_dump_json()
            elif 'findings' in props and 'must_answer' in props: item=brief.model_dump_json()
            elif 'sample_input' in props and 'manual_checks' in props: item=trial_plan().model_dump_json()
            elif set(props)=={'result','capability_missing','limitations'}: item=trial_output().model_dump_json()
            elif set(props)=={'checks','failures'}: item=trial_verdict().model_dump_json()
            elif 'scores' in props and 'publication_qa' in props:
                self.core+=1;item=bad.model_dump_json()
            elif set(props)=={'decisions'} and 'requested_ids' in data:
                recovered=any(x.get('action')=='admitted' for x in r.get('current_run_recovery',[])); qr=review if recovered else bad
                item=json.dumps({'decisions':[{'criterion_id':k,'decision':getattr(qr.publication_qa,k).model_dump()} for k in data['requested_ids']]})
            if item is None:return super().generate_content(**kw)
            self.calls.append(kw);return SimpleNamespace(text=item,usage_metadata=SimpleNamespace(total_token_count=10,prompt_token_count=5))
    f=Provider();pipeline(root,ARGS,'v329-integration',r,ai_client=f,fetcher=object())
    assert r['generated_articles']==1,(r.get('current_run_recovery'),[(x.get('score'),x.get('errors')) for x in r['quality_gate_results']],r.get('errors'),r.get('warnings'),r.get('research_reports'),r.get('candidate_deferrals'))
    # v3.3.0 must recover the first near-complete manuscript before drafting a second.
    assert f.core==f.drafts==r['candidate_budget']['manuscripts_attempted']==1 and not r['resumed_checkpoints']
    assert len(r['quality_record_reuses'])==1
    assert [x['action'] for x in r['current_run_recovery']]==['offered','admitted','finished']
    finished=next(x for x in r['current_run_recovery'] if x['action']=='finished')
    assert finished['outcome']=='ready' and finished['article_digest']==finished['new_digest']
    assert len(r['rejected_output_paths'])==1 and len(r['ready_output_paths'])==1
    assert not State(root).data['pending'] and len(State(root).data['history'])==1
    out=root/r['ready_output_paths'][0];assert (out/'article.md').is_file() and (out/'article.html').is_file()
    assert r['quality_gate_results'][-1]['integrity_passed']
