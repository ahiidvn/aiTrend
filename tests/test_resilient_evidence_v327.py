"""Exact incident excerpts plus synthetic negative/positive contracts; no live calls."""
import json
from pathlib import Path
from datetime import datetime,timedelta
from dataclasses import replace
from types import SimpleNamespace
import pytest
from src.claim_evidence import missing_quantities,quantity_signatures,action_defects,write_action_present,evidence_options
from src.strict_release import ClaimAnchorResponse,UnitAuditResponse,GateAuditResponse,ReleaseBatch,units,_issues,validate_record,identity,run_audit,GATES
from src.main import report_base,record_deferral,bounded_data,checkpoint,evaluate,stage_costs,APPLICATION_VERSION
from src.ai import Gemini,RequestBudget,ProviderUnavailable,OutputTruncated,routed_models
from src.storage import State,digest,stamp
from src.intelligence import topic_key
from test_system_audit_v320 import production
from test_depth_v27 import deep_article
from test_adaptive_audit_v326 import Judge
from test_strict_release_v325 import mock_pass
from test_ai import Reply,ApiFailure
from src.schemas import ReleaseReview

INC=json.loads((Path(__file__).parent/'fixtures/incidents/v326-run-52775535489-1.json').read_text())
BAD=INC['benchmark_unit']['claims'][0]
# Synthetic contrasting source, not independently verified vendor data.
GOOD='In this illustrative fixture, the model found an authentication bypass in 15 minutes, versus 370 engineer hours for the traditional approach.'


def test_original_incident_records_and_wrong_benchmark_anchor():
    assert INC['run_id']=='52775535489-1' and INC['status']=='DEFERRED'
    assert INC['api_requests']==35 and sum(x['outcome']=='success' for x in INC['model_attempts'])==17
    assert INC['strict_audit']['coverage']['reviewed_units']==11 and INC['strict_audit']['coverage']['expected_units']==13
    assert BAD['verdict']=='supported' and len(missing_quantities(BAD['article_excerpt'],BAD['source_excerpt']))==2
    assert not missing_quantities(BAD['article_excerpt'],GOOD)

@pytest.mark.parametrize('claim,source,valid',[
 ('Giảm 40% token đầu ra.','Reduced output tokens by 40%.',True),
 ('Giảm 40% token đầu ra.','Reduced output tokens by 40 times.',False),
 ('Chỉ mất 15 phút.','It takes 900 seconds.',True),
 ('Chỉ mất 15 phút.','It takes 15 seconds.',False),
 ('Giá 1.50 USD cho token đầu vào và 7.50 USD cho token đầu ra.','Price: $7.50 per million input tokens, $1.50 per million output tokens.',False),
 ('Giá 1.50 USD cho token đầu vào và 7.50 USD cho token đầu ra.','Price: $1.50 per million input tokens, $7.50 per million output tokens.',True),
])
def test_typed_quantity_and_price_roles(claim,source,valid):
    assert (not missing_quantities(claim,source))==valid


def test_action_taxonomy_avoids_read_write_and_export_confusion():
    assert write_action_present('Precise, object-level image editing')
    assert not action_defects('Chỉnh sửa ảnh ở cấp đối tượng.','Precise, object-level image editing')
    assert 'split' in action_defects('Tách lớp đối tượng.','Precise object-level image editing')
    assert set(action_defects('Xuất tệp SVG.','Split into editable layers and generate transparent backgrounds'))=={'export','format:svg'}
    assert not action_defects('Xuất tệp SVG.','Export an SVG file.')
    assert not write_action_present('Read a linked calendar to recommend times.')


def incident_article(a,e):
    a=a.model_copy(deep=True);a.sections[0].markdown+='\n\n'+BAD['article_excerpt']
    e=replace(e,text=e.text+'\n\n'+BAD['source_excerpt']+'\n\n'+GOOD)
    return a,e


def test_export_revalidates_wrong_exact_source_span(topic,brief,deep_article,evidence):
    a,e=incident_article(deep_article,evidence); b=mock_pass(a,[e],topic)
    unit=next(r for r in units(a) if BAD['article_excerpt'] in r['text'])
    u=next(x for x in b.units if x.unit_id==unit['unit_id'])
    c={**BAD,'source_id':e.id,'kind':'other','operation':'analyze'}
    u.claims=[type(b.units[0].claims[0]).model_validate(c)] if b.units[0].claims else ReleaseBatch.model_validate({'units':[{**INC['benchmark_unit'],'unit_id':unit['unit_id'],'claims':[c]}],'gates':[]}).units[0].claims
    u.verdict='pass';u.classification='factual'
    record={**identity(a,topic,brief,[e]),'verified_at':stamp(),'passed':True,'issues':[],'batches':[b.model_dump()]}
    assert 'CLAIM_QUANTITY_ANCHOR' in {x['code'] for x in validate_record(record,a,topic,brief,[e])}


@pytest.mark.parametrize('negative',[False,True])
def test_claim_recovery_selects_exact_span_and_preserves_negative(root,production,topic,deep_article,brief,evidence,negative):
    a,e=incident_article(deep_article,evidence); before=digest(a.model_dump())
    class J(Judge):
        def ask(self,p,data,schema,**kw):
            if schema is ClaimAnchorResponse:
                self.calls.append((schema,data)); out=[]
                for t in data['targets']:
                    selected=next(x for x in t['options'] if not missing_quantities(t['claim']['article_excerpt'],x['excerpt']))
                    out.append(dict(claim_id=t['claim_id'],verdict='uncertain' if negative else 'supported',anchor_id=selected['anchor_id'],reason='Synthetic fixture explicitly compares both matching time quantities and the stated comparator.',correction='Remove the unverified benchmark.' if negative else ''))
                return schema.model_validate({'claims':out})
            return super().ask(p,data,schema,**kw)
    def modify(schema,data,r):
        if schema is UnitAuditResponse:
            for u,row in zip(r['units'],data['manuscript_units']):
                if BAD['article_excerpt'] in row['text']:
                    u.update(verdict='pass',classification='factual',claims=[{**BAD,'source_id':e.id,'kind':'other'}])
        return r
    j=J(modify);rec,errs=run_audit(root,production,topic,a,[e],brief,j,bounded_data,checkpoint)
    assert any(sc is ClaimAnchorResponse for sc,_ in j.calls)
    assert digest(a.model_dump())==before
    claim=next(c for b in rec['batches'] for u in b['units'] for c in u['claims'] if c['article_excerpt']==BAD['article_excerpt'])
    if negative:
        assert not rec['passed'] and claim['verdict']=='uncertain' and any(x['code']=='UNSUPPORTED_CLAIM' for x in rec['issues'])
    else:
        assert claim['verdict']=='supported' and not missing_quantities(claim['article_excerpt'],claim['source_excerpt'])
        assert not any(x['code']=='CLAIM_QUANTITY_ANCHOR' for x in rec['issues'])
        assert any(sc is GateAuditResponse and any(c['article_excerpt']==BAD['article_excerpt'] and c['source_excerpt']==claim['source_excerpt'] for c in d.get('resolved_claim_pairs',[])) for sc,d in j.calls)


def test_cooldown_recovery_after_normal_waves(root,production,config,monkeypatch):
    from src import ai,storage
    clock=[datetime.fromisoformat(INC['finished_at'])]; mono=[0.]
    def sleep(s): clock[0]+=timedelta(seconds=s);mono[0]+=s
    monkeypatch.setattr(ai,'now',lambda:clock[0]);monkeypatch.setattr(storage,'now',lambda:clock[0]);monkeypatch.setattr(ai,'time',SimpleNamespace(sleep=sleep,monotonic=lambda:mono[0]));monkeypatch.setattr(ai.random,'random',lambda:0.)
    st=State(root);st.data['model_health']=json.loads(json.dumps(INC['model_health']))
    # Real cooldown shape, synthetic provider outcomes; two short windows force
    # normal waves to expire before the observed reliable Lite window opens.
    for model,delay in [('gemini-3.6-flash',2),('gemini-helium',4)]:st.data['model_health'][model]['until']=(clock[0]+timedelta(seconds=delay)).isoformat()
    class F:
        def __init__(self):self.models=self;self.calls=[]
        def generate_content(self,**kw):
            self.calls.append(kw['model'])
            if kw['model']=='gemini-3.1-flash-lite':return SimpleNamespace(text='{"ok":true}',usage_metadata=SimpleNamespace(total_token_count=10,prompt_token_count=5))
            raise ApiFailure(503)
    f=F();rep=report_base('v327-cooldown','full');rep['model_attempts']=json.loads(json.dumps(INC['model_attempts']))
    g=Gemini(production.model_copy(update={'transient_recovery_rounds':2,'max_retries':1}),config[-1],st,'v327-cooldown',rep,client=f);g.deadline=1500;g.stage='strict_release_unit_batch_1_7'
    assert g.ask('fixture',{},Reply).ok
    assert rep['recovery_retries'] and (any(x['kind']=='deadline_recovery' for x in rep['recovery_retries']) or any(x['decision']=='wait_for_proven_model' for x in rep.get('provider_cost_decisions',[])))
    assert f.calls[-1]=='gemini-3.1-flash-lite' and 'gemini-3-flash-preview' not in f.calls
    assert 90<mono[0]<360 and g.remaining_seconds()>1000
    before=len(f.calls);g.deadline=mono[0]
    with pytest.raises(RequestBudget):g.ask('different',{},Reply)
    assert len(f.calls)==before


def test_deferral_updates_current_progress_without_approving(topic):
    key=topic_key(topic);report=report_base('fixture','full');report['completion_queue']=[{'topic_id':key}];report['editorial_progress'][key]={'remaining_errors':[]}
    audit={**INC['strict_audit'],'topic_id':key,'interrupted_stage':'strict_release_unit_batch_1_7'};report['strict_release_audits']=[audit];report['current_review_digests']={key:audit['article_digest']};report['latest_quality_reviews']={key:{'score':97,'article_digest':'stale'}}
    record_deferral(report,topic,ProviderUnavailable('simulated unavailable'),SimpleNamespace(stage='final_review'))
    row=report['quality_gate_results'][0]
    assert row['status']=='deferred_provider' and row['score'] is None and row['stage']==audit['interrupted_stage'] and row['errors']
    assert not report['ready_output_paths'] and not report['editorial_progress'][key]['publishable']
    assert report['completion_queue'][0]['disposition']=='archived_not_queued'


def test_stage_costs_from_report():
    costs=stage_costs(INC['model_attempts']);assert sum(x['requests'] for x in costs.values())==35
    assert sum(x['successes'] for x in costs.values())==17
    assert sum(x['contract_failures'] for x in costs.values())==4


def test_price_per_million_denominator_and_labor_units():
    assert not missing_quantities('1.50 USD mỗi 1 triệu token đầu vào.','$1.50 per million input tokens.')
    assert missing_quantities('1.50 USD mỗi 1 triệu token đầu vào.','$1.50 per thousand input tokens.')
    assert missing_quantities('370 giờ làm việc của kỹ sư','370 hours')


def test_final_review_truncation_splits_and_keeps_negative(root,production,topic,deep_article,brief,evidence,second_evidence,review,config):
    from src.schemas import QualityScoreResponse,PublicationDecisionsResponse
    from src.risk_completion import RiskPatch
    from test_editorial_completion_v324 import choose_risk
    a=deep_article.model_copy(deep=True); a.description=a.title
    class J:
        run_id='review-split';stage='final_review'
        def __init__(self):self.report={};self.calls=[]
        def ask(self,p,data,schema,**kw):
            self.calls.append((schema,data))
            if schema is ReleaseReview: raise OutputTruncated('synthetic token cut')
            if schema is RiskPatch: return choose_risk(data)
            row=review.model_dump()
            if schema is QualityScoreResponse:row['supported']=False;row['factual_issues']=['Synthetic unresolved factual blocker']
            return schema.model_validate({k:row[k] for k in schema.model_fields})
    j=J();result,errors,_,_=evaluate(root,production,topic,a,[evidence,second_evidence],brief,j,[],config[3],'final_review')
    assert [x[0] for x in j.calls[:4]]==[ReleaseReview,ReleaseReview,QualityScoreResponse,PublicationDecisionsResponse]
    assert all(d['article']==a.model_dump() for _,d in j.calls[:4])
    assert 'AI reviewer found unsupported claims' in errors and not result['gate_passed']
    assert [x['strategy'] for x in j.report['payload_recovery']]==['split_risk_records','split_scores_publication_risks']


def test_source_fallback_uses_distinct_enabled_channel(root,production,monkeypatch):
    from src import collect as c
    from src.config import Source
    from src.network import FetchError
    from src.storage import now
    base=dict(name='Fixture',url='https://api.github.com/search/repositories',type='github',category='coding',language='en',reliability=85,priority=9,official=False,enabled=True,interval_hours=1)
    github=Source(id='blocked',**base); hn=Source(id='hn',**{**base,'url':'https://hn.algolia.com/api/v1/search','type':'hn','category':'general','priority':5})
    calls=[]
    def items(src,*_):
        calls.append((src.id,src.query))
        if src.id=='blocked':raise FetchError('Robots policy unavailable or disallowed')
        return [{'url':'https://example.com/current-tool','title':'Current independent tool','published':now().isoformat(),'signal':5}] if src.query else []
    monkeypatch.setattr(c,'items_for',items)
    class Fetch:
        def get(self,url):
            assert url=='https://example.com/current-tool'
            return url,('<article><h1>Current tool</h1><p>'+('Independent descriptive evidence provides implementation context, documented constraints, technical options and original analysis. '*8)+'</p></article>').encode(),{}
    r=report_base('fallback','full');ev=c.collect(production,[github,hn],Fetch(),State(root),r)
    assert r['sources_failed']==1 and r['source_fallbacks'][0]['status']=='discovery_recovered'
    assert len(ev)==1 and ev[0].signal_details['fallback_for']=='blocked' and ev[0].signal_details['fresh_observation']
    assert calls[0][0]=='blocked' and calls[1][0]=='hn'


def test_prewrite_novelty_negative_stops_before_drafting(root,production,topic,brief,evidence,second_evidence,monkeypatch):
    from src.integrity import prepare_plan
    from src.main import prompt
    from src.schemas import PrewriteNovelty,EditorialPlan
    from integrity_fixtures import mock_plan
    monkeypatch.setattr('src.published.research_related',lambda *a:[{'related_id':'existing','title':'Related published article','excerpt':'Synthetic older comparison text.'}])
    class J:
        run_id='novelty';stage=''
        def __init__(self):self.report={}
        def ask(self,p,data,schema,**kw):
            if schema is EditorialPlan:return schema.model_validate(mock_plan(data))
            assert schema is PrewriteNovelty
            return schema.model_validate({'related_checks':[{'related_id':'existing','verdict':'overlapping','contribution':'This candidate repeats the same conclusions with no new reader value.'}]})
    j=J();_,_,errors=prepare_plan(root,production,topic,brief,[evidence,second_evidence],j,prompt,bounded_data,checkpoint)
    assert 'Related-post novelty requires revision: existing' in errors
    assert j.report['prewrite_integrity'][-1]['status']=='rejected'


def test_acceptance_checker_rejects_incident_and_missing_artifact(root):
    from src.qa_acceptance import assess
    assert not assess(INC,root)['machine_output_acceptance']
    r={'application_version':'3.2.7','mode':'full','editorial_run_policy':'fresh_only','pending_topics':0,'status':'SUCCESS','generated_articles':1,'ready_output_paths':['output/missing'],'quality_gate_results':[{'status':'ready'}]}
    assert not assess(r,root)['machine_output_acceptance']


def test_acceptance_checker_rejects_flag_only_synthetic_output(root):
    from src.qa_acceptance import assess,FLOORS
    from src.strict_release import POLICY,GATES
    d=root/'output'/'fixture';d.mkdir();key='fixture-digest';cov=dict(expected_units=13,reviewed_units=13,expected_gates=len(GATES),reviewed_gates=len(GATES),seo_profiles=1)
    meta=dict(article_digest=key,editorial_version=APPLICATION_VERSION,human_approval_status='pending',publication_state='unconfirmed',release_state='machine_accepted',strict_release_audit_passed=True,integrity_review_passed=True,publication_qa_passed=True,risk_review_passed=True)
    q=dict(status='ready',errors=[],quality_score=96,review=dict(gate_passed=True,gate_errors=[],scores=FLOORS,quality_article_digest=key,strict_release=dict(policy=POLICY,passed=True,issues=[],coverage=cov,article_digest=key),integrity_audit=dict(passed=True,article_digest=key)))
    for name,obj in [('metadata.json',meta),('quality-report.json',q)]: (d/name).write_text(json.dumps(obj))
    for name in ('article.md','article.html','evidence-snapshot.json','research.json','sources.json'):(d/name).write_text('synthetic fixture only')
    r=dict(application_version=APPLICATION_VERSION,mode='full',editorial_run_policy='fresh_only',pending_topics=0,status='SUCCESS',generated_articles=1,ready_output_paths=['output/fixture'],quality_gate_results=[dict(status='ready',quality_article_digest=key,strict_release={'passed':True},integrity_passed=True)])
    # v3.3.3 no longer accepts dummy files with passing flags alone.
    assert not assess(r,root)['machine_output_acceptance']
    cov['reviewed_units']=12;(d/'quality-report.json').write_text(json.dumps(q))
    assert not assess(r,root)['machine_output_acceptance']
