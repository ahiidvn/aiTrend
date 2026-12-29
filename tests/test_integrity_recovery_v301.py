"""Regression for reviewer-report omissions. All semantic verdicts are mocks."""
import json
from dataclasses import replace
from types import SimpleNamespace
import pytest
import yaml
from src.schemas import IntegrityReview, EditorialPlan
from src.audit_completion import CoveragePatch, coverage_only, coverage_targets, audit_errors
from src.integrity import article_manifest, final_integrity
from src.main import report_base, prompt, bounded_data, checkpoint, pipeline
from src.ai import ProviderUnavailable
from src.storage import State
from src.selection import make_topic
from test_depth_v27 import deep_article, audit_reply, analyzed_topic
from test_adaptive_v30 import step, plan as trial_plan, output as trial_output, verdict as trial_verdict
from integrity_fixtures import mock_plan
from test_ai import Fake
from test_recovery_v21 import configure, ARGS


def complete_audit(data):
    audit=audit_reply(data)
    audit['depth_checks']=[]
    audit['answer_checks']=[]
    next(x for x in audit['block_checks'] if x['block_id']=='limitations')['rationale']='Accurate assessment of constraints.'
    return audit


def patch_reply(data):
    group=data['requested_group']; ids=data['requested_ids']; blocks={b['block_id']:b['text'] for b in data['blocks']}
    p={k:[] for k in ('fact_checks','block_checks','depth_checks','answer_checks','issues')}
    rationale='Đây là nhận xét giả lập đủ chiều dài để kiểm tra đúng việc đối chiếu dữ liệu với từng mục trong bài.'
    if group=='block_checks':
        p[group]=[{'block_id':i,'verdict':'pass','source_use':'original_synthesis','rationale':rationale} for i in ids]
    elif group=='depth_checks':
        p[group]=[{'block_id':i,'verdict':'pass','excerpt':' '.join(blocks[i].split()[:18]),'rationale':rationale,'missing':[]} for i in ids]
    elif group=='answer_checks':
        p[group]=[{'question_index':i,'block_id':'section_1','verdict':'answered','excerpt':' '.join(blocks['section_1'].split()[:18]),'rationale':rationale} for i in ids]
    elif group=='fact_checks':
        p[group]=[{'claim_id':i,'verdict':'supported','rationale':rationale} for i in ids]
    return p


class AuditAI:
    def __init__(self,run,patch=patch_reply,base=complete_audit,interrupt=None):
        self.run_id=run; self.report=report_base(run,'full'); self.stage=''; self.calls=[]; self.patch=patch; self.base=base; self.interrupt=interrupt
    def ask(self,p,data,schema,**kw):
        self.calls.append((schema.__name__,data))
        if schema is IntegrityReview: return schema.model_validate(self.base(data))
        assert schema is CoveragePatch
        if self.interrupt==sum(n=='CoveragePatch' for n,_ in self.calls): raise ProviderUnavailable('synthetic provider outage')
        return schema.model_validate(self.patch(data))
    def discard_last_cached_response(self): pass


@pytest.fixture
def case(root,config,analyzed_topic,deep_article,brief,evidence,second_evidence):
    s=config[0].model_copy(update={'editorial_depth_profile':'deep','prompt_format_policy':'adaptive'})
    a=deep_article.model_copy(deep=True); a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    ev=[evidence,second_evidence]; plan=EditorialPlan.model_validate(mock_plan({'research_brief':brief.model_dump()}))
    return root,s,analyzed_topic,a,ev,brief,plan


def run(case,ai):
    return final_integrity(*case,ai,prompt,bounded_data,checkpoint,'final_review')


def test_omitted_reviews_recovered_without_changing_article(case):
    a=case[3]; before=a.model_dump(); ai=AuditAI('audit-first'); result,errors=run(case,ai)
    assert not errors and result['passed'] and not result['audit_incomplete']
    assert result['coverage']['remaining_count']==0 and a.model_dump()==before
    assert result['article_digest']==article_manifest(a)['article_digest']
    assert len(result['depth_checks'])==9 and len(result['answer_checks'])==2
    assert all(len(d['requested_ids'])<=4 for n,d in ai.calls if n=='CoveragePatch')
    assert any(x['group']=='block_checks' and x['requested_ids']==['limitations'] for x in ai.report['integrity_coverage_repairs'])
    assert all(n in ('IntegrityReview','CoveragePatch') for n,_ in ai.calls)


def test_resume_mid_audit_and_invalidate_on_evidence_change(case):
    ai=AuditAI('audit-interrupted',interrupt=2)
    with pytest.raises(ProviderUnavailable): run(case,ai)
    ai2=AuditAI('audit-resumed'); result,errs=run(case,ai2)
    assert not errs and result['passed'] and ai2.report['integrity_recovery_resumed']
    assert all(n!='IntegrityReview' for n,_ in ai2.calls)
    assert all(d['requested_group']!='block_checks' for _,d in ai2.calls)
    changed=list(case); changed[4]=[replace(case[4][0],text=case[4][0].text+' Changed evidence beyond old review.'),case[4][1]]
    ai3=AuditAI('audit-evidence-changed'); result,errs=run(changed,ai3)
    assert ai3.calls[0][0]=='IntegrityReview' and not ai3.report.get('integrity_recovery_resumed')


@pytest.mark.parametrize('kind',['missing','wrong_quote','unexpected'])
def test_malformed_review_cannot_approve(case,kind):
    def bad(data):
        p=patch_reply(data); group=data['requested_group']
        if kind=='missing': p[group]=[]
        elif kind=='wrong_quote' and group=='depth_checks': p[group][0]['excerpt']='This nonexistent paragraph is an invented quotation unrelated to the actual article.'
        elif kind=='unexpected' and group=='block_checks': p[group][0]['block_id']='invented_block'
        return p
    ai=AuditAI('audit-bad-'+kind,patch=bad); result,errs=run(case,ai)
    assert errs and not result['passed'] and result['audit_incomplete']
    assert coverage_only(errs)


def test_negative_verdict_remains_blocker(case):
    def negative(data):
        p=patch_reply(data)
        if data['requested_group']=='block_checks': p['block_checks'][0]['verdict']='revise'
        return p
    ai=AuditAI('audit-negative',patch=negative); result,errs=run(case,ai)
    assert 'Integrity block needs revision: limitations' in errs and not result['passed'] and not result['audit_incomplete']
    assert len(ai.calls)==2


def test_existing_negative_not_reaudited_for_pass(case):
    def initial(data):
        result=complete_audit(data); result['fact_checks'][0]['verdict']='unsupported'; return result
    ai=AuditAI('audit-existing-negative',base=initial); result,errs=run(case,ai)
    assert not result['passed'] and not result['audit_incomplete'] and len(ai.calls)==1
    assert any('Integrity claim not supported' in x for x in errs)


@pytest.mark.parametrize('successful',[True,False])
def test_full_pipeline_audit_only_recovery(root,config,deep_article,brief,evidence,second_evidence,review,monkeypatch,successful):
    settings=root/'config/settings.yaml'; d=yaml.safe_load(settings.read_text()); d.update(editorial_depth_profile='deep',prompt_format_policy='adaptive',prompt_runtime_tests=True,fresh_discovery=True,completion_candidate_attempts=1); settings.write_text(yaml.safe_dump(d))
    ev=[evidence,second_evidence]; configure(monkeypatch,ev)
    class Fetch:
        def get(self,url): return url,b'<rss><channel></channel></rss>',{}
    t=make_topic(evidence,ARGS,config[2]); t.evidence_ids=[e.id for e in ev]
    a=deep_article.model_copy(deep=True); a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    r0=report_base('300-1','full'); checkpoint(root,'300-1',t,ev,'research_brief',brief,r0); checkpoint(root,'300-1',t,ev,'revision',a,r0)
    class CoverageFake(Fake):
        def generate_content(self,**kw):
            data=json.loads(kw['contents'].rsplit('\nDATA_JSON:\n',1)[1])
            if 'requested_group' in data:
                self.calls.append(kw); patch=patch_reply(data)
                if not successful: patch[data['requested_group']]=[]
                return SimpleNamespace(text=json.dumps(patch),usage_metadata=None)
            return super().generate_content(**kw)
    ai=CoverageFake([review.model_dump_json(),trial_plan().model_dump_json(),trial_output().model_dump_json(),trial_verdict().model_dump_json()],integrity_reply=complete_audit)
    r=report_base('301-1','full'); pipeline(root,ARGS,'301-1',r,ai_client=ai,fetcher=Fetch())
    assert not any(x['stage'].startswith('repair_') for x in r['stage_progress'])
    row=r['quality_gate_results'][0]; assert row['audit_incomplete'] is not successful
    if successful:
        assert r['generated_articles']==1 and row['integrity_passed'] and row['prompt_trial_status'][0]['status']=='text_trial_passed'
        path=root/r['ready_output_paths'][0]; assert (path/'article.md').is_file() and (path/'article.html').is_file()
    else:
        assert r['generated_articles']==0 and r['status']=='DEFERRED' and not r['ready_output_paths']
        assert State(root).data['pending'][0]['reason']=='resume incomplete integrity review'
        # Runtime checks precede final integrity in v3.0.5; a passed text
        # trial cannot override a missing/invalid integrity verdict.
        assert any(x['stage'].startswith('prompt_trial_') for x in r['stage_progress'])
