"""Regressions for incident 52460665439-1: evidence IDs, project scope, recovery.
Source passages and model output in these tests are synthetic fixtures, not a
live verification of external product claims or a live Gemini test.
"""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import pytest
from src.ai import Gemini, ProviderUnavailable
from src.main import pipeline, report_base, bounded_data, prompt
from src.research import source_policy, validate_brief, citation_contract
from src.evidence_ids import normalize_brief, normalize_article
from src.schemas import ResearchBrief, WorkflowStep
from src.selection import related, make_topic, select_candidates
from src.storage import State
from src.source_context import build_evidence_context
from test_ai import Fake, ApiFailure, Reply, setup
from test_recovery_v21 import ARGS, configure


def test_registry_id_normalized_without_another_api_call(config,topic,evidence,second_evidence,brief):
    brief.findings[0].excerpt_source_id=evidence.source_id
    brief.findings[2].excerpt_source_id=second_evidence.source_id
    old=brief.model_dump()
    assert 'Research finding references unknown or missing evidence' in validate_brief(brief,topic,[evidence,second_evidence],config[0])
    fixed,changes=normalize_brief(brief,[evidence,second_evidence])
    assert len(changes)==2 and not validate_brief(fixed,topic,[evidence,second_evidence],config[0])
    assert brief.model_dump()==old


def test_shared_registry_id_disambiguated_by_original_excerpt(evidence,second_evidence,brief):
    second_evidence=replace(second_evidence,source_id=evidence.source_id)
    brief.findings[2].excerpt_source_id=evidence.source_id
    fixed,changes=normalize_brief(brief,[evidence,second_evidence])
    assert fixed.findings[2].excerpt_source_id==second_evidence.id and len(changes)==1


def test_ambiguous_registry_id_not_guessed(evidence,second_evidence,brief):
    second_evidence=replace(second_evidence,source_id=evidence.source_id,text=second_evidence.text+' '+brief.findings[0].excerpt)
    brief.findings[0].excerpt_source_id=evidence.source_id
    fixed,changes=normalize_brief(brief,[evidence,second_evidence])
    assert not changes and fixed.findings[0].excerpt_source_id==evidence.source_id


def test_wrong_canonical_id_never_reassigned(evidence,second_evidence,brief):
    brief.findings[0].excerpt_source_id=second_evidence.id
    brief.findings[0].evidence_ids=[second_evidence.id]
    fixed,changes=normalize_brief(brief,[evidence,second_evidence])
    assert not changes and fixed.findings[0].excerpt_source_id==second_evidence.id


def test_invented_quote_and_unknown_alias_rejected(config,topic,evidence,second_evidence,brief):
    brief.findings[0].excerpt_source_id=evidence.source_id
    brief.findings[0].excerpt='This completely invented quote does not occur.'
    brief.findings[1].excerpt_source_id='nonexistent-feed'
    fixed,changes=normalize_brief(brief,[evidence,second_evidence])
    assert not changes and validate_brief(fixed,topic,[evidence,second_evidence],config[0])


def test_no_fake_independent_coverage_from_bad_quotes(config,topic,evidence,second_evidence,brief):
    brief.findings[2].excerpt='Invented quote from the independent publisher.'
    errors=validate_brief(brief,topic,[evidence,second_evidence],config[0])
    assert 'Research evidence excerpt is not grounded' in errors
    assert 'Research brief lacks independent source coverage' in errors


def test_source_registry_removed_from_model_payload(evidence,topic):
    data=build_evidence_context([evidence],2500,{'topic':topic.model_dump()})
    assert data[0]['id']==evidence.id and 'source_id' not in data[0]


def test_minimum_coverage_explicit_in_research_payload(root,config,evidence,second_evidence,topic):
    p=prompt(root,'research_brief')
    data=bounded_data([evidence,second_evidence],{'topic':topic.model_dump()},p,config[0],ResearchBrief)
    c=data['citation_contract']
    assert c['minimum_independent_publishers']==2 and c['require_official_document']
    assert c['minimum_independent_publishers_without_official']==3
    assert {x['id'] for x in c['documents']}=={evidence.id,second_evidence.id}


def repo_fixture(evidence):
    # Synthetic project documentation with three distinct facts and enough substance.
    extra=' '.join(f'Example detail {i} documents another concept for this demonstration.' for i in range(100))
    return replace(evidence,url='https://github.com/example/research-workspace',publisher='github:example',title='GitHub - example/research-workspace: AI prompt research workflow',official=False,reliability=75,category='prompts',evergreen=True,text=evidence.text+' '+extra,source_id='github_prompts')


def test_repository_primary_scope_without_unrelated_sources(root,config,evidence,second_evidence,brief):
    repo=repo_fixture(evidence)
    unrelated=replace(second_evidence,title='Generic prompt engineering course',category='prompts',evergreen=True,text='Prompt engineering and workflow examples for unrelated video generation. '*100)
    assert not related(repo,unrelated)
    s,_,cats,scoring,_=config
    t=make_topic(repo,ARGS,cats)
    assert t.product=='example/research-workspace'
    assert source_policy(t,[repo],s)=='project_primary_only'
    brief.findings[-1].excerpt_source_id=repo.id
    brief.findings[-1].evidence_ids=[repo.id]
    brief.findings[-1].excerpt='The documentation describes a manual export workflow.'
    brief.workflow_goal='Create a research workspace'
    brief.workflow_plan=['Choose input','Organize notes','Check evidence']
    assert not validate_brief(brief,t,[repo],s)
    t.content_type='Product Comparison'
    assert source_policy(t,[repo],s)=='insufficient'


def test_repository_cannot_use_background_as_primary(config,evidence,second_evidence,brief):
    repo=repo_fixture(evidence)
    t=make_topic(repo,ARGS,config[2])
    for i,f in enumerate(brief.findings):
        f.excerpt_source_id=second_evidence.id; f.evidence_ids=[second_evidence.id]
        f.excerpt=['Example AI research workspace supports a manual export workflow.', 'The independent article compares the organization of project notes.', 'Its discussion emphasizes portability, review and manual verification before sharing.'][i]
    brief.workflow_goal='Create a workspace'; brief.workflow_plan=['Prepare','Organize','Validate']
    assert 'Research brief must cite the primary project repository' in validate_brief(brief,t,[repo,second_evidence],config[0])


def test_article_registry_id_correction(evidence,second_evidence,long_article):
    long_article.introduction_claims[0].source_id=evidence.source_id
    fixed,changes=normalize_article(long_article,[evidence,second_evidence])
    assert len(changes)==1 and fixed.introduction_claims[0].source_id==evidence.id


def test_full_pipeline_repairs_identity_locally_and_exports(root,evidence,second_evidence,brief,long_article,review,monkeypatch):
    configure(monkeypatch,[evidence,second_evidence])
    for f in brief.findings:
        f.excerpt_source_id=next(e.source_id for e in [evidence,second_evidence] if e.id==f.excerpt_source_id)
    long_article.introduction_claims[0].source_id=evidence.source_id
    state=State(root); state.quota()['requests']=39; state.save()
    r=report_base('v24-replay','full')
    fake=Fake([brief.model_dump_json(),long_article.model_dump_json(),review.model_dump_json(),long_article.model_dump_json(),review.model_dump_json()])
    pipeline(root,ARGS,'v24-replay',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1 and r['api_requests']==7,r
    assert r['stage_progress'][2]['stage']=='draft'  # no wasted research repair
    assert len(r['citation_normalizations'])==5
    assert r['ready_output_paths'] and not r['rejected_output_paths']
    path=root/r['ready_output_paths'][0]
    assert (path/'article.md').exists() and (path/'article.html').exists()
    assert json.loads((path/'quality-report.json').read_text())['quality_score']==100
    assert all((root/p).is_file() for p in r['checkpoint_paths'])
    assert State(root).quota()['requests']==46


def test_failed_review_leaves_unreviewed_draft_checkpoint(root,evidence,second_evidence,brief,long_article,monkeypatch):
    configure(monkeypatch,[evidence,second_evidence]); orig=Gemini.ask
    def interrupted(self,*a,**k):
        if self.stage=='draft_review': raise ProviderUnavailable('simulated outage')
        return orig(self,*a,**k)
    monkeypatch.setattr(Gemini,'ask',interrupted)
    r=report_base('interrupted','full')
    with pytest.raises(ProviderUnavailable):
        pipeline(root,ARGS,'interrupted',r,ai_client=Fake([brief.model_dump_json(),long_article.model_dump_json()]),fetcher=object())
    assert r['generated_articles']==0 and not list((root/'output').rglob('article.html'))
    path=next(root/p for p in r['checkpoint_paths'] if p.endswith('/draft.json'))
    saved=json.loads(path.read_text())
    assert saved['status']=='unreviewed_checkpoint' and saved['data']['title']==long_article.title
    assert State(root).data['pending']


def test_expired_transient_model_reusable_in_same_run(root,config,monkeypatch):
    clock=[datetime(2026,12,29,6,0,tzinfo=timezone.utc)]
    monkeypatch.setattr('src.ai.now',lambda:clock[0]); monkeypatch.setattr('src.storage.now',lambda:clock[0])
    ai,fake,state,r=setup(root,config,[ApiFailure(503),'{"ok":true}','{"ok":true}'])
    assert ai.ask('one',{},Reply).ok
    first=ai.models[0]
    assert (datetime.fromisoformat(state.data['model_health'][first]['until'])-clock[0]).total_seconds()==120
    clock[0]+=timedelta(seconds=121)
    assert ai.ask('two',{},Reply).ok and fake.calls[-1]['model']==first


def test_legacy_transient_cooldown_migrated_without_resetting_daily_quota(root,config,monkeypatch):
    at=datetime(2026,12,29,6,10,tzinfo=timezone.utc)
    monkeypatch.setattr('src.ai.now',lambda:at); monkeypatch.setattr('src.storage.now',lambda:at)
    s,*_,models=config; state=State(root); first,second=models['order'][:2]
    state.quota()['requests']=39
    state.data['model_health']={first:{'until':(at+timedelta(minutes=40)).isoformat(),'reason':'HTTP_503'},second:{'until':(at+timedelta(hours=24)).isoformat(),'reason':'HTTP_404'}}
    old_404=state.data['model_health'][second].copy(); state.save()
    ai=Gemini(s,models,state,'migrate',report_base('migrate','full'),client=Fake(['{"ok":true}']))
    assert ai.ask('new',{},Reply).ok
    assert state.quota()['requests']==40 and state.data['model_health'][second]==old_404
