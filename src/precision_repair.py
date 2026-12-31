"""Small, grounded repairs. A selected anchor is location evidence, not proof.

Only provider-selected passages from the current document are substituted.
Full quality, factual, originality and runtime gates still decide publication.
"""
from collections import Counter
import math
import re
from typing import Literal
from pydantic import Field
from .schemas import Strict, Claim
from .evidence_ids import normalized, grounded
from .intelligence import words, topic_key


def windows(text, size, stride, min_words, max_words):
    parts=normalized(text).split()
    seen=set()
    for start in range(0,len(parts),stride):
        span=' '.join(parts[start:start+size])
        if min_words<=len(words(span))<=max_words and span not in seen:
            seen.add(span); yield span


def article_anchors(blocks, allowed):
    rows=[]
    for block in blocks:
        bid=block['block_id']
        if bid not in allowed: continue
        # 26 space-delimited tokens per window, overlapping so that a
        # substantive passage is rarely split exactly at the boundary.
        for i,span in enumerate(windows(block['text'],26,18,10,50),1):
            rows.append({'anchor_id':f'{bid}#p{i}','block_id':bid,'excerpt':span})
    return rows


def resolve_article_anchor(row, anchors):
    match=next((x for x in anchors if x['anchor_id']==row.excerpt and x['block_id']==row.block_id),None)
    return row.model_copy(update={'excerpt':match['excerpt']}) if match else row


class ClaimSelection(Strict):
    claim_index:int=Field(ge=0)
    anchor_id:str
    verdict:Literal['supported','unsupported','uncertain']
    rationale:str


class ClaimSelectionPatch(Strict):
    selections:list[ClaimSelection]


class ProseAddition(Strict):
    section_index:int=Field(ge=1)
    markdown:str
    claims:list[Claim]


class ProseAdditionPatch(Strict):
    additions:list[ProseAddition]


def _claim_locations(a):
    return [('intro',a.introduction,c) for c in a.introduction_claims]+[
        (f'section_{i}',sec.markdown,c) for i,sec in enumerate(a.sections,1) for c in sec.claims
    ]+[('conclusion',a.conclusion,c) for c in a.conclusion_claims]


def _terms(s):
    return {w.casefold() for w in words(s) if len(w)>2}


def claim_options(claim,ev):
    # A known document ID is authoritative; do not silently swap sources.
    # A legacy registry alias may refer to several articles in that feed.
    exact=[e for e in ev if e.id==claim.source_id]
    sources=exact or [e for e in ev if e.source_id==claim.source_id]
    query=_terms(claim.excerpt); subject=_terms(claim.claim)
    scored=[]
    for e in sources:
        for offset,span in enumerate(windows(e.text,20,10,2,40)):
            if not grounded(span,e): continue
            terms=_terms(span)
            score=3*len(query&terms)+len(subject&terms)
            scored.append((score,e.id,offset,span))
    scored.sort(key=lambda x:(-x[0],x[1],x[2]))
    return [{'anchor_id':f'c{i+1}','source_id':eid,'excerpt':span} for i,(_,eid,_,span) in enumerate(scored[:8])]


def repair_claims(root,s,t,a,ev,brief,ai,history,prompt,bounded_data,checkpoint,*,record_progress=True,stage="claim_anchor_repair",allowed_blocks=None):
    from .completion import local_errors, _record_progress
    from .editorial import validate_claims
    if not validate_claims(a,ev): return a
    locs=_claim_locations(a); index={e.id:e for e in ev}; targets=[]
    for i,(block,text,c) in enumerate(locs):
        if allowed_blocks is not None and block not in allowed_blocks: continue
        if c.source_id in index and grounded(c.excerpt,index[c.source_id]): continue
        options=claim_options(c,ev)
        if options:
            targets.append({'claim_index':i,'block_id':block,'block_text':text,'claim':c.model_dump(),'options':options})
    if not targets: return a
    # At most one bounded batch; never consume the run rewriting valid prose
    # merely because a model failed to copy the citation verbatim.
    targets=targets[:6]; ai.stage=stage
    p=prompt(root,'claim_anchor_repair')
    from .ai import OutputTruncated, PayloadTooLarge
    patches=[]
    def request(group,sub=''):
        ai.stage=stage+sub
        try:
            data=bounded_data(ev,{'topic':t.model_dump(),'invalid_claims':group},p,s,ClaimSelectionPatch)
            patch=ai.ask(p,data,ClaimSelectionPatch,max_output=min(s.max_output_tokens,max(1500,500*len(group)+800)))
        except (OutputTruncated,PayloadTooLarge):
            if len(group)<=1: return
            mid=len(group)//2
            request(group[:mid],sub+'_a'); request(group[mid:],sub+'_b'); return
        patches.append((group,patch))
        checkpoint(root,ai.run_id,t,ev,ai.stage,patch,ai.report)
    request(targets)
    byid={x['claim_index']:x for x in targets}
    candidate=a.model_copy(deep=True); newlocs=_claim_locations(candidate); accepted=[]
    for group,patch in patches:
        asked={x['claim_index'] for x in group}; counts=Counter(x.claim_index for x in patch.selections)
        if not set(counts)<=asked: continue
        for row in patch.selections:
            if counts[row.claim_index]!=1 or row.verdict!='supported' or len(words(row.rationale))<5: continue
            selected=next((x for x in byid[row.claim_index]['options'] if x['anchor_id']==row.anchor_id),None)
            if not selected or not grounded(selected['excerpt'],index[selected['source_id']]): continue
            c=newlocs[row.claim_index][2]; c.source_id=selected['source_id']; c.excerpt=selected['excerpt']; accepted.append(row.claim_index)
    old_errors=local_errors(a,t,ev,history,s,brief)
    new_errors=local_errors(candidate,t,ev,history,s,brief)
    if not accepted or len(validate_claims(candidate,ev))>=len(validate_claims(a,ev)) or new_errors-old_errors:
        candidate=a; accepted=[]
    ai.report.setdefault('claim_anchor_repairs',[]).append({'topic_id':topic_key(t),'requested_indices':list(byid),'accepted_indices':accepted,'remaining_claim_errors':validate_claims(candidate,ev)})
    ai.stage=stage
    checkpoint(root,ai.run_id,t,ev,stage+'_result',{'accepted_indices':accepted,'requested_indices':list(byid)},ai.report,validate_claims(candidate,ev))
    if accepted and record_progress: _record_progress(root,s,t,candidate,ev,brief,ai,history,checkpoint)
    if len(accepted)!=len(targets):
        discard=getattr(ai,'discard_last_cached_response',None)
        if discard: discard()
    return candidate


def append_prose(root,s,t,a,ev,brief,ai,history,label,prompt,bounded_data,checkpoint,plan,attempt):
    from .depth import measure
    from .completion import _compact_context, local_errors, _record_progress, error_family
    from .evidence_ids import normalize_article
    from .research import source_policy
    from .editorial import validate_claims
    before=measure(a,t,s); missing=before['contract']['minimum_narrative_words']-before['narrative_words']
    # A total narrative gap can coexist with underdeveloped sections.
    if 'Deep editorial prose insufficient' not in before['errors'] or missing<=0 or not a.sections: return None
    # Existing prose must grow even when a thin section also needs paragraphs.
    # A separate slot repair handles genuinely missing sections.
    n=min(3,len(a.sections),max(1,math.ceil(missing/130)))
    previous=[x for x in ai.report.get('prose_append_repairs',[]) if x['topic_id']==topic_key(t)]
    failed={i for x in previous[-2:] for i in x['target_indices'] if i not in x['accepted_indices']}
    from .editorial_convergence import growth_plan, reserve_attempt, preserves_knowledge
    from .config import fresh_only
    indices,_,allocations=growth_plan(before,failed,limit=n)
    if not indices:return None
    if fresh_only(s) and not reserve_attempt(ai,t,a,'append_prose',indices):return None
    per=max(allocations.values(),default=math.ceil((missing+60)/n))
    ai.stage='append_prose_'+label
    p=prompt(root,'append_prose')
    payload={**_compact_context(t,brief,plan),'article_title':a.title,'section_headings':[x.heading for x in a.sections],'existing_narrative':[{'heading':x.heading,'text':x.markdown[:1000]} for x in a.sections],
             'target_sections':[{'index':i,'section':a.sections[i-1].model_dump(),'minimum_added_prose_words':allocations[i],'minimum_new_paragraphs':max(1,before['contract']['minimum_developed_paragraphs']-before['sections'][i-1]['developed_paragraphs'])} for i in indices],
             'remaining_narrative_words':missing,'repair_attempt':attempt,'previous_rejected_additions':previous[-1].get('rejection_details',[]) if previous else [],'source_policy':source_policy(t,ev,s)}
    patch=ai.ask(p,bounded_data(ev,payload,p,s,ProseAdditionPatch),ProseAdditionPatch,max_output=min(8000,max(2500,per*n*5)))
    counts=Counter(x.section_index for x in patch.additions); candidate=a; accepted=[]; rejected=[]; m=before
    errors=local_errors(a,t,ev,history,s,brief)
    if patch.additions:
        for x in patch.additions:
            if x.section_index not in indices or counts[x.section_index]!=1:
                rejected.append({'index':x.section_index,'reason':'duplicate_or_unrequested_section_id'});continue
            if not x.markdown.strip(): rejected.append({'index':x.section_index,'reason':'empty_addition'}); continue
            from .publication import redundant_addition
            if redundant_addition(candidate,x.markdown): rejected.append({'index':x.section_index,'reason':'redundant_addition'}); continue
            proposed=candidate.model_copy(deep=True); sec=proposed.sections[x.section_index-1]
            sec.markdown+='\n\n'+x.markdown.strip(); sec.claims.extend(x.claims)
            proposed,_=normalize_article(proposed,ev,canonicalize=False)
            nm=measure(proposed,t,s); ne=local_errors(proposed,t,ev,history,s,brief)
            from .local_completion import diagnostics, improves
            if preserves_knowledge(candidate,proposed,plan) and improves(diagnostics(candidate,t,ev,history,s,brief),diagnostics(proposed,t,ev,history,s,brief)):
                candidate,m,errors=proposed,nm,ne; accepted.append(x.section_index)
                _record_progress(root,s,t,candidate,ev,brief,ai,history,checkpoint)
            else:
                rejected.append({'index':x.section_index,'reason':'no_safe_measurable_progress','new_error_families':sorted({error_family(e) for e in ne}-{error_family(e) for e in errors}),'added_narrative_words':nm['narrative_words']-m['narrative_words'],'proposed_deficit':nm['deficit']})
    else: rejected.append({'reason':'duplicate_or_unrequested_section_ids','returned_indices':list(counts)})
    for i in indices:
        if i not in counts: rejected.append({'index':i,'reason':'missing_section_id'})
    ai.report.setdefault('prose_append_repairs',[]).append({'topic_id':topic_key(t),'target_indices':indices,'accepted_indices':accepted,'rejection_details':rejected,'before_words':before['narrative_words'],'after_words':m['narrative_words'],'remaining_deficit':m['deficit']})
    checkpoint(root,ai.run_id,t,ev,ai.stage,patch,ai.report,sorted(errors))
    if len(accepted)!=len(indices):
        discard=getattr(ai,'discard_last_cached_response',None)
        if discard: discard()
    return candidate,1
