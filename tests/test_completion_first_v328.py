"""Incident-derived regression; all provider responses are synthetic, not live QA."""
import json
from pathlib import Path
from types import SimpleNamespace
from dataclasses import replace
import pytest
from src.ai import Gemini, InvalidRequest, ProviderUnavailable, CandidateBudget, invalid_request_category
from src.main import report_base, prompt, bounded_data, checkpoint
from src.storage import State
from src.schemas import Section
from src.research import prepare_research_request, resolve_research_anchors, repair_findings, validate_brief, FindingRepair
from src.strict_release import invalid_feature_name
from src.semantic_completion import repair_groups, block_contract, bind_block
from src.local_completion import improves
from test_ai import Fake, ApiFailure, Reply
from test_system_audit_v320 import production
from test_strict_release_v325 import mock_pass, codes

INC=json.loads((Path(__file__).parent/'fixtures/incidents/v327-run-52813422172-1.json').read_text())

def client(root,production,config,results):
    production.max_retries=1
    r=report_base('v328-regression','full'); f=Fake(results)
    return Gemini(production,config[-1],State(root),'v328-regression',r,client=f),f,r

def test_actual_incident_metrics():
    assert INC['api_requests']==125 and INC['token_usage']==842615
    assert sum(x['outcome']=='HTTP_400' for x in INC['model_attempts'])==11
    assert INC['generation_metrics']['recovery_wait_seconds']==1307.08
    assert INC['generation_metrics']['machine_accepted']==0
    assert INC['generation_metrics']['strict_audits_passed']==0

@pytest.mark.parametrize('message,category',[('response_json_schema complexity','output_schema'),('input token limit','context_size'),('max_output_tokens invalid','output_limit'),('invalid argument','request_parameter'),('generic failure','unspecified_invalid_request')])
def test_safe_http400_categories(message,category):
    assert invalid_request_category(message)==category

def test_no_unchanged_http400_retry(root,production,config):
    ai,f,r=client(root,production,config,[ApiFailure(400,'Invalid argument private payload'),'{"ok":true}'])
    ai.stage='draft_sections_1_a1'; ai.begin_candidate('one')
    with pytest.raises(InvalidRequest) as error: ai.ask('request',{'slot':1},Reply)
    assert error.value.category=='request_parameter'
    ai.stage='draft_sections_1_a2'
    with pytest.raises(InvalidRequest): ai.ask('request',{'slot':1},Reply)
    assert len(f.calls)==1
    assert 'private payload' not in json.dumps(r)
    assert ai.ask('request',{'slot':2},Reply).ok and len(f.calls)==2

def test_cumulative_wait_across_candidates(root,production,config):
    from src import ai as module
    ai,f,r=client(root,production,config,[])
    ai.deadline=module.time.monotonic()+3000
    ai.begin_candidate('one',900); ai._wait(239)
    with pytest.raises(ProviderUnavailable): ai._wait(2)
    ai.end_candidate(); ai.begin_candidate('two',900); ai._wait(240)
    assert r['recovery_budget']['run_wait_seconds']==479
    ai.end_candidate()
    with pytest.raises(ProviderUnavailable): ai._wait(2)
    assert len(r['recovery_budget_events'])==2 and not f.calls

def test_near_complete_candidate_grace_is_bounded(root,production,config):
    from src import ai as module
    ai,_,r=client(root,production,config,[])
    ai.deadline=module.time.monotonic()+1000
    ai.begin_candidate('one',180); old=ai.candidate_deadline
    ai.protect_completion(29,1); assert ai.candidate_deadline==old+150
    ai.protect_completion(29,1); assert ai.candidate_deadline==old+150
    assert r['completion_priority_events'][0]['remaining_deficit']==29
    ai.begin_candidate('two',1)
    with pytest.raises(CandidateBudget): ai.ensure_time(5)

def test_depth_progress_66_29_0_without_new_defect():
    def d(n,counts): return {'depth':{'deficit':n,'narrative_words':1500-n,'contract':{'minimum_narrative_words':1500},'developed_sections':4,'required_developed_sections':4},'counts':counts}
    err={'Deep editorial prose insufficient':1}
    assert improves(d(66,err),d(29,err))
    assert improves(d(29,err),d(0,{}))
    assert not improves(d(29,err),d(0,{'Unresolved placeholder':1}))

def test_semantic_schema_scope(article):
    review={'strict_release':{'issues':[{'code':'UNSUPPORTED_CLAIM','block_id':'section_1'},{'code':'UNSUPPORTED_CLAIM','block_id':'section_2'}]}}
    assert repair_groups(review,article)==[['section_1'],['section_2']]
    schema,value=block_contract(article,'section_2'); assert schema is Section
    changed=Section.model_validate({**value,'markdown':'Nội dung mới có phạm vi rõ ràng.'})
    p=bind_block('section_2',changed)
    assert len(p.sections)==1 and p.sections[0].index==2 and not p.metadata and not p.additional_sections
    with pytest.raises(ValueError): schema.model_validate({**value,'index':1})

def test_topic_aware_seo_and_negative_controls(article,topic,evidence):
    b=mock_pass(article,[evidence],topic)
    b.seo.product_name=''; b.seo.subject_name='ghi chú nghiên cứu'; b.seo.subject_kind='method'
    assert not any(x.startswith('SEO_') for x in codes(article,[evidence],[b]))
    b.seo.subject_name='Imaginary subject not present anywhere'
    assert 'SEO_PRODUCT_IDENTITY' in codes(article,[evidence],[b])
    b.seo.subject_name='ghi chú nghiên cứu'; b.seo.related_entities=['Invented product']
    assert 'SEO_ENTITY_UNGROUNDED' in codes(article,[evidence],[b])

def test_feature_headline_not_invented_feature(article,evidence):
    e=replace(evidence,title='Niels Provos on bcrypt, honeypots, AI agents, and imagining how things go wrong')
    assert invalid_feature_name(e.title,article,[e])
    assert not invalid_feature_name('Research workspace',article,[e])

def test_research_anchor_source_binding(production,brief,evidence,second_evidence):
    ev=[evidence,second_evidence]; data=prepare_research_request(ev,{'evidence':[e.ai(50000) for e in ev]},'research',production,type(brief))
    options=data['research_anchor_registry']; assert options
    row=next(x for x in options if x['source_id']==evidence.id)
    b=brief.model_copy(deep=True); b.findings[0].excerpt=row['anchor_id']
    fixed=resolve_research_anchors(b,data,ev)
    assert fixed.findings[0].excerpt==row['excerpt'] and fixed.findings[1:]==b.findings[1:]
    b.findings[0].excerpt_source_id=second_evidence.id; b.findings[0].evidence_ids=[second_evidence.id]
    assert resolve_research_anchors(b,data,ev).findings[0].excerpt==row['anchor_id']

def test_finding_repair_retains_valid_findings(root,production,topic,brief,evidence,second_evidence):
    ev=[evidence,second_evidence]; b=brief.model_copy(deep=True); b.findings[0].excerpt='fabricated missing passage'
    class Writer:
        run_id='research-repair'; report={}
        def ask(self,p,d,schema,**kw):
            assert schema is FindingRepair
            assert d['targets'][0]['finding_index']==0
            row=next(x for x in d['targets'][0]['options'] if x['source_id']==evidence.id)
            return schema.model_validate({'replacements':[{'finding_index':0,'anchor_id':row['anchor_id'],'statement':row['excerpt'],'certainty':'verified'}]})
    w=Writer(); out=repair_findings(root,production,topic,b,ev,w,bounded_data,checkpoint)
    assert out.findings[1:]==b.findings[1:]
    assert not validate_brief(out,topic,ev,production)
    assert w.report['research_finding_repairs'][0]['accepted_indices']==[0]

from test_depth_v27 import deep_article

def test_workflow_repair_uses_rejected_step_without_accepting_bad_url(root,production,topic,deep_article,brief,evidence,second_evidence):
    from src.schemas import WorkflowStep
    from src.local_completion import complete_local
    from src.technical_qa import technical_checks
    cmd='npx @example-ai/cli init'; e=replace(evidence,text=evidence.text+'\n\n'+cmd+'\n\n')
    ev=[e,second_evidence]; a=deep_article.model_copy(deep=True)
    bad=WorkflowStep(kind='command',title='Kiểm tra cấu hình',input='Môi trường đã chuẩn bị',prompt='Chạy lệnh kiểm tra cấu hình để xuất ra danh sách các plugin đang được tải.',expected_output='Danh sách cấu hình',validation='Đối chiếu với tài liệu',handoff='Tiếp tục khi đã xác nhận')
    a.workflow_steps=[bad]; fixed=bad.model_copy(update={'prompt':cmd,'title':'Khởi tạo cấu hình mẫu'})
    invalid=fixed.model_copy(update={'validation':'Mở https://unverified.invalid/check'})
    class Writer:
        run_id='workflow-feedback'; stage='draft'; report=report_base('workflow-feedback','full'); calls=0
        def ask(self,p,data,schema,**kw):
            assert schema is WorkflowStep
            self.calls+=1
            if self.calls==1:return invalid
            assert data['previous_rejected_step']['step']['prompt']==cmd
            assert 'Invalid prompt formatting or unsafe URL' in data['previous_rejected_step']['new_errors']
            return fixed
    w=Writer(); result=complete_local(root,production,topic,a,ev,brief,w,[],prompt,bounded_data,checkpoint)
    assert w.calls==2 and result.sections==a.sections and result.workflow_steps==[fixed]
    assert not technical_checks(result,ev,topic.product)['errors']
    assert [x['accepted'] for x in w.report['workflow_completion_attempts']]==[False,True]
