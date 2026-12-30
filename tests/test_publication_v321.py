"""Regression of the real ECC failure, using documentary fixtures only."""
from dataclasses import replace
from types import SimpleNamespace
import json
import pytest
from bs4 import BeautifulSoup
from src.publication import simulation_misuse, command_evidence, publication_checks, citation_artifacts, strip_citation_lines, style_diagnostics
from src.editorial import assemble, render_html, validate_article, export
from src.local_completion import LocalPatch, StepReplacement, apply_patch, format_only
from src.prompt_trials import test_article_prompts as run_trials, validate_trial_records
from src.schemas import WorkflowStep
from src.main import report_base, checkpoint
from test_system_audit_v320 import production
from test_depth_v27 import deep_article
from test_adaptive_v30 import step
from test_editorial_pipeline import render_review

# Minimal fixture reproduces the failure, not a claim that ECC was executed.
FAKE=WorkflowStep(kind='ai_prompt',title='Cài đặt an toàn với Dry-run',input='Harness mục tiêu (ví dụ: cursor)',prompt="Thực hiện mô phỏng quy trình cài đặt ECC. Hãy tạo ra các dòng nhật ký (logs) minh họa quá trình kiểm tra tiền cấu hình, liệt kê các tệp sẽ được ghi. Sử dụng kết quả này để người dùng xác nhận các tham số cấu hình trước khi chạy cài đặt chính thức.",expected_output='Mô phỏng nhật ký CLI',validation='Xác nhận có thông báo không có tệp nào bị thay đổi',handoff='Nếu các thông số đúng ý định, hãy tiến hành lệnh cài đặt thực tế bằng cách loại bỏ cờ --dry-run.')
CMD='npx example-tool@2.2.3 install --guided --harness codex --dry-run'
REAL=WorkflowStep(kind='command',title='Kiểm tra kế hoạch cài đặt',input='Codex đã có, chọn môi trường thử riêng',prompt=CMD,expected_output='Kế hoạch thay đổi dự kiến; đọc kết quả thật',validation='Đối chiếu target và tệp dự kiến, dừng nếu lệnh lỗi hoặc có xung đột',handoff='Chỉ tiếp tục sau khi đã kiểm tra kết quả thực và quyền truy cập.')


def test_bad_ecc_workflow_never_receives_text_trial(root,production,topic,deep_article,evidence):
    a=deep_article.model_copy(deep=True); a.workflow_steps=[FAKE]
    assert simulation_misuse(FAKE)
    assert any('Synthetic execution evidence' in e for e in validate_article(a,topic,[evidence],[],s=production)[0])
    class NoProvider:
        run_id='unsafe-trial'; report=report_base('unsafe-trial','full'); stage='trial'
        def ask(self,*args,**kwargs): pytest.fail('No Gemini call for fictitious runtime validation')
    rows,errors=run_trials(root,production,topic,a,[evidence],NoProvider(),checkpoint)
    assert errors==['Prompt trial failed: workflow_1'] and rows[0]['status']=='failed'
    assert validate_trial_records(a,rows)


def test_real_log_analysis_and_educational_example_allowed():
    a=step().model_copy(update={'prompt':'Phân tích log thật do người đọc cung cấp. Không tạo ra nhật ký giả. Chỉ ra lỗi và yêu cầu bổ sung nếu thiếu dữ liệu.', 'handoff':'Đọc log thật trước khi tiến hành cài đặt.'})
    b=step().model_copy(update={'prompt':'Tạo log minh họa cho bài học cài đặt.', 'handoff':'Chỉ để học, không dùng để cài đặt thật.'})
    assert not simulation_misuse(a) and not simulation_misuse(b) and not simulation_misuse(REAL)


def test_correct_command_can_replace_false_prompt(production,topic,deep_article,brief,evidence,second_evidence):
    a=deep_article.model_copy(deep=True); a.workflow_steps=[FAKE]
    e=replace(evidence,text=evidence.text+'\n'+CMD+'\n'); ev=[e,second_evidence]
    patch=LocalPatch(metadata=[],lists=[],prose=[],sections=[],steps=[StepReplacement(index=1,step=REAL)],additional_sections=[],additional_steps=[])
    b,accepted,reason=apply_patch(a,patch,topic,ev,[],production,brief)
    assert accepted==['workflow_1'], (reason,publication_checks(a,ev),publication_checks(b,ev))
    assert b.sections==a.sections and b.workflow_steps[0].kind=='command'
    assert not publication_checks(b,ev)['errors']
    a.workflow_steps=[step()]
    b,accepted,reason=apply_patch(a,patch,topic,ev,[],production,brief)
    assert not accepted and 'cannot be relabelled' in reason


@pytest.mark.parametrize('wrong',[CMD.replace('codex','cursor'), CMD.replace('2.2.3','2.2.4'), CMD+' --force'])
def test_product_command_not_in_documentation(wrong,deep_article,evidence):
    a=deep_article.model_copy(deep=True); a.workflow_steps=[REAL.model_copy(update={'prompt':wrong})]
    e=replace(evidence,text=evidence.text+'\n'+CMD+'\n')
    report=publication_checks(a,[e]); assert report['errors'] and not report['command_evidence'][0]['source_ids']


def test_command_evidence_for_prose_and_multiline(deep_article,evidence):
    a=deep_article.model_copy(deep=True); a.workflow_steps=[]
    a.sections[0].markdown+='\n\nChạy `'+CMD+'`.\n\n```bash\n'+CMD.replace(' --guided',' \\\n --guided')+'\n```'
    e=replace(evidence,text=evidence.text+'\n'+CMD+'\n'); rows=command_evidence(a,[e])
    assert len(rows)==1 and rows[0]['source_ids']==[e.id]
    assert not publication_checks(a,[e])['errors']


def test_references_only_in_footer_and_evidence_retained(root,config,topic,article,evidence):
    a=article.model_copy(deep=True); a.sections[0].claims=list(a.introduction_claims)
    a.conclusion_claims=list(a.introduction_claims)
    before=a.model_dump(); body=assemble(a,topic,[evidence],[])
    prose,refs=body.split('## Nguồn tham khảo',1)
    assert 'Nguồn đối chiếu' not in body and evidence.url not in prose and refs.count(evidence.url)==1
    assert body.count('## Nguồn tham khảo')==1 and a.model_dump()==before
    path=export(root,config[0],topic,a,[evidence],90,render_review(a,{'quality_score':95}),[],[],500,[])
    dest=root/path; html=BeautifulSoup((dest/'article.html').read_text(),'html.parser')
    assert len(html.find_all('a'))==1 and html.find_all('h2')[-1].get_text()=='Nguồn tham khảo'
    research=json.loads((dest/'research.json').read_text())
    assert research['claims'] and all(c['source_id']==evidence.id for c in research['claims'])


def test_generated_citation_line_removed_without_touching_code_or_claims(topic,article,evidence):
    line='*Nguồn đối chiếu: [1](<'+evidence.url+'>).*'
    a=article.model_copy(deep=True); a.sections[0].markdown+='\n\n'+line
    assert citation_artifacts(a.sections[0].markdown)
    b=format_only(a,topic)
    assert not citation_artifacts(b.sections[0].markdown) and b.sections[0].claims==a.sections[0].claims
    assert line in strip_citation_lines('```text\n'+line+'\n```')


def test_style_diagnostics_not_arbitrary_hard_gate(deep_article):
    a=deep_article.model_copy(deep=True); a.sections[0].markdown+='\n\nNgười dùng bắt buộc kiểm tra cấu hình trước khi triển khai.'
    hints=style_diagnostics(a); assert 'section_1' in hints['absolute_language_blocks']
    assert 'errors' not in hints


def test_fresh_pipeline_repairs_operational_mock_then_exports(root,production,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    from src.drafting import Blueprint, SectionPlan, DraftBatch, DraftSection
    from src.main import pipeline
    from test_ai import Fake
    from test_fresh_discovery_v310 import observed
    from test_recovery_v21 import ARGS
    from test_depth_v27 import audit_reply
    ev=[observed(replace(evidence,text=evidence.text+'\n'+CMD+'\n')),observed(second_evidence)]
    monkeypatch.setattr('src.main.collect',lambda *a,**k:ev)
    monkeypatch.setattr('src.main.sitemap_links',lambda *a:[])
    a=deep_article.model_copy(deep=True); a.workflow_steps=[FAKE]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    b=Blueprint(**a.model_dump(exclude={'sections'}),section_plans=[SectionPlan(heading=x.heading,reader_question=f'What problem is addressed by section {i}?',contribution=x.heading) for i,x in enumerate(a.sections,1)])
    correction=LocalPatch(metadata=[],lists=[],prose=[],sections=[],steps=[StepReplacement(index=1,step=REAL)],additional_sections=[],additional_steps=[])
    class Provider(Fake):
        def generate_content(self,**kw):
            props=kw['config'].get('response_json_schema',{}).get('properties',{})
            data=json.loads(kw['contents'].rsplit('\nDATA_JSON:\n',1)[1])
            item=None
            if 'section_plans' in props: item=b.model_dump_json()
            elif set(props)=={'sections'} and 'targets' in data:
                item=DraftBatch(sections=[DraftSection(index=x['index'],markdown=a.sections[x['index']-1].markdown,claims=a.sections[x['index']-1].claims) for x in data['targets']]).model_dump_json()
            if item is None: return super().generate_content(**kw)
            self.calls.append(kw)
            return SimpleNamespace(text=item,usage_metadata=SimpleNamespace(total_token_count=10,prompt_token_count=5))
    fake=Provider([brief.model_dump_json(),correction.model_dump_json(),review.model_dump_json()],integrity_reply=audit_reply)
    r=report_base('publication-correction','full')
    pipeline(root,ARGS,'publication-correction',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1,(r['quality_gate_results'],r['errors'],r.get('local_completion_attempts'))
    assert r['integrity_reviews'][0]['passed'] and not r.get('prompt_trial_results')
    assert r['local_completion_attempts'][-1]['accepted_targets']==['workflow_1']
    dest=root/r['ready_output_paths'][0]
    md=(dest/'article.md').read_text(); fragment=(dest/'article.html').read_text()
    assert 'Nguồn đối chiếu' not in md and 'Nguồn đối chiếu' not in fragment and CMD in md and 'Hãy tạo ra các dòng nhật ký' not in md
    assert BeautifulSoup(fragment,'html.parser').find_all('h2')[-1].get_text()=='Nguồn tham khảo'
    q=json.loads((dest/'quality-report.json').read_text()); assert q['review']['quality_article_digest']==q['review']['integrity_audit']['article_digest']
    assert q['review']['content_audit']['publication_checks']['command_evidence'][0]['source_ids']==[ev[0].id]


def test_material_overlap_across_current_scan_not_only_dossier(deep_article,evidence,second_evidence):
    from src.publication import scan_overlap
    a=deep_article.model_copy(deep=True)
    other=replace(second_evidence,text='\n\n'.join(x.markdown for x in a.sections),id='outside-dossier')
    check=scan_overlap(a,[evidence,other]); assert check['errors'] and check['documents_compared']==2
    assert 'section_1' in check['blocking_blocks'] and any(x['source_id']=='outside-dossier' for x in check['matches'])
    # The unrelated comparison document does not become a cited source.
    from src.editorial import reference_ids
    assert 'outside-dossier' not in reference_ids(a,[evidence,other])


def test_scan_overlap_ignores_code_fixture(deep_article,evidence):
    from src.publication import scan_overlap
    a=deep_article.model_copy(deep=True); code=' '.join('literal_'+str(i) for i in range(600))
    a.sections[0].markdown+='\n\n```text\n'+code+'\n```'
    e=replace(evidence,text=code); assert not scan_overlap(a,[e])['errors'] and not scan_overlap(a,[e])['matched_words']
