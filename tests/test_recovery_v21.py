from dataclasses import replace
from types import SimpleNamespace
from datetime import timedelta
import json
import pytest
from src.main import pipeline,report_base
from src.selection import select_candidates
from src.storage import State,now
from src.research import source_policy
from src.ai import ProviderUnavailable, Gemini,reserve,finish_reservation
from test_ai import Fake,ApiFailure,Reply,setup

ARGS=SimpleNamespace(mode='full',category='',product='',topic='',max_articles=1)

def configure(monkeypatch,ev):
    monkeypatch.setattr('src.main.collect',lambda *a,**k:ev)
    monkeypatch.setattr('src.main.sitemap_links',lambda *a:[])

def noise(evidence,n):
    return [replace(evidence,id=f'noise{i}',url=f'https://noise{i}.example.org/',title=f'Unrelated short source {i}',text='Only a short teaser with no useful evidence.',official=False,reliability=65,publisher=f'noise{i}') for i in range(n)]

@pytest.mark.parametrize('total',[45,46])
def test_report_scenario_outputs_after_overload(root,config,evidence,second_evidence,brief,long_article,review,monkeypatch,total):
    clock=[now()]
    monkeypatch.setattr('src.ai.now',lambda:clock[0])
    monkeypatch.setattr('src.storage.now',lambda:clock[0])
    monkeypatch.setattr('src.ai.time.sleep',lambda seconds:clock.__setitem__(0,clock[0]+timedelta(seconds=seconds)))
    # Counts and failure types match the user's run reports; source content/AI responses are synthetic.
    ev=[evidence,second_evidence]+noise(evidence,total-2)
    configure(monkeypatch,ev)
    responses=[ApiFailure(504),ApiFailure(503),ApiFailure(504),brief.model_dump_json(),long_article.model_dump_json(),review.model_dump_json(),long_article.model_dump_json(),review.model_dump_json()]
    r=report_base('incident','full'); fake=Fake(responses)
    pipeline(root,ARGS,'incident',r,ai_client=fake,fetcher=object())
    assert r['discovered_topics']==total and r['selected_topics']>=1 and r['generated_articles']==1,r
    assert r['api_requests']==10 and r['stage_progress'][0]['stage']=='research_brief'
    assert sum(x['status']=='rejected' for x in r['topic_decisions'])==total-2
    assert len(State(root).data['model_health'])==3
    assert (root/r['output_paths'][0]/'article.md').exists() and (root/r['output_paths'][0]/'article.html').exists()
    assert json.loads((root/r['output_paths'][0]/'quality-report.json').read_text())['quality_score']==100

def test_provider_interruption_and_resume_cached_stages(root,evidence,second_evidence,brief,long_article,review,monkeypatch):
    ev=[evidence,second_evidence]; configure(monkeypatch,ev)
    # Simulate the provider becoming unavailable after two completed stages,
    # not the removed artificial run budget.
    ask=Gemini.ask
    def interrupt(self,*a,**k):
        if self.stage=='draft_review': raise ProviderUnavailable('Simulated provider interruption')
        return ask(self,*a,**k)
    monkeypatch.setattr(Gemini,'ask',interrupt)
    r=report_base('first','full')
    with pytest.raises(ProviderUnavailable): pipeline(root,ARGS,'first',r,ai_client=Fake([brief.model_dump_json(),long_article.model_dump_json()]),fetcher=object())
    assert r['api_requests']==3 and State(root).data['pending'] and not list((root/'output').rglob('article.html'))
    # Evidence access time changes but content and sources are unchanged.
    configure(monkeypatch,[replace(e,accessed=(now()+timedelta(minutes=1)).isoformat()) for e in ev])
    monkeypatch.setattr(Gemini,'ask',ask)
    r2=report_base('second','full'); fake=Fake([review.model_dump_json(),long_article.model_dump_json(),review.model_dump_json()])
    pipeline(root,ARGS,'second',r2,ai_client=fake,fetcher=object())
    assert r2['generated_articles']==1 and r2['api_requests']==4 and r2['cache_hits']==3,r2
    assert r2['topic_decisions'][0]['resumed'] and not State(root).data['pending']

def test_primary_scope_is_not_independent_verification(root,config,evidence,topic):
    # Synthetic substantive official document, not real product claims.
    e=replace(evidence,evergreen=True,text=evidence.text+' '.join(f'context{i} describes a distinct documented concept.' for i in range(100)))
    topic.release_status='evergreen'; topic.content_type='How-to Tutorial'
    assert source_policy(topic,[e],config[0])=='official_primary_only'
    topic.content_type='Product Comparison'
    assert source_policy(topic,[e],config[0])=='insufficient'
    topic.content_type='How-to Tutorial'; topic.release_status='preview'
    assert source_policy(topic,[e],config[0])=='insufficient'
    topic.release_status='evergreen'; config[0].allow_primary_source_articles=False
    assert source_policy(topic,[e],config[0])=='insufficient'

def test_unrelated_sources_never_pad_dossier(root,config,evidence,second_evidence):
    s,_,cats,scoring,_=config
    unrelated=replace(second_evidence,title='Different audio synthesis product',text='Audio signal harmonics spectrum timbre synthesis ' * 80)
    r=report_base('selection','full')
    assert not select_candidates([evidence,unrelated],State(root),s,cats,scoring,ARGS,r)
    assert r['rejected_topics']==2 and all('reason' in x for x in r['topic_decisions'])

def test_cooldown_persists_across_runs(root,config,monkeypatch):
    ai,fake,state,r=setup(root,config,[ApiFailure(504),'{"ok":true}'])
    assert ai.ask('first',{},Reply).ok and len(fake.calls)==2
    finish_reservation(state,'run'); s,_,_,_,models=config
    state=State(root); reserve(state,s,'next'); r=report_base('next','full'); fake=Fake(['{"ok":true}']); new=Gemini(s,models,state,'next',r,client=fake)
    assert new.ask('next',{},Reply).ok and fake.calls[0]['model']==models['order'][1]
    assert models['order'][0] in r['model_skips']

def test_filters_respected(root,config,evidence,second_evidence):
    s,_,cats,scoring,_=config; r=report_base('target','full')
    args=SimpleNamespace(mode='full',category='',product='Not-existing-product',topic='',max_articles=1)
    assert select_candidates([evidence,second_evidence],State(root),s,cats,scoring,args,r)==[]

def test_primary_source_only_pipeline_discloses_limitation(root,evidence,brief,long_article,review,monkeypatch):
    e=replace(evidence,evergreen=True,text=evidence.text+' '.join(f'context{i} describes a distinct documented concept.' for i in range(100)))
    configure(monkeypatch,[e])
    f=brief.findings[-1]; f.evidence_ids=[e.id]; f.excerpt_source_id=e.id; f.excerpt='The documentation describes a manual export workflow.'
    for sec in long_article.sections:
        for claim in sec.claims:
            claim.source_id=e.id; claim.excerpt='The documentation describes a manual export workflow.'
    long_article.limitations=['Bài dựa trên tài liệu chính thức, chưa có đối chiếu độc lập.']
    fake=Fake([brief.model_dump_json(),long_article.model_dump_json(),review.model_dump_json(),long_article.model_dump_json(),review.model_dump_json()]); r=report_base('primary','full')
    pipeline(root,ARGS,'primary',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1,r
    dest=root/r['output_paths'][0]
    assert json.loads((dest/'metadata.json').read_text())['source_policy']=='official_primary_only'
    assert 'chưa có đối chiếu độc lập' in (dest/'article.html').read_text()

def test_research_brief_repair_before_reject(root,evidence,second_evidence,brief,long_article,review,monkeypatch):
    configure(monkeypatch,[evidence,second_evidence]); invalid=brief.model_copy(deep=True); invalid.findings[0].excerpt='Invented excerpt not present in the original source.'
    fake=Fake([invalid.model_dump_json(),brief.model_dump_json(),long_article.model_dump_json(),review.model_dump_json(),long_article.model_dump_json(),review.model_dump_json()]); r=report_base('research-repair','full')
    pipeline(root,ARGS,'research-repair',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1 and r['api_requests']==8
    assert [x['stage'] for x in r['stage_progress']][:2]==['research_brief','research_repair']
