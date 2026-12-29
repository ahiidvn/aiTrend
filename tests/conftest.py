import shutil
from pathlib import Path
import pytest
from src.config import ROOT,load_config
from src.collect import Evidence
from src.schemas import Topic,TopicScores,Article,Claim,Section,Review,QualityScores,ResearchBrief,ResearchFinding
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
    return Evidence('evidence01','https://example.com/product','Example AI research workspace official notes','Example Labs','official','platforms',True,95,stamp(),None,stamp(),'Public organization',text,100,signal_type='github_repository_stars')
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

@pytest.fixture
def second_evidence():
    return Evidence('evidence02','https://independent.example.org/research','Example AI research workspace independent analysis','Independent Research','independent','platforms',False,85,stamp(),None,stamp(),'Research group','Example AI research workspace supports a manual export workflow. The independent article compares the organization of project notes. Its discussion emphasizes portability, review and manual verification before sharing. '+('The research method separates source notes from proposed actions and avoids assumptions about implementation. '*8),25,publisher='independent')

@pytest.fixture
def brief(evidence,second_evidence):
    return ResearchBrief(audience='Người nghiên cứu',reader_problem='Sắp xếp ghi chú',distinct_angle='Kiểm tra nguồn và chuyển giao',findings=[ResearchFinding(statement='Tổ chức ghi chú dự án',evidence_ids=[evidence.id],excerpt='Users can organize notes in a project.',excerpt_source_id=evidence.id,certainty='verified'),ResearchFinding(statement='Tính năng ở preview',evidence_ids=[evidence.id],excerpt='The feature is currently in preview.',excerpt_source_id=evidence.id,certainty='verified'),ResearchFinding(statement='Có quy trình xuất thủ công',evidence_ids=[second_evidence.id],excerpt='Example AI research workspace supports a manual export workflow.',excerpt_source_id=second_evidence.id,certainty='verified')],uncertainties=['Chưa thử sản phẩm'],outline=['Bối cảnh','Tổ chức','Xuất','Nghiệm thu'],practical_examples=['Minh họa ghi chú và bản xuất'],editorial_risks=['Preview'],source_assessment='Hai nhà xuất bản',workflow_goal='',workflow_plan=[],trend_assessment='Chỉ tín hiệu quan sát')

@pytest.fixture
def long_article(article,second_evidence):
    # Distinct simulated prose for structural tests; no live editorial claims.
    paragraphs=[
        'Để bắt đầu, xác định câu hỏi nghiên cứu cụ thể, phạm vi tài liệu và thời hạn hoàn thành. Phân chia hồ sơ thành nhóm nguồn gốc, ghi chú phân tích và nội dung cần xác minh. Trong ví dụ minh họa, người đọc chọn ba tài liệu về một chủ đề kỹ thuật, ghi ngày truy cập rồi phân loại luận điểm theo mức độ chắc chắn. Mỗi ghi chú cần liên kết lại với bằng chứng để tránh nhầm suy luận với dữ kiện. ',
        'Tiếp theo, xây dựng một quy trình xử lý thông tin. Ghi rõ mục tiêu của từng tác vụ, người chịu trách nhiệm, định dạng kết quả mong đợi và điều kiện chuyển sang bước sau. Khi phát hiện dữ liệu thiếu, đánh dấu khoảng trống thay vì yêu cầu hệ thống tự phỏng đoán. Với dữ liệu nhạy cảm, chỉ sử dụng nội dung được phép chia sẻ. Xem lại các câu hỏi còn bỏ ngỏ trước khi chuyển qua phần phân tích. ',
        'Ở giai đoạn chuyển giao, lựa chọn định dạng lưu trữ có thể đọc được mà không phụ thuộc một công cụ cụ thể. Đặt tên tệp thống nhất, tránh dùng thông tin cá nhân trong tiêu đề, lưu phiên bản và kiểm tra tính đầy đủ của tài liệu. Ví dụ, một bản ghi chú có thể chứa danh mục nguồn, giải thích thuật ngữ, kết quả tổng hợp và các quyết định còn chờ. Đừng mặc định thao tác xuất tự động có sẵn. ',
        'Cuối cùng, đánh giá chất lượng kết quả bằng tiêu chí cụ thể. Kiểm tra liệu tài liệu có trả lời câu hỏi ban đầu, phân biệt thông tin được kiểm chứng với nhận định, và trình bày đúng phạm vi. So sánh với bản ghi nguồn, rà soát mục trùng lặp, sửa các câu mơ hồ và yêu cầu người biên tập kiểm tra lần cuối. Nếu điều kiện thực tế khác ví dụ, hãy điều chỉnh các bước thay vì coi mẫu là quy trình bắt buộc. '
    ]
    claim=Claim(claim='Nguồn phân tích mô tả xuất thủ công.',source_id=second_evidence.id,excerpt='Example AI research workspace supports a manual export workflow.')
    article.sections=[Section(heading=f'Phần {i+1}',markdown=para+para.replace('người đọc','nhóm nghiên cứu').replace('ví dụ','tình huống')+' Trong tình huống minh họa này, hãy ghi lại quyết định, lý do lựa chọn và tiêu chí cần xem xét để người khác có thể tiếp tục công việc.',claims=[claim] if i==2 else []) for i,para in enumerate(paragraphs)]
    return article
