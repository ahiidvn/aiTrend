"""Regression cases for v2.7's real workflow-only repair failure."""
import json
import pytest
import yaml
from src.ai import Gemini, ProviderUnavailable
from src.completion import repair_workflow_step, narrative_targets, workflow_targets, recover_revision
from src.depth import measure
from src.main import pipeline, report_base, checkpoint, prompt, bounded_data
from src.schemas import WorkflowStep
from src.workflow_format import StructuredStep, PromptFields
from src.selection import make_topic
from src.storage import State
from test_ai import Fake
from test_recovery_v21 import ARGS,configure
from test_depth_v27 import deep,analyzed_topic,deep_article,audit_reply


def action(i):
    return WorkflowStep(kind='action',title=f'Thao tác kiểm tra {i}',
        input=f'Bản ghi nghiên cứu có mã nguồn tham chiếu và câu hỏi cụ thể cần kiểm tra ở bước {i}.',
        prompt=f'Đọc bản ghi thứ {i}, đánh dấu câu hỏi chưa có bằng chứng và lưu nhận xét.',
        expected_output='Một bản ghi nhận xét riêng, nêu rõ dữ kiện đã đối chiếu và câu hỏi còn chưa được giải quyết.',
        validation='So sánh từng nhận xét với tài liệu gốc được phép sử dụng; nếu còn thiếu bằng chứng, ghi rõ khoảng trống thay vì tự suy đoán.',
        handoff='Chuyển bản ghi nhận xét có mã tham chiếu sang người kiểm tra tiếp theo.')


def structured_action(i):
    d=action(i).model_dump(); instruction=d.pop('prompt')
    return StructuredStep(**d,instruction=instruction,prompt_fields=PromptFields(context='',input_spec='',task='',constraints='',output_spec='',quality_check=''))


def short_steps():
    return [WorkflowStep(kind='ai_prompt',title=f'Kiểm tra {i}',input='Dữ liệu',prompt='Hãy đọc và kiểm tra.',expected_output='Kết quả',validation='Đối chiếu',handoff='Bước sau') for i in range(1,4)]


def test_workflow_only_patch_preserves_prose(root,deep,analyzed_topic,deep_article,brief,evidence,second_evidence):
    a=deep_article.model_copy(deep=True); a.workflow_steps=short_steps(); ev=[evidence,second_evidence]
    m=measure(a,analyzed_topic,deep)
    assert narrative_targets(m)==([],0) and workflow_targets(a,m)==[1,2,3]
    class AI:
        run_id='28-1'; report=report_base(run_id,'full'); stage=''
        def ask(self,p,data,schema,**kw):
            assert schema is StructuredStep and kw['max_output']==4000
            assert 'article_to_repair' not in data and 'target_sections' not in data
            return structured_action(data['target_step_index'])
    ai=AI()
    for i in (1,2,3):
        a,used=repair_workflow_step(root,deep,analyzed_topic,a,ev,brief,ai,[],'resumed',i,prompt,bounded_data,checkpoint)
        assert used==1 and ai.report['workflow_completion_attempts'][-1]['accepted']
        assert a.sections==deep_article.sections
    assert not measure(a,analyzed_topic,deep)['errors']
    saved=json.loads((root/next(p for p in ai.report['checkpoint_paths'] if p.endswith('/best_revision.json'))).read_text())
    assert saved['data']['workflow_steps'][2]['kind']=='action'


def test_genuine_prompt_cannot_be_relabelled(root,deep,topic,deep_article,brief,evidence,second_evidence):
    topic.content_type='Prompt Workflow'; a=deep_article.model_copy(deep=True); a.workflow_steps=short_steps()
    class AI:
        run_id='28-prompt'; report=report_base(run_id,'full'); stage=''
        def ask(self,p,data,schema,**kw):
            assert data['must_be_ai_prompt']
            return structured_action(1)
    ai=AI(); result,used=repair_workflow_step(root,deep,topic,a,[evidence,second_evidence],brief,ai,[],'resumed',1,prompt,bounded_data,checkpoint)
    assert used==1 and result==a and not ai.report['workflow_completion_attempts'][0]['patch_valid']


def test_best_checkpoint_not_latest_weaker_rewrite(root,deep,analyzed_topic,deep_article,brief,evidence,second_evidence):
    ev=[evidence,second_evidence]; a=deep_article.model_copy(deep=True); a.workflow_steps=[action(i) for i in range(1,4)]
    for run,stage,candidate in [('100-1','best_revision',a),('101-1','repair_1',a.model_copy(update={'workflow_steps':short_steps()}))]:
        r=report_base(run,'full'); checkpoint(root,run,analyzed_topic,ev,'research_brief',brief,r); checkpoint(root,run,analyzed_topic,ev,stage,candidate,r)
    got=recover_revision(root,analyzed_topic,ev,deep,'102-1',{})
    assert got and got[1]==a and got[2].endswith('/best_revision.json')


def test_interrupted_step_resume_and_export(root,config,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    path=root/'config/settings.yaml'; settings=yaml.safe_load(path.read_text()); settings.pop('editorial_depth_profile'); path.write_text(yaml.safe_dump(settings))
    ev=[evidence,second_evidence]; configure(monkeypatch,ev)
    t=make_topic(evidence,ARGS,config[2]); t.evidence_ids=[e.id for e in ev]
    a=deep_article.model_copy(deep=True); a.workflow_steps=short_steps()
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    r0=report_base('200-1','full'); checkpoint(root,'200-1',t,ev,'research_brief',brief,r0); checkpoint(root,'200-1',t,ev,'revision',a,r0)
    ask=Gemini.ask
    def interrupt(self,*args,**kwargs):
        if self.stage=='deepen_step_resumed_2_1': raise ProviderUnavailable('Simulated 503 on second step')
        return ask(self,*args,**kwargs)
    monkeypatch.setattr(Gemini,'ask',interrupt)
    r=report_base('201-1','full')
    with pytest.raises(ProviderUnavailable): pipeline(root,ARGS,'201-1',r,ai_client=Fake([structured_action(1).model_dump_json()]),fetcher=object())
    assert r['workflow_completion_attempts'][0]['accepted'] and r['generated_articles']==0
    assert State(root).data['pending']
    monkeypatch.setattr(Gemini,'ask',ask)
    r2=report_base('202-1','full'); fake=Fake([structured_action(2).model_dump_json(),structured_action(3).model_dump_json(),review.model_dump_json()],integrity_reply=audit_reply)
    pipeline(root,ARGS,'202-1',r2,ai_client=fake,fetcher=object())
    assert [x['index'] for x in r2['workflow_completion_attempts']]==[2,3],r2['stage_progress']
    assert r2['generated_articles']==1,r2['quality_gate_results']
    dest=root/r2['ready_output_paths'][0]
    assert (dest/'article.md').is_file() and (dest/'article.html').is_file()
    assert json.loads((dest/'quality-report.json').read_text())['review']['integrity_audit']['passed']
    assert len(State(root).data['history'])==1
