"""Regression from 52702105041-1. Source excerpts/decisions are simulated.

The incident fixture contains recorded diagnostics, not the original source
snapshot or manuscripts. No live Gemini call is made by these tests.
"""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import json
import pytest
from src.ai import AIError, PayloadTooLarge
from src.main import prompt, bounded_data, checkpoint, evaluate, pipeline, report_base
from src.payload import request_size, compact_projection
from src.risk_completion import RiskPatch, repair_risks
from src.evidence_release import inventory, errors as risk_errors
from src.schemas import RiskDecision, Claim, Section, WorkflowStep, ReleaseReview, DepthPatch, SectionReplacement, EditorialPlan
from src.storage import digest, State
from src.drafting import Blueprint, SectionPlan, DraftBatch, DraftSection, draft_article
from src.completion import deepen_if_needed, heading_duplicates, local_errors
from src.local_completion import complete_local, improves, diagnostics
from src.technical_qa import technical_checks
from src.intelligence import topic_key
from src.precision_repair import ClaimSelectionPatch
from src.integrity import article_manifest
from integrity_fixtures import mock_plan
from test_system_audit_v320 import production
from test_depth_v27 import deep_article, audit_reply
from test_fresh_discovery_v310 import observed
from test_ai import Fake
from test_recovery_v21 import ARGS

INCIDENT=json.loads((Path(__file__).parent/'fixtures/incidents/v323-run-52702105041.json').read_text())
QUOTE='In our own runs, November 2026, at list prices, Claude Code sessions were 42.9% cheaper on the specified coding tasks, with 32 of 32 tasks passed.'


def incident_article(a,evidence,review):
    a=a.model_copy(deep=True)
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    for row in INCIDENT['risk_passages']:
        a.sections[2].markdown+='\n\n'+row['passage']
    rows=inventory(a,[evidence]); r=review.model_copy(deep=True)
    for row in rows:
        old=next((x for x in INCIDENT['risk_checks'] if x['risk_id']==row['risk_id']),None)
        if old:r.risk_checks.append(RiskDecision.model_validate({**old,'source_id':evidence.id}))
        else: raise AssertionError('Unexpected risk in synthetic manuscript: '+row['passage'])
    return a,r


def choose_risk(data,wrong=False,negative=False):
    result=[]
    for row in data['risk_targets']:
        if 'Hãy đảm bảo' in row['passage']:
            result.append(RiskDecision(risk_id=row['risk_id'],verdict='editorial',source_id='',excerpt='',rationale='This is a proposed test, not a product guarantee.',correction=''))
        elif negative:
            result.append(RiskDecision(risk_id=row['risk_id'],verdict='insufficient',source_id='',excerpt='',rationale='The available evidence cannot establish the claimed benchmark.',correction='Remove the unsupported numerical claim.'))
        else:
            opts=[x for x in row['options'] if ('42.9%' in x['excerpt']) != wrong]
            x=(opts or row['options'])[0]
            result.append(RiskDecision(risk_id=row['risk_id'],verdict='supported',source_id=x['source_id'],excerpt=x['anchor_id'],rationale='The selected source passage describes the synthetic benchmark scope.',correction=''))
    return RiskPatch(risk_checks=result)


def test_incident_fixture_matches_report():
    assert INCIDENT['api_requests']==44 and INCIDENT['selected_topics']==24 and INCIDENT['status']=='FAILED'
    assert INCIDENT['drafting_contracts'][0]['planned_sections']==5 and INCIDENT['drafting_contracts'][0]['written_sections']==3
    assert INCIDENT['research_failure']['errors']==['Research payload too large for configured budget']
    assert len(INCIDENT['risk_checks'])==2


def test_repair_caveman_records_without_changing_article(root,production,topic,deep_article,evidence,review):
    e=replace(evidence,text=evidence.text+'\n\n'+QUOTE+'\n\nOur own runs, November 2026, at list prices.')
    a,r=incident_article(deep_article,e,review); before=digest(a.model_dump())
    assert len(risk_errors(r,a,[e]))==2
    class Judge:
        run_id='risk-incident'; stage='final_review'; report={}
        def ask(self,p,data,schema,**kw):
            assert schema is RiskPatch
            return choose_risk(data)
    judge=Judge(); repaired=repair_risks(root,production,topic,a,[e],r,judge,prompt,bounded_data,checkpoint)
    assert not risk_errors(repaired,a,[e]) and digest(a.model_dump())==before
    assert repaired.scores==r.scores and len(judge.report['risk_record_repairs'])==1
    assert judge.report['risk_record_repairs'][0]['manuscript_changed'] is False
    assert len(risk_errors(r,a,[e]))==2  # old record not mutated


def test_risk_record_repair_cannot_approve_wrong_metric(root,production,topic,deep_article,evidence,review):
    e=replace(evidence,text=evidence.text+'\n\n'+QUOTE+'\n\nOur own runs, November 2026, at list prices.')
    a,r=incident_article(deep_article,e,review)
    class Judge:
        run_id='risk-wrong-metric'; stage='final_review'; report={}
        def ask(self,p,data,schema,**kw):
            response=choose_risk(data)
            for record in response.risk_checks:
                if record.risk_id.endswith('f0067701b5cb'):
                    record.source_id=e.id
                    record.excerpt='Our own runs, November 2026, at list prices.'
            return response
    judge=Judge(); result=repair_risks(root,production,topic,a,[e],r,judge,prompt,bounded_data,checkpoint)
    assert any('section_3:f0067701b5cb' in err for err in risk_errors(result,a,[e]))
    assert not any('section_3:f0067701b5cb' in row['accepted_ids'] for row in judge.report['risk_record_repairs'])


def test_negative_risk_is_never_reasked_or_autoapproved(root,production,topic,deep_article,evidence,review):
    e=replace(evidence,text=evidence.text+'\n\n'+QUOTE+'\n\nOur own runs, November 2026, at list prices.')
    a,r=incident_article(deep_article,e,review)
    metric=next(x for x in r.risk_checks if x.risk_id.endswith('f0067701b5cb')); metric.verdict='contradicted'
    class Judge:
        run_id='risk-negative'; stage='final_review'; report={}
        def ask(self,p,data,schema,**kw):
            assert all(x['risk_id']!=metric.risk_id for x in data['risk_targets'])
            return choose_risk(data)
    repaired=repair_risks(root,production,topic,a,[e],r,Judge(),prompt,bounded_data,checkpoint)
    assert any(x.verdict=='contradicted' for x in repaired.risk_checks)
    assert any('requires revision' in x for x in risk_errors(repaired,a,[e]))


def test_new_negative_decision_remains_blocking(root,production,topic,deep_article,evidence,review):
    e=replace(evidence,text=evidence.text+'\n\n'+QUOTE)
    a,r=incident_article(deep_article,e,review)
    class Judge:
        run_id='risk-negative-new'; stage='final_review'; report={}
        def ask(self,p,data,schema,**kw): return choose_risk(data,negative=True)
    out=repair_risks(root,production,topic,a,[e],r,Judge(),prompt,bounded_data,checkpoint)
    assert any(x.verdict=='insufficient' for x in out.risk_checks) and risk_errors(out,a,[e])


def test_compaction_preserves_all_critical_review_records(root,production,topic,deep_article,evidence):
    e=replace(evidence,text=evidence.text+'\n\nGemini Titanium is available only to approved partners in this preview.\n\n'+QUOTE)
    audit={'depth':{'errors':[]},'section_narrative_words':[100]*10000,'risk_passages':INCIDENT['risk_passages'],'access_conflicts':[{'entity':'Gemini Titanium','passage':'Access restricted'}],'related_posts':[{'related_id':'related','excerpt':'Old article comparison'}]}
    payload={'topic':topic.model_dump(),'article':deep_article.model_dump(),'content_audit':audit,'writing_contract':{'depth_measurement':{'redundant':'x'*90000}}}
    p=prompt(root,'quality_review'); data=bounded_data([e],payload,p,production,ReleaseReview)
    assert data['context_policy']=='compact_quote_preserving' and request_size(p,data,ReleaseReview)<=production.max_input_tokens
    assert data['article']==payload['article']
    for key in ('risk_passages','access_conflicts','related_posts'): assert data['content_audit'][key]==audit[key]
    assert any('approved partners' in x['passage'] for x in data['evidence'][0]['critical_passages'])
    assert payload['writing_contract']['depth_measurement']  # original untouched


def test_unfit_mandatory_text_fails_with_measured_size(production):
    s=production.model_copy(update={'max_input_tokens':1000})
    with pytest.raises(PayloadTooLarge) as exc: bounded_data([],{'article':'x'*2000},'Review all text',s,ReleaseReview)
    assert exc.value.required_bytes>exc.value.cap_bytes==1000


def test_duplicate_heading_not_accepted_for_missing_slot(root,production,topic,deep_article,brief,evidence,second_evidence):
    a=deep_article.model_copy(deep=True); a.sections=a.sections[:3]
    dup=deep_article.sections[3].model_copy(update={'heading':a.sections[2].heading})
    class Writer:
        run_id='duplicate-slot'; stage='draft'; report={}
        def ask(self,p,data,schema,**kw): return DepthPatch(replacements=[],additional_sections=[dup],workflow_steps=[])
    candidate,_=deepen_if_needed(root,production,topic,a,[evidence,second_evidence],brief,Writer(),[],'draft',prompt,bounded_data,checkpoint)
    assert candidate==a and heading_duplicates(candidate)==0


def test_tiny_padding_is_not_local_progress():
    a={'counts':{'Deep editorial prose insufficient':1,'Insufficient or duplicate headings':1},'depth':{'deficit':393,'narrative_words':1207,'developed_sections':3,'required_developed_sections':4,'contract':{'minimum_narrative_words':1500}}}
    b={**a,'depth':{**a['depth'],'deficit':390,'narrative_words':1210}}
    assert not improves(a,b)


def test_command_without_invocation_repaired_in_isolation(root,production,topic,deep_article,brief,evidence,second_evidence):
    cmd='npx @example-ai/cli init'; e=replace(evidence,text=evidence.text+'\n\n'+cmd+'\n\n')
    ev=[e,second_evidence]; a=deep_article.model_copy(deep=True)
    bad=WorkflowStep(kind='command',title='Kiểm tra cấu hình',input='Môi trường đã chuẩn bị',prompt='Chạy lệnh kiểm tra cấu hình để xuất ra danh sách các plugin đang được tải.',expected_output='Danh sách cấu hình',validation='Đối chiếu với tài liệu',handoff='Tiếp tục khi đã xác nhận')
    a.workflow_steps=[bad]; fixed=bad.model_copy(update={'prompt':cmd,'title':'Khởi tạo cấu hình mẫu'})
    assert any('lacks a recognizable' in x for x in technical_checks(a,ev,topic.product)['errors'])
    assert not any(x['block_id']=='workflow_1' for x in technical_checks(a,ev,topic.product)['syntax_checks'])
    class Writer:
        run_id='workflow-incident'; stage='draft'; report=report_base('workflow-incident','full')
        def ask(self,p,data,schema,**kw):
            assert schema is WorkflowStep and data['local_feedback']['errors']
            return fixed
    result=complete_local(root,production,topic,a,ev,brief,Writer(),[],prompt,bounded_data,checkpoint)
    assert result.sections==a.sections and result.workflow_steps==[fixed]
    assert not technical_checks(result,ev,topic.product)['errors']


def test_section_claim_mapping_repair_then_full_export(root,production,topic,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    e=replace(evidence,text=evidence.text+'\n\n'+QUOTE+'\n\nOur own runs, November 2026, at list prices.')
    ev=[observed(e),observed(second_evidence)]
    monkeypatch.setattr('src.main.collect',lambda *a,**k:ev)
    monkeypatch.setattr('src.main.sitemap_links',lambda *a:[])
    a,r=incident_article(deep_article,e,review)
    good=a.sections[0].claims[0] if a.sections[0].claims else a.introduction_claims[0]
    a.sections[0].claims=[good.model_copy(deep=True)]
    b=Blueprint(**a.model_dump(exclude={'sections'}),section_plans=[SectionPlan(heading=x.heading,reader_question=f'Question {i}',contribution=x.heading) for i,x in enumerate(a.sections,1)])
    class Provider(Fake):
        def generate_content(self,**kw):
            props=kw['config'].get('response_json_schema',{}).get('properties',{})
            data=json.loads(kw['contents'].rsplit('\nDATA_JSON:\n',1)[1]); item=None
            if 'section_plans' in props: item=b.model_dump_json()
            elif set(props)=={'sections'} and 'targets' in data:
                sections=[DraftSection(index=x['index'],markdown=a.sections[x['index']-1].markdown,claims=a.sections[x['index']-1].claims) for x in data['targets']]
                for sec in sections:
                    if sec.index==1 and data['attempt']==1: sec.claims=[good.model_copy(update={'excerpt':'Users may organize notes in a project.'})]
                item=DraftBatch(sections=sections).model_dump_json()
            elif 'invalid_claims' in data:
                sel=[]
                for x in data['invalid_claims']:
                    opt=next(y for y in x['options'] if good.excerpt in y['excerpt'])
                    sel.append({'claim_index':x['claim_index'],'anchor_id':opt['anchor_id'],'verdict':'supported','rationale':'The synthetic source contains the original claim.'})
                item=ClaimSelectionPatch(selections=sel).model_dump_json()
            elif 'risk_targets' in data: item=choose_risk(data).model_dump_json()
            elif 'risk_checks' in props: item=r.model_dump_json()
            if item is None:return super().generate_content(**kw)
            self.calls.append(kw); return SimpleNamespace(text=item,usage_metadata=SimpleNamespace(total_token_count=10,prompt_token_count=5))
    f=Provider([brief.model_dump_json()],integrity_reply=audit_reply)
    result=report_base('incident-completion','full'); pipeline(root,ARGS,'incident-completion',result,ai_client=f,fetcher=object())
    assert result['generated_articles']==1,(result['quality_gate_results'],result.get('draft_slot_claim_repairs'),result['research_reports'])
    assert result['draft_slot_claim_repairs'][0]['accepted_slots']==[1]
    assert result['risk_record_repairs'] and not result.get('semantic_patch_attempts')
    assert result['integrity_reviews'][0]['passed']
    dest=root/result['ready_output_paths'][0]
    assert (dest/'article.md').is_file() and (dest/'article.html').is_file()
    q=json.loads((dest/'quality-report.json').read_text())['review']
    assert q['quality_article_digest']==q['integrity_audit']['article_digest']
    assert not State(root).data['pending']


def test_real_byte_budget_can_split_risk_inventory(root,production,topic,deep_article,brief,evidence,second_evidence,review,config,monkeypatch):
    # Use a synthetic large but structurally realistic request. Measure the
    # actual wire payload instead of mocking a payload exception.
    e=replace(evidence,text=evidence.text+'\n\n'+QUOTE)
    ev=[e,second_evidence]
    a=deep_article.model_copy(deep=True)
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    for i,sec in enumerate(a.sections):
        for j in range(4):
            sec.markdown+=f'\n\nTheo benchmark nội bộ, Claude Code giảm 42,9% chi phí trong phép so sánh được công bố; ví dụ minh họa nhóm {i+1} tình huống {j+1} cần đo lại theo điều kiện của mình.'
    a.description=a.title  # intentional independent deterministic publication blocker
    capture={}
    def observe(ev,payload,p,s,schema):
        if schema is ReleaseReview and not capture: capture.update(payload=payload,p=p)
        return bounded_data(ev,payload,p,s,schema)
    monkeypatch.setattr('src.main.bounded_data',observe)
    class Judge:
        def __init__(self): self.report={}; self.run_id='large-transport'; self.calls=[]
        def ask(self,p,data,schema,**kw):
            self.calls.append((schema,data))
            if schema is RiskPatch:return choose_risk(data)
            r=review.model_copy(deep=True)
            r.risk_checks=[RiskDecision(risk_id=x['risk_id'],verdict='supported',source_id=e.id,excerpt=QUOTE,rationale='Synthetic benchmark used to exercise record transport.',correction='') for x in data['content_audit']['risk_passages']]
            return r
    probe=Judge(); evaluate(root,production,topic,a,ev,brief,probe,[],config[3],'final_review')
    full=capture['payload']; p=capture['p']
    assert len(full['content_audit']['risk_passages'])>=24
    tiny=production.model_copy(update={'max_input_tokens':1000})
    with pytest.raises(PayloadTooLarge) as f: bounded_data(ev,full,p,tiny,ReleaseReview)
    reduced=compact_projection(full); reduced['content_audit']={**reduced['content_audit'],'risk_passages':[],'risk_review_deferred':True}
    suffix='\nOversize transport fallback: assess the ENTIRE article and all publication criteria as usual. Risk records are requested in separate evidence batches; return risk_checks=[] in this call. No automatic release approval. Report unsupported facts and negative findings even though risk records are deferred.'
    with pytest.raises(PayloadTooLarge) as g: bounded_data(ev,reduced,p+suffix,tiny,ReleaseReview)
    cap=g.value.required_bytes+150
    assert cap+128<f.value.required_bytes
    s=production.model_copy(update={'max_input_tokens':cap})
    judge=Judge(); result,issues,_,_=evaluate(root,s,topic,a,ev,brief,judge,[],config[3],'final_review')
    assert judge.report['payload_recovery'][0]['strategy']=='split_risk_records'
    assert judge.calls[0][1]['article']==a.model_dump()
    assert len(result['content_audit']['risk_passages'])==len(full['content_audit']['risk_passages'])
    assert {x['risk_id'] for x in result['risk_checks']}=={x['risk_id'] for x in result['content_audit']['risk_passages']}
    assert not any(x.startswith('Risk ') for x in issues)
    # Transport success must not bypass an independent deterministic blocker.
    assert 'Meta description repeats the title instead of describing article value' in issues
    assert not result['gate_passed']


def test_fresh_candidate_fallback_after_three_failures(root,production,topic,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    import src.main as main_module
    import src.drafting as drafting_module
    ev=[observed(evidence),observed(second_evidence)]
    candidates=[topic.model_copy(update={'event':f'Synthetic event {i}','feature':f'Synthetic feature {i}','title':f'Current synthetic topic {i}'}) for i in range(1,5)]
    monkeypatch.setattr(main_module,'collect',lambda *a,**k:ev)
    monkeypatch.setattr(main_module,'sitemap_links',lambda *a:[])
    monkeypatch.setattr(main_module,'select_candidates',lambda *a,**k:[(95-i,t,ev) for i,t in enumerate(candidates)])
    monkeypatch.setattr('src.selection.diversify_attempts',lambda ranked,decisions:ranked)
    a=deep_article.model_copy(deep=True); a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    monkeypatch.setattr(drafting_module,'draft_article',lambda *args,**kw:a.model_copy(deep=True))
    original=main_module.repair_and_review
    calls=[]
    def complete(*args,**kw):
        calls.append(args[2].title)
        if len(calls)<=3: raise AIError('Synthetic candidate processing failure')
        return original(*args,**kw)
    monkeypatch.setattr(main_module,'repair_and_review',complete)
    fake=Fake([brief.model_dump_json()]*4+[review.model_dump_json()],integrity_reply=audit_reply)
    r=report_base('fresh-fallback','full'); pipeline(root,ARGS,'fresh-fallback',r,ai_client=fake,fetcher=object())
    assert len(calls)==4 and r['candidate_budget']['fallback_started'] and r['candidate_budget']['goal_met']
    assert r['generated_articles']==1 and r['status']=='PARTIAL_SUCCESS'
    assert [x['status'] for x in r['completion_queue']]==['processing_failed']*3+['ready']
    assert not r['resumed_checkpoints'] and not State(root).data['pending']
