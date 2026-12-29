"""Synthetic provider replies used only to exercise workflow, not quality evidence."""
from src.integrity import article_manifest


def mock_plan(data):
    return {'thesis':'Chọn cách tổ chức ghi chú dựa trên yêu cầu kiểm tra nguồn trước khi chia sẻ.',
            'reader_decision':'Độc giả quyết định có cần quy trình kiểm tra thủ công trước khi dùng công cụ.',
            'counterargument':'Quy trình kiểm tra tốn thời gian và có thể không cần cho ghi chú cá nhân ngắn.',
            'tradeoff':'Cân đối công sức kiểm tra với rủi ro sai lệch dữ liệu trong hồ sơ.',
            'original_contribution':'Đề xuất một mẫu ghi nguồn và phương pháp nghiệm thu cho hồ sơ minh họa.',
            'verification_method':'Đối chiếu từng ghi chú với tài liệu nguồn và kiểm tra bản xuất thủ công.',
            'finding_assessments':[{'finding_index':i,'verdict':'supported','safe_statement':'','boundary':'','rationale':'Dữ kiện kiểm thử giả lập đã có đoạn nguồn tương ứng.'} for i,_ in enumerate(data['research_brief']['findings'])],
            'excluded_claims':[]}


def mock_integrity(data):
    candidates=[x for x in data['blocks'] if x['block_id'].startswith('section_') or x['block_id']=='intro']
    anchors=[]
    for b in candidates:
        # For deterministic fixtures, take a contiguous span, not an assessment
        # of the real literary value of the test article.
        text=' '.join(b['text'].split())
        if len(text.split())>=12: anchors.append({'block_id':b['block_id'],'excerpt':' '.join(text.split()[:18]),'rationale':'Đoạn văn mô phỏng dùng để kiểm thử ánh xạ và quy trình.'})
    if len(anchors)<4:
        raise AssertionError('Test article needs four anchored spans')
    return {'fact_checks':[{'claim_id':x['claim_id'],'verdict':'supported','rationale':'Tuyên bố mô phỏng có nguồn tương ứng trong fixture.'} for x in data['claims']],
            'block_checks':[{'block_id':x['block_id'],'verdict':'pass','source_use':'original_synthesis','rationale':'Khối nội dung mô phỏng được kiểm tra trong bộ test.'} for x in data['blocks']],
            **dict(zip(('thesis','counterargument','conditional_judgment','original_contribution'),anchors)), 'issues':[]}


def render_review(article,review):
    manifest=article_manifest(article)
    return {**review,'gate_passed':True,'integrity_audit':{**mock_integrity(manifest),'article_digest':manifest['article_digest'],'passed':True,'errors':[]}}
