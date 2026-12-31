"""Actual v3.3.0 report records replayed with reconstructed minimal dossiers.
No original full rejected manuscript, original registry or live Gemini implied.
Synthetic fixtures drive the real validators, queue and export gates.
"""
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import pytest
from src.claim_evidence import write_supports_claim,command_effect_defects,privacy_guarantee_defects
from src.strict_release import (UnitCheck,ReleaseBatch,GateAuditResponse,UnitAuditResponse,
    atomic_material_spans,material_mapped,_issues,units,unresolved_content_targets,validate_record)
from src.audit_anchors import resolve
from src.current_completion import recovery_rank
from src.technical_qa import remote_shell_download
from src.ai import Gemini,ProviderUnavailable
from src.storage import State,digest
from src.main import report_base,prompt,bounded_data,checkpoint
from src.semantic_completion import semantic_patch,repair_groups
from src.precision_repair import ClaimSelectionPatch
from src.editorial import validate_claims
from src.schemas import Section
from test_adaptive_audit_v326 import Judge,run
from test_system_audit_v320 import production
from test_depth_v27 import deep_article
from test_ai import Fake

INC=json.loads((Path(__file__).parent/'fixtures/incidents/v330-run-52902605943-1.json').read_text())

def record(index,mode,key):
    return INC['article_results'][index]['strict_release']['unresolved_records'][mode][key]['record']

@pytest.mark.parametrize('index,key',[(0,'section_3:3'),(4,'section_2:2')])
def test_actual_read_to_write_records(index,key):
    u=record(index,'unit_batch',key)
    c=next(c for c in u['claims'] if c['operation']=='write')
    assert write_supports_claim(c['article_excerpt'],c['source_excerpt'],c['statement_class'])
    assert not write_supports_claim('The tool automatically sends email to users.',c['source_excerpt'],'factual_claim')
    assert not write_supports_claim('Công cụ tự động cập nhật lịch người dùng.',c['source_excerpt'],'documented_instruction')
    assert not write_supports_claim('Lệnh docker volume create sửa dữ liệu khách hàng.',c['source_excerpt'],'documented_instruction')

@pytest.mark.parametrize('index,key,expected',[(0,'section_3:3','static_source_artifact'),(4,'section_2:2','persistence_across_restart')])
def test_real_validator_distinguishes_action_from_effect(index,key,expected,deep_article,evidence):
    u=UnitCheck.model_validate(record(index,'unit_batch',key))
    text=' '.join(c.article_excerpt for c in u.claims)
    a=deep_article.model_copy(deep=True);a.sections[0].markdown=text
    row=next(r for r in units(a) if r['block_id']=='section_1' and text in r['text'])
    u.unit_id=row['unit_id']
    ev=[replace(evidence,id=u.claims[0].source_id,text='\n'.join(c.source_excerpt for c in u.claims))]
    issues=_issues(a,ev,[row],[ReleaseBatch(units=[u],gates=[])],[])
    assert not any(x['code']=='READ_TO_WRITE' for x in issues)
    assert any(x['code']=='CLAIM_EFFECT_ENTAILMENT' and expected in x['reason'] for x in issues)
    assert command_effect_defects('Lệnh pnpm run build chuẩn bị artifact của kho mã nguồn.','pnpm run build prepares the repository artifacts.')==[]


def test_gate_whitespace_and_no_wrong_block_rebinding():
    g=record(4,'gate_batch','practical_validation')
    a=({g['article_excerpt']:(None,'workflow_2','Exact workflow evidence for the validation step.')},{})
    r,fail=resolve(GateAuditResponse(gates=[g]),a,diagnostics=True)
    assert not fail and r.gates[0].block_id=='workflow_2' and r.gates[0].article_excerpt.startswith('Exact workflow')
    r,fail=resolve(GateAuditResponse(gates=[{**g,'block_id':'workflow_3'}]),a,diagnostics=True)
    assert fail and r.gates[0].article_excerpt==g['article_excerpt']
    r,fail=resolve(GateAuditResponse(gates=[{**g,'block_id':''}]),a,diagnostics=True)
    assert not fail and r.gates[0].block_id=='workflow_2'
    r,fail=resolve(GateAuditResponse(gates=[g]),({},{}),diagnostics=True)
    assert fail and r.gates[0].article_excerpt.startswith('@g:')


def test_actual_privacy_rationale_cannot_pass_with_only_safety_notice(deep_article,evidence):
    g=record(1,'gate_batch','privacy')
    assert {'no_collection','local_only'}<=set(privacy_guarantee_defects(g['reason'],g['source_excerpt']))
    g={**g,'block_id':'intro','article_excerpt':' '.join(deep_article.introduction.split()[:18])}
    ev=replace(evidence,id=g['source_id'],text=g['source_excerpt'])
    b=ReleaseBatch(units=[],gates=[g])
    errors=_issues(deep_article,[ev],units(deep_article),[b],['privacy'])
    assert 'GATE_PRIVACY_ENTAILMENT' in {e['code'] for e in errors}
    g['reason']='Read the safety notice; the source does not establish data handling details.'
    errors=_issues(deep_article,[ev],units(deep_article),[ReleaseBatch(units=[],gates=[g])],['privacy'])
    assert 'GATE_PRIVACY_ENTAILMENT' not in {e['code'] for e in errors}


def test_actual_mixed_claim_uses_exact_factual_clause():
    u=UnitCheck.model_validate(record(1,'unit_batch','section_4:4'))
    c=u.claims[1]; spans=list(atomic_material_spans(c.article_excerpt));assert len(spans)==1
    assert spans[0] in c.article_excerpt and not spans[0].startswith('Điều mình quan tâm')
    c.article_excerpt=spans[0]
    assert material_mapped(spans[0],[c])
    c.article_excerpt='Điều mình quan tâm'
    assert not material_mapped(spans[0],[c])


def test_actual_niels_rank_by_block_caveman_score_still_rejected():
    n,c=INC['article_results'][2:4]
    assert recovery_rank({**n,'quality_score':n['score']},n['errors'],0)[:2]==(2,1)
    assert recovery_rank({**c,'quality_score':c['score']},c['errors'],0) is None
    targets=unresolved_content_targets(INC['article_results'][0]['strict_release'])
    assert {x['block_id'] for x in targets}=={'section_3','section_4'}
    assert not any(x['block_id']=='metadata' for x in targets)

@pytest.mark.parametrize('command',[INC['caveman_remote_command'],
    'wget -O ./install.sh https://example.com/install.sh\nsh ./install.sh',
    'curl https://example.com/install.sh -o install.sh && cat install.sh && sudo bash install.sh',
    'curl https://example.com/install.sh >install.sh; ./install.sh',
    'curl https://example.com/install.sh | bash',
    'curl -O https://example.com/install.sh && bash install.sh'])
def test_remote_download_execute_rejected(command):
    assert remote_shell_download(command)

@pytest.mark.parametrize('command',['curl https://example.com/install.sh -o install.sh','cat install.sh','bash local-script.sh','docker volume create n8n_data','echo "curl https://example.com/file && bash local.sh"'])
def test_safe_independent_command_not_remote_chain(command):
    assert not remote_shell_download(command)


def test_real_reserve_incident_without_quota_reset(root,production,config):
    from src import ai as module
    report=report_base('reserve331','full');state=State(root)
    g=Gemini(production,config[-1],state,'reserve331',report,client=Fake([]));g.deadline=module.time.monotonic()+2200
    g.completion_wait_reserve=120.;g.recovery_wait_seconds=INC['recovery_budget']['run_wait_seconds'];g.end_candidate()
    assert g.wait_capacity(False)==0
    before=digest(state.data)
    assert g.rebalance_completion_reserve({}, {'deepseek','n8n'},3)==0
    assert g.wait_capacity(False)==pytest.approx(112.89)
    assert digest(state.data)==before and report['api_requests']==0
    g.begin_candidate('microsoft',600);g._wait(1.91,'local_rate_window')
    g.end_candidate();g.begin_candidate('activepieces',600);g._wait(60.15,'provider_recovery')
    assert g.recovery_wait_seconds==pytest.approx(429.17)
    with pytest.raises(ProviderUnavailable):g._wait(51)
    assert g.rebalance_completion_reserve({'x':object()},{'deepseek','n8n'},3)==120


def test_transaction_recovers_citation_and_only_commits_target(root,production,topic,deep_article,brief,evidence,second_evidence):
    a=deep_article.model_copy(deep=True);sec=a.sections[2].model_copy(deep=True);ev=[evidence,second_evidence]
    assert sec.claims
    sec.markdown+='\n\nĐề xuất bổ sung của bài là yêu cầu người bàn giao ghi rõ điều kiện mà nhóm cần xác minh trước khi dùng tài liệu này.'
    sec.claims[0].excerpt='A paraphrase not found in the collected source.'
    review={'strict_release':{'issues':[{'code':'UNSUPPORTED_CLAIM','block_id':'section_3','reason':'Synthetic issue to test transaction.'}]}}
    class Writer:
        run_id='tx331';stage='';report=report_base(run_id,'full')
        def ask(self,p,data,schema,**kw):
            if schema is Section:return sec
            assert schema is ClaimSelectionPatch
            choices=[]
            for x in data['invalid_claims']:
                choices.append({'claim_index':x['claim_index'],'anchor_id':x['options'][0]['anchor_id'],'verdict':'supported','rationale':'The exact fixture source passage supports the mapped synthetic note claim.'})
            return schema.model_validate({'selections':choices})
    w=Writer();new=semantic_patch(root,production,topic,a,ev,brief,None,w,[],review,{},prompt,bounded_data,checkpoint,'1',targets=['section_3'])
    assert new!=a,w.report.get('semantic_patch_attempts')
    assert new.sections[:2]==a.sections[:2] and new.sections[3:]==a.sections[3:] and new.introduction==a.introduction
    assert not validate_claims(new,ev) and w.report['semantic_patch_attempts'][0]['transaction'][0]['step']=='citation'
    assert not w.report['semantic_patch_attempts'][0]['introduced_errors']


def test_stable_material_record_escalates_without_repeat_and_no_pass(root,production,topic,deep_article,brief,evidence):
    a=deep_article.model_copy(deep=True)
    sentence='Công cụ cho phép tổ chức ghi chú theo dự án.'
    a.sections[-1].markdown+='\n\n'+sentence
    target=next(r['unit_id'] for r in units(a) if r['text']==sentence)
    def modify(schema,data,r):
        if schema is UnitAuditResponse:
            for u in r['units']:
                if u['unit_id']==target:u.update(verdict='pass',classification='editorial',claims=[],editorial_statements=[],reason='Scripted invalid mapping of the actual material statement.',correction='')
        return r
    j=Judge(modify);result,errs=run(root,production,topic,a,evidence,brief,j)
    assert errs and not result['passed']
    assert any(x.get('outcome')=='stable_material_defect_escalate_without_equivalent_retry' for x in result['recovery'])
    assert repair_groups({'strict_release':result},a)==[[target.split(':')[0]]]
    n=len(j.calls);result2,errs2=run(root,production,topic,a,evidence,brief,j)
    assert errs2 and not result2['passed']
    assert not any(target in d['requested_ids'] for sc,d in j.calls[n:] if sc is UnitAuditResponse)
    assert validate_record(result2,a,topic,brief,[evidence])
    assert j.report.get('release_replay_keys')


def test_pipeline_actual_material_failure_escalates_to_ready(root,production,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    """Replay the report's mixed-claim failure using a synthetic article.

    Real draft, validator, repair, integrity, render, lifecycle and acceptance
    paths; every provider decision is a scripted fixture, not live evidence.
    """
    import src.main as m
    from src.drafting import Blueprint,SectionPlan,DraftBatch,DraftSection
    from test_depth_v27 import audit_reply
    from test_fresh_discovery_v310 import observed
    from test_recovery_v21 import ARGS
    from test_adaptive_v30 import step,plan as trial_plan,output as trial_output,verdict as trial_verdict
    from strict_release_fixtures import synthetic_release
    from src.qa_acceptance import assess
    ev=[observed(evidence),observed(second_evidence)]
    monkeypatch.setattr(m,'collect',lambda *a,**k:ev)
    monkeypatch.setattr(m,'sitemap_links',lambda *a:[])
    a=deep_article.model_copy(deep=True);a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    # The exact unsupported assertion from the DeepSeek report is deliberately
    # inserted into an otherwise synthetic manuscript. Correct by replacing
    # it with a scoped reader recommendation, not by relabelling it editorial.
    sentence=record(1,'unit_batch','section_4:4')['claims'][1]['article_excerpt']
    corrected=a.sections[1].model_copy(deep=True)
    corrected.markdown+='\n\nĐề xuất của bài là xác định phần cấu hình cần kiểm tra, ghi lại điều kiện áp dụng và xác nhận bằng một tài liệu nhỏ trước khi đưa ra quyết định.'
    a.sections[1].markdown+='\n\n'+sentence
    b=Blueprint(**a.model_dump(exclude={'sections'}),section_plans=[SectionPlan(heading=x.heading,reader_question=f'What problem is addressed by section {i}?',contribution=x.heading) for i,x in enumerate(a.sections,1)])
    class Provider(Fake):
        def __init__(self):super().__init__([],integrity_reply=audit_reply);self.invalid=0;self.repairs=0
        def generate_content(self,**kw):
            props=kw['config'].get('response_json_schema',{}).get('properties',{}); data=json.loads(kw['contents'].rsplit('\nDATA_JSON:\n',1)[1]); item=None
            if 'section_plans' in props:item=b.model_dump_json()
            elif set(props)=={'sections'} and 'targets' in data:item=DraftBatch(sections=[DraftSection(index=i,markdown=a.sections[i-1].markdown,claims=a.sections[i-1].claims) for i in [x['index'] for x in data['targets']]]).model_dump_json()
            elif 'findings' in props and 'must_answer' in props:item=brief.model_dump_json()
            elif set(props)=={'heading','markdown','claims'} and data.get('target_block_id')=='section_2':
                self.repairs+=1;item=corrected.model_dump_json()
            elif 'sample_input' in props and 'manual_checks' in props:item=trial_plan().model_dump_json()
            elif set(props)=={'result','capability_missing','limitations'}:item=trial_output().model_dump_json()
            elif set(props)=={'checks','failures'}:item=trial_verdict().model_dump_json()
            elif 'scores' in props and 'publication_qa' in props:item=review.model_dump_json()
            elif set(props)=={'units'}:
                result=synthetic_release(data)['units']
                ids={row['unit_id'] for row in data['manuscript_units'] if sentence in row['text']}
                for u in result:
                    if u['unit_id'] in ids:
                        self.invalid+=1;u.update(verdict='pass',classification='mixed',claims=[],editorial_statements=[],reason='Scripted invalid classification of the material assertion.',correction='')
                item=json.dumps({'units':result},ensure_ascii=False)
            if item is None:return super().generate_content(**kw)
            self.calls.append(kw);return SimpleNamespace(text=item,usage_metadata=SimpleNamespace(total_token_count=10,prompt_token_count=5))
    provider=Provider();r=report_base('v331-integrated','full')
    m.pipeline(root,ARGS,'v331-integrated',r,ai_client=provider,fetcher=object())
    assert r['generated_articles']==1,(r.get('quality_gate_results'),r.get('errors'),r.get('warnings'),r.get('semantic_patch_attempts'))
    assert provider.invalid==2 and provider.repairs==1
    assert r['audit_to_content_escalations'] and r['semantic_patch_attempts'][0]['accepted']
    out=root/r['ready_output_paths'][0];assert (out/'article.md').is_file() and (out/'article.html').is_file()
    assert sentence not in (out/'article.md').read_text()
    assert assess(r,root)['machine_output_acceptance'],assess(r,root)


def test_uncertain_source_does_not_prove_privacy_guarantee():
    assert privacy_guarantee_defects('The service does not collect user data.','We cannot confirm that the service does not collect user data.')==['no_collection']
    assert privacy_guarantee_defects('Chưa xác nhận công cụ không thu thập dữ liệu.','Review the safety notice before running the project.')==[]
