"""Current-run repair regression. All sources and API responses are synthetic."""
from dataclasses import replace
import pytest
from src.depth import measure
from src.local_completion import LocalPatch, TextEdit, ProseEdit, ListEdit, StepReplacement, apply_patch, diagnostics, format_only
from src.schemas import SectionReplacement, Claim, WorkflowStep
from src.main import pipeline, report_base, summary
from src.completion import local_errors
from src.storage import State
from test_fresh_discovery_v310 import enable_fresh, observed
from test_recovery_v21 import ARGS
from test_ai import Fake
from test_depth_v27 import deep_article, audit_reply
from test_adaptive_v30 import step, plan as trial_plan, output as trial_output, verdict as trial_verdict


def patch(**kwargs):
    return LocalPatch(**{**{k:[] for k in ('metadata','lists','prose','sections','steps','additional_sections','additional_steps')},**kwargs})


@pytest.fixture
def production(root):
    return enable_fresh(root,editorial_depth_profile='deep',prompt_format_policy='adaptive',prompt_runtime_tests=True)[0]


@pytest.mark.parametrize('command',['npx example init','pipx install example-tool','uvx example-tool --help','winget install Example.Tool','curl -L https://example.com/install.sh','PS C:\\test> winget install Example.Tool','claude plugin install example'])
def test_install_recognizes_modern_cli(production,topic,deep_article,command):
    topic.product='owner/example'; deep_article.title='Hướng dẫn cài đặt công cụ'; deep_article.seo_title=deep_article.title
    deep_article.workflow_steps=[step().model_copy(update={'kind':'command','prompt':command})]
    assert 'Repository installation title lacks a concrete executable command' not in measure(deep_article,topic,production)['errors']


def test_explicit_install_without_command_still_blocks_but_deploy_workflow_not_install(production,topic,deep_article):
    topic.product='owner/example'; deep_article.workflow_steps=[]
    deep_article.title=deep_article.seo_title='Cách triển khai workflow nghiên cứu'
    assert 'Repository installation title lacks a concrete executable command' not in measure(deep_article,topic,production)['errors']
    deep_article.title='Hướng dẫn cài đặt công cụ'
    assert 'Repository installation title lacks a concrete executable command' in measure(deep_article,topic,production)['errors']
    deep_article.workflow_steps=[step().model_copy(update={'prompt':'npx example install'})]
    assert 'Repository installation title lacks a concrete executable command' in measure(deep_article,topic,production)['errors'], 'Prompt text is not executable command evidence'


def test_format_normalization_does_not_change_claims(production,topic,deep_article):
    deep_article.slug='SEO tiếng Việt'; deep_article.sections[0].heading='Hai dòng\n tiêu đề'; deep_article.category='wrong'
    before=deep_article.model_dump(); out=format_only(deep_article,topic)
    assert out.slug=='seo-tieng-viet' and out.sections[0].heading=='Hai dòng tiêu đề' and out.category==topic.category
    assert out.introduction_claims==deep_article.introduction_claims and out.sections[0].claims==deep_article.sections[0].claims
    assert deep_article.model_dump()==before


def test_partial_same_family_repairs_are_retained(production,topic,deep_article,evidence,second_evidence,brief):
    ev=[evidence,second_evidence]; a=deep_article.model_copy(deep=True)
    a.sections[0].markdown+='\n\n[TODO]';a.sections[1].markdown+='\n\n[TODO]'
    p=patch(sections=[SectionReplacement(index=1,section=deep_article.sections[0])])
    fixed,targets,_=apply_patch(a,p,topic,ev,[],production,brief)
    assert targets==['section_1']
    assert fixed.sections[1]==a.sections[1] and fixed.sections[0]==deep_article.sections[0]
    assert 'Unresolved placeholder' in local_errors(fixed,topic,ev,[],production,brief)
    assert diagnostics(fixed,topic,ev,[],production,brief)['counts']['Unresolved placeholder']==1


def test_valid_sibling_survives_unsafe_edit(production,topic,deep_article,evidence,second_evidence,brief):
    ev=[evidence,second_evidence]; a=deep_article.model_copy(deep=True)
    a.sections[0].markdown+='\n\n[TODO]'
    bad=deep_article.sections[1].model_copy(deep=True)
    bad.claims=[Claim(claim='Unsupported synthetic assertion',source_id='unknown',excerpt='Invented evidence excerpt')]
    fixed,targets,_=apply_patch(a,patch(sections=[SectionReplacement(index=1,section=deep_article.sections[0]),SectionReplacement(index=2,section=bad)]),topic,ev,[],production,brief)
    assert targets==['section_1'] and fixed.sections[1]==a.sections[1]
    assert not local_errors(fixed,topic,ev,[],production,brief)


def test_gratuitous_change_dropped_when_fix_only_needs_metadata(production,topic,deep_article,evidence,second_evidence,brief):
    ev=[evidence,second_evidence]; a=deep_article.model_copy(deep=True); a.description=a.title
    p=patch(metadata=[TextEdit(field='description',value=deep_article.description),TextEdit(field='summary',value='Different unrelated summary')])
    fixed,targets,_=apply_patch(a,p,topic,ev,[],production,brief)
    assert targets==['description'] and fixed.summary==a.summary


def test_patch_cannot_relabel_real_prompt_or_remove_required_depth(production,topic,deep_article,evidence,second_evidence,brief):
    ev=[evidence,second_evidence];a=deep_article.model_copy(deep=True);a.workflow_steps=[step()];a.slug='INVALID SLUG'
    replacement=step().model_copy(update={'kind':'action'})
    fixed,targets,reason=apply_patch(a,patch(steps=[StepReplacement(index=1,step=replacement)],metadata=[TextEdit(field='slug',value='valid-slug')]),topic,ev,[],production,brief)
    assert fixed==a and not targets and 'relabelled' in reason
    bad=a.sections[0].model_copy(update={'markdown':'Rút gọn.'})
    fixed,targets,_=apply_patch(a,patch(sections=[SectionReplacement(index=1,section=bad)]),topic,ev,[],production,brief)
    assert fixed==a and not targets


def test_preflight_zero_deficit_two_repairs_then_fresh_output(root,production,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    ev=[observed(evidence),observed(second_evidence)]
    monkeypatch.setattr('src.main.collect',lambda *a,**k:ev)
    monkeypatch.setattr('src.main.sitemap_links',lambda *a:[])
    a=deep_article.model_copy(deep=True); a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    a.slug='Ví dụ mới'; a.sections[0].markdown+='\n\n[TODO]'; a.sections[1].markdown+='\n\n[TODO]'
    r1=patch(sections=[SectionReplacement(index=1,section=deep_article.sections[0])])
    r2=patch(sections=[SectionReplacement(index=2,section=deep_article.sections[1])])
    fake=Fake([brief.model_dump_json(),a.model_dump_json(),r1.model_dump_json(),r2.model_dump_json(),review.model_dump_json(),trial_plan().model_dump_json(),trial_output().model_dump_json(),trial_verdict().model_dump_json()],integrity_reply=audit_reply)
    r=report_base('fresh-preflight-311','full')
    pipeline(root,ARGS,'fresh-preflight-311',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1,r['quality_gate_results']
    assert not r['resumed_checkpoints'] and not State(root).data['pending']
    stages=[x['stage'] for x in r['stage_progress']]
    assert stages.index('local_blocker_patch_2')<stages.index('final_review')
    assert not any(x=='local_blocker_repair' for x in stages)
    assert r['prompt_trial_results'][0]['status']=='text_trial_passed' and r['integrity_reviews'][0]['passed']
    dest=root/r['ready_output_paths'][0]
    assert (dest/'article.md').is_file() and (dest/'article.html').is_file() and '[TODO]' not in (dest/'article.md').read_text()


def test_summary_reports_preflight_errors_without_command_injection():
    r=report_base('test','full');r['status']='QUALITY_REJECTED'
    r['quality_gate_results']=[{'topic':'Example <tag>\n::error::fake','score':None,'status':'rejected','errors':['Invalid SEO slug','Unresolved placeholder']}]
    text=summary(r)
    assert 'Not reviewed' in text and 'Local preflight (AI review not called)' in text
    assert 'Invalid SEO slug' in text and 'Unresolved placeholder' in text and '\n::error::' not in text
