"""Editorial integrity protocol tests. Semantic verdicts are injected, not live AI results."""
from dataclasses import replace
import json
import pytest
from src.integrity import article_manifest, integrity_errors, overlap_report, verify_plan
from src.schemas import EditorialPlan, IntegrityReview, WorkflowStep
from src.editorial import export, quality_markdown
from src.main import pipeline, report_base
from src.storage import State
from integrity_fixtures import mock_plan, mock_integrity, render_review
from test_ai import Fake
from test_recovery_v21 import ARGS, configure


def plan_for(brief):
    return EditorialPlan.model_validate(mock_plan({'research_brief':brief.model_dump()}))


def test_prewrite_missing_and_duplicate_findings(brief,topic,evidence,second_evidence,config):
    plan=plan_for(brief); plan.finding_assessments[1].finding_index=0
    _,errors=verify_plan(plan,brief,topic,[evidence,second_evidence],config[0])
    assert 'Prewrite audit must assess each finding exactly once' in errors


def test_prewrite_qualifies_without_replacing_evidence(brief,topic,evidence,second_evidence,config):
    plan=plan_for(brief); item=plan.finding_assessments[0]
    item.verdict='qualified'; item.safe_statement='Tài liệu mô tả khả năng tổ chức ghi chú theo dự án.'
    item.boundary='Không xác nhận chất lượng thực tế khi triển khai ngoài ví dụ.'
    result,errors=verify_plan(plan,brief,topic,[evidence,second_evidence],config[0])
    assert not errors
    assert result.findings[0].statement==item.safe_statement and result.findings[0].certainty=='qualified'
    assert result.findings[0].excerpt==brief.findings[0].excerpt and item.boundary in result.uncertainties
    assert result.findings[0].excerpt_source_id==brief.findings[0].excerpt_source_id
    assert brief.findings[0].certainty=='verified'


def test_prewrite_unsupported_cannot_count_toward_coverage(brief,topic,evidence,second_evidence,config):
    plan=plan_for(brief); plan.finding_assessments[2].verdict='unsupported'
    result,errors=verify_plan(plan,brief,topic,[evidence,second_evidence],config[0])
    assert len(result.findings)==2 and brief.findings[2].statement in result.excluded_claims
    assert any('three distinct' in x for x in errors)


def test_prewrite_conflicting_fact_not_promoted(brief,topic,evidence,second_evidence,config):
    brief.findings[0].certainty='conflicting'
    _,errors=verify_plan(plan_for(brief),brief,topic,[evidence,second_evidence],config[0])
    assert any('Conflicting finding' in x for x in errors)


def test_prewrite_rejection_never_calls_writer(root,evidence,second_evidence,brief,monkeypatch):
    configure(monkeypatch,[evidence,second_evidence])
    def bad(data):
        result=mock_plan(data)
        for x in result['finding_assessments']: x['verdict']='unsupported'
        return result
    from src.selection import select_candidates
    monkeypatch.setattr('src.main.select_candidates',lambda *args,**kwargs:select_candidates(*args,**kwargs)[:1])
    fake=Fake([brief.model_dump_json()],plan_reply=bad); report=report_base('bad-plan','full')
    pipeline(root,ARGS,'bad-plan',report,ai_client=fake,fetcher=object())
    assert report['generated_articles']==0 and report['status']=='QUALITY_REJECTED'
    assert [x['stage'] for x in report['stage_progress']]==['research_brief','prewrite_integrity']
    assert not list((root/'output').rglob('article.html'))


@pytest.mark.parametrize('change,expected',[
    ('missing_fact','missing or duplicating claim IDs'),
    ('missing_block','missing or duplicating reader-facing block IDs'),
    ('overstatement','Integrity claim not supported'),
    ('derivative','Integrity block needs revision'),
    ('false_anchor','Missing grounded editorial argument'),
    ('duplicate_anchor','anchors must be distinct'),
    ('reference_only','Original contribution must be in a synthesis block'),
    ('unmapped_fact','Integrity issue requires correction'),
])
def test_integrity_rejects_incomplete_or_negative_review(long_article,change,expected):
    manifest=article_manifest(long_article); data=mock_integrity(manifest)
    if change=='missing_fact': data['fact_checks'].pop()
    if change=='missing_block': data['block_checks'].pop()
    if change=='overstatement': data['fact_checks'][0]['verdict']='overstated'
    if change=='derivative': data['block_checks'][0]['source_use']='derivative'
    if change=='false_anchor': data['thesis']['excerpt']='Một đoạn văn chưa hề xuất hiện trong nội dung của bài.'
    if change=='duplicate_anchor': data['counterargument']=data['thesis'].copy()
    if change=='reference_only':
        for b in data['block_checks']:
            if b['block_id']==data['original_contribution']['block_id']: b['source_use']='technical_reference'
    if change=='unmapped_fact': data['issues']=[{'block_id':'intro','excerpt':long_article.introduction,'reason':'Unsupported assertion (synthetic audit verdict).','correction':'Remove the assertion.'}]
    assert any(expected in x for x in integrity_errors(IntegrityReview.model_validate(data),manifest))


def test_overlap_combines_fragments_and_excludes_code(long_article,evidence,second_evidence):
    # Each contiguous copied span is shorter than the legacy 20-token threshold.
    chunks=[' '.join(f'fragment{j}word{i}' for i in range(16)) for j in range(5)]
    a=long_article.model_copy(deep=True); a.introduction='\n\n'.join(chunks); a.conclusion='Kết luận ngắn.'; a.sections=[]
    sources=[replace(evidence,text=' unrelated separator '.join(chunks[:3])),replace(second_evidence,text=' unrelated separator '.join(chunks[3:]))]
    overlap=overlap_report(a,sources)
    assert overlap['matched_tokens']==80 and len(overlap['sources'])==2 and overlap['errors']
    a.introduction='Ví dụ minh họa.\n\n```text\n'+'\n'.join(chunks)+'\n```'
    assert overlap_report(a,sources)['matched_tokens']==0


def test_ready_export_requires_current_integrity(root,config,topic,long_article,evidence,second_evidence):
    def save(a,r): return export(root,config[0],topic,a,[evidence,second_evidence],90,r,[],[],900,[])
    with pytest.raises(ValueError,match='passing integrity audit'): save(long_article,{'gate_passed':True,'quality_score':100})
    report=render_review(long_article,{'quality_score':100})
    changed=long_article.model_copy(deep=True); changed.conclusion+=' Nội dung sửa sau kiểm tra.'
    with pytest.raises(ValueError,match='exact article'): save(changed,report)
    report['integrity_audit']['fact_checks'].pop()
    with pytest.raises(ValueError,match='incomplete'): save(long_article,report)
    assert not list((root/'output').rglob('article.html'))


def test_high_score_does_not_override_semantic_rejection(root,evidence,second_evidence,brief,long_article,review,monkeypatch):
    configure(monkeypatch,[evidence,second_evidence]); r=report_base('integrity-reject','full')
    def bad(data):
        result=mock_integrity(data); result['fact_checks'][0]['verdict']='overstated'; return result
    fixed=long_article.model_copy(deep=True); fixed.conclusion+=' Điều kiện áp dụng cần kiểm tra riêng.'
    fake=Fake([brief.model_dump_json(),long_article.model_dump_json(),review.model_dump_json(),long_article.model_dump_json(),review.model_dump_json(),fixed.model_dump_json(),review.model_dump_json()],integrity_reply=bad)
    pipeline(root,ARGS,'integrity-reject',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==0 and r['quality_gate_results'][0]['score']==100
    assert r['quality_gate_results'][0]['status']=='rejected' and not r['integrity_reviews'][-1]['passed']
    assert not list((root/'output').rglob('article.html')) and not State(root).data['history']


def test_targeted_repair_reaudits_and_exports(root,evidence,second_evidence,brief,long_article,review,monkeypatch):
    configure(monkeypatch,[evidence,second_evidence]); r=report_base('integrity-repair','full')
    revised=long_article.model_copy(deep=True); revised.conclusion+=' Điều kiện mới được giải thích trong bản sửa.'
    def audit(data):
        result=mock_integrity(data)
        if data['article_digest']==article_manifest(long_article)['article_digest']:
            result['fact_checks'][0]['verdict']='overstated'
        return result
    fake=Fake([brief.model_dump_json(),long_article.model_dump_json(),review.model_dump_json(),long_article.model_dump_json(),review.model_dump_json(),revised.model_dump_json(),review.model_dump_json()],integrity_reply=audit)
    pipeline(root,ARGS,'integrity-repair',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1 and [x['passed'] for x in r['integrity_reviews']]==[False,True]
    dest=root/r['ready_output_paths'][0]
    assert (dest/'article.md').is_file() and (dest/'article.html').is_file()
    report=json.loads((dest/'quality-report.json').read_text())
    assert report['review']['integrity_audit']['article_digest']==article_manifest(revised)['article_digest']
    assert report['review']['editorial_plan'] and report['review']['content_audit']['source_overlap']
    assert 'Đối chứng trước khi viết' in quality_markdown(report)
    assert json.loads((dest/'metadata.json').read_text())['integrity_review_passed']
