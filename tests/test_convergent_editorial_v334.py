"""Actual production incident measurements; source/AI replies reconstructed in tests."""
import json
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import pytest
from pydantic import ValidationError
from src.substance import KnowledgeSelection,evidence_registry,resolve_selection,build_map,chunks,map_errors
from src.editorial_convergence import growth_plan,fresh_candidate_extension,recovery_seconds,reserve_attempt
from src.current_completion import recovery_rank
from src.evidence_ids import grounded
from src.drafting import Blueprint,SectionPlan,BlueprintRepair,repair_blueprint,blueprint_errors
from src.main import prompt,checkpoint,bounded_data
from src.storage import State
from src.lifecycle import apply_human_review,active_history
from test_system_audit_v320 import production
from test_depth_v27 import deep_article
INC=json.loads((Path(__file__).parent/'fixtures/incidents/v333-run-52931040130-1.json').read_text())

@pytest.mark.parametrize('i',[0,1])
def test_production_depth_stall_allocates_global_shortage_and_admits_progress(i):
    result=INC['quality_gate_results'][i];d=result['content_audit']['depth'];progress=INC['completion_queue'][i]
    targets,additional,allocation=growth_plan(d)
    assert additional==0 and len(targets)==3 and 4 in targets and set(targets)-{4}
    assert sum(allocation.values())>=1500-d['narrative_words']
    review={'quality_score':None,'stage':'local_preflight','content_audit':result['content_audit'],'completion_progress':progress}
    rank=recovery_rank(review,result['errors'],d['deficit']);assert rank and rank[0]==1
    assert 180<recovery_seconds(rank,d['deficit'])<983.43
    assert recovery_rank(review,[*result['errors'],'Unsupported claim'],d['deficit']) is None
    assert recovery_rank({**review,'completion_progress':{'starting_deficit':d['deficit']}},result['errors'],d['deficit']) is None
    assert recovery_rank({**review,'quality_score':89},result['errors'],d['deficit']) is None

@pytest.mark.parametrize('remaining,expected',[(983.43,14),(599.99,12)])
def test_incident_research_limit_adaptive(remaining,expected):
    b=INC['candidate_budget'];assert fresh_candidate_extension(b['research_candidates'],b['research_attempted'],23,b['manuscripts_attempted'],b['manuscripts'],remaining,[])[0]==expected
    assert fresh_candidate_extension(12,12,23,6,6,983.43,[])[0]==12


def test_actual_overlong_excerpt_uses_exact_windows_not_fuzzy(evidence,topic):
    over=[r['excerpt'] for m in INC['knowledge_maps'] for c in m['map']['chunks'] for r in c['requirements'] if len(r['excerpt'].split())>20]
    assert len(over)>=9
    for quote in over:
        e=replace(evidence,text=quote);rows=chunks(topic,[e]);registry=evidence_registry(rows)
        assert not grounded(quote,e) and registry
        assert all(grounded(x['excerpt'],e) for x in registry.values())
        anchor=next(iter(registry));cid=rows[0]['chunk_id']
        resp=KnowledgeSelection(core_chunks=[dict(chunk_id=cid,rationale='Synthetic relevant passage classification for regression.',requirements=[dict(explanation='Explain the source mechanism in this synthetic regression case',evidence_id=anchor,terms=[])])],context_chunks=[])
        ok,errors,foreign=resolve_selection(resp,topic,[e],rows);assert cid in ok and not errors and not foreign
        resp.core_chunks[0].requirements[0].evidence_id='KE_unknown'
        ok,errors,foreign=resolve_selection(resp,topic,[e],rows);assert not ok and cid in errors


def test_knowledge_schema_disallows_context_requirements():
    with pytest.raises(ValidationError):KnowledgeSelection(core_chunks=[],context_chunks=[{'chunk_id':'K001','disposition':'context','rationale':'Some reason','requirements':[]}])
    with pytest.raises(ValidationError):KnowledgeSelection(core_chunks=[{'chunk_id':'K001','rationale':'Some reason','requirements':[]}],context_chunks=[])


def test_targeted_map_repair_retains_valid_siblings(root,production,topic,evidence,brief):
    ev=[replace(evidence,text='\n\n'.join(f'The source section {i} explains independently verifiable editorial research steps and records the original observations before using the available information. '*12 for i in range(4)))];rows=chunks(topic,ev);assert len(rows)>=3
    class Adapter:
        run_id='334-map';report={};last_cache_key=None
        def ask(self,p,data,schema,**kw):
            if 'record_defects' in data:assert list(data['record_defects'])==['K001'] and data['locked_chunk_ids']
            result=[]
            for c in data['source_chunks']:
                anchor=next(x['evidence_id'] for x in data['evidence_registry'] if x['chunk_id']==c['chunk_id'])
                if c['chunk_id']=='K001' and 'record_defects' not in data:anchor='KE_foreign'
                result.append(dict(chunk_id=c['chunk_id'],rationale='This chunk contains substantive synthetic editorial evidence.',requirements=[dict(explanation='Explain the source research mechanism in '+c['chunk_id'],evidence_id=anchor,terms=[])]))
            return schema(core_chunks=result,context_chunks=[])
    ai=Adapter();plan=SimpleNamespace(thesis='Source based analysis');km,errors=build_map(root,production,topic,ev,brief,plan,ai,lambda *a,**k:None)
    assert not errors and len(km.chunks)==len(rows) and not map_errors(km,topic,ev)
    assert ai.report['knowledge_record_repairs'][0]['accepted_ids']==['K001']


def test_blueprint_repairs_three_sections_and_unassigned_knowledge(root,production,topic,evidence,deep_article):
    b=Blueprint(**deep_article.model_dump(exclude={'sections'}),section_plans=[SectionPlan(heading=x.heading,reader_question='Question '+str(i),contribution='Contribution '+str(i),knowledge_ids=['K001:1'] if i==1 else []) for i,x in enumerate(deep_article.sections[:3],1)])
    knowledge=[{'requirement_id':x} for x in ['K001:1','K002:1']];contract={'minimum_sections':4,'maximum_sections':8}
    class Adapter:
        run_id='334-plan';report={}
        def ask(self,p,data,schema,**kw):
            assert schema==BlueprintRepair and data['required_additions']==1 and data['replace_indices']==[]
            assert data['unassigned_requirements']==[knowledge[1]]
            return schema(replacements=[],additions=[SectionPlan(heading='Fourth unique section',reader_question='Fourth question',contribution='Fourth contribution')],assignments=[{'requirement_id':'K002:1','section_index':4}])
    repaired,err=repair_blueprint(root,production,topic,[evidence],Adapter(),b,contract,knowledge,prompt,bounded_data,lambda *a,**k:None)
    assert not err and repaired.section_plans[:3]==b.section_plans and repaired.title==b.title and repaired.workflow_steps==b.workflow_steps
    assert not blueprint_errors(repaired,contract,['K001:1','K002:1'])


def test_same_digest_same_strategy_not_repeated(article,topic):
    ai=SimpleNamespace(report={});assert reserve_attempt(ai,topic,article,'append',[1,4]);assert not reserve_attempt(ai,topic,article,'append',[4,1]);assert reserve_attempt(ai,topic,article,'replace',[1,4]);assert reserve_attempt(ai,topic,article.model_copy(update={'conclusion':'New conclusion'}),'append',[1,4])


def test_human_review_explicit_no_publication_or_quota_reset(root):
    state=State(root);d='a'*64;row={'topic_id':'t','path':'output/article','article_digest':d,'review_state':'machine_reviewed','publication_state':'unconfirmed'}
    state.data['history']=[row];state.data['editorial_attempts']=[{**row,'run_id':'test'}];state.data['quota']['keep']={'requests':11}
    decision={'topic_id':'t','article_digest':d,'verdict':'rejected','reason':'Explicit test reviewer decision'}
    with pytest.raises(ValueError):apply_human_review(state,{**decision,'article_digest':'b'*64})
    apply_human_review(state,decision);assert not active_history(state.data['history'])
    assert row['publication_state']=='unconfirmed' and state.data['quota']['keep']=={'requests':11}
    row['publication_state']='rss_observed';assert active_history(state.data['history'])==[row]
    assert State(root).data['history'][0]['human_review']['article_digest']==d


def test_growth_does_not_remove_existing_knowledge(article,topic,evidence):
    from src.editorial_convergence import preserves_knowledge
    from src.schemas import KnowledgeMap
    a=article.model_copy(deep=True);a.sections[0].markdown+='\n\nExample workspace uses the specific term AlphaMechanism.'
    km=KnowledgeMap(chunks=[dict(chunk_id='K001',disposition='core',rationale='Synthetic source coverage regression test only.',requirements=[dict(explanation='Explain the documented mechanism in context',source_id=evidence.id,excerpt='The example product offers a configurable research workspace.',terms=['AlphaMechanism'])])])
    plan=SimpleNamespace(knowledge_map=km);b=a.model_copy(deep=True);b.sections[0].markdown=b.sections[0].markdown.replace('AlphaMechanism','Generic mechanism')
    assert not preserves_knowledge(a,b,plan)
    assert preserves_knowledge(a,a,plan)
