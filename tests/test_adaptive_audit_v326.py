"""Regression replay for real v3.2.5 failure shapes. All approvals below are
synthetic fixture decisions, not live Gemini or product verification."""
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from collections import Counter
import json
import pytest
from pydantic import ValidationError
from src.strict_release import (run_audit, units, validate_record, UnitAuditResponse,
    GateAuditResponse, FeatureAuditResponse, SEOAuditResponse, ReleaseBatch, GATES,
    content_issues, audit_contract_issue)
from src.audit_anchors import prepare, resolve
from src.ai import (AIError, OutputTruncated, RequestBudget, Gemini, routed_models,
                    stage_family)
from src.main import bounded_data, checkpoint, report_base, prompt
from src.storage import digest, State
from src.payload import request_size
from src.semantic_completion import repair_groups, targeted_feedback
from src.overlap_locator import locate
from src.local_completion import diagnostics, improves
from src.evidence_release import risk_context, inventory, errors as risk_errors
from src.risk_completion import repair_risks, RiskPatch
from src.schemas import RiskDecision, Claim
from src.precision_repair import repair_claims, ClaimSelectionPatch
from strict_release_fixtures import synthetic_release
from test_system_audit_v320 import production
from test_depth_v27 import deep_article

INCIDENT=json.loads((Path(__file__).parent/'fixtures/incidents/v325-run-52763353913-1.json').read_text())


def test_original_incident_is_exact_recorded_failure_shape():
    assert INCIDENT['run_id']=='52763353913-1' and INCIDENT['generated_articles']==0
    deep,cave=INCIDENT['strict_audit_shapes']
    assert deep['unit_count']==16 and len(deep['batches'][0]['unit_ids'])==3
    assert cave['unit_count']==19 and sum(len(x['unit_ids']) for x in cave['batches'])==14
    assert sum(x['seo_present'] for x in cave['batches'])==2
    assert [a['score'] for a in INCIDENT['article_results']]==[96,92,87,94,None,None]


class Judge:
    run_id='v326-test'; stage='final_review'
    def __init__(self,modify=None): self.report={};self.calls=[];self.modify=modify
    def ask(self,p,data,schema,**kw):
        self.calls.append((schema,data))
        response=synthetic_release(data)
        result={k:response[k] for k in schema.model_fields}
        if self.modify: result=self.modify(schema,data,result)
        return schema.model_validate(result)


def run(root,s,t,a,e,brief,judge):
    return run_audit(root,s,t,a,[e],brief,judge,bounded_data,checkpoint)


def test_missing_unit_coverage_recovered_without_rewriting(root,production,topic,deep_article,brief,evidence):
    a=deep_article.model_copy(deep=True); before=digest(a.model_dump())
    first=[]
    def modify(schema,data,r):
        if schema is UnitAuditResponse and data['repair_wave']==0 and not first:
            first.extend(data['requested_ids']);r['units']=r['units'][:1]
        return r
    j=Judge(modify); record,errors=run(root,production,topic,a,evidence,brief,j)
    assert not errors,errors
    assert record['passed'] and record['coverage']['reviewed_units']==len(units(a))
    requested=[d['requested_ids'] for schema,d in j.calls if schema is UnitAuditResponse and d['repair_wave']>0]
    assert {x for batch in requested for x in batch}==set(first[1:])
    assert digest(a.model_dump())==before
    assert not validate_record(record,a,topic,brief,[evidence])


def test_invalid_article_anchor_is_repaired_only_for_affected_unit(root,production,topic,deep_article,brief,evidence):
    a=deep_article.model_copy(deep=True); invalid=[]
    def modify(schema,data,r):
        if schema is UnitAuditResponse and data['repair_wave']==0 and not invalid:
            for u in r['units']:
                if u['claims']:
                    u['claims'][0]['article_excerpt']='A reconstructed quotation not in the actual manuscript.'
                    invalid.append(u['unit_id']);break
        return r
    j=Judge(modify); record,errs=run(root,production,topic,a,evidence,brief,j)
    assert invalid and not errs,errs
    assert any(d['requested_ids']==invalid and d['repair_wave']>0 for sc,d in j.calls if sc is UnitAuditResponse)


def test_wrong_gate_anchor_recovered_only_for_requested_gate(root,production,topic,deep_article,brief,evidence):
    def modify(schema,data,r):
        if schema is GateAuditResponse and data['repair_wave']==0:
            for g in r['gates']:
                if g['gate_id']=='reader_intent':g['source_id']=evidence.id;g['source_excerpt']='Fabricated source passage with joined ellipses.'
        return r
    j=Judge(modify); record,errs=run(root,production,topic,deep_article,evidence,brief,j)
    assert not errs,errs
    assert any(d['requested_ids']==['reader_intent'] and d['repair_wave']>0 for sc,d in j.calls if sc is GateAuditResponse)


@pytest.mark.parametrize('kind',['duplicate_negative','foreign_negative','negative_invalid_anchor'])
def test_negative_records_never_disappear_on_recovery(root,production,topic,deep_article,brief,evidence,kind):
    first=[]
    def modify(schema,data,r):
        if schema is UnitAuditResponse and data['repair_wave']==0 and not first:
            old=r['units'][0]; first.append(old['unit_id'])
            bad={**old,'verdict':'revise','reason':'Synthetic negative: exact product condition still missing from the manuscript.','correction':'Add the documented condition.'}
            if kind=='duplicate_negative':r['units'].append(bad)
            elif kind=='foreign_negative':r['units'].append({**bad,'unit_id':'foreign:999'})
            else:
                bad['classification']='mixed';bad['claims']=[dict(article_excerpt='Not an exact manuscript excerpt.',kind='capability',operation='none',verdict='uncertain',source_id='',source_excerpt='',reason='This factual assertion is unsupported by the fixture.',correction='Remove the unsupported assertion.')]
                r['units'][0]=bad
        return r
    j=Judge(modify); rec,errs=run(root,production,topic,deep_article,evidence,brief,j)
    assert errs and not rec['passed']
    assert any(x['code'] in ('UNIT_REVISION','AUDIT_NEGATIVE_CONFLICT','UNSUPPORTED_CLAIM') for x in rec['issues'])
    if kind!='foreign_negative':
        assert any(u['unit_id']==first[0] and u['verdict']=='revise' for b in rec['batches'] for u in b['units'])
        assert not any(first[0] in d['requested_ids'] for sc,d in j.calls if sc is UnitAuditResponse and d['repair_wave']>0)


def test_extra_positive_is_quarantined_without_counting_coverage(root,production,topic,deep_article,brief,evidence):
    def modify(schema,data,r):
        if schema is UnitAuditResponse and data['repair_wave']==0:
            r['units'].append({**r['units'][0],'unit_id':'foreign:999'})
        return r
    j=Judge(modify); rec,errs=run(root,production,topic,deep_article,evidence,brief,j)
    assert not errs,errs
    assert any('foreign:999' in row.get('discarded_unrequested_positive',[]) for row in rec['recovery'])
    assert all(u['unit_id']!='foreign:999' for b in rec['batches'] for u in b['units'])


def test_incomplete_feature_inventory_blocks_even_without_known_names(root,production,topic,deep_article,brief,evidence):
    def modify(schema,data,r):
        if schema is FeatureAuditResponse:raise AIError('fixture failed')
        return r
    j=Judge(modify); rec,errs=run(root,production,topic,deep_article,evidence,brief,j)
    assert not rec['passed'] and any('Feature inventory was not completed' in x for x in errs)


def test_disjoint_schema_does_not_allow_spurious_seo():
    with pytest.raises(ValidationError):UnitAuditResponse.model_validate({'units':[],'seo':None})
    with pytest.raises(ValidationError):GateAuditResponse.model_validate({'gates':[],'seo':None})
    with pytest.raises(ValidationError):SEOAuditResponse.model_validate({'seo':None})


def test_truncated_strict_unit_output_splits_not_rotates(root,production,topic,deep_article,brief,evidence):
    sizes=[]
    def modify(schema,data,r):
        if schema is UnitAuditResponse:
            sizes.append(len(data['requested_ids']))
            if len(data['requested_ids'])>2:raise OutputTruncated('fixture truncated')
        return r
    rec,errs=run(root,production,topic,deep_article,evidence,brief,Judge(modify))
    assert not errs and rec['passed']
    assert 4 in sizes and 2 in sizes


def test_evidence_anchor_resolution_is_scoped_and_exact(production,topic,deep_article,evidence):
    rows=units(deep_article); group=rows[:4]
    base={'manuscript_units':group,'evidence':[{'id':evidence.id,'text':evidence.text}]}
    data,registry=prepare(base,[evidence],group,'test',production,UnitAuditResponse,request_size)
    assert data['article_anchor_registry'] and data['source_anchor_registry']
    aa=data['article_anchor_registry'][0]; ss=data['source_anchor_registry'][0]
    claim=dict(article_excerpt=aa['anchor_id'],kind='other',operation='none',verdict='supported',source_id=ss['source_id'],source_excerpt=ss['anchor_id'],reason='Synthetic selected exact anchor for contract testing.',correction='')
    row=dict(unit_id=aa['unit_id'],verdict='pass',classification='mixed',claims=[claim],reason='Synthetic unit with a selected exact source anchor.',correction='')
    reply=UnitAuditResponse.model_validate({'units':[row]})
    bound=resolve(reply,registry).units[0].claims[0]
    assert bound.article_excerpt==aa['text'] and bound.source_excerpt==ss['text']
    wrong=reply.model_copy(deep=True);wrong.units[0].unit_id='foreign:0';wrong.units[0].claims[0].source_id='foreign'
    bound=resolve(wrong,registry).units[0].claims[0]
    assert bound.article_excerpt==aa['anchor_id'] and bound.source_excerpt==ss['anchor_id']


def test_record_only_errors_not_semantic_targets(deep_article):
    deep,cave=INCIDENT['strict_audit_shapes']
    assert all(audit_contract_issue(x) for x in deep['issues'])
    assert repair_groups({'strict_release':{'issues':deep['issues']}},deep_article)==[]
    a=deep_article.model_copy(deep=True)
    while len(a.sections)<6:a.sections.append(a.sections[-1].model_copy())
    # Preserve actual incident content findings and exclude audit-only issues.
    groups=repair_groups({'strict_release':{'issues':cave['issues']}},a)
    assert all(len(g)<=3 for g in groups)
    assert 'section_5' in {x for g in groups for x in g} and 'metadata' not in {x for g in groups for x in g}
    assert 'GATE_PRIVACY' in {x['code'] for x in content_issues({'issues':cave['issues']})}


def test_risk_guarantees_from_real_report_require_content_rewrite(deep_article):
    assert len(INCIDENT['risk_passages'])==3
    for row in INCIDENT['risk_passages']:
        assert risk_context(row['passage']) in ('ambiguous_guarantee','fact_or_mixed')
        groups=repair_groups({'gate_errors':['Risk evidence misclassified as editorial: '+row['risk_id']]},deep_article)
        assert row['block_id'] in groups[0]
    assert risk_context('Hãy đảm bảo rằng sau khi áp dụng chế độ nén, mã nguồn đầu ra vẫn vượt qua toàn bộ các test suite hiện có của dự án.')=='verification_advice'
    assert risk_context('Nên dùng công cụ vì nó tiết kiệm chi phí 40%.')=='metric'


def test_risk_repair_keeps_duplicate_negative(root,production,topic,deep_article,brief,evidence,review):
    a=deep_article.model_copy(deep=True);a.sections[0].markdown+='\n\nGemini Helium giảm 40% token.'
    e=replace(evidence,text=evidence.text+'\nGemini Helium consumed 40% fewer output tokens on a synthetic benchmark.')
    row=next(x for x in inventory(a,[e]) if 'Helium' in x['passage']);r=review.model_copy(deep=True);r.risk_checks=[]
    class J:
        run_id='risk-negative';stage='final_review';report={}
        def ask(self,p,data,schema,**kw):
            target=data['risk_targets'][0];rid=target['risk_id'];opt=target['options'][0]
            ok=RiskDecision(risk_id=rid,verdict='supported',source_id=opt['source_id'],excerpt=opt['anchor_id'],rationale='Synthetic source appears to describe the metric.',correction='')
            bad=RiskDecision(risk_id=rid,verdict='insufficient',source_id='',excerpt='',rationale='The benchmark context does not substantiate the claim.',correction='Qualify the claim.')
            return RiskPatch(risk_checks=[ok,bad])
    repaired=repair_risks(root,production,topic,a,[e],r,J(),prompt,bounded_data,checkpoint)
    assert any(x.risk_id==row['risk_id'] and x.verdict=='insufficient' for x in repaired.risk_checks)
    assert any('requires revision' in x for x in risk_errors(repaired,a,[e]))


def test_verbatim_overlap_locator_partial_progress_and_code(production,topic,deep_article,brief,evidence):
    one=' '.join('uniquealpha'+str(i) for i in range(30));two=' '.join('uniquebeta'+str(i) for i in range(25))
    e=replace(evidence,text=evidence.text+'\n'+one+'\n'+two)
    a=deep_article.model_copy(deep=True);a.sections[0].markdown+='\n\n'+one;a.sections[1].markdown+='\n\n'+two
    before=diagnostics(a,topic,[e],[],production,brief)
    assert before['source_overlap_locations']['matched_token_count']>=55
    assert {'section_1','section_2'}<=set(before['source_overlap_locations']['blocking_blocks'])
    b=a.model_copy(deep=True);b.sections[0].markdown=b.sections[0].markdown.replace(one,' '.join('newalpha'+str(i) for i in range(30)))
    after=diagnostics(b,topic,[e],[],production,brief)
    assert after['source_overlap_locations']['matched_token_count']<before['source_overlap_locations']['matched_token_count']
    assert 'Long verbatim source overlap' in after['errors'] and improves(before,after)
    c=deep_article.model_copy(deep=True);c.sections[0].markdown+='\n\n```text\n'+one+'\n```'
    assert not locate(c,[e])['locations']


def test_overlap_cross_block_keeps_original_threshold(deep_article,evidence):
    a=deep_article.model_copy(deep=True);seq=['boundaryunique'+str(i) for i in range(20)]
    a.sections[0].markdown+='\n\n'+' '.join(seq[:10]);a.sections[1].markdown=' '.join(seq[10:])+'\n\n'+a.sections[1].markdown
    e=replace(evidence,text=' '.join(seq))
    loc=locate(a,[e]);assert loc['matched_token_count']==20
    assert loc['locations'][0]['block_ids']==['section_1','section_2']


def test_routing_replay_prefers_observed_reliable_model():
    rows=INCIDENT['model_attempts'];models=list(dict.fromkeys(x['model'] for x in rows))
    assert routed_models(models,rows,'strict_release_unit_batch_2_1')[0]=='gemini-3.1-flash-lite'
    assert stage_family('strict_release_unit_batch_2_1')=='strict_release_unit_batch'


def test_truncation_no_identical_model_rotation_and_deadline(root,production,config):
    class F:
        def __init__(self):self.models=self;self.calls=[]
        def generate_content(self,**kw):
            self.calls.append(kw);return SimpleNamespace(candidates=[SimpleNamespace(finish_reason='MAX_TOKENS')],usage_metadata=None)
    fake=F();report=report_base('v326-truncate','full');g=Gemini(production,config[-1],State(root),'v326-truncate',report,client=fake)
    g.stage='strict_release_unit_batch_1_1'
    with pytest.raises(OutputTruncated):g.ask('p',{},UnitAuditResponse,max_output=1000)
    assert len(fake.calls)==1
    g.deadline=0
    with pytest.raises(RequestBudget):g.ask('another',{},UnitAuditResponse)
    assert len(fake.calls)==1


def test_claim_record_payload_split(root,production,topic,deep_article,brief,evidence):
    a=deep_article.model_copy(deep=True)
    c=a.introduction_claims[0].model_copy(update={'excerpt':'Reconstructed unsupported quote.'})
    a.introduction_claims=[c,c.model_copy(update={'claim':'Second distinct fixture mapping'})]
    sizes=[]
    class J:
        run_id='claim-split';stage='';report={}
        def ask(self,p,data,schema,**kw):
            assert schema is ClaimSelectionPatch; rows=data['invalid_claims'];sizes.append(len(rows))
            if len(rows)>1:raise OutputTruncated('fixture truncated')
            x=rows[0]
            return schema.model_validate({'selections':[dict(claim_index=x['claim_index'],anchor_id=x['options'][0]['anchor_id'],verdict='supported',rationale='Synthetic claim mapping selects a real contiguous source span.')]})
    j=J();result=repair_claims(root,production,topic,a,[evidence],brief,j,[],prompt,bounded_data,checkpoint)
    assert sizes==[2,1,1] and result!=a


def test_generation_metrics_keep_api_and_editorial_failures_separate():
    from src.main import generation_metrics
    r=report_base('fixture','full')
    r.update(api_requests=3,token_usage=120,model_attempts=[{'outcome':'success','contract_valid':False},{'outcome':'success','contract_valid':True},{'outcome':'HTTP_503'}],strict_release_audits=[{'passed':False,'audit_contract_issue_count':2,'content_issue_count':1,'recovery':[{'wave':1,'returned':['u1']},{'wave':2,'outcome':'OutputTruncated'}]}])
    m=generation_metrics(r,1)
    assert m['audit_record_defects']==2 and m['strict_content_findings']==1
    assert m['model_transport_successes']==2 and m['model_contract_failures']==1
    assert m['audit_recovery_responses']==1 and m['api_requests_per_ready_article'] is None
    assert m['quality_bypass_allowed'] is False
