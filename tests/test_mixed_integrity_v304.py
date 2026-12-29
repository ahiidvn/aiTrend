"""Regression of report 52536139728-1; mock semantic verdicts, real local gates."""
import json
from types import SimpleNamespace
import pytest
import yaml
from src.schemas import IntegrityReview
from src.audit_completion import ArgumentPatch, CoveragePatch, ARGUMENTS, audit_errors, coverage_only
from src.integrity import article_manifest
from src.main import report_base, pipeline, checkpoint
from src.selection import make_topic
from src.storage import State
from test_integrity_recovery_v301 import AuditAI, case, run
from test_precision_v303 import anchor_reply
from test_depth_v27 import audit_reply, deep_article, analyzed_topic
from test_adaptive_v30 import step, plan as trial_plan, output as trial_output, verdict as trial_verdict
from test_ai import Fake
from test_recovery_v21 import configure, ARGS

RATIONALE='Nhận xét mô phỏng có đủ độ dài, chọn đúng đoạn thuộc bản nháp để kiểm thử hợp đồng truy vết.'


def mixed_audit(data, kind='cursor'):
    a=audit_reply(data)
    if kind=='cursor':
        # Actual shape: no depth/answer arrays, two invalid argument anchors.
        a['depth_checks']=[]; a['answer_checks']=[]
        a['counterargument']['block_id']='limitations'
        a['original_contribution']['excerpt']='This is an English source paraphrase absent from the Vietnamese article.'
    elif kind in ('caveman','openai'):
        keys=('section_3','conclusion','section_5' if kind=='caveman' else 'section_6')
        for row in a['depth_checks']:
            if row['block_id'] in keys: row['excerpt']='An unrelated quotation which cannot be traced to this manuscript block.'
        a['answer_checks'][1 if kind=='caveman' else 0]['excerpt']='The external source was quoted instead of the actual reader facing text.'
        a['original_contribution' if kind=='caveman' else 'thesis']['excerpt']='The editorial argument was paraphrased and does not occur in the original manuscript.'
    return a


def argument_reply(data):
    used={(v['block_id'],v['excerpt']) for v in data['other_arguments'].values()}
    synthesis={x['block_id'] for x in data['block_assessments'] if x['source_use']=='original_synthesis' and x['verdict']=='pass'}
    rows=[]
    for k in data['requested_arguments']:
        # This provider simulation chooses real catalog passages. It does NOT
        # establish the semantic truth of a manuscript or a source.
        row=next(x for x in data['article_anchors'] if x['block_id'].startswith('section_') and (x['block_id'],x['excerpt']) not in used and (k!='original_contribution' or x['block_id'] in synthesis))
        used.add((row['block_id'],row['excerpt']))
        rows.append({'argument_id':k,'verdict':'grounded','block_id':row['block_id'],'anchor_id':row['anchor_id'],'rationale':RATIONALE,'correction':''})
    return {'assessments':rows,'issues':[]}


class MixedAI(AuditAI):
    def __init__(self,run_id,kind='cursor',arg=argument_reply,**kw):
        super().__init__(run_id,patch=anchor_reply,base=lambda d:mixed_audit(d,kind),**kw);self.arg=arg
    def ask(self,p,data,schema,**kw):
        if schema is ArgumentPatch:
            self.calls.append((schema.__name__,data));return schema.model_validate(self.arg(data))
        return super().ask(p,data,schema,**kw)


@pytest.mark.parametrize('kind',['cursor','caveman','openai'])
def test_mixed_records_recovered_without_manuscript_edit(case,kind):
    a=case[3]; before=article_manifest(a)['article_digest']; ai=MixedAI('mixed-'+kind,kind)
    result,errors=run(case,ai)
    assert not errors and result['passed'] and not result['audit_incomplete']
    assert result['coverage']['remaining_count']==0 and article_manifest(a)['article_digest']==before
    assert any(n=='ArgumentPatch' for n,_ in ai.calls) and any(n=='CoveragePatch' for n,_ in ai.calls)
    assert len([n for n,_ in ai.calls if n=='IntegrityReview'])==1
    assert not any(x['stage'].startswith('repair_') for x in ai.report['integrity_coverage_repairs'])


@pytest.mark.parametrize('kind',['missing','foreign','wrong_block','duplicate','unknown_argument','reuse','short_rationale'])
def test_missing_or_invalid_argument_does_not_pass(case,kind):
    def patch(data):
        p=argument_reply(data); row=p['assessments'][0]
        if kind=='missing': row.update(verdict='missing',correction='Bổ sung phản đề cụ thể và giải thích giới hạn thực tế.')
        elif kind=='foreign': row['anchor_id']='section_2#p999999'
        elif kind=='wrong_block': row['block_id']='limitations'
        elif kind=='duplicate': p['assessments']=[row,row]
        elif kind=='unknown_argument': row['argument_id']='thesis'
        elif kind=='reuse':
            valid=data['other_arguments']['thesis']; option=next((x for x in data['article_anchors'] if x['block_id']==valid['block_id'] and x['excerpt']==valid['excerpt']),None)
            # Existing valid anchors may not share the catalog window length.
            # If absent, inventing an ID must still be rejected.
            row['anchor_id']=option['anchor_id'] if option else 'section_1#p999999';row['block_id']=valid['block_id']
        else: row['rationale']='OK'
        return p
    ai=MixedAI('bad-argument-'+kind,arg=patch); result,errors=run(case,ai)
    assert errors and not result['passed']
    if kind=='missing': assert not result['audit_incomplete'] and any('Integrity issue requires correction' in e for e in errors)
    else: assert result['audit_incomplete'] and coverage_only(errors)


def test_initial_passage_ids_resolved_without_extra_calls(case):
    def initial(data):
        a=audit_reply(data);anchors=data['article_anchors']
        for row in a['depth_checks']+a['answer_checks']:
            row['excerpt']=next(x['anchor_id'] for x in anchors if x['block_id']==row['block_id'])
        used=set()
        for k in ARGUMENTS:
            row=a[k];option=next(x for x in anchors if x['block_id']==row['block_id'] and x['anchor_id'] not in used)
            used.add(option['anchor_id']);row['excerpt']=option['anchor_id']
        return a
    ai=AuditAI('initial-ids',base=initial);result,errors=run(case,ai)
    assert not errors and result['passed'] and len(ai.calls)==1
    assert all('#p' not in result[k]['excerpt'] for k in ARGUMENTS)


def test_mixed_recovery_can_resume_after_api_interruption(case):
    from src.ai import ProviderUnavailable
    ai=MixedAI('52536139728-1',interrupt=1)
    with pytest.raises(ProviderUnavailable): run(case,ai)
    ai2=MixedAI('52536139729-1');result,errors=run(case,ai2)
    assert not errors and result['passed']
    assert ai2.report['integrity_recovery_resumed']
    assert all(n not in ('ArgumentPatch','IntegrityReview') for n,_ in ai2.calls)
    # A completed snapshot also reuses no AI call if exact context is unchanged.
    ai3=MixedAI('52536139730-1');result,errors=run(case,ai3)
    assert not errors and result['passed'] and not ai3.calls


def test_full_pipeline_mixed_defects_export(root,config,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    settings=root/'config/settings.yaml'; d=yaml.safe_load(settings.read_text()); d.update(editorial_depth_profile='deep',prompt_format_policy='adaptive',prompt_runtime_tests=True,fresh_discovery=True,completion_candidate_attempts=1); settings.write_text(yaml.safe_dump(d))
    ev=[evidence,second_evidence]; configure(monkeypatch,ev)
    class Fetch:
        def get(self,url): return url,b'<rss><channel></channel></rss>',{}
    t=make_topic(evidence,ARGS,config[2]);t.evidence_ids=[e.id for e in ev]
    a=deep_article.model_copy(deep=True);a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    r0=report_base('303-1','full');checkpoint(root,'303-1',t,ev,'research_brief',brief,r0);checkpoint(root,'303-1',t,ev,'revision',a,r0)
    class MixedFake(Fake):
        def generate_content(self,**kw):
            data=json.loads(kw['contents'].rsplit('\nDATA_JSON:\n',1)[1])
            if 'requested_arguments' in data or 'requested_group' in data:
                self.calls.append(kw);patch=argument_reply(data) if 'requested_arguments' in data else anchor_reply(data)
                return SimpleNamespace(text=json.dumps(patch),usage_metadata=None)
            return super().generate_content(**kw)
    ai=MixedFake([review.model_dump_json(),trial_plan().model_dump_json(),trial_output().model_dump_json(),trial_verdict().model_dump_json()],integrity_reply=mixed_audit)
    r=report_base('304-1','full');pipeline(root,ARGS,'304-1',r,ai_client=ai,fetcher=Fetch())
    assert r['generated_articles']==1 and r['quality_gate_results'][0]['integrity_passed']
    assert r['quality_gate_results'][0]['integrity_coverage']['remaining_count']==0
    assert not any(x['stage'].startswith(('repair_','draft','revision')) for x in r['stage_progress'])
    p=root/r['ready_output_paths'][0];assert all((p/f).is_file() for f in ('article.md','article.html','prompt-test-report.json','quality-report.json'))
    assert State(root).data['history'] and not State(root).data['pending']
