import json
import shutil
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import pytest
import yaml
from src.config import ROOT,load_config
from src.collect import Evidence
from src.schemas import Topic,TopicScores,Article,Claim,Section,Review,QualityScores,ResearchBrief,ResearchFinding,CriterionNotes,ReaderValue,PublicationQA,QADecision
from src.storage import stamp

# Tests must never inherit production quota/history, repository variables or CI output paths.
TEST_CONFIG = Path(__file__).resolve().parent / 'fixtures' / 'config'
RUNTIME_ENV = (
    'GEMINI_API_KEY', 'GOOGLE_API_KEY', 'GITHUB_TOKEN', 'GH_TOKEN',
    'FREE_TIER_CONFIRMED', 'GEMINI_MODELS', 'MAX_REQUESTS_PER_RUN',
    'MAX_REQUESTS_PER_DAY', 'MAX_REQUESTS_PER_MINUTE', 'MAX_INPUT_TOKENS',
    'MAX_INPUT_TOKENS_PER_MINUTE', 'MAX_OUTPUT_TOKENS', 'MAX_RETRIES',
    'REQUEST_INTERVAL_SECONDS', 'GITHUB_RUN_ID', 'GITHUB_RUN_ATTEMPT',
    'GITHUB_STEP_SUMMARY', 'GITHUB_OUTPUT', 'GITHUB_ENV', 'GITHUB_PATH',
)

@pytest.fixture(autouse=True)
def isolated_runtime_env(monkeypatch):
    # Tests may explicitly set dummy variables or temporary output paths afterwards.
    for name in RUNTIME_ENV:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def virtual_provider_clock(monkeypatch):
    # All API calls in this suite are mocks. Advance the same provider clock
    # used by rate-limit checks instead of sleeping for wall-clock minutes.
    # Keep this isolated to src.ai; network/timeouts still use real clocks.
    from datetime import timedelta
    from types import SimpleNamespace
    from src import ai, storage
    clock=[storage.now()]
    def sleep(seconds):
        clock[0]+=timedelta(seconds=max(0.000001,seconds))
    monkeypatch.setattr(ai,'now',lambda:clock[0])
    monkeypatch.setattr(storage,'now',lambda:clock[0])
    monkeypatch.setattr(ai,'time',SimpleNamespace(sleep=sleep,monotonic=ai.time.monotonic))


def build_test_root(destination, project_root=ROOT):
    # Snapshot of default config for deterministic tests; actual repository config
    # and state are validated separately by the offline CLI in the workflow.
    shutil.copytree(TEST_CONFIG, destination / 'config')
    shutil.copytree(project_root / 'prompts', destination / 'prompts')
    model_file = destination / 'config/models.yaml'
    models = yaml.safe_load(model_file.read_text(encoding='utf-8'))
    # This is a test-only simulated review date, not a Free Tier verification.
    today = datetime.now(ZoneInfo('Asia/Ho_Chi_Minh')).date().isoformat()
    for entry in models['allowlist'].values():
        entry['verified_at'] = today
    model_file.write_text(yaml.safe_dump(models, sort_keys=False), encoding='utf-8')
    (destination / 'state').mkdir()
    fresh = {'version': 1, 'history': [], 'pending': [], 'sources': {},
             'processed': {}, 'quota': {}, 'cache': {}}
    (destination / 'state/state.json').write_text(json.dumps(fresh), encoding='utf-8')
    for name in ('output', 'rejected', 'reports'):
        (destination / name).mkdir()
    return destination

@pytest.fixture
def root(tmp_path):
    return build_test_root(tmp_path)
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
def review(): return Review(publication_qa=PublicationQA(**{k:QADecision(verdict="pass",block_id="intro",reason="Synthetic fixture: this check is explicitly simulated for pipeline tests.") for k in PublicationQA.model_fields}),scores=QualityScores(accuracy=20,sources=15,depth=15,utility=15,originality=10,seo=10,vietnamese=10,formatting=5),supported=True,original=True,fake_experience=False,factual_issues=[],issues=[],improvements=[],criterion_notes=CriterionNotes(accuracy='Dữ kiện mô phỏng được ánh xạ vào đúng nguồn.',sources='Hai tài liệu mô phỏng bổ sung bối cảnh nghiên cứu.',depth='Các phần giải thích phương pháp ghi chú và chuyển giao.',utility='Có ví dụ và tiêu chí kiểm tra kết quả.',originality='Tình huống minh họa có đóng góp riêng.',seo='Tiêu đề phản ánh chủ đề và mục đích tìm kiếm.',vietnamese='Các đoạn giải thích dùng tiếng Việt rõ ràng.',formatting='Phần hướng dẫn có cấu trúc Markdown hợp lệ.'),reader_value=ReaderValue(answer_complete=True,specific_analysis=True,actionable=True,coherent=True,natural_language=True,metadata_faithful=True),blocking_issues=[])

@pytest.fixture
def second_evidence():
    return Evidence('evidence02','https://independent.example.org/research','Example AI research workspace independent analysis','Independent Research','independent','platforms',False,85,stamp(),None,stamp(),'Research group','Example AI research workspace supports a manual export workflow. The independent article compares the organization of project notes. Its discussion emphasizes portability, review and manual verification before sharing. '+('The research method separates source notes from proposed actions and avoids assumptions about implementation. '*8),25,publisher='independent')

@pytest.fixture
def brief(evidence,second_evidence):
    return ResearchBrief(audience='Người nghiên cứu',reader_problem='Sắp xếp ghi chú',distinct_angle='Kiểm tra nguồn và chuyển giao',findings=[ResearchFinding(statement='Tổ chức ghi chú dự án',evidence_ids=[evidence.id],excerpt='Users can organize notes in a project.',excerpt_source_id=evidence.id,certainty='verified'),ResearchFinding(statement='Tính năng ở preview',evidence_ids=[evidence.id],excerpt='The feature is currently in preview.',excerpt_source_id=evidence.id,certainty='verified'),ResearchFinding(statement='Có quy trình xuất thủ công',evidence_ids=[second_evidence.id],excerpt='Example AI research workspace supports a manual export workflow.',excerpt_source_id=second_evidence.id,certainty='verified')],uncertainties=['Chưa thử sản phẩm'],outline=['Bối cảnh','Tổ chức','Xuất','Nghiệm thu'],practical_examples=['Minh họa ghi chú và bản xuất'],editorial_risks=['Preview'],source_assessment='Hai nhà xuất bản',workflow_goal='',workflow_plan=[],trend_assessment='Chỉ tín hiệu quan sát',reader_outcome='Tạo hồ sơ ghi chú có thể chuyển giao và kiểm tra',must_answer=['Tổ chức ghi chú như thế nào?', 'Kiểm tra bản xuất trước khi chuyển giao ra sao?'],practical_scenario='Ba tài liệu kỹ thuật, bản ghi nguồn và bản xuất ghi chú để rà soát',verification_plan='Đối chiếu câu hỏi ban đầu và kiểm tra từng ghi chú với nguồn trước khi chuyển giao',excluded_claims=['Không khẳng định đã dùng thử hoặc có xuất tự động'],seo_primary_keyword='Example AI',seo_secondary_keywords=['quy trình ghi chú nghiên cứu'],seo_search_intent='Tutorial')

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
    expansions=[
        'Chẳng hạn, đặt câu hỏi liệu một quy trình tổng hợp tin có bỏ sót tài liệu gốc hay không. Tạo mẫu ghi gồm tên tài liệu, tác giả, câu hỏi cần giải đáp, đoạn dẫn chứng, và nhận định của nhóm. Nếu chưa tìm được ngày xuất bản, để trống trường đó và ghi rõ cần kiểm tra. Đặt một mã riêng cho từng nguồn để thuận tiện truy vết. Mục tiêu của mẫu không phải thu thập càng nhiều càng tốt mà là giữ được mối liên hệ giữa câu hỏi và thông tin có ích.',
        'Một cách minh họa là chuyển danh mục tài liệu sang bản tóm tắt theo từng chủ đề. Đầu vào gồm ghi chú và mã nguồn đã lập ở phần trước. Đầu ra dự kiến là bảng các luận điểm, nguồn hỗ trợ và câu hỏi chưa giải quyết. Nếu hai tài liệu mâu thuẫn, ghi lại cả hai cách diễn giải thay vì chọn kết luận có vẻ thuận tiện hơn. Chỉ chuyển sang khâu tổng hợp khi từng kết luận chính đã có lý do rõ ràng và không còn thông tin chưa kiểm chứng bị trình bày như dữ kiện.',
        'Nguồn phân tích mô tả quy trình xuất thủ công. Khi áp dụng minh họa, nhóm có thể chuẩn bị một bản Markdown làm đầu ra, lưu kèm danh mục nguồn và bảng các điểm cần quyết định. Sau khi lưu, mở lại bản ghi bằng trình đọc khác để xác nhận chữ tiếng Việt, tiêu đề và đường dẫn không bị mất. Nếu công cụ không hỗ trợ định dạng mong muốn, cân nhắc sao chép dữ liệu được phép sử dụng theo phương pháp thủ công. Việc lựa chọn định dạng cần dựa vào mục đích trao đổi, không phải giả định về một nút bấm cụ thể.',
        'Tại bước nghiệm thu, dùng danh sách câu hỏi ban đầu làm tiêu chuẩn. Kiểm tra xem mỗi câu trả lời có dẫn về nguồn hay không và người nhận có thể tìm lại ghi chú tương ứng. Đánh dấu riêng những nội dung còn đang tranh luận. Nếu một luận điểm không có bằng chứng, sửa phạm vi hoặc loại bỏ trước khi chia sẻ. Kết quả mong đợi là tài liệu đủ rõ để đồng nghiệp tiếp nhận mà không phải hỏi lại vì thiếu thông tin. Đây là quy trình đề xuất, không phải xác nhận đã thử trên sản phẩm.'
    ]
    headings=['Lập hồ sơ tài liệu và câu hỏi nghiên cứu','Tổ chức luận điểm và kiểm tra nguồn','Chuyển giao ghi chú bằng định dạng phù hợp','Nghiệm thu hồ sơ trước khi chia sẻ']
    article.sections=[Section(heading=headings[i],markdown=para+'\n\n'+expansions[i],claims=[claim] if i==2 else []) for i,para in enumerate(paragraphs)]
    return article
