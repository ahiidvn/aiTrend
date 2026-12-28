import shutil
from pathlib import Path
import pytest
from src.config import ROOT,load_config
from src.collect import Evidence
from src.schemas import Topic,TopicScores,Article,Claim,Section,Review,QualityScores
from src.storage import stamp

@pytest.fixture
def root(tmp_path):
    for name in ('config','prompts','state'): shutil.copytree(ROOT/name,tmp_path/name)
    for name in ('output','rejected','reports'): (tmp_path/name).mkdir()
    return tmp_path
@pytest.fixture
def config(root): return load_config(root)
@pytest.fixture
def evidence():
    text='The example product offers a configurable research workspace. Users can organize notes in a project. The feature is currently in preview. The documentation describes a manual export workflow. '+('Different factual context is provided for editorial research. '*15)
    return Evidence('evidence01','https://example.com/product','Example product official notes','Example Labs','official','platforms',True,95,stamp(),None,stamp(),'Public organization',text,100)
@pytest.fixture
def topic(evidence):
    return Topic(product='Example AI',event='Research workspace preview',feature='Research workspace',event_date=stamp(),release_status='preview',title='Tìm hiểu Example AI',category='platforms',content_type='Practical Workflow',search_intent='Tutorial',primary_keyword='Example AI',secondary_keywords=['AI workspace'],semantic_keywords=['ghi chú'],long_tail_keywords=['cách tổ chức ghi chú'],related_entities=['Example AI'],user_questions=['Dùng như thế nào?'],angle='Quy trình tổ chức ghi chú',evidence_ids=[evidence.id],scores=TopicScores(freshness=20,trend=15,utility=20,search_intent=15,reliability=15,originality=10,depth=5),rationale='Ví dụ có căn cứ')
@pytest.fixture
def article(evidence):
    claim=Claim(claim='Công cụ hỗ trợ tổ chức ghi chú theo dự án.',source_id=evidence.id,excerpt='Users can organize notes in a project.')
    paragraphs=[]
    for i in range(3):
        paragraphs.append(' '.join([f'Với bước {i+1}, người đọc có thể cân nhắc cách xây dựng quy trình minh họa theo nhu cầu riêng, kiểm tra thông tin và lựa chọn phương pháp phù hợp. ']*6))
    return Article(title='Example AI: cách xây dựng quy trình ghi chú nghiên cứu',seo_title='Example AI: cách xây dựng quy trình ghi chú nghiên cứu',description='Hướng dẫn phân tích cách tổ chức ghi chú nghiên cứu với Example AI, các bước minh họa, giới hạn của bản preview và những lưu ý khi bắt đầu sử dụng.',slug='example-ai-quy-trinh-ghi-chu',category='platforms',tags=['AI','Workflow'],summary='Quy trình minh họa cho nghiên cứu.',introduction='Công cụ hỗ trợ tổ chức ghi chú theo dự án. Đây là ví dụ minh họa.',introduction_claims=[claim],sections=[Section(heading=f'Bước {i+1}',markdown=para,claims=[claim] if i==0 else []) for i,para in enumerate(paragraphs)],conclusion='Hãy kiểm tra tài liệu trước khi áp dụng.',conclusion_claims=[],limitations=['Bản preview; cần xác minh trước khi áp dụng.'],editorial_notes=['Dữ liệu giả lập dành cho test.'])
@pytest.fixture
def review(): return Review(scores=QualityScores(accuracy=20,sources=15,depth=15,utility=15,originality=10,seo=10,vietnamese=10,formatting=5),supported=True,original=True,fake_experience=False,factual_issues=[],issues=[],improvements=[])
