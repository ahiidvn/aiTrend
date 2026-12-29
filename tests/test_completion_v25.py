"""Regression tests for the v2.4 completion failures. Provider responses are mocked."""
import json
from dataclasses import replace
from src.completion import writing_contract, deficit, expand_if_needed, recover_revision
from src.editorial import validate_article
from src.main import pipeline, report_base, checkpoint, prompt, bounded_data
from src.schemas import Expansion, WorkflowStep
from src.selection import make_topic
from src.storage import State
from src.intelligence import topic_key
from test_ai import Fake
from test_recovery_v21 import ARGS, configure


def practical_steps(kind='command'):
    return [WorkflowStep(kind=kind,title=title,input='Môi trường thử nghiệm và dữ liệu mẫu đã được người dùng chuẩn bị.',prompt=command,
             expected_output='Kết quả thao tác hiển thị đúng cấu trúc mong muốn.',validation='Đối chiếu kết quả với tài liệu chính thức trước khi chuyển bước.',handoff='Chuyển kết quả đã kiểm tra sang giai đoạn kế tiếp.')
             for title,command in [('Chuẩn bị','npm install'),('Thiết lập','npm run setup'),('Kiểm tra','npm run dev')]]


def test_short_command_valid_for_practical_but_not_prompt_guide(config,topic,long_article,evidence,second_evidence):
    t=topic; t.category=long_article.category='prompts'; t.content_type='Practical Workflow'
    long_article.workflow_steps=practical_steps()
    ev=[evidence,second_evidence]; s=config[0]
    assert not validate_article(long_article,t,ev,[],s=s)[0]
    assert deficit(writing_contract(long_article,t,s))==0
    t.content_type='Prompt Workflow'
    assert 'AI prompt guide requires at least three AI prompt steps' in validate_article(long_article,t,ev,[],s=s)[0]
    long_article.workflow_steps=practical_steps('ai_prompt')
    assert 'Prompt step too short to be actionable' in validate_article(long_article,t,ev,[],s=s)[0]


def test_repository_topic_classified_as_practical(config,evidence):
    repo=replace(evidence,url='https://github.com/example/tool',publisher='github:example',category='prompts',title='GitHub - example/tool: AI prompt collection')
    t=make_topic(repo,ARGS,config[2]); assert t.content_type=='Practical Workflow'
    guide=replace(evidence,url='https://example.com/prompt-chaining',category='prompts',title='Prompt Chaining techniques')
    assert make_topic(guide,ARGS,config[2]).content_type=='Prompt Workflow'


def test_short_draft_expansion_then_normal_gate_exports(root,config,evidence,second_evidence,brief,long_article,review,monkeypatch):
    ev=[evidence,second_evidence]; configure(monkeypatch,ev)
    short=long_article.model_copy(deep=True); short.sections=short.sections[:2]
    patch=Expansion(sections=long_article.sections[2:],workflow_steps=[])
    r=report_base('v25-completion','full')
    fake=Fake([brief.model_dump_json(),short.model_dump_json(),patch.model_dump_json(),review.model_dump_json(),long_article.model_dump_json(),review.model_dump_json()])
    pipeline(root,ARGS,'v25-completion',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1 and r['api_requests']==8,r
    assert r['completion_attempts'][0]['accepted']
    before,after=(r['completion_attempts'][0][key] for key in ('before','after'))
    assert before['actual_total_words']<config[0].min_article_words<=after['actual_total_words']
    assert deficit(after)==0
    dest=root/r['ready_output_paths'][0]
    assert (dest/'article.md').is_file() and (dest/'article.html').is_file()
    assert json.loads((dest/'quality-report.json').read_text())['review']['gate_passed']


def test_reject_duplicate_expansion_and_keep_original(root,config,topic,evidence,second_evidence,brief,long_article):
    short=long_article.model_copy(deep=True); short.sections=short.sections[:2]
    class AI:
        run_id='duplicate-1'; report=report_base(run_id,'full'); stage='draft'
        def ask(self,*a,**kw): return Expansion(sections=[short.sections[0]],workflow_steps=[])
    ai=AI(); original=short.model_dump()
    repaired,used=expand_if_needed(root,config[0],topic,short,[evidence,second_evidence],brief,ai,[],'draft',prompt,bounded_data,checkpoint)
    assert used==1 and repaired.model_dump()==original and not ai.report['completion_attempts'][0]['accepted']


def test_revision_shrinks_then_expand_before_final_review(root,config,evidence,second_evidence,brief,long_article,review,monkeypatch):
    configure(monkeypatch,[evidence,second_evidence]); short=long_article.model_copy(deep=True); short.sections=short.sections[:2]
    patch=Expansion(sections=long_article.sections[2:],workflow_steps=[])
    fake=Fake([brief.model_dump_json(),long_article.model_dump_json(),review.model_dump_json(),short.model_dump_json(),patch.model_dump_json(),review.model_dump_json()])
    r=report_base('v25-shrink','full'); pipeline(root,ARGS,'v25-shrink',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1 and r['api_requests']==8
    assert r['completion_attempts'][0]['stage']=='expand_revision'
    assert r['completion_attempts'][0]['accepted']


def test_resume_verified_revision_with_fresh_integrity_reviews(root,config,evidence,second_evidence,brief,long_article,review,monkeypatch):
    ev=[evidence,second_evidence]; configure(monkeypatch,ev)
    t=make_topic(evidence,ARGS,config[2]); t.evidence_ids=[e.id for e in ev]
    r0=report_base('100-1','full'); checkpoint(root,'100-1',t,ev,'research_brief',brief,r0); checkpoint(root,'100-1',t,ev,'revision',long_article,r0)
    # Old checkpoints need not carry the current editorial version; they must
    # pass fresh local evidence validation and a new final review.
    r=report_base('101-1','full'); fake=Fake([review.model_dump_json()]); pipeline(root,ARGS,'101-1',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1 and r['api_requests']==3,r
    assert r['resumed_checkpoints'][0]['path'].endswith('/revision.json')
    assert r['stage_progress'][0]['stage']=='prewrite_integrity'
    assert State(root).quota()['requests']==3


def test_resume_rejects_changed_source_without_grounded_claims(root,config,evidence,second_evidence,brief,long_article):
    ev=[evidence,second_evidence]; t=make_topic(evidence,ARGS,config[2]); t.evidence_ids=[e.id for e in ev]
    r=report_base('100-1','full'); checkpoint(root,'100-1',t,ev,'research_brief',brief,r); checkpoint(root,'100-1',t,ev,'revision',long_article,r)
    changed=[replace(evidence,text='Different updated text without original quotes. '*80),second_evidence]
    assert recover_revision(root,t,changed,config[0],'101-1',{}) is None


def test_resume_same_anchor_legacy_topic_id(root,config,evidence,second_evidence,brief,long_article):
    ev=[evidence,second_evidence]; t=make_topic(evidence,ARGS,config[2]); t.evidence_ids=[e.id for e in ev]
    old=t.model_copy(deep=True); old.product='legacy product identity'; assert topic_key(old)!=topic_key(t)
    r=report_base('100-1','full'); checkpoint(root,'100-1',old,ev,'research_brief',brief,r); checkpoint(root,'100-1',old,ev,'repair_1',long_article,r)
    recovered=recover_revision(root,t,ev,config[0],'101-1',{})
    assert recovered and recovered[1].title==long_article.title
    unrelated=t.model_copy(deep=True); unrelated.event='A different event'
    assert recover_revision(root,unrelated,ev,config[0],'101-1',{}) is None
