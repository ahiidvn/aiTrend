from integrity_fixtures import render_review
from dataclasses import replace
import json
from bs4 import BeautifulSoup
from src.research import diverse_evidence,validate_brief,independent_sources,dossier_info
from src.editorial import validate_article,export
from src.schemas import WorkflowStep
from src.collect import items_for,extract_page
from src.main import evaluate
from src.intelligence import words
from test_ai import Fake


def test_independent_publishers_and_syndication(config,topic,evidence,second_evidence):
    s=config[0]
    same=replace(evidence,id='copy',url='https://mirror.example.net/repost',publisher='mirror')
    same_org=replace(second_evidence,id='other',url='https://example.com/another',publisher='example.com')
    assert independent_sources(diverse_evidence(topic,[evidence,same], [evidence,same,second_evidence],s))==2
    assert independent_sources([evidence,same_org])==1


def test_research_brief_grounded(config,topic,evidence,second_evidence,brief):
    assert not validate_brief(brief,topic,[evidence,second_evidence],config[0])
    brief.findings[0].excerpt='Quote invented from nothing'
    assert 'Research evidence excerpt is not grounded' in validate_brief(brief,topic,[evidence,second_evidence],config[0])


def test_brief_cannot_pad_sources(config,topic,evidence,second_evidence,brief):
    brief.findings[-1].excerpt_source_id=evidence.id
    brief.findings[-1].evidence_ids=[evidence.id,second_evidence.id]
    brief.findings[-1].excerpt='The documentation describes a manual export workflow.'
    assert 'Research brief lacks independent source coverage' in validate_brief(brief,topic,[evidence,second_evidence],config[0])


def test_prompt_workflow_blogger(root,config,topic,long_article,evidence,second_evidence,brief):
    s=config[0]; a=long_article; t=topic; t.category=a.category='prompts'; t.content_type='Prompt Workflow'
    assert any('three complete steps' in e for e in validate_article(a,t,[evidence,second_evidence],[],s=s)[0])
    for title,task in [('Lập kế hoạch','Phân tích câu hỏi và tạo dàn ý'),('Viết nháp','Viết bản nháp theo dàn ý'),('Nghiệm thu','Đối chiếu bản nháp với nguồn và sửa lỗi')]:
        a.workflow_steps.append(WorkflowStep(title=title,input='Kết quả bước trước hoặc dữ liệu được cung cấp',prompt=task+'. Dùng dữ liệu [INPUT: tài liệu] để thực hiện công việc; không phỏng đoán thông tin còn thiếu. Trình bày kết quả thành các mục dễ kiểm tra. Nêu tiêu chí đánh giá, ghi lại những giới hạn và cung cấp nội dung có thể chuyển sang bước sau.',expected_output='Tài liệu có cấu trúc',validation='Đối chiếu các tiêu chí của nhiệm vụ',handoff='Chuyển tài liệu sang bước tiếp theo hoặc nghiệm thu'))
    assert not validate_article(a,t,[evidence,second_evidence],[],s=s)[0]
    path=export(root,s,t,a,[evidence,second_evidence],90,render_review(a,{'quality_score':95}),[],[],len(words(a.introduction)),[],brief=brief)
    soup=BeautifulSoup((root/path/'article.html').read_text(),'html.parser')
    assert len(soup.find_all('pre'))==3 and '[INPUT: tài liệu]' in soup.get_text()
    assert len(json.loads((root/path/'research.json').read_text())['workflow_steps'])==3
    assert 'chưa được chạy thử' in soup.get_text()


def test_hn_prompt_query(config):
    s,sources,*_=config; source=next(x for x in sources if x.id=='hn_prompts')
    class F:
        def get(self,url):
            assert 'prompt+engineering' in url and 'numericFilters' in url
            return url,json.dumps({'hits':[{'title':'New prompt workflow','url':'https://example.com/prompt','points':38}]}).encode(),{}
    row=items_for(source,F(),s)[0]; assert row['signal_type']=='hacker_news_points' and row['signal']==38


def test_extraction_preserves_blocks():
    result=extract_page(b'<article><h2>Step 1</h2><p>Plan the work.</p><pre>one\ntwo</pre><h2>Step 2</h2><p>Check outputs.</p></article>',2000)
    assert 'Step 1\n\nPlan the work.' in result['text'] and 'one\ntwo' in result['text']


def test_quality_floor_even_high_total(config,topic,long_article,evidence,second_evidence,brief,review,root):
    review.scores.accuracy=17
    class Reviewer:
        def ask(self,*a,**k): return review
    q,errors,_,_=evaluate(root,config[0],topic,long_article,[evidence,second_evidence],brief,Reviewer(),[],config[3],'final_review')
    assert q['quality_score']==97 and any('accuracy score below' in e for e in errors)


def test_quality_report_readable(root,config,topic,article,evidence,review):
    review_data={**review.model_dump(),'quality_score':100,'required_threshold':90,'review_rounds':[{'stage':'draft_review','quality_score':91,'deterministic_errors':[]},{'stage':'final_review','quality_score':100,'deterministic_errors':[]}],'research_dossier':dossier_info([evidence])}
    path=export(root,config[0],topic,article,[evidence],91,render_review(article,review_data),[],[],800,[])
    report=(root/path/'quality-report.md').read_text()
    assert '100/100' in report and 'draft' in report and 'final' in report and 'Độ chính xác' in report
