"""Exact rejected Markdown, reconstructed structured input, synthetic evidence and reviewers.

The evidence passages are paraphrased test data, NOT the original production snapshot.
"""
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
import re
import pytest
import yaml
from test_system_audit_v320 import production
from src.schemas import Article,Section,WorkflowStep,KnowledgeMap,SubstanceResponse,EditorialPlan
from src.substance import chunks,requirements,map_errors,issues,narrative,identity,validate_record,missing_terms,required
from src.editorial_substance import workflow_closure_errors,metadata_alignment
from src.citation_rendering import article_marker_errors,render_markers,visible_marker_errors,marker_ids
from src.storage import stamp

SOURCE='https://blog.github.com/engineering/architecture-optimization/re-architecting-githubs-dns-building-a-simpler-more-resilient-stack/'
SOURCE_ID='dfc5dd78d0a4fb3c'
# Synthetic paraphrases for regression only; no production evidence snapshot available.
PASSAGES=[
    'Unbound handled recursive requests while NSD handled intermediate authoritative service.',
    'The replacement combines PowerDNS Recursor, PowerDNS Authoritative Server and dnsdist in a common DNS architecture.',
    'The dnstap interface captures traffic for shadow testing, without returning the shadow system response to the client.',
    'Lightning Stream copies LMDB state through shared Azure Blob Storage snapshots, rather than relying on primary-secondary zone transfers.',
    'Multiple writers converge eventually; local reads can continue while shared storage is temporarily unavailable. DNSSEC key state also needs replication.',
    'Zone Updater obtains the zone inventory from the authoritative REST API and rewrites Recursor forward-zones configuration.',
]
CONTEXT='A DNS architecture review needs to identify the data plane, control plane and failure boundary separately. A diagram alone cannot establish performance under production workloads. Operational changes require a migration plan with explicit verification conditions and a way to reverse a failed rollout. '

@pytest.fixture
def incident(topic,evidence):
    raw=(Path(__file__).parent/'fixtures/incidents/v332-excelsior-article.md').read_text(encoding='utf-8')
    _,front,body=raw.split('---\n',2);meta=yaml.safe_load(front)
    parts=re.split(r'(?m)^## ',body);intro=re.sub(r'(?m)^# .*\n','',parts[0],count=1).strip()
    secs=[Section(heading=x.split('\n',1)[0],markdown=x.split('\n',1)[1].strip(),claims=[]) for x in parts[1:5]]
    workflow=parts[5]
    def field(name):return re.search(r'\*\*'+name+r':\*\* (.+)',workflow).group(1)
    step=WorkflowStep(kind='action',title='Phân tích cấu trúc phân giải hiện tại',input=field('Đầu vào'),prompt=field('Thao tác'),expected_output=field('Đầu ra mong đợi'),validation=field('Kiểm tra'),handoff=field('Chuyển tiếp'))
    a=Article(**{k:meta[k] for k in ('title','seo_title','description','slug','category','tags','summary')},introduction=intro,introduction_claims=[],sections=secs,conclusion=parts[6].split('\n',1)[1].strip(),conclusion_claims=[],limitations=re.findall(r'(?m)^- (.+)',parts[7]),editorial_notes=[],workflow_steps=[step])
    ev=replace(evidence,id=SOURCE_ID,url=SOURCE,title=meta['event'],text='\n\n'.join(x+' '+CONTEXT*2 for x in PASSAGES))
    t=topic.model_copy(update={'title':meta['title'],'product':'','event':meta['event'],'feature':'Excelsior','angle':'Kiến trúc DNS','category':'coding','content_type':'Technology Explained','primary_keyword':meta['primary_keyword'],'evidence_ids':[ev.id]})
    return a,t,[ev],meta

def make_map(t,ev):
    rows=[]
    concepts=[['Unbound','NSD'],['PowerDNS Recursor','dnsdist'],['dnstap'],['Lightning Stream','LMDB','Azure Blob Storage'],['DNSSEC'],['Zone Updater','forward-zones']]
    for c in chunks(t,ev):
        req=[dict(explanation='Explain the architecture relationship in source passage number '+str(i+1),source_id=c['source_id'],excerpt=p,terms=concepts[i]) for i,p in enumerate(PASSAGES) if p in c['text']]
        rows.append(dict(chunk_id=c['chunk_id'],disposition='core' if req else 'context',rationale='This passage supplies relevant context or necessary architectural details.',requirements=req))
    return KnowledgeMap(chunks=rows)

def response(a,km,selected=None,section_ids=None):
    blocks=narrative(a); section_ids=section_ids if section_ids is not None else [k for k in blocks if k.startswith('section_')]
    def anchor(bid):return ' '.join(blocks[bid].split()[:12])
    checks=[]
    for req in requirements(km,selected):
        bid=next((k for k,v in blocks.items() if all(x.casefold() in v.casefold() for x in req['terms'])),'section_1')
        checks.append(dict(requirement_id=req['requirement_id'],verdict='covered',block_id=bid,excerpt=anchor(bid),rationale='Synthetic positive reviewer assessment for testing deterministic validation.',correction=''))
    return SubstanceResponse(knowledge_checks=checks,scope_checks=[dict(chunk_id=x.chunk_id,verdict='appropriate',block_id='section_1',rationale='Synthetic scope assessment covers this entire collected passage.',correction='') for x in km.chunks if selected is None or x.chunk_id in selected],section_checks=[dict(block_id=bid,verdict='pass',excerpt=anchor(bid),rationale='Synthetic assessment of reader value for this section.',correction='') for bid in section_ids])

def test_actual_rejected_article_blocks_even_optimistic_reviewer(incident,production):
    a,t,ev,meta=incident;km=make_map(t,ev)
    assert required(production,t,ev) and not map_errors(km,t,ev)
    assert ' '.join(c['text'] for c in chunks(t,ev))==' '.join(ev[0].text.split())
    assert meta['release_state']=='machine_accepted' and meta['editorial_version']=='3.3.2'
    assert sum(len(marker_ids(s.markdown,[SOURCE_ID])) for s in a.sections)==22
    failures=issues(a,t,ev,km,[response(a,km)])
    absent={x for f in failures for x in f.get('missing_terms',[])}
    assert {'Lightning Stream','LMDB','Azure Blob Storage','dnstap','dnsdist','DNSSEC'}<=absent
    assert workflow_closure_errors(a)
    assert any('no verified local evidence' in x for x in article_marker_errors(a,ev,final=True))

def test_map_cannot_drop_tail_duplicate_or_invent_evidence(incident):
    a,t,ev,_=incident;km=make_map(t,ev)
    assert not map_errors(km,t,ev)
    for mutate in (lambda k:k.chunks.pop(),lambda k:k.chunks.append(k.chunks[0]),lambda k:setattr(next(x for x in k.chunks if x.requirements).requirements[0],'excerpt','Unrelated invented factual excerpt.'),lambda k:next(x for x in k.chunks if x.requirements).requirements[0].terms.append('Invented feature')):
        broken=km.model_copy(deep=True);mutate(broken);assert map_errors(broken,t,ev)

def test_headings_and_code_do_not_satisfy_omitted_knowledge(incident):
    a,t,ev,_=incident;km=make_map(t,ev)
    before=missing_terms(a,km);a.sections[0].markdown+='\n\n### Lightning Stream LMDB Azure Blob Storage\n\n```text\ndnstap dnsdist DNSSEC\n```'
    assert missing_terms(a,km)==before

def test_scope_and_semantic_negative_cannot_be_hidden_by_terms(incident):
    a,t,ev,_=incident;km=make_map(t,ev);r=response(a,km)
    r.scope_checks[-1].verdict='omission';r.scope_checks[-1].correction='Describe the distinct configuration refresh and data replication roles.'
    r.knowledge_checks[0].verdict='partial';r.section_checks[0].verdict='revise'
    codes={x['code'] for x in issues(a,t,ev,km,[r])}
    assert {'SOURCE_SCOPE_OMISSION','CORE_KNOWLEDGE_PARTIAL','SECTION_VALUE_INSUFFICIENT'}<=codes

def test_positive_record_and_tampered_identity(incident):
    a,t,ev,_=incident;km=make_map(t,ev)
    # Counterfactual synthetic positive manuscript, not a production-quality article.
    for req in requirements(km):a.sections[0].markdown+='\n\n'+req['excerpt']
    r=response(a,km);assert not issues(a,t,ev,km,[r])
    record={**identity(a,t,ev,km),'passed':True,'issues':[],'verified_at':stamp(),'responses':[r.model_dump()],'request_groups':[{'chunk_ids':[c.chunk_id for c in km.chunks],'section_ids':list(x.block_id for x in r.section_checks)}]}
    plan=type('Plan',(),{'knowledge_map':km})()
    assert not validate_record(record,a,t,ev,plan)
    stale=a.model_copy(update={'conclusion':a.conclusion+' Revision.'});assert validate_record(record,stale,t,ev,plan)
    changed=deepcopy(record);changed['responses'][0]['knowledge_checks'].pop();assert validate_record(changed,a,t,ev,plan)
    changed=deepcopy(record);changed['responses'][0]['knowledge_checks'][0]['verdict']='incorrect';assert validate_record(changed,a,t,ev,plan)

def test_citations_link_only_locally_grounded_and_preserve_code(incident):
    a,t,ev,_=incident;sid=ev[0].id
    from src.schemas import Claim
    a.sections[0].claims=[Claim(claim='The source discusses DNS service roles.',source_id=sid,excerpt=PASSAGES[0])]
    assert not any('section_1:' in x for x in article_marker_errors(a,ev,final=True))
    value=f'Nguồn [{sid}] và `[{sid}]`.\n\n```text\n[{sid}]\n```'
    rendered=render_markers(value,{sid:1},{sid:ev[0]},{sid})
    assert f'[1](<{SOURCE}>)' in rendered and rendered.count(f'[{sid}]')==2
    assert not visible_marker_errors(rendered,'<p>Reference 1</p><code>['+sid+']</code>',[sid])
    with pytest.raises(ValueError):render_markers(value,{sid:1},{sid:ev[0]},set())
    a.sections[0].markdown+=' [0123456789abcdef]';assert any('unknown source' in x for x in article_marker_errors(a,ev))

def test_workflow_single_complete_or_omitted_is_valid(incident):
    a,t,ev,_=incident;assert workflow_closure_errors(a)
    a.workflow_steps[0].handoff='Lưu danh sách đã kiểm tra và kết thúc quy trình.';assert not workflow_closure_errors(a)
    a.workflow_steps[0].handoff='Chuyển sang bước 2.';assert workflow_closure_errors(a)
    a.workflow_steps=[];assert not workflow_closure_errors(a)

def test_metadata_does_not_advertise_missing_concept(incident,brief):
    a,t,ev,meta=incident;result=metadata_alignment(meta,a,t,brief)
    assert meta['primary_keyword']!='Re-architecting GitHub’s DNS' and 'Lightning Stream' not in meta['semantic_keywords']
    assert meta['editorial_lane']=='engineering_and_programming' and result['search_volume_verified'] is False


from test_provider_continuation_v332 import virtual, LITE, Fake, ApiFailure, Gemini, State, storage, report_base, deep_article, audit_reply
from types import SimpleNamespace
import json

@pytest.mark.parametrize("incident_repair",[False,True])
def test_long_source_pipeline_and_artifact_tamper(root,production,config,deep_article,brief,evidence,second_evidence,review,monkeypatch,incident_repair):
    """Run real bounded production pipeline through strict QA and export.

    Synthetic article/evidence/judgments, scripted failures at the first
    research, prewrite and first section batch; no mocked validation gates.
    """
    import src.main as m
    from src.drafting import Blueprint,SectionPlan,DraftBatch,DraftSection
    from test_fresh_discovery_v310 import observed
    from test_recovery_v21 import ARGS
    from test_adaptive_v30 import step,plan as trial_plan,output as trial_output,verdict as trial_verdict
    from src.qa_acceptance import assess
    import yaml
    path=root/'config/settings.yaml';cfg=yaml.safe_load(path.read_text());cfg['transient_recovery_rounds']=2;path.write_text(yaml.safe_dump(cfg))
    c=virtual(monkeypatch,storage.now())
    monkeypatch.setattr(m,'time',SimpleNamespace(monotonic=c.monotonic))
    st=State(root);q=st.quota();q['model_blocks']={x:'daily quota' for x in config[-1]['order'] if x!=LITE};st.save()
    # Force the mock path to use exactly the production runtime policy; no
    # changes to validators, candidate code, or production configuration.
    class DeadlineGemini(Gemini):
        def __init__(self,*a,**kw):super().__init__(*a,**kw);self.deadline=c.monotonic()+2220
    monkeypatch.setattr(m,'Gemini',DeadlineGemini)
    from dataclasses import replace
    from src.schemas import KnowledgeMap,SubstanceResponse
    extra=[f'In example context number {i}, distinguish project notes from an independently verified source before sharing the document. The example workflow requires reviewers to record questions, identify unsupported statements and confirm the final document before handoff.' for i in range(14)]
    ev=[observed(replace(evidence,text=evidence.text+'\n\n'+'\n\n'.join(extra))),observed(second_evidence)]
    monkeypatch.setattr(m,'collect',lambda *a,**k:ev)
    monkeypatch.setattr(m,'sitemap_links',lambda *a:[])
    a=deep_article.model_copy(deep=True);a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    b=Blueprint(**a.model_dump(exclude={'sections'}),section_plans=[SectionPlan(heading=x.heading,reader_question=f'What problem is addressed by section {i}?',contribution=x.heading) for i,x in enumerate(a.sections,1)])
    class Provider(Fake):
        def __init__(self):super().__init__([],integrity_reply=audit_reply);self.failed=set();self.successes={};self.attempts=[];self.kids=[]
        def generate_content(self,**kw):
            props=kw['config'].get('response_json_schema',{}).get('properties',{});data=json.loads(kw['contents'].rsplit('\nDATA_JSON:\n',1)[1]);item=None;stage=None
            if set(props)=={'core_chunks','context_chunks'}:
                stage='knowledge_map';rows=[]
                for c in data['source_chunks']:
                    anchor=next(x for x in data['evidence_registry'] if x['chunk_id']==c['chunk_id']);rid=c['chunk_id']+':1'
                    if rid not in self.kids:self.kids.append(rid)
                    rows.append(dict(chunk_id=c['chunk_id'],rationale='Synthetic source scope for this integration test.',requirements=[dict(explanation='Explain the synthetic note review mechanism for chunk '+c['chunk_id'],evidence_id=anchor['evidence_id'],terms=[])]))
                if incident_repair and 'record_defects' not in data and not getattr(self,'map_corrupted',False):
                    rows[0]['requirements'][0]['evidence_id']='KE_FOREIGN';self.map_corrupted=True
                item=json.dumps({'core_chunks':rows,'context_chunks':[]})
            elif set(props)=={'knowledge_checks','scope_checks','section_checks'}:
                stage='substance_review';blocks=data['article_blocks'];anchor=lambda bid:' '.join(blocks[bid].split()[:12])
                item=SubstanceResponse(knowledge_checks=[dict(requirement_id=x['requirement_id'],verdict='covered',block_id='section_1',excerpt=anchor('section_1'),rationale='Synthetic reviewer confirms the example note review mechanism.',correction='') for x in data['requirements']],scope_checks=[dict(chunk_id=x['chunk_id'],verdict='appropriate',block_id='section_1',rationale='Synthetic reviewer confirms source scope for this chunk.',correction='') for x in data['source_chunks']],section_checks=[dict(block_id=bid,verdict='pass',excerpt=anchor(bid),rationale='Synthetic reviewer confirms distinct contribution of this section.',correction='') for bid in data['section_ids']]).model_dump_json()
            elif 'section_plans' in props:
                stage='blueprint';b.section_plans[0].knowledge_ids=list(self.kids[:-1] if incident_repair else self.kids);item=b.model_dump_json()
            elif set(props)=={'replacements','additions','assignments'}:
                stage='blueprint_targeted';item=json.dumps({'replacements':[],'additions':[],'assignments':[{'requirement_id':x['requirement_id'],'section_index':1} for x in data['unassigned_requirements']]})
            elif set(props)=={'sections'} and 'targets' in data:
                ids=[x['index'] for x in data['targets']];stage='sections_'+str(ids)
                item=DraftBatch(sections=[DraftSection(index=i,markdown=a.sections[i-1].markdown,claims=a.sections[i-1].claims) for i in ids]).model_dump_json()
            elif 'findings' in props and 'must_answer' in props:item=brief.model_dump_json();stage='research'
            elif 'finding_assessments' in props:stage='prewrite'
            elif 'sample_input' in props and 'manual_checks' in props:item=trial_plan().model_dump_json()
            elif set(props)=={'result','capability_missing','limitations'}:item=trial_output().model_dump_json()
            elif set(props)=={'checks','failures'}:item=trial_verdict().model_dump_json()
            elif 'scores' in props and 'publication_qa' in props:item=review.model_dump_json()
            self.attempts.append((stage,kw['contents'],kw['model']))
            if stage in ('research','prewrite','sections_[1, 2]') and stage not in self.failed:
                self.failed.add(stage);self.calls.append(kw);raise ApiFailure(503)
            if stage:self.successes[stage]=self.successes.get(stage,0)+1
            if item is None:return super().generate_content(**kw)
            self.calls.append(kw);return SimpleNamespace(text=item,usage_metadata=SimpleNamespace(total_token_count=10,prompt_token_count=5))
    provider=Provider();r=report_base('v332-integrated','full')
    m.pipeline(root,ARGS,'v332-integrated',r,ai_client=provider,fetcher=object())
    assert r['generated_articles']==1,(r.get('quality_gate_results'),r.get('errors'),r.get('warnings'))
    assert provider.failed=={'research','prewrite','sections_[1, 2]'}
    assert provider.successes['research']==provider.successes['prewrite']==provider.successes['blueprint']==1
    assert provider.successes['sections_[1, 2]']==1 and {x[2] for x in provider.attempts}=={LITE}
    for target in provider.failed:
        calls=[x[1] for x in provider.attempts if x[0]==target];assert len(calls)==2 and calls[0]==calls[1]
    assert len(r['stage_continuations'])==3 and not r.get('candidate_deferrals') and not r.get('provider_candidate_switches')
    assert r['generation_metrics']['strict_audits_passed']>=1 and not r['resumed_checkpoints']
    out=root/r['ready_output_paths'][0];assert (out/'article.md').is_file() and (out/'article.html').is_file()
    assert r['source_substance_audits'][-1]['passed'] and r['knowledge_maps'][-1]['requirement_count']>=3
    if incident_repair:
        assert r['knowledge_record_repairs'][0]['accepted_ids'] and r['knowledge_record_repairs'][0]['locked_ids']
        assert r['blueprint_repairs'][-1]['after_errors']==[] and provider.successes['blueprint_targeted']==1
        assert not r.get('drafting_fallbacks')
    assert assess(r,root)['machine_output_acceptance'],assess(r,root)
    html=out/'article.html';html.write_text(html.read_text()+'\n<p>Unapproved edit</p>')
    assert not assess(r,root)['machine_output_acceptance']
    assert len(State(root).data['history'])==1 and not State(root).data['pending']

