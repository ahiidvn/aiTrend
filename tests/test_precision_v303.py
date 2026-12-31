"""Replay the three distinct failure modes in report 52531799878-1.
All provider verdicts and HTTP responses are simulated, not real approvals.
"""
import json
from dataclasses import replace
from types import SimpleNamespace
import pytest
import yaml
from src.schemas import Article, Claim
from src.precision_repair import (article_anchors, ClaimSelectionPatch, ProseAdditionPatch,
    repair_claims, append_prose)
from src.audit_completion import CoveragePatch
from src.integrity import article_manifest
from src.depth import measure, paragraphs
from src.editorial import validate_claims
from src.main import report_base, prompt, bounded_data, checkpoint, pipeline
from src.network import Fetcher, FetchError
from test_integrity_recovery_v301 import AuditAI, case, run, patch_reply, complete_audit
from test_depth_v27 import deep_article, analyzed_topic, audit_reply
from test_adaptive_v30 import step, plan as trial_plan, output as trial_output, verdict as trial_verdict
from test_ai import Fake
from test_recovery_v21 import configure, ARGS
from src.selection import make_topic
from src.intelligence import words

# The exact failure shape seen in state(6): an English source quote instead of
# the reader-facing Vietnamese block. The article fixture is independent.
BAD_ANSWER='Voice chat is a two-way conversation where the agent answers out loud. Dictation still turns your speech into text'
RATIONALE='Đánh giá giả lập chọn đoạn văn đúng phạm vi để kiểm tra quy tắc truy vết của ứng dụng.'

def missing_one(data):
    audit=audit_reply(data)
    audit['answer_checks'][1]['excerpt']=BAD_ANSWER
    return audit

def anchor_reply(data):
    p=patch_reply(data)
    if data['requested_group'] in ('answer_checks','depth_checks'):
        for row in p[data['requested_group']]:
            row['excerpt']=next(x['anchor_id'] for x in data['article_anchors'] if x['block_id']==row['block_id'])
            row['rationale']=RATIONALE
    return p


def test_one_missing_reader_anchor_resolved_to_verbatim(case):
    a=case[3]; before=a.model_dump(); ai=AuditAI('v303-one-answer',patch=anchor_reply,base=missing_one)
    result,errors=run(case,ai)
    assert not errors and result['passed'] and result['coverage']['remaining_count']==0
    assert a.model_dump()==before and len(ai.calls)==2
    assert ai.calls[-1][1]['requested_ids']==[1]
    row=next(x for x in result['answer_checks'] if x['question_index']==1)
    blocks={b['block_id']:b['text'] for b in article_manifest(a)['blocks']}
    assert row['excerpt']!='section_1#p1' and row['excerpt'] in ' '.join(blocks[row['block_id']].split())


@pytest.mark.parametrize('bad',['wrong_block','unknown_anchor','negative'])
def test_anchor_does_not_invent_pass(case,bad):
    def bad_patch(data):
        p=anchor_reply(data); row=p['answer_checks'][0]
        if bad=='wrong_block': row['excerpt']=next(x['anchor_id'] for x in data['article_anchors'] if x['block_id']=='section_2')
        elif bad=='unknown_anchor': row['excerpt']='section_1#p99999'
        else: row['verdict']='partial'
        return p
    ai=AuditAI('v303-bad-'+bad,patch=bad_patch,base=missing_one)
    result,errors=run(case,ai)
    assert errors and not result['passed']
    if bad=='negative': assert any('not substantively answered' in x for x in errors)
    else: assert result['audit_incomplete']


def test_exact_answer_repair_full_pipeline(root,config,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    settings=root/'config/settings.yaml'; d=yaml.safe_load(settings.read_text()); d.update(editorial_depth_profile='deep',prompt_format_policy='adaptive',prompt_runtime_tests=True,fresh_discovery=True,completion_candidate_attempts=1); settings.write_text(yaml.safe_dump(d))
    ev=[evidence,second_evidence]; configure(monkeypatch,ev)
    class Fetch:
        def get(self,url): return url,b'<rss><channel></channel></rss>',{}
    t=make_topic(evidence,ARGS,config[2]); t.evidence_ids=[e.id for e in ev]
    a=deep_article.model_copy(deep=True); a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    r0=report_base('302-1','full'); checkpoint(root,'302-1',t,ev,'research_brief',brief,r0); checkpoint(root,'302-1',t,ev,'revision',a,r0)
    class AnchorFake(Fake):
        def generate_content(self,**kw):
            data=json.loads(kw['contents'].rsplit('\nDATA_JSON:\n',1)[1])
            if 'requested_group' in data:
                self.calls.append(kw); return SimpleNamespace(text=json.dumps(anchor_reply(data)),usage_metadata=None)
            return super().generate_content(**kw)
    ai=AnchorFake([review.model_dump_json(),trial_plan().model_dump_json(),trial_output().model_dump_json(),trial_verdict().model_dump_json()],integrity_reply=missing_one)
    r=report_base('303-1','full'); pipeline(root,ARGS,'303-1',r,ai_client=ai,fetcher=Fetch())
    assert r['generated_articles']==1 and r['quality_gate_results'][0]['integrity_passed']
    dest=root/r['ready_output_paths'][0]
    assert (dest/'article.md').is_file() and (dest/'article.html').is_file() and (dest/'prompt-test-report.json').is_file()
    assert not any(x['stage'].startswith(('repair_','local_blocker_repair','draft','revision')) for x in r['stage_progress'])
    assert r['quality_gate_results'][0]['integrity_coverage']['remaining_count']==0


@pytest.mark.parametrize('kind',['valid','unsupported','foreign','duplicate'])
def test_claim_anchor_repair(root,config,analyzed_topic,deep_article,brief,evidence,second_evidence,kind):
    s=config[0].model_copy(update={'editorial_depth_profile':'deep','prompt_format_policy':'adaptive'})
    ev=[evidence,second_evidence]; a=deep_article.model_copy(deep=True)
    a.introduction_claims[0].excerpt='A paraphrase not present verbatim in the collected source.'
    assert validate_claims(a,ev)
    class AI:
        run_id='claim-'+kind; report=report_base(run_id,'full'); stage=''
        def ask(self,p,data,schema,**kw):
            assert schema is ClaimSelectionPatch and len(data['invalid_claims'])==1
            target=data['invalid_claims'][0]; option=target['options'][0]
            row=dict(claim_index=target['claim_index'],anchor_id=option['anchor_id'],verdict='supported',rationale=RATIONALE)
            if kind=='unsupported': row['verdict']='unsupported'
            elif kind=='foreign': row['anchor_id']='c99999'
            return schema.model_validate({'selections':[row,row] if kind=='duplicate' else [row]})
    ai=AI(); updated=repair_claims(root,s,analyzed_topic,a,ev,brief,ai,[],prompt,bounded_data,checkpoint)
    if kind=='valid':
        assert not validate_claims(updated,ev) and ai.report['claim_anchor_repairs'][0]['accepted_indices']==[0]
        assert updated.introduction_claims[0].claim==a.introduction_claims[0].claim
        assert updated.introduction_claims[0].source_id==a.introduction_claims[0].source_id
        assert updated.sections==a.sections and updated.workflow_steps==a.workflow_steps and updated.introduction==a.introduction
    else: assert updated==a and validate_claims(updated,ev)


def prose_case(config,analyzed_topic,deep_article):
    a=deep_article.model_copy(deep=True)
    # Use a developed fixture and create a 199-word aggregate-only deficit.
    s=config[0].model_copy(update={'editorial_depth_profile':'deep','prompt_format_policy':'adaptive'})
    n=measure(a,analyzed_topic,s)['narrative_words']; s=s.model_copy(update={'min_article_words':n+199})
    assert measure(a,analyzed_topic,s)['errors']==['Deep editorial prose insufficient']
    return s,a


@pytest.mark.parametrize('kind',['valid','foreign','bad_citation'])
def test_append_only_prose(root,config,analyzed_topic,deep_article,brief,evidence,second_evidence,kind):
    s,a=prose_case(config,analyzed_topic,deep_article); ev=[evidence,second_evidence]
    additions=[
        'Trong ví dụ giả định, một nhóm nhỏ tiếp nhận danh sách công việc vào đầu tuần và cần xác định tài liệu nào phải đọc trước. Người điều phối có thể đánh dấu một tài liệu theo mức ảnh hưởng đến quyết định, sau đó ghi rõ người chịu trách nhiệm kiểm tra. Mỗi lần bàn giao chỉ mang theo những mục liên quan đến nhiệm vụ hiện tại; những vấn đề chưa rõ vẫn nằm trong danh sách theo dõi riêng. Nếu người nhận có thể nhắc lại điều kiện cần đáp ứng và chọn đúng tài liệu để xác minh, nhóm đã có căn cứ ban đầu để tiếp tục. Cách tổ chức này là đề xuất cho tình huống minh họa, không phải tuyên bố về kết quả đo được hay tính năng đã xác nhận trên sản phẩm. Khi gặp ngoại lệ, nên cập nhật câu hỏi kiểm tra thay vì thêm các thông tin không liên quan.',
        'Một tình huống khác cần xem xét là người phụ trách tài liệu thay đổi giữa chừng. Trong trường hợp giả định này, hãy chuẩn bị một bản ghi bàn giao chỉ chứa lý do lựa chọn, những quyết định có thể đảo ngược và các điều kiện để xem xét lại. Người mới thử giải quyết một nhiệm vụ nhỏ từ bản ghi rồi ghi lại phần hướng dẫn khiến họ mất thời gian. Nếu vấn đề nằm ở thuật ngữ không thống nhất, bổ sung ví dụ phân biệt thay vì kéo dài phần mô tả chung. Nếu thiếu căn cứ của quyết định, quay lại nguồn ban đầu để ghi nhận điều kiện áp dụng. Đây là phương pháp nghiệm thu đề xuất, không khẳng định đã triển khai. Giá trị của phương pháp phụ thuộc vào khả năng giải thích được lựa chọn và duy trì trách nhiệm khi thay đổi người phụ trách.'
    ]
    class AI:
        run_id='append-'+kind; report=report_base(run_id,'full'); stage=''
        def ask(self,p,data,schema,**kw):
            assert schema is ProseAdditionPatch and data['remaining_narrative_words']==199
            rows=[dict(section_index=x['index'],markdown=additions[i],claims=[]) for i,x in enumerate(data['target_sections'])]
            if kind=='foreign': rows[0]['section_index']=999
            if kind=='bad_citation':
                for row in rows: row['claims']=[dict(claim='Factual assertion',source_id=evidence.id,excerpt='Unfounded quotation invented by provider.')]
            return schema.model_validate({'additions':rows})
    ai=AI(); result,used=append_prose(root,s,analyzed_topic,a,ev,brief,ai,[],'resumed',prompt,bounded_data,checkpoint,None,1)
    assert used==1
    if kind=='valid':
        assert not measure(result,analyzed_topic,s)['errors']
        assert all(b.markdown.startswith(x.markdown) and x.heading==b.heading for x,b in zip(a.sections,result.sections))
        assert a.workflow_steps==result.workflow_steps
    elif kind=='foreign':
        # Valid sibling is retained; the foreign ID never enters the manuscript.
        row=ai.report['prose_append_repairs'][-1]
        assert len(row['accepted_indices'])==1 and row['accepted_indices'][0]!=999
        assert any(x.get('index')==999 for x in row['rejection_details'])
        assert 0<measure(result,analyzed_topic,s)['deficit']<measure(a,analyzed_topic,s)['deficit']
        assert all(new.markdown.startswith(old.markdown) for old,new in zip(a.sections,result.sections))
    else: assert result==a


def test_robots_redirect_respected(config,monkeypatch):
    f=Fetcher(config[0]); calls=[]
    def request(u,l):
        calls.append(u)
        if u=='https://ahi.id.vn/robots.txt':return 302,{'location':'https://www.ahi.id.vn/robots.txt'},b''
        if u.endswith('/robots.txt'):return 200,{},b'User-agent: *\nDisallow: /private\n'
        return 200,{},b'<rss/>'
    monkeypatch.setattr(f,'_request',request)
    assert f.get('https://ahi.id.vn/feeds/posts/default')[1]==b'<rss/>'
    with pytest.raises(FetchError,match='explicit robots exclusion'): f.get('https://ahi.id.vn/private')
    assert calls[:2]==['https://ahi.id.vn/robots.txt','https://www.ahi.id.vn/robots.txt']


@pytest.mark.parametrize('status,body,reason',[(503,b'','robots.txt HTTP 503'),(200,b'<html>challenge</html>','returned HTML')])
def test_robots_diagnostic(config,monkeypatch,status,body,reason):
    f=Fetcher(config[0]);monkeypatch.setattr(f,'_request',lambda u,l:(status,{},body))
    with pytest.raises(FetchError,match=reason): f.get('https://ahi.id.vn/feeds/posts/default')


@pytest.mark.parametrize('kind',['valid','oversized','invalid'])
def test_gzip_response_bounded(config,monkeypatch,kind):
    import gzip
    import io
    content=b'<rss>'+b'a'*100+b'</rss>' if kind=='valid' else b'x'*2000
    wire=gzip.compress(content) if kind!='invalid' else b'not gzip'
    class Response:
        status=200
        def __init__(self): self.body=io.BytesIO(wire)
        def getheaders(self): return [('Content-Encoding','gzip')]
        def read1(self,n): return self.body.read(n)
    class Connection:
        def __init__(self,*a): pass
        def request(self,*a,**kw): pass
        def getresponse(self): return Response()
        def close(self): pass
    monkeypatch.setattr('src.network.public_addresses',lambda *a:['8.8.8.8'])
    monkeypatch.setattr('src.network.PinnedHTTPS',Connection)
    f=Fetcher(config[0])
    if kind=='valid': assert f._request('https://ahi.id.vn/feeds/posts/default',1000)[2]==content
    else:
        with pytest.raises(FetchError,match='too large' if kind=='oversized' else 'Invalid gzip'): f._request('https://ahi.id.vn/feeds/posts/default',1000)


def test_robots_redirect_private_address_blocked(config,monkeypatch):
    f=Fetcher(config[0]); calls=[]
    def request(u,l):
        calls.append(u); return 302,{'location':'https://127.0.0.1/robots.txt'},b''
    monkeypatch.setattr(f,'_request',request)
    with pytest.raises(FetchError,match='unsafe URL'): f.get('https://ahi.id.vn/feeds/posts/default')
    assert len(calls)==1
