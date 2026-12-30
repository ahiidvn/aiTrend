"""Regression cases derived from the DiodeBug article incident.
Fixtures model documentation and provider decisions, not runtime product tests.
"""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace
import json
import pytest
from bs4 import BeautifulSoup
from src.schemas import WorkflowStep, ReleaseReview
from src.technical_qa import technical_checks, workflow_kind, normalize_kind, bash_parse, source_commands, product_names
from src.release_qa import errors as qa_errors
from src.local_completion import LocalPatch,StepReplacement,apply_patch
from src.publication import publication_checks
from src.project_docs import linked_docs,supplement,same_repo_doc
from src.source_context import build_evidence_context
from src.trends import editorial_discovery_class
from src.main import report_base,checkpoint,evaluate,pipeline
from src.editorial import export
from src.storage import now,digest
from test_system_audit_v320 import production
from test_depth_v27 import deep_article,audit_reply
from test_adaptive_v30 import step
from test_ai import Fake
from test_fresh_discovery_v310 import observed
from test_recovery_v21 import ARGS

# Only concrete CLI syntax and a short paraphrased restriction; test snapshot.
INSPECT='diodebug inspect examples/minimal-inverter.json'
GEMINI='diodebug review examples/minimal-inverter.json --backend gemini --output gemini-report'
CODEX='diodebug review examples/minimal-inverter.json --backend codex --output codex-report --datasheet path/to/datasheet.pdf'
BAD='diodebug review <path_to_netlist> --backend gemini --datasheet <path_to_pdf> --output report'
DOCS='\n\n'+'\n'.join(('git clone https://github.com/giulioea/DiodeBug-core.git','cd DiodeBug-core','uv tool install .','diodebug --version',INSPECT,GEMINI,CODEX))+'\n\nPDF attachments via --datasheet are restricted to Codex and Antigravity review modes. API modes send circuit context to the provider; normal exit cleans temporary local files.\n'

def fixture_step(text=BAD,kind='ai_prompt'):
    return WorkflowStep(kind=kind,title='Soát xét mạch',input='Netlist ví dụ, đã xác thực backend',prompt=text,expected_output='Báo cáo Markdown',validation='Đối chiếu từng phát hiện với dữ liệu gốc, dừng khi lỗi',handoff='Kiểm tra thủ công các cảnh báo và bỏ sót')

def fixture_ev(evidence):
    return replace(evidence,url='https://github.com/giulioea/DiodeBug-core',text=evidence.text+DOCS,publisher='github:giulioea')


def test_actual_incident_detected_even_when_ai_prompt(deep_article,evidence):
    a=deep_article.model_copy(deep=True); a.workflow_steps=[fixture_step()]; ev=[fixture_ev(evidence)]
    r=technical_checks(a,ev)
    assert any('kind mismatch' in e for e in r['errors'])
    assert any('Unresolved CLI placeholder' in e for e in r['errors'])
    assert any('Product CLI command not found' in e for e in r['errors'])
    assert not r['command_evidence'][0]['source_ids']
    b=normalize_kind(a,ev); assert b.workflow_steps[0].kind=='command' and b.workflow_steps[0].prompt==BAD
    assert a.workflow_steps[0].kind=='ai_prompt' and technical_checks(b,ev)['errors']


@pytest.mark.parametrize('invocation',[GEMINI+' --datasheet path/to/datasheet.pdf',CODEX.replace('--backend codex','--backend gemini'),GEMINI+' --unknown',GEMINI.replace('--output gemini-report','--output wrong-report')])
def test_complete_invocation_not_union_or_prefix(invocation,deep_article,evidence):
    a=deep_article.model_copy(deep=True); a.workflow_steps=[fixture_step(invocation,'command')]
    assert any('not found' in x for x in technical_checks(a,[fixture_ev(evidence)])['errors'])


@pytest.mark.parametrize('cmd',[GEMINI,CODEX,INSPECT,'uv tool install .'])
def test_documented_commands_not_executed(cmd,deep_article,evidence):
    a=deep_article.model_copy(deep=True); a.workflow_steps=[fixture_step(cmd,'command')]
    r=technical_checks(a,[fixture_ev(evidence)])
    assert not r['errors'],r
    assert all(x['scope']=='bash parse only' for x in r['syntax_checks'])
    assert r['command_evidence'][0]['source_ids']==[evidence.id]


def test_shell_placeholder_and_chain(deep_article,evidence):
    a=deep_article.model_copy(deep=True); a.workflow_steps=[]
    a.sections[0].markdown+='\n\n```bash\ndiodebug inspect <path_to_netlist>\n```\n\n```bash\nnode -v && '+GEMINI+' --datasheet path/to/datasheet.pdf\n```'
    r=technical_checks(a,[fixture_ev(evidence)])
    assert any('Invalid shell syntax' in x for x in r['errors'])
    assert any('Unresolved CLI placeholder' in x for x in r['errors'])
    assert any('not found' in x and '--datasheet' in x for x in r['errors'])
    assert bash_parse('echo "safe"\n')=='parsed'


def test_natural_prompt_preserved_and_code_not_prompt(deep_article,evidence):
    a=deep_article.model_copy(deep=True); ev=[fixture_ev(evidence)]
    real=step().model_copy(update={'prompt':'Phân tích nhật ký thật do người dùng cung cấp và giải thích nguyên nhân lỗi; không thực thi lệnh.'})
    a.workflow_steps=[real,fixture_step('```python\nprint(1)\n```')]
    assert workflow_kind(real,ev)=='ai_prompt'
    assert workflow_kind(a.workflow_steps[1],ev)=='code'
    assert any('Code snippet' in x for x in technical_checks(a,ev)['errors'])
    assert normalize_kind(a,ev).workflow_steps[0]==real


def test_correct_patch_replaces_misclassified_command(production,topic,deep_article,brief,evidence,second_evidence):
    a=deep_article.model_copy(deep=True); a.workflow_steps=[fixture_step()]
    # The patch is not allowed to erase the manuscript or to bless the wrong CLI.
    ev=[replace(evidence,text=evidence.text+DOCS),second_evidence]
    p=LocalPatch(metadata=[],lists=[],prose=[],sections=[],steps=[StepReplacement(index=1,step=fixture_step(GEMINI,'command'))],additional_sections=[],additional_steps=[])
    b,accepted,why=apply_patch(a,p,topic,ev,[],production,brief)
    assert accepted==['workflow_1'],(why,technical_checks(a,ev),technical_checks(b,ev))
    assert b.sections==a.sections and not technical_checks(b,ev)['errors']


def test_no_text_trial_for_cli(root,production,topic,deep_article,evidence):
    from src.prompt_trials import test_article_prompts
    a=deep_article.model_copy(deep=True); a.workflow_steps=[fixture_step()]
    class NoAI:
        run_id='no-cli-trial'; report=report_base('no-cli-trial','full'); stage='trial'
        def ask(self,*args,**kwargs): pytest.fail('CLI must not enter prompt trial')
    rows,errs=test_article_prompts(root,production,topic,a,[fixture_ev(evidence)],NoAI(),checkpoint)
    assert errs and rows[0]['status']=='failed'


def test_non_compensatory_release_qa_blocks_100_score(root,production,topic,deep_article,brief,evidence,second_evidence,review,config):
    a=deep_article.model_copy(deep=True); review.publication_qa.data_and_cost.verdict='revise'; review.publication_qa.data_and_cost.block_id='section_1'; review.publication_qa.data_and_cost.reason='The scope of provider retention is not established.'
    class Judge:
        report={}
        def ask(self,p,data,schema,**kw):
            assert schema is ReleaseReview and 'release_qa_contract' in data['content_audit']
            return review
    result,errs,_,_=evaluate(root,production,topic,a,[evidence,second_evidence],brief,Judge(),[],config[3],'final_review')
    assert result['quality_score']==100 and not result['gate_passed']
    assert 'Publication QA requires revision: data_and_cost at section_1' in errs
    assert qa_errors(review,a)
    from src.semantic_completion import reviewed_targets
    assert 'section_1' in reviewed_targets(result,a)
    with pytest.raises(ValueError,match='non-compensatory publication QA'):
        export(root,production,topic,a,[evidence,second_evidence],95,result,[],[],1800,[],brief=brief)


def test_required_qa_record_cannot_be_missing_or_fake_id(review,deep_article):
    raw=review.model_dump(); raw.pop('publication_qa')
    with pytest.raises(ValueError): ReleaseReview.model_validate(raw)
    review.publication_qa.technical_accuracy.block_id='section_999'
    assert 'Publication QA record invalid: technical_accuracy' in qa_errors(review,deep_article)


def test_constraint_context_and_doc_links_same_publisher(topic,evidence,production):
    e=fixture_ev(evidence); good=e.url+'/blob/main/docs/cli.md'; bad='https://github.com/other/project/blob/main/docs/cli.md'
    body=f'<article><a href="{good}">CLI</a><a href="{bad}">Other</a><a href="{e.url}/blob/main/docs/%2e%2e/hidden.md">Bad</a></article>'.encode()
    links=linked_docs(body,e.url); assert links==[good]
    e=replace(e,technical_links=links); topic.evidence_ids=[e.id]
    class Fetch:
        def get(self,url):
            assert url==good
            return good,('<html><article><h1>CLI restrictions</h1><p>'+('Relevant distinct example with documented configuration constraints and user-controlled backend settings. '*25)+' Additional conditions include Linux, credentials, output path, mode compatibility, and report verification with known expected values before any changes.</p></article></html>').encode(),{}
    report={}; ev=supplement(topic,[e],Fetch(),production,report)
    assert len(ev)==2 and ev[0].publisher==ev[1].publisher and ev[1].signal==0
    assert ev[1].id in topic.evidence_ids and report['project_document_checks'][0]['status']=='fetched'
    context=build_evidence_context([e],1000,{'topic':topic.model_dump()})[0]
    assert GEMINI in context['documented_cli_examples'] and any('restricted' in x for x in context['constraint_passages'])


def test_new_tool_not_hot(production,evidence):
    e=replace(evidence,signal=2,published=now().isoformat(),signal_type='github_repository_stars',signal_details={'fresh_observation':True,'star_change':1,'observation_hours':2})
    assert editorial_discovery_class(e,production)[0]=='new_discovery'
    assert editorial_discovery_class(replace(e,signal=100000,signal_details={**e.signal_details,'star_change':150}),production)[0]=='hot_trend'


def test_full_fresh_pipeline_corrects_diodelike_command_and_exports(root,production,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    from src.drafting import Blueprint,SectionPlan,DraftBatch,DraftSection
    ev=[observed(replace(evidence,text=evidence.text+DOCS)),observed(second_evidence)]
    monkeypatch.setattr('src.main.collect',lambda *a,**k:ev)
    monkeypatch.setattr('src.main.sitemap_links',lambda *a:[])
    a=deep_article.model_copy(deep=True); a.workflow_steps=[fixture_step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    b=Blueprint(**a.model_dump(exclude={'sections'}),section_plans=[SectionPlan(heading=x.heading,reader_question=f'What problem is addressed by section {i}?',contribution=x.heading) for i,x in enumerate(a.sections,1)])
    correction=LocalPatch(metadata=[],lists=[],prose=[],sections=[],steps=[StepReplacement(index=1,step=fixture_step(GEMINI,'command'))],additional_sections=[],additional_steps=[])
    class Provider(Fake):
        def generate_content(self,**kw):
            props=kw['config'].get('response_json_schema',{}).get('properties',{})
            data=json.loads(kw['contents'].rsplit('\nDATA_JSON:\n',1)[1]); item=None
            if 'section_plans' in props: item=b.model_dump_json()
            elif set(props)=={'sections'} and 'targets' in data:
                item=DraftBatch(sections=[DraftSection(index=x['index'],markdown=a.sections[x['index']-1].markdown,claims=a.sections[x['index']-1].claims) for x in data['targets']]).model_dump_json()
            if item is None: return super().generate_content(**kw)
            self.calls.append(kw)
            return SimpleNamespace(text=item,usage_metadata=SimpleNamespace(total_token_count=10,prompt_token_count=5))
    fake=Provider([brief.model_dump_json(),correction.model_dump_json(),review.model_dump_json()],integrity_reply=audit_reply)
    r=report_base('qa-command-correction','full'); pipeline(root,ARGS,'qa-command-correction',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1,(r['quality_gate_results'],r['errors'],r.get('local_completion_attempts'))
    assert r['integrity_reviews'][0]['passed'] and not r.get('prompt_trial_results')
    dest=root/r['ready_output_paths'][0]; md=(dest/'article.md').read_text(); html=BeautifulSoup((dest/'article.html').read_text(),'html.parser')
    assert GEMINI in md and BAD not in md and '**Prompt AI:**' not in md and 'Nguồn đối chiếu' not in md
    assert html.find_all('h2')[-1].get_text()=='Nguồn tham khảo'
    meta=json.loads((dest/'metadata.json').read_text()); q=json.loads((dest/'quality-report.json').read_text())
    assert meta['publication_qa_passed'] and q['review']['quality_article_digest']==q['review']['integrity_audit']['article_digest']
