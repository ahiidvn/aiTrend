"""Synthetic regression tests of editorial mechanisms, not real article quality."""
from dataclasses import replace
from types import SimpleNamespace
import json
import pytest
from pydantic import ValidationError
from src.content_audit import audit_article, review_value_errors, EDITORIAL_VERSION
from src.source_context import build_evidence_context
from src.research import validate_brief
from src.editorial import export, find_internal, sitemap_overlap
from src.schemas import ResearchBrief, Review, WorkflowStep
from src.main import bounded_data, evaluate, prompt, pipeline, report_base
from src.ai import GUARD, estimate_tokens
from src.network import FetchError
from test_ai import Fake


def test_substantial_narrative_no_false_block(config, long_article, topic, brief):
    audit = audit_article(long_article, topic, config[0], brief)
    assert not audit['errors'] and audit['narrative_words'] >= 750
    assert audit['policy_version'] == EDITORIAL_VERSION
    assert audit['repeated_long_sentence_count'] == 0


def test_padding_repetition_is_blocked(config, long_article, topic, brief):
    original = long_article.sections[0].markdown
    long_article.sections[0].markdown = original + '\n\n' + original + '\n\n' + original
    audit = audit_article(long_article, topic, config[0], brief)
    assert audit['repeated_word_ratio'] > 0.08
    assert any('Repeated long sentences' in x for x in audit['errors'])
    assert audit['near_duplicate_paragraphs'] >= 1


def test_near_duplicate_paragraph_is_blocked(config, long_article, topic, brief):
    original = long_article.sections[0].markdown.split('\n\n')[0]
    long_article.sections[1].markdown += '\n\n' + original.replace('thời hạn', 'mốc thời gian')
    audit = audit_article(long_article, topic, config[0], brief)
    assert any('Near-identical long paragraphs' in x for x in audit['errors'])


def test_code_and_prompt_cannot_inflate_explanation(config, long_article, topic, brief):
    for section in long_article.sections:
        section.markdown = 'Ví dụ đề xuất.\n\n```text\n' + ('some code or sample output ' * 300) + '\n```'
    long_article.workflow_steps = [WorkflowStep(title='Tạo mẫu',input='Tài liệu',prompt='Dữ liệu mô phỏng ' * 500,expected_output='Mẫu',validation='Kiểm tra',handoff='Nghiệm thu')]
    audit = audit_article(long_article, topic, config[0], brief)
    assert audit['prompt_words'] > 1000 and audit['narrative_words'] < 100
    assert any('Insufficient explanatory prose' in x for x in audit['errors'])


def test_metadata_not_duplicate_title(config, long_article, topic, brief):
    long_article.description = long_article.title
    assert 'Meta description repeats the title instead of describing article value' in audit_article(long_article,topic,config[0],brief)['errors']


def test_keyword_warning_is_not_a_hard_density_rule(config, long_article, topic, brief):
    brief.seo_primary_keyword = 'tài liệu nghiên cứu minh bạch'
    audit = audit_article(long_article,topic,config[0],brief)
    assert audit['exact_keyword_occurrences'] == 0
    assert any('natural synonyms' in x for x in audit['warnings'])
    assert not audit['errors']


def test_brief_needs_reader_outcome_and_distinct_questions(config,topic,evidence,second_evidence,brief):
    brief.reader_outcome = ''
    brief.must_answer = ['Câu hỏi giống nhau', 'Câu hỏi giống nhau']
    errors = validate_brief(brief,topic,[evidence,second_evidence],config[0])
    assert any('concrete reader outcome' in x for x in errors)


def test_brief_reused_excerpt_is_not_distinct_evidence(config,topic,evidence,second_evidence,brief):
    brief.findings[1].excerpt = brief.findings[0].excerpt
    errors = validate_brief(brief,topic,[evidence,second_evidence],config[0])
    assert 'Research findings reuse the same evidence excerpt' in errors


def test_new_schema_requires_editorial_values(brief,review):
    b=brief.model_dump(); del b['reader_outcome']
    with pytest.raises(ValidationError): ResearchBrief.model_validate(b)
    r=review.model_dump(); del r['reader_value']
    with pytest.raises(ValidationError): Review.model_validate(r)


def test_missing_score_reason_and_value_failure(review):
    review.criterion_notes.depth = 'Tốt'
    review.reader_value.actionable=False
    assert 'Missing substantive score rationale: depth' in review_value_errors(review)
    assert 'Reader-value check failed: actionable' in review_value_errors(review)


def test_high_score_cannot_bypass_value_gate(root,config,topic,long_article,evidence,second_evidence,brief,review):
    review.reader_value.actionable=False
    review.blocking_issues=['Ví dụ chưa nêu đầu ra và cách kiểm tra.']
    class Reviewer:
        def ask(self,p,d,schema,max_output):
            assert 'content_audit' in d and d['research_brief']['reader_outcome']
            return review
    result,errors,_,_=evaluate(root,config[0],topic,long_article,[evidence,second_evidence],brief,Reviewer(),[],config[3],'final_review')
    assert result['quality_score']==100 and result['gate_passed'] is False
    assert 'Reader-value check failed: actionable' in errors
    assert 'Editorial reviewer reported unresolved blocking issues' in errors
    assert result['deterministic_errors']==[] and result['gate_errors']==errors


def test_source_quote_after_prefix_is_preserved(evidence,topic):
    quote='The manual export workflow preserves original research notes.'
    full=' '.join(f'background passage {i} unrelated context.' for i in range(500))+' '+quote+' Export conditions are limited to documentation.'
    e=replace(evidence,text=full)
    other={'topic':topic.model_dump(),'article':{'sections':[{'claims':[{'source_id':e.id,'excerpt':quote}]}]}}
    ctx=build_evidence_context([e],1000,other)[0]
    assert quote not in ctx['text'] and any(quote in p for p in ctx['additional_passages'])
    assert all(p in ' '.join(full.split()) for p in ctx['additional_passages'])
    assert ctx['text']==full[:1000]


def test_research_context_selects_relevant_later_passage(evidence,topic):
    relevant='Example AI Research workspace preview supports a manual research workspace export workflow.'
    full=' '.join(f'unrelated archive note {i}.' for i in range(700))+' '+relevant
    e=replace(evidence,text=full)
    ctx=build_evidence_context([e],1200,{'topic':topic.model_dump()})[0]
    assert any(relevant in p for p in ctx['additional_passages'])
    assert all(p in full for p in ctx['additional_passages'])


def test_bounded_context_remains_inside_budget(root,config,evidence,second_evidence,topic,brief):
    s=config[0]; s.max_input_tokens=42000
    ev=[replace(e,text=e.text+' '+('unrelated archived context for testing. '*350)) for e in (evidence,second_evidence)]
    p=prompt(root,'research_brief')
    data=bounded_data(ev,{'topic':topic.model_dump(),'previous_brief':brief.model_dump()},p,s,ResearchBrief)
    actual=GUARD+'\n'+p+'\nDATA_JSON:\n'+json.dumps(data,ensure_ascii=False,separators=(',',':'))+json.dumps(ResearchBrief.model_json_schema(),ensure_ascii=False)
    assert estimate_tokens(actual)<=s.max_input_tokens
    for f in brief.findings:
        source=next(e for e in data['evidence'] if e['id']==f.excerpt_source_id)
        assert any(f.excerpt in ' '.join(p.split()) for p in [source['text'],*source.get('additional_passages',[])])


def test_internal_links_use_vietnamese_keyword_and_skip_existing_slug(topic,long_article,brief):
    brief.seo_primary_keyword='quản lý tài liệu nghiên cứu'
    long_article.title='Quản lý tài liệu nghiên cứu bằng AI'
    long_article.slug='quan-ly-tai-lieu-nghien-cuu'
    duplicate_url='https://ahi.id.vn/2026/01/quan-ly-tai-lieu-nghien-cuu.html'
    relevant='https://ahi.id.vn/2026/02/tai-lieu-nghien-cuu-markdown.html'
    unrelated='https://ahi.id.vn/2026/02/ai-tao-video.html'
    redirected='https://ahi.id.vn/2026/03/quan-ly-tai-lieu.html'
    class Fetcher:
        def get(self,u):
            if u==redirected: return 'https://ahi.id.vn/',b'',{}
            assert u==relevant
            return u,b'',{}
    assert sitemap_overlap(long_article,[duplicate_url,relevant])==[duplicate_url]
    assert find_internal(topic,[unrelated,duplicate_url,relevant,redirected],Fetcher(),long_article,brief)==[relevant]


def test_export_rejects_ready_with_errors(root,config,topic,long_article,evidence):
    with pytest.raises(ValueError): export(root,config[0],topic,long_article,[evidence],90,{},['blocking'],[],900,[])


def configure(monkeypatch,evidence):
    monkeypatch.setattr('src.main.collect',lambda *a,**k:evidence)
    monkeypatch.setattr('src.main.sitemap_links',lambda *a:[])
    monkeypatch.setattr('src.ai.time.sleep',lambda *a:None)
    monkeypatch.setenv('REQUEST_INTERVAL_SECONDS','0')
    monkeypatch.setenv('MAX_REQUESTS_PER_MINUTE','60')
    monkeypatch.setenv('MAX_INPUT_TOKENS_PER_MINUTE','1000000')


@pytest.mark.parametrize('pass_final',[False,True])
def test_reader_value_pipeline_repair_and_report(root,topic,long_article,evidence,second_evidence,brief,review,monkeypatch,pass_final):
    configure(monkeypatch,[evidence,second_evidence])
    failed=review.model_copy(deep=True)
    failed.reader_value.actionable=False
    failed.blocking_issues=['Bản mô phỏng chưa thỏa tiêu chí nghiệm thu.']
    final=review if pass_final else failed
    # First and revised drafts fail a reader-value check, triggering one bounded repair.
    fake=Fake([brief.model_dump_json(),long_article.model_dump_json(),failed.model_dump_json(),long_article.model_dump_json(),failed.model_dump_json(),long_article.model_dump_json(),final.model_dump_json()])
    args=SimpleNamespace(mode='full',category='',product='',topic='official notes',max_articles=1)
    r=report_base('reader-value','full'); pipeline(root,args,'reader-value',r,ai_client=fake,fetcher=object())
    assert r['api_requests']==8+int(pass_final) and r['generated_articles']==int(pass_final),r
    assert bool(list((root/'output').rglob('article.html')))==pass_final
    result=root/r['output_paths'][0]
    q=json.loads((result/'quality-report.json').read_text())
    assert q['editorial_version']==EDITORIAL_VERSION and q['quality_score']==100
    assert q['review']['reader_value']['actionable']==pass_final
    assert q['review']['gate_passed']==pass_final
    assert len(q['review']['review_rounds'])==3
    assert q['reader_brief']['must_answer']==brief.must_answer
    assert 'Giải trình điểm số' in (result/'quality-report.md').read_text()
    assert 'Kiểm tra giá trị độc giả' in (result/'quality-report.md').read_text()
    assert 'Kiểm tra bằng mã nguồn' in (result/'quality-report.md').read_text()
    if pass_final:
        metadata=json.loads((result/'metadata.json').read_text())
        assert metadata['editorial_version']==EDITORIAL_VERSION and metadata['primary_keyword']==brief.seo_primary_keyword
        assert metadata['user_questions']==brief.must_answer and metadata['publication_date'] is None

@pytest.mark.parametrize('dimension,score',[('seo',7),('vietnamese',7),('originality',7),('formatting',3)])
def test_all_quality_dimensions_have_independent_floors(root,config,topic,long_article,evidence,second_evidence,brief,review,dimension,score):
    setattr(review.scores,dimension,score)
    class Reviewer:
        def ask(self,*a,**k): return review
    result,errors,_,_=evaluate(root,config[0],topic,long_article,[evidence,second_evidence],brief,Reviewer(),[],config[3],'final_review')
    assert result['quality_score']>=90 and result['gate_passed'] is False
    assert any(dimension+' score below mandatory floor' in x for x in errors)
