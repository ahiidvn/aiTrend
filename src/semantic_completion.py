"""Current-run semantic correction. Do not let a full rewrite erase good sections.

A patch is a candidate change, not approval. The caller must rerun the complete
quality, runtime and integrity checks on the changed article before export.
"""
from .local_completion import LocalPatch, _edits, _apply, diagnostics, SectionReplacement, StepReplacement, ProseEdit, TextEdit, ListEdit
from .schemas import Strict, Section, WorkflowStep, Claim
from .completion import _compact_context, _record_progress, local_errors
from .ai import AIError, QuotaExhausted, RateLimited, RequestBudget, ProviderUnavailable,InvalidRequest,CandidateBudget
from .intelligence import topic_key
from .depth import measure
from .storage import digest
import re


def reviewed_targets(review,article):
    audit=review.get('integrity_audit') or {}; found=[]
    def add(block):
        if block not in found: found.append(block)
    for x in audit.get('issues',[]): add(x.get('block_id'))
    for x in review.get('source_substance',{}).get('issues',[]):
        if not x.get('contract'): add(x.get('block_id'))
    for note in review.get('gate_errors',[]):
        if note.startswith('Citation marker'):
            for match in re.finditer(r'\b(?:section_\d+|intro|conclusion|metadata|limitations|workflow_\d+)\b',note): add(match.group())
    from .strict_release import repairable_content_issues
    for x in repairable_content_issues(review.get('strict_release',{})): add(x.get('block_id'))
    for x in audit.get('fact_checks',[]):
        if x.get('verdict')!='supported': add(str(x.get('claim_id','')).split(':',1)[0])
    for group in ('block_checks','depth_checks','answer_checks'):
        for x in audit.get(group,[]):
            if x.get('verdict') not in ('pass','answered') or x.get('source_use') in ('derivative','uncertain') or x.get('missing'):
                add(x.get('block_id'))
    for block in review.get('content_audit',{}).get('current_scan_overlap',{}).get('blocking_blocks',[]): add(block)
    for item in review.get('risk_checks',[]):
        if item.get('verdict') in ('contradicted','insufficient'): add(item.get('risk_id','').split(':',1)[0])
    for item in review.get('content_audit',{}).get('access_conflicts',[]): add(item.get('block_id'))
    for item in review.get('related_checks',[]):
        if item.get('verdict')!='distinct':
            for related in review.get('content_audit',{}).get('related_posts',[]):
                if related['related_id']==item.get('related_id'):
                    for block in related['blocks']: add(block)
    for note in review.get('gate_errors',[]):
        if note.startswith(('Risk evidence requires revision','Risk evidence misclassified as editorial','Risk token benchmark extrapolated','Restricted access')):
            for m in re.finditer(r'\b(?:section_\d+|workflow_\d+|metadata|intro|conclusion|limitations)\b',note): add(m.group())
    for item in (review.get('publication_qa') or {}).values():
        if item.get('verdict')!='pass': add(item.get('block_id'))
    for note in [*review.get('blocking_issues',[]),*review.get('factual_issues',[])]:
        for m in re.finditer(r'\b(section|workflow)[_ ](\d+)\b|\b(intro|conclusion|metadata|limitations)\b',str(note),re.I):
            add(m.group(1).lower()+'_'+m.group(2) if m.group(1) else m.group(3).lower())
    valid={'metadata','intro','conclusion','limitations',*[f'section_{i}' for i in range(1,len(article.sections)+1)],*[f'workflow_{i}' for i in range(1,len(article.workflow_steps)+1)]}
    found=[x for x in found if x in valid]
    return found


def repair_groups(review,article):
    targets=reviewed_targets(review,article)
    if not targets:
        from .strict_release import content_issues
        if review.get('strict_release',{}).get('issues') and not content_issues(review['strict_release']): return []
        if review.get('gate_errors') and all(e.startswith(('Publication QA record invalid:','Publication QA decisions missing','Publication QA conflicting negative record:')) for e in review['gate_errors']): return []
        return [[]]
    return [[target] for target in targets]


def targeted_feedback(feedback,targets):
    if not targets: return feedback
    allowed=set(targets)
    out=dict(feedback)
    for key in ('strict_release_issues','source_substance_issues','risk_passages','access_conflicts'):
        if key in out: out[key]=[x for x in out[key] if x.get('block_id') in allowed]
    if 'risk_checks' in out: out['risk_checks']=[x for x in out['risk_checks'] if x.get('risk_id','').split(':',1)[0] in allowed]
    if 'publication_qa' in out and out['publication_qa']: out['publication_qa']={k:v for k,v in out['publication_qa'].items() if v.get('block_id') in allowed}
    if 'integrity_audit' in out:
        out['integrity_audit']={k:[x for x in v if not isinstance(x,dict) or x.get('block_id',str(x.get('claim_id','')).split(':',1)[0]) in allowed] if isinstance(v,list) else v for k,v in out['integrity_audit'].items()}
    from .strict_release import AUDIT_CODES
    if 'gate_errors' in out:
        out['gate_errors']=[x for x in out['gate_errors'] if not any(x.startswith('Strict release '+code+' ') for code in AUDIT_CODES) and (not re.search(r'\b(?:section_\d+|workflow_\d+|metadata|intro|conclusion|limitations)\b',x) or any(re.search(r'\b'+re.escape(b)+r'\b',x) for b in allowed))]
    return out


class ProseContent(Strict):
    markdown:str
    claims:list[Claim]

class MetadataContent(Strict):
    title:str
    seo_title:str
    slug:str
    description:str
    summary:str
    tags:list[str]

class LimitationsContent(Strict):
    limitations:list[str]


def block_contract(article,block):
    """Code, not the model, chooses the sole editable block/index."""
    if block.startswith('section_'):
        index=int(block.split('_')[1]); return Section, article.sections[index-1].model_dump()
    if block.startswith('workflow_'):
        index=int(block.split('_')[1]); return WorkflowStep,article.workflow_steps[index-1].model_dump()
    if block in ('intro','conclusion'):
        name='introduction' if block=='intro' else block
        return ProseContent,{'markdown':getattr(article,name),'claims':[c.model_dump() for c in getattr(article,name+'_claims')]}
    if block=='metadata': return MetadataContent,{k:getattr(article,k) for k in MetadataContent.model_fields}
    if block=='limitations': return LimitationsContent,{'limitations':article.limitations}
    raise ValueError('Unknown semantic repair block')


def bind_block(block,value):
    patch=LocalPatch(metadata=[],lists=[],prose=[],sections=[],steps=[],additional_sections=[],additional_steps=[])
    if block.startswith('section_'): patch.sections=[SectionReplacement(index=int(block.split('_')[1]),section=value)]
    elif block.startswith('workflow_'): patch.steps=[StepReplacement(index=int(block.split('_')[1]),step=value)]
    elif block in ('intro','conclusion'): patch.prose=[ProseEdit(block=block,**value.model_dump())]
    elif block=='metadata':
        patch.metadata=[TextEdit(field=k,value=getattr(value,k)) for k in ('title','seo_title','slug','description','summary')]
        patch.lists=[ListEdit(field='tags',values=value.tags)]
    elif block=='limitations': patch.lists=[ListEdit(field='limitations',values=value.limitations)]
    else: raise ValueError('Unknown semantic repair block')
    return patch


def semantic_patch(root,s,t,a,ev,brief,plan,ai,history,review,feedback,prompt,bounded_data,checkpoint,attempt,targets=None):
    allowed=reviewed_targets(review,a)[:1] if targets is None else targets; ai.stage=f'semantic_block_patch_{attempt}'
    if len(allowed)!=1:
        ai.report.setdefault('semantic_patch_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'accepted':False,'requested_blocks':allowed,'reason':'No single explicit reader-facing target'})
        return a
    block=allowed[0]; schema,content=block_contract(a,block)
    p=prompt(root,'semantic_patch')
    from .integrity import article_manifest
    payload={**_compact_context(t,brief,plan),'article_title':a.title,'target_block_id':block,'target_block':content,
             'continuity':[{'block_id':b['block_id'],'text':b['text'][:450]} for b in article_manifest(a)['blocks'] if b['block_id']!=block],
             'review_feedback':targeted_feedback(feedback,allowed),'explicit_targets':allowed,'maximum_changed_blocks':1,'writing_contract':measure(a,t,s)['contract'],'attempt':attempt,
             'previous_attempt':next((x for x in reversed(ai.report.get('semantic_patch_attempts',[])) if x.get('topic_id')==topic_key(t) and x.get('requested_blocks')==allowed and not x.get('accepted')),None)}
    try:
        response=ai.ask(p,bounded_data(ev,payload,p,s,schema),schema,max_output=4500)
        # Test clients must also honor the concrete response contract.
        response=schema.model_validate(response.model_dump())
        patch=bind_block(block,response)
    except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
    except (AIError,ValueError):
        ai.report.setdefault('semantic_patch_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'accepted':False,'reason':'AI patch request failed'})
        return a
    reason=''; candidate=a; keys=[]; introduced=[]; introduced_locations=[]; remaining_negative=[]; transaction=[]; patch_stage=ai.stage
    try:
        before=diagnostics(a,t,ev,history,s,brief)
        ops=[op for op in _edits(a,patch,before,ev,t.product) if op[0]!='editorial_notes']
        if patch.additional_sections or patch.additional_steps: raise ValueError('Semantic patch cannot add structural slots')
        groups=[]
        for key,kind,_ in ops:
            group='metadata' if key in ('title','seo_title','slug','description','summary','tags') else key
            groups.append(group)
        if not ops or len(set(groups))!=1: raise ValueError('Patch must change exactly one reader-facing block')
        if allowed and not set(groups)<=set(allowed): raise ValueError('Patch changes a block outside explicit review feedback')
        proposed=_apply(a,ops,ev)
        if proposed==a: raise ValueError('No content change')
        introduced=sorted(local_errors(proposed,t,ev,history,s,brief))
        # Repair new citation defects on a provisional copy, never publish or
        # checkpoint as best revision until the entire transaction validates.
        from .editorial import validate_claims
        from .precision_repair import repair_claims
        citation_errors=validate_claims(proposed,ev)
        if citation_errors:
            try:
                repaired=repair_claims(root,s,t,proposed,ev,brief,ai,history,prompt,bounded_data,checkpoint,record_progress=False,stage=patch_stage+'_citation',allowed_blocks={block})
                transaction.append({'step':'citation','changed':repaired!=proposed,'remaining':validate_claims(repaired,ev)})
                proposed=repaired
            except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
            except AIError:
                transaction.append({'step':'citation','changed':False,'remaining':citation_errors})
            ai.stage=patch_stage
            introduced=sorted(local_errors(proposed,t,ev,history,s,brief))
        depth_now=measure(proposed,t,s)
        depth_errors=set(depth_now['errors'])
        if block.startswith('section_') and depth_errors and set(introduced)<=depth_errors and not validate_claims(proposed,ev):
            ai.stage=patch_stage+'_depth'
            _,temporary=block_contract(proposed,block)
            followup={**payload,'target_block':temporary,'transaction_repair':{'errors':sorted(depth_errors),'narrative_words':depth_now['narrative_words'],'remaining_deficit':depth_now['deficit'],'minimum_narrative_words':depth_now['contract']['minimum_narrative_words'],'rule':'Keep the substantive correction, add distinct supported reasoning in this same block only. No invented facts or repetition.'}}
            try:
                revised=schema.model_validate(ai.ask(p,bounded_data(ev,followup,p,s,schema),schema,max_output=4500).model_dump())
                patch2=bind_block(block,revised)
                proposal2=_apply(a,_edits(a,patch2,before,ev,t.product),ev)
                if validate_claims(proposal2,ev):
                    proposal2=repair_claims(root,s,t,proposal2,ev,brief,ai,history,prompt,bounded_data,checkpoint,record_progress=False,stage=patch_stage+'_depth_citation',allowed_blocks={block})
                errors2=sorted(local_errors(proposal2,t,ev,history,s,brief))
                transaction.append({'step':'depth','remaining':errors2,'accepted_provisional':not errors2,'patch':patch2.model_dump()})
                if not errors2 and proposal2!=a: proposed=proposal2; introduced=errors2
            except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
            except (AIError,ValueError): transaction.append({'step':'depth','accepted_provisional':False})
            ai.stage=patch_stage
        if introduced:
            from .editorial import formatting_locations
            introduced_locations=formatting_locations(proposed,ev,s)
            raise ValueError('Patch introduces deterministic content blockers: '+ '; '.join(introduced[:5]))
        from .evidence_release import inventory,risk_context
        current_risks={r['risk_id']:r for r in inventory(proposed,ev)}
        negative_ids={r['risk_id'] for r in review.get('risk_checks',[]) if r.get('verdict') in ('contradicted','insufficient') and r.get('risk_id','').split(':',1)[0]==block}
        remaining_negative=sorted(negative_ids & set(current_risks))
        # A contradicted explicit guarantee must be corrected in the actual
        # sentence, not merely surrounded with more text or approved again.
        contradicted={r['risk_id'] for r in review.get('risk_checks',[]) if r.get('verdict')=='contradicted'}
        if any(rid in contradicted and risk_context(current_risks[rid]['passage'])=='ambiguous_guarantee' for rid in remaining_negative):
            raise ValueError('Contradicted guarantee remains unchanged in target block: '+', '.join(remaining_negative))
        old,new=before['depth'],measure(proposed,t,s)
        if new['narrative_words']<min(old['narrative_words'],old['contract']['minimum_narrative_words']) or new['developed_sections']<min(old['developed_sections'],old['required_developed_sections']) or new['deficit']>old['deficit']:
            raise ValueError('Patch loses required editorial depth')
        if plan and getattr(plan,'knowledge_map',None):
            from .substance import missing_terms
            old_missing=missing_terms(a,plan.knowledge_map); new_missing=missing_terms(proposed,plan.knowledge_map)
            if new_missing-old_missing:raise ValueError('Patch removes previously present core source concepts')
            targeted={(x.get('requirement_id'),term) for x in review.get('source_substance',{}).get('issues',[]) if x.get('block_id')==block for term in x.get('missing_terms',[])}
            if targeted & old_missing and not ((targeted & old_missing)-new_missing):raise ValueError('Patch makes no progress on missing named source concepts')
        if proposed==a: raise ValueError('Transaction reverted to original content')
        # The only permitted reader-facing change is the explicitly bound
        # block, including its claim records. Compare all other model fields.
        other_before=a.model_dump(); other_after=proposed.model_dump()
        if block.startswith('section_') or block.startswith('workflow_'):
            field='sections' if block.startswith('section_') else 'workflow_steps'
            index=int(block.split('_')[1])-1
            other_before[field][index]=other_after[field][index]=None
        elif block in ('intro','conclusion'):
            field='introduction' if block=='intro' else 'conclusion'
            for k in (field,field+'_claims'): other_before.pop(k,None);other_after.pop(k,None)
        elif block=='metadata':
            for k in MetadataContent.model_fields: other_before.pop(k,None);other_after.pop(k,None)
        elif block=='limitations': other_before.pop('limitations',None);other_after.pop('limitations',None)
        if other_before!=other_after: raise ValueError('Transaction changed another block')
        candidate=proposed; keys=list(dict.fromkeys(groups))
    except ValueError as exc:
        reason=str(exc)
    ai.stage=patch_stage
    checkpoint(root,ai.run_id,t,ev,ai.stage,{'patch':patch.model_dump(),'transaction':transaction,'candidate_digest':digest(candidate.model_dump())},ai.report,[reason] if reason else [])
    ai.report.setdefault('semantic_patch_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'accepted':candidate!=a,'changed_blocks':keys,'returned_blocks':list(dict.fromkeys(groups)) if 'groups' in locals() else [],'requested_blocks':allowed,'reason':reason,'introduced_errors':introduced,'introduced_locations':introduced_locations,'remaining_negative_risk_ids':remaining_negative,'transaction':transaction})
    if candidate!=a:
        _record_progress(root,s,t,candidate,ev,brief,ai,history,checkpoint)
    else:
        discard=getattr(ai,'discard_last_cached_response',None)
        if discard: discard()
    return candidate
