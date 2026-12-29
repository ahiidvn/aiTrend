"""Test v2.7 with the production deep profile; mock provider responses only."""
import json,re
from dataclasses import replace
from pathlib import Path
import pytest,yaml
from src.depth import paragraphs,profile,measure,prompt_metrics,review_errors
from src.config import Settings,load_config,ROOT
from src.content_audit import audit_article
from src.completion import writing_contract,expand_if_needed
from src.editorial import validate_article,export,_code_urls_allowed,assemble
from src.schemas import Section,WorkflowStep,DepthPatch,SectionReplacement,IntegrityReview
from src.main import pipeline,report_base,checkpoint,prompt,bounded_data
from src.integrity import article_manifest
from src.collect import extract_page
from src.source_context import build_evidence_context
from src.intelligence import words
from integrity_fixtures import mock_integrity
from test_ai import Fake
from test_recovery_v21 import ARGS,configure
from test_completion_v25 import practical_steps

@pytest.fixture
def deep(config): return config[0].model_copy(update={'editorial_depth_profile':'deep'})

@pytest.fixture
def analyzed_topic(topic):
    topic.content_type='Technology Explained'; return topic

@pytest.fixture
def deep_article(long_article):
    # Synthetic prose with distinct subjects and paragraphs. This tests content
    # shape and the gate, not whether Gemini writes professionally in production.
    a=long_article.model_copy(deep=True)
    extras=[
        'Một hồ sơ nghiên cứu có giá trị khi người tiếp nhận hiểu được vì sao câu hỏi ban đầu quan trọng. Chẳng hạn, một nhóm đang cân nhắc đổi quy trình lưu tài liệu nên ghi riêng các yêu cầu về khả năng truy cập, thời gian tìm kiếm và chính sách lưu giữ. Đề xuất của bài là dùng một bảng quyết định có cột yêu cầu, điều kiện tối thiểu và vấn đề chưa rõ, rồi kiểm tra từng nguồn có giúp thu hẹp quyết định hay không. Cách làm này tránh biến danh sách tài liệu thành kho lưu trữ không phục vụ công việc. ',
        'Khi đọc một nhận định mâu thuẫn, ghi lại chính xác đối tượng được mô tả và điều kiện mà tài liệu đang áp dụng. Ví dụ, một hướng dẫn dành cho môi trường thử nghiệm không nhất thiết phản ánh môi trường sản xuất. Cần giữ hai ghi chú riêng, xác định điều kiện nào phù hợp với bài toán và ghi nhận vấn đề chưa giải quyết. Không nên trộn cả hai thành một phát biểu chung nghe có vẻ chắc chắn. Khi chuyển hồ sơ cho đồng nghiệp, cung cấp cả câu hỏi còn mở để họ không nhầm phần chưa biết với một kết luận cuối cùng. ',
        'Định dạng trao đổi có ảnh hưởng đến khả năng kiểm tra lại. Nếu mục tiêu là đọc và nhận xét, một tài liệu có tiêu đề rõ ràng cùng mã tham chiếu có thể đủ. Nếu nhóm cần xử lý tự động, nên thống nhất cấu trúc trường dữ liệu, quy tắc ký tự và cách nhận diện mục trùng. Các mẫu đề xuất ở đây là thiết kế độc lập, chưa xác nhận sản phẩm hỗ trợ tự động. Hãy kiểm tra một mẫu nhỏ trước khi chuyển toàn bộ hồ sơ. Việc làm này giảm công sửa khi định dạng đầu ra không đúng với nhu cầu phía nhận. ',
        'Một cách nghiệm thu khác là đặt người nhận vào tình huống không có tác giả bên cạnh. Cho họ đọc bản ghi và tìm một bằng chứng đã chọn, sau đó ghi lại đường dẫn truy xuất và những câu hỏi họ chưa thể tự trả lời. Nếu cần liên hệ tác giả để hiểu cả kết luận lẫn nguồn gốc, bản ghi chưa đủ rõ cho chuyển giao. Tuy nhiên, với ghi chú cá nhân dùng ngắn hạn, áp dụng toàn bộ quy trình có thể tạo thêm công việc không đáng có. Chọn mức kiểm tra theo mức độ quan trọng và khả năng xảy ra sai sót.'
    ]
    for sec,extra in zip(a.sections,extras): sec.markdown+='\n\n'+extra
    a.sections.extend([
      Section(heading='Thiết kế ranh giới giữa dữ kiện và quyết định',claims=[],markdown='Một lỗi dễ gặp khi nghiên cứu là biến bản ghi tài liệu thành quyết định chính thức mà không có bước phản biện. Ví dụ giả định, nhóm muốn thay đổi cách tổ chức ghi chú vì tài liệu hiện tại khó tìm. Thay vì bắt đầu bằng tên công cụ, hãy ghi rõ ai sẽ tìm dữ liệu, họ cần trả lời câu hỏi nào và điều kiện nào được coi là cải thiện. Dùng một vài tác vụ đại diện để thiết kế phép thử trước khi thay đổi toàn bộ quy trình.\n\nTách đầu ra thành ba phần: thông tin có thể kiểm chứng, giả định cần xác nhận và đề xuất hành động. Một phương án có thể phù hợp trong nhóm nhỏ nhưng gây khó khăn khi nhiều người phải cùng kiểm soát phiên bản. Phản biện hợp lý là quy trình kiểm tra mất thời gian; với tài liệu không quan trọng, cần giảm mức kiểm tra. Với hồ sơ phục vụ quyết định kỹ thuật, nên giữ dấu vết từ đề xuất trở về ghi chú ban đầu để có thể thay đổi quyết định khi dữ liệu mới xuất hiện.\n\nMẫu đầu ra do bài đề xuất gồm mã quyết định, câu hỏi, căn cứ, ngoại lệ, người duyệt và ngày cần xem lại. Mỗi mục nên mô tả điều gì khiến nhóm thay đổi lựa chọn. Người đọc có thể tạo mẫu trên một công cụ văn bản bất kỳ; không cần khẳng định sản phẩm có trường dữ liệu tương ứng.'),
      Section(heading='Lựa chọn mức độ kiểm soát theo mục đích sử dụng',claims=[],markdown='Không phải mọi ghi chú đều phải được xử lý như tài liệu chính thức. Với việc tự học, một bản ghi ngắn có thể giúp nhớ khái niệm và câu hỏi tiếp theo. Trong tình huống đó, quá nhiều trường bắt buộc có thể làm mất động lực ghi chép. Ngược lại, nếu tài liệu được dùng để bàn giao cho một nhóm khác, nên ưu tiên nguồn có thể truy cập lại và diễn giải rõ điều kiện áp dụng. Sự khác biệt này cho thấy lựa chọn quy trình cần xuất phát từ hậu quả của sai lệch, không chỉ từ số lượng chức năng công cụ cung cấp.\n\nĐể minh họa, chọn một bộ tài liệu kỹ thuật đã được phép chia sẻ, xây dựng hai phiên bản ghi chú: bản tối giản để tra cứu cá nhân và bản có bảng căn cứ để chuyển giao. Yêu cầu người nhận tìm lại luận điểm và đánh dấu nơi còn thiếu dữ kiện. Đây là thử nghiệm do bài đề xuất, không phải kết quả đã quan sát. Nếu bản tối giản đủ dùng cho nhiệm vụ ít rủi ro, không cần thêm bước không tạo giá trị. Nếu người nhận không hiểu phạm vi áp dụng, bổ sung thông tin ở chính mục gây hiểu nhầm thay vì kéo dài toàn bộ tài liệu.\n\nCuối cùng, ghi tiêu chí chấp nhận trước khi chọn công cụ: người dùng truy vết được dữ kiện quan trọng, biết cách xử lý ngoại lệ và có thể tiếp tục công việc từ bản bàn giao. Các yếu tố này giúp đánh giá giá trị thực tế của quy trình thay vì chỉ quan tâm đến giao diện hoặc số tính năng.')
    ])
    return a


def audit_reply(data):
    result=mock_integrity(data)
    result['depth_checks']=[{'block_id':b['block_id'],'verdict':'pass','excerpt':' '.join(b['text'].split()[:18]),'rationale':'Đánh giá giả lập để kiểm tra hợp đồng dữ liệu của một mục và khả năng truy vết đoạn văn.','missing':[]} for b in data['blocks'] if b['block_id'] in ('intro','conclusion') or b['block_id'].startswith(('section_','workflow_'))]
    # Fixture introduction/conclusion may be short; new deep fixtures use a
    # developed conclusion. The gate checks real excerpts and coverage.
    result['answer_checks']=[{'question_index':i,'block_id':'section_1','verdict':'answered','excerpt':' '.join(next(b['text'] for b in data['blocks'] if b['block_id']=='section_1').split()[:18]),'rationale':'Đánh giá giả lập xác nhận các trường câu trả lời và đoạn trích đúng phạm vi của fixture.'} for i,_ in enumerate(data['research_brief']['must_answer'])]
    return result


def test_default_production_is_deep(config):
    d=config[0].model_dump(); d.pop('editorial_depth_profile'); assert Settings.model_validate(d).editorial_depth_profile=='deep'


def test_only_real_paragraphs_count():
    text='### Heading not prose\n\nMột đoạn giải thích thực tế.\n\n- Danh sách không tính.\n- Dòng tiếp theo.\n\n```python\nprint("abc")\n```\n\n| col | value |\n|---|---|\n| a | b |\n\nĐoạn thứ hai **có nhấn mạnh**.'
    assert paragraphs(text)==['Một đoạn giải thích thực tế.','Đoạn thứ hai có nhấn mạnh.']


def test_sample_shape_rejected_even_if_old_gate_scores_high(deep,topic,long_article):
    topic.product='owner/tool'; topic.content_type='Practical Workflow'; topic.category='prompts'; long_article.category='prompts'; long_article.title='Hướng dẫn cài đặt công cụ AI'; long_article.sections=[Section(heading=f'Chi tiết {i}',markdown=' '.join(words(long_article.sections[i%4].markdown)[:n]),claims=[]) for i,n in enumerate([77,64,70,64,123,119])]
    long_article.workflow_steps=practical_steps('ai_prompt')
    m=measure(long_article,topic,deep)
    assert m['developed_sections']==0 and len(m['errors'])>=5
    assert 'Deep editorial prose insufficient' in audit_article(long_article,topic,deep)['errors']
    assert 'Repository installation title lacks a concrete executable command' in m['errors']


def test_four_example_prompts_are_structurally_complete(deep,topic):
    topic.content_type='Prompt Workflow'
    c=profile(topic,deep); examples=re.findall(r'```text\n(.*?)\n```',(ROOT/'docs/EXAMPLE-VIDEO-WORKFLOW-v2.7.md').read_text(),re.S)
    assert len(examples)==4 and all(prompt_metrics(x,c)['deficit']==0 for x in examples)
    assert all(260<=prompt_metrics(x,c)['words']<=450 for x in examples)
    assert prompt_metrics(examples[0].replace('[QUALITY CHECK]','[CHECK]'),c)['deficit']>0
    assert prompt_metrics(examples[0].replace('[INPUT:','[VALUE:'),c)['deficit']>0
    assert prompt_metrics(examples[0]+'\n[CONTEXT]\nDuplicate field.',c)['deficit']>0


def test_short_command_has_no_ai_length_floor(deep,topic,deep_article):
    topic.content_type='Practical Workflow'; deep_article.workflow_steps=practical_steps()
    for x in deep_article.workflow_steps:
        x.input='Môi trường kiểm thử riêng đã chuẩn bị và thư mục mã nguồn được xác định trước khi chạy.'
        x.expected_output='Các gói đã được đồng bộ theo tài liệu dự án, không có mã lỗi cài đặt.'
        x.validation='Đọc mã trả về, xem nhật ký lỗi và so sánh phiên bản đã cài với yêu cầu trong tài liệu.'
        x.handoff='Chỉ chuyển sang bước cấu hình sau khi các điều kiện được xác nhận.'
    assert all(x['prompt'] is None and not x['context_deficit'] for x in measure(deep_article,topic,deep)['workflow_steps'])


def test_url_in_exact_repository_clone_code_only(config,topic,long_article,evidence,second_evidence):
    repo=replace(evidence,url='https://github.com/example/tool')
    assert _code_urls_allowed('git clone https://github.com/example/tool.git',[repo])
    assert not _code_urls_allowed('git clone https://github.com/other/tool.git',[repo])
    long_article.sections[0].markdown+='\n\n```bash\ngit clone https://github.com/example/tool.git\n```'
    assert 'Unapproved URL or HTML in generated content' not in validate_article(long_article,topic,[repo,second_evidence],[],s=config[0])[0]
    long_article.sections[0].markdown+='\n\nhttps://github.com/example/tool'
    assert 'Unapproved URL or HTML in generated content' in validate_article(long_article,topic,[repo,second_evidence],[],s=config[0])[0]


def test_source_code_preserved_and_selected(evidence,topic):
    data=extract_page(b'<article><h2>Setup</h2><pre><span>pip</span> <span>install</span> -r requirements.txt\npython app.py</pre></article>',16000)
    command='pip install -r requirements.txt\npython app.py'
    assert command in data['text']
    ev=replace(evidence,text=('Introductory overview of the research product. '*140)+'\n\nSetup\n\n'+command)
    ctx=build_evidence_context([ev],1200,{'topic':topic.model_dump()})[0]
    assert command in ctx['technical_passages'] and command not in ctx['text']


def test_targeted_patch_replaces_weak_sections_only(root,deep,analyzed_topic,deep_article,brief,evidence,second_evidence):
    original=deep_article.model_copy(deep=True); original.sections[0].markdown='Tóm tắt ngắn.'
    class AI:
        run_id='depth-patch'; report=report_base(run_id,'full'); stage=''
        def ask(self,p,data,schema,**kwargs):
            assert 1 in data['target_section_indices']
            return DepthPatch(replacements=[SectionReplacement(index=1,section=deep_article.sections[0])],additional_sections=[],workflow_steps=[])
    ai=AI(); candidate,n=expand_if_needed(root,deep,analyzed_topic,original,[evidence,second_evidence],brief,ai,[],'draft',prompt,bounded_data,checkpoint)
    assert n==1 and ai.report['depth_completion_attempts'][0]['accepted']
    assert candidate.sections[0]==deep_article.sections[0] and candidate.sections[1:]==original.sections[1:]
    assert measure(candidate,analyzed_topic,deep)['deficit']<measure(original,analyzed_topic,deep)['deficit']


def test_unrequested_patch_rejected(root,deep,analyzed_topic,deep_article,brief,evidence,second_evidence):
    original=deep_article.model_copy(deep=True); original.sections[0].markdown='Tóm tắt ngắn.'
    class AI:
        run_id='depth-reject'; report=report_base(run_id,'full'); stage=''
        def ask(self,p,data,schema,**kwargs):
            bad=next(i for i in range(1,len(original.sections)+1) if i not in data['target_section_indices'])
            return DepthPatch(replacements=[SectionReplacement(index=bad,section=deep_article.sections[0])],additional_sections=[],workflow_steps=[])
    ai=AI(); result,n=expand_if_needed(root,deep,analyzed_topic,original,[evidence,second_evidence],brief,ai,[],'draft',prompt,bounded_data,checkpoint)
    assert result==original and n==1 and not ai.report['depth_completion_attempts'][0]['patch_valid']


def test_depth_audit_requires_every_section_and_question(deep_article,brief):
    # Make the short fixture conclusion a traceable sentence for this test.
    deep_article.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm.'
    manifest=article_manifest(deep_article); data={**manifest,'research_brief':brief.model_dump()}; check=audit_reply(data)
    assert not review_errors(IntegrityReview.model_validate(check),manifest,brief)
    check['answer_checks'][0]['verdict']='partial'; check['depth_checks'].pop()
    errors=review_errors(IntegrityReview.model_validate(check),manifest,brief)
    assert any('every section' in x for x in errors) and any('not substantively answered' in x for x in errors)


def test_deep_pipeline_exports_only_with_depth_review(root,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    path=root/'config/settings.yaml'; d=yaml.safe_load(path.read_text()); d.pop('editorial_depth_profile'); path.write_text(yaml.safe_dump(d))
    deep_article.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    configure(monkeypatch,[evidence,second_evidence]); r=report_base('v27-deep','full')
    fake=Fake([brief.model_dump_json(),deep_article.model_dump_json(),review.model_dump_json(),deep_article.model_dump_json(),review.model_dump_json()],integrity_reply=audit_reply)
    pipeline(root,ARGS,'v27-deep',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1,r['quality_gate_results']
    target=root/r['ready_output_paths'][0]; assert (target/'article.md').is_file() and (target/'article.html').is_file()
    saved=json.loads((target/'quality-report.json').read_text()); assert saved['review']['content_audit']['depth']['developed_sections']>=4
    assert saved['review']['integrity_audit']['depth_checks'] and saved['review']['integrity_audit']['answer_checks']
    assert 'Chiều sâu từng phần' in (target/'quality-report.md').read_text()
    assert saved['review']['gate_passed']


def test_deep_gate_overrides_100_score(root,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    path=root/'config/settings.yaml'; d=yaml.safe_load(path.read_text()); d.pop('editorial_depth_profile'); d['max_repairs']=0; path.write_text(yaml.safe_dump(d))
    short=deep_article.model_copy(deep=True)
    short.sections=short.sections[:4]
    for section in short.sections: section.markdown=' '.join(section.markdown.split()[:75])
    noop=DepthPatch(replacements=[],additional_sections=[],workflow_steps=[])
    configure(monkeypatch,[evidence,second_evidence]); r=report_base('v27-reject','full')
    fake=Fake([brief.model_dump_json(),short.model_dump_json(),noop.model_dump_json(),review.model_dump_json(),short.model_dump_json(),noop.model_dump_json(),review.model_dump_json()])
    pipeline(root,ARGS,'v27-reject',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==0 and not r['ready_output_paths']
    assert r['quality_gate_results'][0]['score']==100
    assert 'Deep editorial prose insufficient' in r['quality_gate_results'][0]['errors']
    assert not list((root/'output').rglob('article.html'))
    assert all(not x['accepted'] for x in r['depth_completion_attempts'])


def test_deep_patch_and_final_export(root,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    path=root/'config/settings.yaml'; d=yaml.safe_load(path.read_text()); d.pop('editorial_depth_profile'); path.write_text(yaml.safe_dump(d))
    deep_article.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    short=deep_article.model_copy(deep=True); short.sections[0].markdown='Mục còn thiếu diễn giải.'
    patch=DepthPatch(replacements=[SectionReplacement(index=1,section=deep_article.sections[0])],additional_sections=[],workflow_steps=[])
    configure(monkeypatch,[evidence,second_evidence]); r=report_base('v27-complete','full')
    fake=Fake([brief.model_dump_json(),short.model_dump_json(),patch.model_dump_json(),review.model_dump_json(),deep_article.model_dump_json(),review.model_dump_json()],integrity_reply=audit_reply)
    pipeline(root,ARGS,'v27-complete',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1,r['quality_gate_results']
    assert r['depth_completion_attempts'][0]['accepted']
    assert (root/r['ready_output_paths'][0]/'article.html').is_file()


def test_revision_feedback_keeps_blockers_not_duplicate_payload():
    from src.main import revision_feedback
    data={'gate_errors':['missing section'], 'content_audit':{'depth':{'narrative_words':900}},'writing_contract':{'depth_measurement':{}}, 'integrity_audit':{'issues':[{'reason':'Wrong claim'}],'errors':['bad'],'fact_checks':[{'verdict':'supported'},{'verdict':'unsupported'}],'depth_checks':[{'verdict':'pass','missing':[]},{'verdict':'revise','missing':['concrete example']}]}}
    result=revision_feedback(data)
    assert result['gate_errors']==['missing section'] and result['integrity_audit']['errors']==['bad']
    assert result['integrity_audit']['fact_checks']==[{'verdict':'unsupported'}]
    assert result['integrity_audit']['depth_checks']==[{'verdict':'revise','missing':['concrete example']}]
    assert 'content_audit' not in result and 'writing_contract' not in result
