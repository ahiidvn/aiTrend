"""Reverse source coverage for substantive primary documents.

Map the collected primary text *before* writing, including later portions. An
independent semantic pass rechecks both core requirements and exclusions. Exact
IDs, source excerpts, coverage, visible anchors and digests are deterministic;
semantic decisions remain fallible model judgments. No historical work reused.
"""
from collections import Counter
from .schemas import KnowledgeMap, SubstanceResponse, Strict, KnowledgeChunk
from typing import Literal
from pydantic import Field
from .evidence_ids import normalized, grounded
from .intelligence import words, topic_key
from .storage import digest, stamp
from .config import fresh_only
from .depth import enabled
from .publication import fold
from .payload import request_size
from .ai import PayloadTooLarge, AIError, QuotaExhausted, RateLimited, RequestBudget, ProviderUnavailable, InvalidRequest, CandidateBudget

POLICY='source-substance-3.3.4'
# A compact primary text is already visible to the ordinary research/quality
# prompts. A long document needs an explicit reverse-coverage sweep. Threshold
# refers to collected content, not a publisher, topic ID or particular fixture.
SWEEP_CHARS=2200
CHUNK_CHARS=1250
GROUP_LIMIT=6


def primary(t,ev):
    return next((e for e in ev if t.evidence_ids and e.id==t.evidence_ids[0]),ev[0] if ev else None)


def required(s,t,ev):
    e=primary(t,ev)
    return bool(s and e and fresh_only(s) and enabled(s) and s.prompt_format_policy=='adaptive' and s.draft_generation_policy=='section_first' and len(normalized(e.text))>=SWEEP_CHARS)


def chunks(t,ev):
    e=primary(t,ev)
    if not e: return []
    # Preserve all collected words in source order. Prefer paragraph and
    # sentence boundaries; split unusually long spans only at whitespace.
    # Do not select only passages lexically similar to the source headline.
    import re
    pieces=[]
    for para in re.split(r'\n\s*\n',e.text):
        for sent in re.split(r'(?<=[.!?])\s+',normalized(para)):
            if not sent: continue
            if len(sent)<=CHUNK_CHARS:pieces.append(sent);continue
            partial=[];size=0
            for word in sent.split():
                if partial and size+len(word)+1>CHUNK_CHARS:
                    pieces.append(' '.join(partial));partial=[];size=0
                partial.append(word);size+=len(word)+1
            if partial:pieces.append(' '.join(partial))
    out=[];current=[];size=0
    for part in pieces:
        if current and size+len(part)+1>CHUNK_CHARS:
            out.append(' '.join(current));current=[];size=0
        current.append(part);size+=len(part)+1
    if current:out.append(' '.join(current))
    return [{'chunk_id':f'K{i+1:03d}','source_id':e.id,'text':text} for i,text in enumerate(out)]


def requirements(knowledge_map, selected=None):
    return [{'requirement_id':f'{row.chunk_id}:{i+1}', 'chunk_id':row.chunk_id,**item.model_dump()}
            for row in knowledge_map.chunks if selected is None or row.chunk_id in selected
            for i,item in enumerate(row.requirements)]


def map_errors(knowledge_map,t,ev, selected=None):
    expected={x['chunk_id']:x for x in chunks(t,ev) if selected is None or x['chunk_id'] in selected}
    if not isinstance(knowledge_map,KnowledgeMap): return ['Knowledge map missing or invalid']
    errors=[]; index={e.id:e for e in ev}; seen=set()
    if Counter(x.chunk_id for x in knowledge_map.chunks)!=Counter(expected.keys()): errors.append('Knowledge map must classify every source chunk exactly once')
    for row in knowledge_map.chunks:
        c=expected.get(row.chunk_id)
        if not c: continue
        if len(words(row.rationale))<5: errors.append('Knowledge scope rationale missing: '+row.chunk_id)
        if (row.disposition=='core')!=bool(row.requirements): errors.append('Core disposition requires substantive requirements only: '+row.chunk_id)
        if len(row.requirements)>6: errors.append('Knowledge map must group related mechanisms, not enumerate trivia: '+row.chunk_id)
        for req in row.requirements:
            key=fold(normalized(req.explanation))
            if len(words(req.explanation))<6 or key in seen: errors.append('Knowledge requirement vague or duplicate: '+row.chunk_id)
            seen.add(key)
            if req.source_id!=c['source_id'] or req.source_id not in index or not grounded(req.excerpt,index[req.source_id]) or normalized(req.excerpt) not in c['text']:
                errors.append('Knowledge requirement lacks exact chunk evidence: '+row.chunk_id)
            if len(req.terms)>5 or len(set(fold(x) for x in req.terms))!=len(req.terms) or any(not term.strip() or len(term)>100 or fold(term) not in fold(c['text']) for term in req.terms):
                errors.append('Knowledge requirement terms are not traceable to source chunk: '+row.chunk_id)
    if selected is None and expected and (len(requirements(knowledge_map))<3 or sum(x.disposition=='core' for x in knowledge_map.chunks)<2):
        errors.append('Substantive source needs at least three distinct core explanations spanning multiple chunks')
    return list(dict.fromkeys(errors))


def _groups(rows,prompt,base,s,schema,project):
    group=[]
    for row in rows:
        attempt=group+[row]; data=project(base,attempt)
        if group and (len(attempt)>GROUP_LIMIT or request_size(prompt,data,schema)+128>s.max_input_tokens):
            yield group; group=[row]
        else: group=attempt
        if request_size(prompt,project(base,group),schema)+128>s.max_input_tokens:
            raise PayloadTooLarge('Full source coverage group cannot fit configured context; no silent truncation',request_size(prompt,project(base,group),schema),s.max_input_tokens)
    if group: yield group


class EvidenceSelection(Strict):
    explanation: str
    evidence_id: str
    terms: list[str]


class CoreChunk(Strict):
    chunk_id: str
    rationale: str
    requirements: list[EvidenceSelection] = Field(min_length=1, max_length=6)


class ContextChunk(Strict):
    chunk_id: str
    disposition: Literal['context','out_of_scope']
    rationale: str


class KnowledgeSelection(Strict):
    core_chunks: list[CoreChunk]
    context_chunks: list[ContextChunk]


def evidence_registry(rows):
    """Request-scoped, exact contiguous passages; no fuzzy/automatic substitution."""
    registry={}
    for row in rows:
        tokens=row['text'].split()
        for size,stride in ((20,10),(12,8)):
            for start in range(0,len(tokens),stride):
                excerpt=' '.join(tokens[start:start+size])
                if len(excerpt)<12: continue
                key='KE'+digest([row['chunk_id'],row['source_id'],start,excerpt])[:20]
                registry[key]={'evidence_id':key,'chunk_id':row['chunk_id'],'source_id':row['source_id'],'word_offset':start,'excerpt':excerpt}
    return registry


def resolve_selection(response,t,ev,rows):
    registry=evidence_registry(rows); expected={x['chunk_id'] for x in rows}
    all_rows=[*response.core_chunks,*response.context_chunks]; counts=Counter(x.chunk_id for x in all_rows)
    accepted={}; defects={}
    for cid in sorted(expected):
        if counts[cid]!=1:
            defects[cid]=['Missing or duplicate chunk identity'];continue
        item=next(x for x in all_rows if x.chunk_id==cid)
        req=[]; errors=[]
        if isinstance(item,CoreChunk):
            for r in item.requirements:
                anchor=registry.get(r.evidence_id)
                if not anchor or anchor['chunk_id']!=cid:
                    errors.append('Unknown or foreign evidence ID: '+r.evidence_id);continue
                req.append({'explanation':r.explanation,'source_id':anchor['source_id'],'excerpt':anchor['excerpt'],'terms':r.terms})
        row=KnowledgeChunk(chunk_id=cid,disposition='core' if isinstance(item,CoreChunk) else item.disposition,rationale=item.rationale,requirements=req)
        errors+=map_errors(KnowledgeMap(chunks=[row]),t,ev,{cid})
        if errors: defects[cid]=errors
        else: accepted[cid]=row
    foreign=sorted(set(counts)-expected)
    return accepted,defects,foreign


def build_map(root,s,t,ev,brief,plan,ai,checkpoint):
    rows=chunks(t,ev)
    needed=required(s,t,ev)
    ai.report.setdefault('knowledge_scope',[]).append({'topic_id':topic_key(t),'required':needed,'policy':POLICY,'chunk_count':len(rows),'source_digest':digest(rows),'reason':'reverse_primary_coverage' if needed else 'compact_primary_existing_research_and_final_review' if rows and len(normalized(primary(t,ev).text))<SWEEP_CHARS else 'profile_not_applicable'})
    if not needed: return None,[]
    p=(root/'prompts'/'knowledge_map.md').read_text(encoding='utf-8')
    base={'topic':t.model_dump(),'reader_scope':{'outcome':brief.reader_outcome,'questions':brief.must_answer,'angle':brief.distinct_angle,'thesis':plan.thesis},'source_chunk_count':len(rows)}
    def project(b,g):return {**b,'source_chunks':g,'evidence_registry':list(evidence_registry(g).values())}
    merged={}; errs=[]
    for n,group in enumerate(_groups(rows,p,base,s,KnowledgeSelection,project),1):
        data=project(base,group); ai.stage=f'knowledge_map_{n}'
        response=ai.ask(p,data,KnowledgeSelection,max_output=min(6000,s.max_output_tokens))
        valid,problems,foreign=resolve_selection(response,t,ev,group)
        checkpoint(root,ai.run_id,t,ev,ai.stage,{'selection':response.model_dump(),'registry':data['evidence_registry']},ai.report,[e for v in problems.values() for e in v]+['Foreign chunk ID: '+x for x in foreign])
        if problems or foreign:_invalid_contract(ai)
        # Keep independent valid records immutable. Unknown foreign rows never
        # enter the merged map; repair only missing/invalid expected identities.
        for wave in (1,2):
            if not problems:break
            targets=[x for x in group if x['chunk_id'] in problems]
            feedback=project({**base,'record_defects':problems,'locked_chunk_ids':sorted(valid)},targets)
            if request_size(p,feedback,KnowledgeSelection)+128>s.max_input_tokens:break
            ai.stage=f'knowledge_map_{n}_repair_{wave}'
            fixed=ai.ask(p,feedback,KnowledgeSelection,max_output=min(6000,s.max_output_tokens))
            new,remaining,extra=resolve_selection(fixed,t,ev,targets)
            checkpoint(root,ai.run_id,t,ev,ai.stage,{'selection':fixed.model_dump(),'registry':feedback['evidence_registry']},ai.report,[e for v in remaining.values() for e in v])
            ai.report.setdefault('knowledge_record_repairs',[]).append({'topic_id':topic_key(t),'requested_ids':sorted(problems),'accepted_ids':sorted(new),'locked_ids':sorted(valid),'remaining_ids':sorted(remaining),'foreign_ids':extra})
            if remaining or extra:_invalid_contract(ai)
            valid.update(new)
            if not new and remaining==problems:problems=remaining;break
            problems=remaining
        merged.update(valid)
        errs.extend(e for v in problems.values() for e in v)
    result=KnowledgeMap(chunks=[merged[x['chunk_id']] for x in rows if x['chunk_id'] in merged]);errs.extend(map_errors(result,t,ev))
    ai.report.setdefault('knowledge_maps',[]).append({'topic_id':topic_key(t),'policy':POLICY,'source_digest':digest(rows),'chunk_count':len(rows),'requirement_count':len(requirements(result)),'errors':list(dict.fromkeys(errs)),'map':result.model_dump()})
    return result,list(dict.fromkeys(errs))


def identity(a,t,ev,knowledge_map):
    return {'policy':POLICY,'article_digest':digest(a.model_dump()),'topic_digest':digest(t.model_dump()),'source_digest':digest([(e.public(),digest(e.text)) for e in ev]),'map_digest':digest(knowledge_map.model_dump())}


def narrative(a):
    # Exclude metadata, headings and fenced code from explanatory coverage.
    # Inline technical identifiers remain available within real prose.
    from .editorial import MD
    from bs4 import BeautifulSoup
    def prose(text):
        soup=BeautifulSoup(MD.render(text),'html.parser')
        for node in soup.find_all(['h1','h2','h3','h4','h5','h6','pre']):node.decompose()
        return soup.get_text(' ',strip=True)
    return {'intro':prose(a.introduction),**{f'section_{i}':prose(x.markdown) for i,x in enumerate(a.sections,1)},'conclusion':prose(a.conclusion),'limitations':' '.join(a.limitations)}


def has_term(text,term):
    import re
    return bool(re.search(r'(?<!\w)'+re.escape(fold(normalized(term)))+r'(?!\w)',fold(normalized(text))))


def issues(a,t,ev,knowledge_map,responses,selected=None,section_ids=None):
    blocks=narrative(a); body='\n'.join(blocks.values()); expected_chunks={x.chunk_id for x in knowledge_map.chunks if selected is None or x.chunk_id in selected}; reqs={r['requirement_id']:r for r in requirements(knowledge_map,selected)}
    expected_sections=set(section_ids if section_ids is not None else [k for k in blocks if k.startswith('section_')]); out=[]
    def add(code,bid,reason,correction='',contract=False,**details):
        out.append({'code':code,'block_id':bid,'reason':reason,'correction':correction,'contract':contract,**details})
    checks=[x for r in responses for x in r.knowledge_checks]; scopes=[x for r in responses for x in r.scope_checks]; sections=[x for r in responses for x in r.section_checks]
    for label,values,expected in [('requirements',[x.requirement_id for x in checks],set(reqs)),('source chunks',[x.chunk_id for x in scopes],expected_chunks),('sections',[x.block_id for x in sections],expected_sections)]:
        if Counter(values)!=Counter(expected): add('SUBSTANCE_RECORD_COVERAGE','metadata',f'{label}: missing={sorted(expected-set(values))}; duplicate={sorted(k for k,v in Counter(values).items() if v>1)}; unknown={sorted(set(values)-expected)}',contract=True)
    def anchor(row):
        return row.block_id in blocks and len(words(row.excerpt))>=6 and normalized(row.excerpt) in normalized(blocks[row.block_id])
    for row in checks:
        req=reqs.get(row.requirement_id)
        if not req: continue
        bid=row.block_id if row.block_id in blocks else 'section_1'
        missing=[term for term in req['terms'] if not has_term(body,term)]
        if missing: add('CORE_KNOWLEDGE_MISSING',bid,f"{row.requirement_id}: {req['explanation']} — absent named concepts: {', '.join(missing)}",'Explain the supported relationship, not a keyword list. '+req['explanation'],requirement_id=row.requirement_id,missing_terms=missing,source_id=req['source_id'],excerpt=req['excerpt'])
        if row.verdict!='covered': add('CORE_KNOWLEDGE_'+row.verdict.upper(),bid,f'{row.requirement_id}: {req["explanation"]}. {row.rationale}',row.correction or req['explanation'],requirement_id=row.requirement_id,source_id=req['source_id'],excerpt=req['excerpt'])
        elif not anchor(row) or (req['terms'] and not any(has_term(blocks.get(row.block_id,''),term) for term in req['terms'])):
            add('SUBSTANCE_ARTICLE_ANCHOR',bid,'Covered requirement lacks a traceable explanatory passage: '+row.requirement_id,contract=True)
        if len(words(row.rationale))<5: add('SUBSTANCE_RATIONALE',bid,'Requirement assessment lacks specific rationale: '+row.requirement_id,contract=True)
    # Even a missing or malformed reviewer record cannot hide lexical absence.
    for rid,req in reqs.items():
        if rid in {x.requirement_id for x in checks}: continue
        if any(not has_term(body,term) for term in req['terms']): add('CORE_KNOWLEDGE_MISSING','section_1',rid+': '+req['explanation'],req['explanation'],requirement_id=rid,missing_terms=[term for term in req['terms'] if not has_term(body,term)],source_id=req['source_id'],excerpt=req['excerpt'])
    for row in scopes:
        if row.chunk_id not in expected_chunks: continue
        bid=row.block_id if row.block_id in blocks else 'section_1'
        if row.verdict!='appropriate':
            source_chunk=next(x for x in chunks(t,ev) if x['chunk_id']==row.chunk_id)
            add('SOURCE_SCOPE_OMISSION',bid,row.chunk_id+': '+row.rationale,row.correction,chunk_id=row.chunk_id,source_id=source_chunk['source_id'],source_passage=source_chunk['text'])
        if len(words(row.rationale))<5: add('SUBSTANCE_RATIONALE',bid,'Source scope rationale missing: '+row.chunk_id,contract=True)
    for row in sections:
        if row.block_id not in expected_sections: continue
        if row.verdict!='pass': add('SECTION_VALUE_INSUFFICIENT',row.block_id,row.rationale,row.correction)
        elif not anchor(row): add('SUBSTANCE_ARTICLE_ANCHOR',row.block_id,'Section contribution lacks traceable prose',contract=True)
        if len(words(row.rationale))<5: add('SUBSTANCE_RATIONALE',row.block_id,'Section contribution rationale missing',contract=True)
    return out


def run_review(root,s,t,a,ev,brief,plan,ai,checkpoint):
    km=plan.knowledge_map
    invalid=map_errors(km,t,ev)
    if invalid: return {'passed':False,'issues':[{'code':'SUBSTANCE_MAP_INVALID','block_id':'metadata','reason':e,'correction':'','contract':True} for e in invalid]},invalid
    ident=identity(a,t,ev,km); key=digest(ident)
    cache=getattr(ai,'_source_substance_records',{})
    if key in cache:
        record=cache[key]; return record,error_messages(record['issues'])
    p=(root/'prompts'/'substance_review.md').read_text(encoding='utf-8')
    rows=chunks(t,ev); sections=[k for k in narrative(a) if k.startswith('section_')]
    base={'topic':t.model_dump(),'reader_questions':brief.must_answer,'reader_outcome':brief.reader_outcome,'article_blocks':narrative(a),'section_headings':{f'section_{i}':x.heading for i,x in enumerate(a.sections,1)},'workflow_steps':[x.model_dump() for x in a.workflow_steps]}
    def project(b,g):
        ids={x['chunk_id'] for x in g}; return {**b,'source_chunks':g,'source_dispositions':[x.model_dump() for x in km.chunks if x.chunk_id in ids],'requirements':requirements(km,ids),'section_ids':sections if g[0]['chunk_id']==rows[0]['chunk_id'] else []}
    responses=[]; group_issues=[]; manifests=[]
    for n,group in enumerate(_groups(rows,p,base,s,SubstanceResponse,project),1):
        data=project(base,group); ids={x['chunk_id'] for x in group}; sec=data['section_ids']
        ai.stage=f'substance_review_{n}'
        response=ai.ask(p,data,SubstanceResponse,max_output=min(6000,s.max_output_tokens))
        findings=issues(a,t,ev,km,[response],ids,sec)
        checkpoint(root,ai.run_id,t,ev,ai.stage,response,ai.report,error_messages(findings))
        # Do not erase a real omission by retrying the same manuscript until
        # an agreeable reviewer appears. Repair only pure contract defects.
        if findings and all(x['contract'] for x in findings):
            _invalid_contract(ai)
            data={**data,'record_defects':findings}
            if request_size(p,data,SubstanceResponse)+128<=s.max_input_tokens:
                ai.stage+='_repair'; response=ai.ask(p,data,SubstanceResponse,max_output=min(6000,s.max_output_tokens)); findings=issues(a,t,ev,km,[response],ids,sec)
                checkpoint(root,ai.run_id,t,ev,ai.stage,response,ai.report,error_messages(findings))
                if findings and all(x['contract'] for x in findings):_invalid_contract(ai)
        group_issues.extend(findings); responses.append(response)
        manifests.append({'chunk_ids':[x['chunk_id'] for x in group],'section_ids':sec})
    all_issues=issues(a,t,ev,km,responses)
    # Retain group-level foreign/missing-ID errors even if a later group
    # accidentally returns the same record and makes global counts match.
    all_issues=list({digest(x):x for x in [*group_issues,*all_issues]}.values())
    record={**ident,'verified_at':stamp(),'passed':not all_issues,'issues':all_issues,'responses':[x.model_dump() for x in responses],'request_groups':manifests, 'expected_chunks':len(rows),'expected_requirements':len(requirements(km))}
    if record['passed'] or any(not x['contract'] for x in record['issues']): cache[key]=record
    ai._source_substance_records=cache
    ai.report.setdefault('source_substance_audits',[]).append({'topic_id':topic_key(t),**record})
    return record,error_messages(all_issues)


def _invalid_contract(ai):
    mark=getattr(ai,'mark_contract',None)
    if mark:mark(False)
    discard=getattr(ai,'discard_last_cached_response',None)
    if discard:discard()


def missing_terms(a,knowledge_map):
    body='\n'.join(narrative(a).values())
    return {(r['requirement_id'],term) for r in requirements(knowledge_map) for term in r['terms'] if not has_term(body,term)}


def error_messages(rows):
    return list(dict.fromkeys(f"Source substance {'record' if x['contract'] else 'content'} {x['code']} at {x['block_id']}: {x['reason']}" for x in rows))


def validate_record(record,a,t,ev,plan):
    km=plan.knowledge_map if plan else None
    errs=map_errors(km,t,ev)
    if errs:return errs
    if not isinstance(record,dict) or any(record.get(k)!=v for k,v in identity(a,t,ev,km).items()) or record.get('passed') is not True or record.get('issues') or not record.get('verified_at'):
        return ['Missing, failed or stale source substance audit']
    try: responses=[SubstanceResponse.model_validate(x) for x in record['responses']]
    except (KeyError,ValueError,TypeError):return ['Invalid source substance audit schema']
    groups=record.get('request_groups',[])
    expected=[x['chunk_id'] for x in chunks(t,ev)]
    sections=[x for x in narrative(a) if x.startswith('section_')]
    if (len(groups)!=len(responses) or [cid for group in groups for cid in group.get('chunk_ids',[])]!=expected or
        Counter(bid for group in groups for bid in group.get('section_ids',[]))!=Counter(sections)):
        return ['Source substance request-group coverage invalid']
    found=issues(a,t,ev,km,responses)
    for group,response in zip(groups,responses):found.extend(issues(a,t,ev,km,[response],set(group['chunk_ids']),group['section_ids']))
    return error_messages(found)
