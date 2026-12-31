"""Regression cases for QA report 52694167907-1 (synthetic evidence, no live product claims)."""
from dataclasses import replace
from types import SimpleNamespace
import json
import pytest
from src.schemas import RiskDecision, RelatedDecision, ReleaseReview, Claim
from src.evidence_release import inventory, errors, availability_issues, article_blocks, source_passages, bind_passages, plan_issues
from src.main import evaluate, report_base, pipeline
from src.editorial import export, formatting_locations, reference_ids
from src.published import Post, related_sections, related_review_errors, parse_feed, sync
from src.project_docs import linked_docs, supplement, official_doc
from src.lifecycle import sync_history, record_attempt
from src.intelligence import duplicate, topic_key
from src.publication import style_diagnostics, redundant_addition
from src.source_context import build_evidence_context
from src.depth import profile
from src.drafting import Blueprint, SectionPlan, blueprint_errors, DraftBatch, DraftSection
from test_system_audit_v320 import production
from test_depth_v27 import deep_article, audit_reply
from test_fresh_discovery_v310 import observed
from test_ai import Fake
from test_recovery_v21 import ARGS


@pytest.fixture
def restricted(evidence):
    # Explicitly fabricated documentation fixture, shaped like the real QA incident.
    return replace(evidence,text=evidence.text+'\n\nGemini Titanium is available only to approved partners in this preview program.\n\nGemini Helium consumed 40% fewer output tokens than the baseline on a specified internal benchmark. This result does not establish total cost or latency.')


def decision(row,e,quote,verdict='supported'):
    return RiskDecision(risk_id=row['risk_id'],verdict=verdict,source_id=e.id,excerpt=quote,rationale='Synthetic assessment for the exact metric and source scope.',correction='Clarify scope before any product recommendation.' if verdict!='supported' else '')


def test_all_pass_review_cannot_override_missing_claim_and_access(root,production,topic,deep_article,brief,restricted,second_evidence,review,config):
    a=deep_article.model_copy(deep=True)
    a.sections[0].markdown+='\n\nHãy thử nghiệm Gemini Titanium trong Google AI Studio ngay hôm nay. Khả năng phát hiện lỗi cao gấp 5 lần.'
    class Judge:
        report={}
        def ask(self,*args,**kwargs):return review
    result,issues,_,_=evaluate(root,production,topic,a,[restricted,second_evidence],brief,Judge(),[],config[3],'final_review')
    assert result['quality_score']==100 and not result['gate_passed']
    assert any(x.startswith('Restricted access') for x in issues)
    assert any(x.startswith('Risk evidence assessment missing') for x in issues)
    with pytest.raises(ValueError,match='non-compensatory publication QA'):
        export(root,production,topic,a,[restricted,second_evidence],100,result,[],[],2000,[],brief=brief)


def test_fabricated_benchmark_even_with_real_quote(deep_article,restricted,review):
    a=deep_article.model_copy(deep=True); a.sections[0].markdown+='\n\nGemini Helium giảm 95% token.'
    rows=inventory(a,[restricted]); assert len(rows)==1
    review.risk_checks=[decision(rows[0],restricted,'Gemini Helium consumed 40% fewer output tokens than the baseline on a specified internal benchmark.')]
    assert any('metric absent' in x for x in errors(review,a,[restricted]))
    review.risk_checks[0].excerpt='A hallucinated report showing 95% improvement.'
    assert any('quote invalid' in x for x in errors(review,a,[restricted]))


def test_metric_cannot_be_labeled_editorial(deep_article,restricted,review):
    a=deep_article.model_copy(deep=True); a.sections[0].markdown+='\n\nTheo đề xuất, Gemini Helium giảm 40% token.'
    row=inventory(a,[restricted])[0]
    review.risk_checks=[RiskDecision(risk_id=row['risk_id'],verdict='editorial',source_id='',excerpt='',rationale='This synthetic opinion does not provide proof.',correction='')]
    assert any('misclassified' in x for x in errors(review,a,[restricted]))


def test_exact_source_selection_and_negative_retained(deep_article,restricted,review):
    a=deep_article.model_copy(deep=True); a.sections[0].markdown+='\n\nTrong benchmark nội bộ nêu trên, Gemini Helium tiêu thụ ít hơn 40% token đầu ra so với baseline.'
    row=inventory(a,[restricted])[0]; anchor=next(x for x in source_passages(restricted) if '40%' in x['passage'])
    review.risk_checks=[decision(row,restricted,'@passage:'+anchor['passage_id'])]
    bound=bind_passages(review, [restricted]); assert bound.risk_checks[0].excerpt==anchor['passage'] and not errors(bound,a,[restricted])
    bound.risk_checks[0].verdict='contradicted'
    assert any('requires revision' in x for x in errors(bound,a,[restricted]))


def test_duplicate_and_unknown_risk_ids_fail(deep_article,restricted,review):
    a=deep_article.model_copy(deep=True); a.sections[0].markdown+='\n\nGemini Helium giảm 40% token.'
    row=inventory(a,[restricted])[0]; q=decision(row,restricted,'Gemini Helium consumed 40% fewer output tokens than the baseline on a specified internal benchmark.')
    review.risk_checks=[q,q.model_copy(),q.model_copy(update={'risk_id':'invented'})]
    result=errors(review,a,[restricted]); assert any('duplicate' in x for x in result) and any('unknown ID' in x for x in result)


def test_restricted_reference_and_qualified_path(restricted):
    assert availability_issues([('section_1','Hãy dùng Titanium qua API.')],[restricted])
    assert availability_issues([('conclusion','Gemini Titanium là một mô hình mới. Hãy thử nghiệm mô hình này trong AI Studio.')],[restricted])
    assert not availability_issues([('section_1','Gemini Titanium chỉ dành cho đối tác được phê duyệt. Nếu có quyền truy cập Gemini Titanium, hãy kiểm chứng trong môi trường riêng.')],[restricted])
    assert not availability_issues([('section_1','Gemini Helium có thể được đánh giá riêng.')],[restricted])


def test_source_tail_preserves_restriction(topic,restricted):
    e=replace(restricted,text=('Ordinary unrelated introduction. '*250)+'\n\n'+restricted.text)
    rows=build_evidence_context([e],500,{'topic':topic.model_dump()})[0]['critical_passages']
    assert any('approved partners' in x['passage'] for x in rows)


def test_related_subtopics_not_google_brand_overlap(deep_article,review):
    a=deep_article.model_copy(deep=True); a.title='Google AI 2026'; a.sections[0].heading='Gemini Titanium'; a.sections[1].heading='Nano Banana 3'
    posts=[Post('https://ahi.id.vn/2026/12/titanium.html','Gemini Titanium: Phan tich benchmark'),Post('https://ahi.id.vn/2026/12/nano.html','Nano Banana 3: Gioi han tach lop'),Post('https://ahi.id.vn/2026/12/seo.html','Google Core Update 2026')]
    rows=related_sections(a,posts); assert {r['url'] for r in rows}=={p.url for p in posts[:2]}
    assert related_review_errors(review,rows)
    review.related_checks=[RelatedDecision(related_id=r['related_id'],verdict='distinct',contribution='New comparison and decision conditions explicitly stated in this synthetic test.') for r in rows]
    assert not related_review_errors(review,rows)
    review.related_checks[0].verdict='overlapping'; assert related_review_errors(review,rows)


def test_rss_preserves_inline_and_code_separately():
    rss=b'<rss><channel><item><title>Test</title><link>https://ahi.id.vn/2026/12/test.html</link><description><![CDATA[<p>Run <code>pip install demo</code>.</p><pre>print(1)</pre><script>unsafe()</script>]]></description></item></channel></rss>'
    posts,*_=parse_feed(rss,'https://ahi.id.vn'); p=posts[0]
    assert 'pip install demo' in p.text and 'print(1)' not in p.text and p.code_samples==['print(1)'] and 'unsafe' not in p.text


def test_rss_description_not_full_content(root,config):
    text='Substantive RSS description '*160
    rss=('<rss><channel><item><title>Test</title><link>https://ahi.id.vn/2026/12/test.html</link><description>'+text+'</description></item></channel></rss>').encode()
    class Fetch:
        def get(self,url):return url,rss,{}
    r={'warnings':[]}; sync(root,config[0].model_copy(update={'published_page_fetch_limit':0}),Fetch(),r)
    assert r['published_feed']['feed_description_posts']==1 and r['published_feed']['full_text_posts']==0 and r['published_feed']['body_text_posts']==1


def test_official_links_only_and_no_independence_padding(topic,production,evidence):
    e=replace(evidence,url='https://blog.google/innovation-and-ai/recap/',publisher='google',official=True)
    good='https://ai.google.dev/gemini-api/docs/models'; bad='https://unrelated.example/docs/models'
    body=f'<article><a href="{good}">Documentation</a><a href="{bad}">Other</a></article>'.encode()
    assert linked_docs(body,e.url,official=True)==[good] and not official_doc(e.url,bad)
    e=replace(e,technical_links=[good]); report={}
    class Fetch:
        def get(self,url):return url,('<article><h1>Model access</h1><p>'+('Model access conditions, version compatibility, pricing and API configuration documentation. Regional availability depends on account eligibility. Developers must review authentication requirements, endpoint capabilities, supported input modalities, deployment constraints, rate limits, retention terms and the current release notes before integration. '*10)+'</p></article>').encode(),{}
    ev=supplement(topic,[e],Fetch(),production,report)
    assert len(ev)==2 and ev[1].publisher==ev[0].publisher and ev[1].signal==0


def test_state_lifecycle_separates_rejection_and_published(topic,deep_article,evidence):
    from src.editorial import history_entry
    h=history_entry(topic,deep_article,'output/test',[evidence]); assert h['publication_state']=='unconfirmed'
    state=SimpleNamespace(data={'history':[h]}); assert duplicate(topic,state.data['history'])
    h['review_state']='qa_rejected'; assert not duplicate(topic,state.data['history'])
    sync_history(state,[Post('https://ahi.id.vn/2026/12/'+h['slug']+'.html',h['title'])]); assert h['publication_state']=='rss_observed' and h['review_state']=='qa_rejected'
    record_attempt(state,topic,deep_article,'rejected/test','rejected','run'); assert state.data['editorial_attempts'][0]['review_state']=='machine_rejected'


def test_blueprint_can_use_four_developed_sections(production,topic,deep_article):
    c=profile(topic,production); b=Blueprint(**deep_article.model_dump(exclude={'sections'}),section_plans=[SectionPlan(heading=s.heading,reader_question='Question '+str(i),contribution='Contribution '+str(i)) for i,s in enumerate(deep_article.sections[:4])])
    assert not blueprint_errors(b,c) and c['minimum_narrative_words']>=1350


def test_format_diagnostic_is_local(deep_article,evidence,production):
    a=deep_article.model_copy(deep=True); a.sections[2].markdown+='\n\nOpen https://unapproved.example/path.'
    rows=formatting_locations(a,[evidence],production); assert any(x['block_id']=='section_3' and 'unapproved.example' in x['text'] for x in rows)


def test_no_repeated_append(deep_article):
    paragraph=deep_article.sections[0].markdown.split('\n\n')[0]
    assert redundant_addition(deep_article,paragraph)


def test_full_pipeline_exports_supported_risk_and_source_snapshot(root,production,deep_article,brief,restricted,second_evidence,review,monkeypatch):
    ev=[observed(restricted),observed(second_evidence)]
    monkeypatch.setattr('src.main.collect',lambda *a,**k:ev)
    monkeypatch.setattr('src.main.sitemap_links',lambda *a:[])
    a=deep_article.model_copy(deep=True)
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    a.sections[0].markdown+='\n\nTrong benchmark nội bộ nêu trên, Gemini Helium tiêu thụ ít hơn 40% token đầu ra so với baseline.'
    a.sections[0].claims.append(Claim(claim='Benchmark nội bộ ghi nhận ít hơn 40% token đầu ra.',source_id=restricted.id,excerpt='Gemini Helium consumed 40% fewer output tokens than the baseline on a specified internal benchmark.'))
    b=Blueprint(**a.model_dump(exclude={'sections'}),section_plans=[SectionPlan(heading=x.heading,reader_question=f'Question {i}',contribution=x.heading) for i,x in enumerate(a.sections,1)])
    class Provider(Fake):
        def generate_content(self,**kw):
            props=kw['config'].get('response_json_schema',{}).get('properties',{}); data=json.loads(kw['contents'].rsplit('\nDATA_JSON:\n',1)[1]); item=None
            if 'section_plans' in props: item=b.model_dump_json()
            elif set(props)=={'sections'} and 'targets' in data: item=DraftBatch(sections=[DraftSection(index=x['index'],markdown=a.sections[x['index']-1].markdown,claims=a.sections[x['index']-1].claims) for x in data['targets']]).model_dump_json()
            elif 'risk_checks' in props:
                r=review.model_copy(deep=True); r.risk_checks=[decision(row,restricted,'Gemini Helium consumed 40% fewer output tokens than the baseline on a specified internal benchmark.') for row in data['content_audit']['risk_passages']]; item=r.model_dump_json()
            if item is None:return super().generate_content(**kw)
            self.calls.append(kw); return SimpleNamespace(text=item,usage_metadata=SimpleNamespace(total_token_count=10,prompt_token_count=5))
    fake=Provider([brief.model_dump_json()],integrity_reply=audit_reply)
    r=report_base('qa-v323','full'); pipeline(root,ARGS,'qa-v323',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1,(r['quality_gate_results'],r['errors'],r['research_reports'])
    dest=root/r['ready_output_paths'][0]; assert (dest/'article.md').is_file() and (dest/'article.html').is_file() and (dest/'evidence-snapshot.json').is_file()
    q=json.loads((dest/'quality-report.json').read_text()); assert q['review']['risk_checks'] and q['review']['integrity_audit']['passed']


def test_token_benchmark_does_not_establish_latency_or_cost(deep_article,restricted,review):
    a=deep_article.model_copy(deep=True)
    a.sections[0].markdown+='\n\nGemini Helium tiêu thụ ít hơn 40% token đầu ra, giúp tiết kiệm chi phí và giảm đáng kể độ trễ.'
    row=inventory(a,[restricted])[0]
    review.risk_checks=[decision(row,restricted,'Gemini Helium consumed 40% fewer output tokens than the baseline on a specified internal benchmark.')]
    assert any('extrapolated beyond' in x for x in errors(review,a,[restricted]))
    a.sections[0].markdown=a.sections[0].markdown.replace('giúp tiết kiệm chi phí và giảm đáng kể độ trễ','có thể tiết kiệm chi phí tùy thuộc vào biểu giá; cần đo độ trễ riêng')
    row=inventory(a,[restricted])[0]; review.risk_checks[0].risk_id=row['risk_id']
    assert not errors(review,a,[restricted])


def test_prewrite_access_repair_must_correct_reader_path(root,production,topic,brief,restricted,second_evidence):
    from src.integrity import prepare_plan
    from src.main import prompt,bounded_data,checkpoint
    from integrity_fixtures import mock_plan
    b=brief.model_copy(deep=True)
    b.practical_scenario='Hãy dùng Gemini Titanium qua API ngay để xây dựng quy trình nghiên cứu.'
    class Judge:
        report={}; run_id='scope-repair'; calls=[]
        def ask(self,p,data,schema,**kw):
            self.calls.append(data)
            if 'access_conflicts' in data:
                from src.integrity import AccessPatch
                assert schema is AccessPatch and set(data['target_texts'])=={'practical_scenario'}
                return schema.model_validate({'edits':[{'block_id':'practical_scenario','text':'Nếu có quyền truy cập Gemini Titanium, hãy kiểm chứng riêng; nếu không, dùng quy trình nghiên cứu thủ công.'}]})
            return schema.model_validate(mock_plan(data))
    judge=Judge()
    approved,plan,issues=prepare_plan(root,production,topic,b,[restricted,second_evidence],judge,prompt,bounded_data,checkpoint)
    assert len(judge.calls)==2 and judge.report['prewrite_access_conflicts'] and not plan_issues(plan,approved,[restricted,second_evidence])
    assert not issues,issues
