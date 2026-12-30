"""Regression of the supplied v3.2.4 artifact plus deterministic gate contracts.
No live model, product, or blogger account is used. Source text below is a
synthetic contract fixture, not a copy of the original run's evidence snapshot.
"""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import json,re,yaml
import pytest
from src.schemas import Article,Section,WorkflowStep
from src.strict_release import (GATES,ReleaseBatch,units,local_issues,_issues,identity,
    validate_record,topic_issues,enforce_live_policy,run_audit)
from src.evidence_release import availability_issues,restrictions,article_blocks
from src.collect import extract_page
from src.project_docs import official_doc
from src.editorial import verify_internal_links,assemble,render_html,export
from src.config import ConfigError
from src.storage import stamp,digest
from strict_release_fixtures import synthetic_release
from test_system_audit_v320 import production
from test_depth_v27 import deep_article


def incident():
    text=(Path(__file__).parent/'fixtures/incidents/v324-article.md').read_text()
    _,front,body=text.split('---',2); m=yaml.safe_load(front)
    chunks=re.split(r'^## (.+)$',body,flags=re.M)
    parts={chunks[i]:chunks[i+1].strip() for i in range(1,len(chunks),2)}
    intro=re.sub(r'^\s*# [^\n]+\n','',chunks[0]).strip()
    wf=parts['Prompt thực hành']; prompt=re.search(r'```text\n(.*?)\n```',wf,re.S).group(1)
    sections=[Section(heading=k,markdown=v,claims=[]) for k,v in parts.items() if k not in ('Prompt thực hành','Kết luận','Giới hạn và lưu ý','Bài viết liên quan','Nguồn tham khảo')]
    step=WorkflowStep(title='Thiết lập mục tiêu trong AI Mode',input='Danh sách mục tiêu năm mới',prompt=prompt,expected_output='Lịch tích hợp Google',validation='Kiểm tra lịch',handoff='Điều chỉnh nếu cần')
    a=Article(**{k:m[k] for k in ('title','seo_title','description','slug','category','tags','summary')},introduction=intro,introduction_claims=[],sections=sections,conclusion=parts['Kết luận'],conclusion_claims=[],limitations=[x[2:] for x in parts['Giới hạn và lưu ý'].splitlines() if x.startswith('- ')],editorial_notes=[],workflow_steps=[step])
    return a,m


def synthetic_source(e):
    return replace(e,text=e.text+'\n\nCanvas is available in English to users in the US.\n\nGoogle Calendar and Google Drive are available in English to users in the US.\n\nThe service can read a linked calendar to recommend times. It does not execute changes.\n\nManage connected apps in settings.')


def mock_pass(a,ev,topic):
    payload={'manuscript_units':units(a),'evidence':[e.ai(50000) for e in ev], 'mode':'combined','mandatory_gates':GATES}
    return ReleaseBatch.model_validate(synthetic_release(payload))


def codes(a,ev,batches): return {x['code'] for x in _issues(a,ev,units(a),batches,GATES.keys())}


def test_real_rejected_article_is_not_publishable(topic,brief,evidence):
    a,m=incident(); assert m['publication_qa_passed'] and m['release_state']=='machine_accepted'
    assert {'INDIRECT_PROMPT','INCOMPLETE_ENUMERATION'} <= {x['code'] for x in local_issues(a)}
    assert validate_record({'passed':True},a,topic,brief,[evidence])[0]['code']=='MISSING_OR_STALE_RELEASE_AUDIT'
    ev=synthetic_source(evidence)
    conflicts=availability_issues(article_blocks(a),[ev]); assert conflicts and any('Calendar' in x['entity'] or 'Canvas' in x['entity'] for x in conflicts)


def test_exact_audit_pass_and_stale_source_or_article_blocks(article,topic,brief,evidence):
    a=article; ev=[evidence]; b=mock_pass(a,ev,topic)
    assert not codes(a,ev,[b])
    record={**identity(a,topic,brief,ev),'verified_at':stamp(),'passed':True,'issues':[],'batches':[b.model_dump()]}
    assert not validate_record(record,a,topic,brief,ev)
    assert validate_record(record,a.model_copy(update={'summary':'A different claim.'}),topic,brief,ev)
    assert validate_record(record,a,topic,brief,[replace(evidence,text=evidence.text+' changed')])
    record['passed']=False; assert validate_record(record,a,topic,brief,ev)


def test_coverage_duplicate_or_missing_record(article,topic,evidence):
    b=mock_pass(article,[evidence],topic); b.units.pop(); b.gates.append(b.gates[0])
    assert {'UNIT_COVERAGE','GATE_COVERAGE'} <= codes(article,[evidence],[b])


def test_high_score_cannot_cover_unmapped_sentence(article,topic,evidence):
    a=article.model_copy(deep=True); a.introduction+=' Công cụ tự động thêm sự kiện vào lịch.'
    b=mock_pass(a,[evidence],topic)
    row=next(x for x in b.units if x.unit_id=='intro:1'); row.claims=row.claims[:1]; row.verdict='pass'
    assert 'UNMAPPED_CAPABILITY_SENTENCE' in codes(a,[evidence],[b])


def test_read_to_write_and_automatic_extrapolation(article,topic,evidence):
    a=article.model_copy(deep=True); a.introduction='Công cụ tự động thêm sự kiện vào lịch.'; ev=[synthetic_source(evidence)]; b=mock_pass(a,ev,topic)
    row=next(x for x in b.units if x.unit_id=='intro:1'); c=row.claims[0]
    c.verdict='supported'; c.operation='write'; c.source_id=ev[0].id; c.source_excerpt='The service can read a linked calendar to recommend times.'; row.verdict='pass'
    assert {'READ_TO_WRITE','AUTOMATION_EXTRAPOLATION'} <= codes(a,ev,[b])
    c.source_excerpt='This is a fabricated source excerpt.'; assert 'CLAIM_SOURCE_ANCHOR' in codes(a,ev,[b])


def test_privacy_and_scope_cannot_be_na(article,topic,evidence):
    a=article.model_copy(deep=True); a.sections[0].markdown+='\n\nGoogle Wallet kết nối tài khoản ngân hàng.'
    b=mock_pass(a,[evidence],topic)
    for g in b.gates:
        if g.gate_id in ('privacy','feature_scope'): g.verdict='not_applicable'
    assert 'INVALID_NOT_APPLICABLE' in codes(a,[evidence],[b])


def test_seo_empty_and_unconfirmed_release(article,topic,evidence):
    b=mock_pass(article,[evidence],topic); b.seo.long_tail_keywords=[]; b.seo.related_entities=['Nonexistent fictional product']
    assert {'SEO_PROFILE_INCOMPLETE','SEO_ENTITY_UNGROUNDED'} <= codes(article,[evidence],[b])
    b.seo.topic_kind='release'; topic.event_date='';topic.release_status='unknown'
    assert topic_issues(topic,[b])[0]['code']=='UNCONFIRMED_RELEASE_LABEL'


def test_doc_family_and_region_scope(evidence):
    anchor='https://blog.google/products/search/example/'
    assert official_doc(anchor,'https://support.google.com/websearch/answer/16859283?hl=en')
    assert not official_doc(anchor,'https://support.google.com.evil.example/websearch/answer/16859283?hl=en')
    e=synthetic_source(evidence); names={x['entity'] for x in restrictions([e])}
    assert {'Canvas','Google Calendar','Google Drive'} <= names
    assert availability_issues([('section_1','Sử dụng Canvas để lập kế hoạch.')],[e])
    assert not availability_issues([('section_1','Sử dụng Canvas chỉ dành cho người dùng tại Hoa Kỳ bằng tiếng Anh.')],[e])


def test_ai_summary_not_primary_evidence():
    body=b'<article><h1>News</h1><p>This content is generated by Google AI</p><p>Unsupported automatic action</p><p>Summaries were generated by Google AI</p><p>Official text only describes reading.</p></article>'
    text=extract_page(body,10000)['text']; assert 'Unsupported automatic action' not in text and 'Official text only' in text


def test_internal_link_must_resolve_to_real_title(production,topic,article,brief):
    base=production.target_website; good=base+'/2026/12/example-ai-quy-trinh-ghi-chu-khac.html'; bad=base+'/2026/12/invalid-ai-ghi-chu.html'; report={}
    class Fetch:
        def get(self,url):
            if url==bad:return base,b'<html>wrong page</html>',{}
            return url,('<html><head><title>Example AI: Cách tổ chức ghi chú nghiên cứu</title></head><article><p>'+('Example AI quy trình ghi chú nghiên cứu với tài liệu phù hợp. '*10)+'</p></article></html>').encode(),{}
    result=verify_internal_links(topic,[],[good,bad],Fetch(),production,article,brief,report)
    assert len(result)==1 and result[0]['title']=='Example AI: Cách tổ chức ghi chú nghiên cứu' and result[0]['url']==good
    assert report['internal_link_checks'][1]['status']=='omitted'


def test_strict_live_config_no_weakening(production):
    enforce_live_policy(production)
    for update in ({'min_article_quality_score':89},{'min_accuracy_score':17},{'prompt_runtime_tests':False},{'prompt_format_policy':'legacy'},{'editorial_depth_profile':'standard'}):
        with pytest.raises(ConfigError):enforce_live_policy(production.model_copy(update=update))


def test_failed_judge_cannot_approve(root,production,topic,article,brief,evidence):
    from src.ai import AIError
    class Judge:
        run_id='strict-fail'; report={}; stage=''
        def ask(self,*a,**k):raise AIError('Invalid or missing review response')
    r,errors=run_audit(root,production,topic,article,[evidence],brief,Judge(),lambda *a:{},lambda *a:None)
    assert not r['passed'] and errors and r['issues'][0]['code']=='RELEASE_AUDIT_INCOMPLETE'


def test_missing_feature_records_for_real_article(topic,evidence):
    a,_=incident(); ev=[synthetic_source(evidence)]; b=mock_pass(a,ev,topic)
    assert 'FEATURE_SCOPE_MISSING' in codes(a,ev,[b])
    from src.strict_release import named_features
    assert {'AI Mode','Canvas','Google Calendar','Google Wallet','Personal Intelligence','Plaid'} <= set(named_features(a,ev))
