"""Repair review records, not a manuscript that already passed local checks.

Every accepted assessment is a provider judgment over current-run source
passages. A negative assessment is retained. No automatic approval is generated.
"""
from collections import Counter
import re
from .schemas import Strict, RiskDecision
from .storage import digest
from .intelligence import topic_key
from .evidence_ids import normalized
from .evidence_release import inventory, errors, source_passages, article_blocks, risk_context
from .precision_repair import windows
from .publication import fold
from .ai import AIError, QuotaExhausted, RateLimited, RequestBudget, ProviderUnavailable,InvalidRequest,CandidateBudget


class RiskPatch(Strict):
    risk_checks: list[RiskDecision]


REPAIRABLE=(
    'Risk evidence assessment missing or duplicate: ',
    'Risk evidence quote invalid: ',
    'Risk evidence rationale missing: ',
    'Risk metric absent from cited context: ',
    'Risk metric unit missing from cited context: ',
    'Risk evidence misclassified as editorial: ',
)


def repairable_ids(issues,review):
    negatives={x.risk_id for x in review.risk_checks if x.verdict in ('contradicted','insufficient')}
    ids={e[len(p):] for p in REPAIRABLE for e in issues if e.startswith(p)}
    # An extrapolation or restricted access judgment needs content repair, not
    # another attempt to persuade the reviewer to approve the same claim.
    content_defects={e.split(": ",1)[1] for e in issues if e.startswith("Risk token benchmark extrapolated beyond cited outcome: ")}
    return ids-negatives-content_defects


def options_for(row,evidence,prior):
    terms=lambda text: set(re.findall(r'\w+',fold(text)))
    numbers=lambda text: set(n.replace(',','.') for n in re.findall(r'\d+(?:[.,]\d+)?',text))
    query=terms(row['passage']); nums=numbers(row['passage'])
    old=next((x for x in prior if x.risk_id==row['risk_id']),None)
    old_terms=terms(old.excerpt) if old else set()
    ranked=[]
    for e in evidence:
        # Include contiguous source paragraphs and overlapping windows. Exact
        # short quotes are expanded by choosing a surrounding *real* passage.
        source=normalized(e.text)
        candidates=[x['passage'] for x in source_passages(e,20)]
        candidates.extend(windows(e.text,50,25,5,65))
        seen=set()
        for q in candidates:
            q=normalized(q)
            if q in seen or not 20<=len(q)<=1800 or q not in source: continue
            seen.add(q)
            qterms=terms(q); qnums=numbers(q)
            rank=(len(nums&qnums),int(bool(old and old.source_id==e.id)),len(query&qterms)+len(old_terms&qterms)*2)
            ranked.append((rank,e.id,q))
    ranked.sort(key=lambda x:(x[0],x[1],x[2]),reverse=True)
    # Preserve diversity across documents; only supply exact bounded spans.
    selected=[]; per=Counter()
    for _,eid,q in ranked:
        if per[eid]>=4: continue
        selected.append({'source_id':eid,'anchor_id':'@risk:'+digest([eid,q])[:16],'excerpt':q}); per[eid]+=1
        if len(selected)>=10: break
    return selected


def resolve(row,options):
    if row.verdict!='supported': return row
    for x in options:
        if row.source_id!=x['source_id']: continue
        if row.excerpt==x['anchor_id']:
            return row.model_copy(update={'excerpt':x['excerpt']})
        if normalized(row.excerpt) and normalized(row.excerpt) in normalized(x['excerpt']):
            return row
    # Keep invalid response invalid rather than silently choosing an anchor.
    return None


def repair_risks(root,s,t,a,ev,review,ai,prompt,bounded_data,checkpoint):
    original_stage=getattr(ai,'stage','final_review')
    rows={x['risk_id']:x for x in inventory(a,ev)}
    blocks=dict(article_blocks(a)); result=review.model_copy(deep=True)
    if not rows: return result
    # Unknown positive IDs are not findings of this manuscript. Keep negative
    # records, including foreign negatives, so they cannot disappear on retry.
    result.risk_checks=[x for x in result.risk_checks if x.risk_id in rows or x.verdict in ('contradicted','insufficient')]
    requested=repairable_ids(errors(result,a,ev),result)
    # An ambiguous guarantee after an editorial verdict is a writing issue.
    # Repeatedly soliciting supporting records for it would invite a false PASS.
    ambiguous={x.risk_id for x in result.risk_checks if x.verdict=='editorial' and x.risk_id in rows and risk_context(rows[x.risk_id]['passage'])=='ambiguous_guarantee'}
    requested-=ambiguous
    if ambiguous:
        ai.report.setdefault('risk_content_repairs',[]).append({'topic_id':topic_key(t),'risk_ids':sorted(ambiguous),'reason':'Ambiguous guarantee: require qualification in manuscript; do not seek an approval by retrying classification.'})
    if not requested: return result
    p=prompt(root,'risk_record_repair')
    batches=[sorted(requested)[i:i+3] for i in range(0,len(requested),3)]
    attempt_no=0
    try:
        for wave in (1,2):
            pending=repairable_ids(errors(result,a,ev),result)-ambiguous
            if not pending: break
            # Second wave is single-record to avoid repeated large requests.
            todo=batches if wave==1 else [[x] for x in sorted(pending)]
            for ids in todo:
                ids=[rid for rid in ids if rid in pending and rid in rows]
                if not ids: continue
                attempt_no+=1; ai.stage=f'risk_record_repair_{original_stage}_{attempt_no}'
                targets=[{**rows[rid],'block_text':blocks.get(rows[rid]['block_id'],''),
                    'previous_checks':[x.model_dump() for x in result.risk_checks if x.risk_id==rid],
                    'validation_errors':[e for e in errors(result,a,ev) if e.endswith(': '+rid)],
                    'options':options_for(rows[rid],ev,result.risk_checks)} for rid in ids]
                payload={'topic':t.model_dump(),'article_digest':digest(a.model_dump()),'risk_targets':targets,
                         'article_title':a.title,'limitations':a.limitations,'attempt':wave}
                try:
                    from .claim_evidence import targeted_context
                    from .payload import request_size
                    focused={**payload,'evidence':targeted_context({},ev,[{'text':x['block_text']} for x in targets]),'context_policy':'risk_scoped_exact_passages'}
                    data=focused if request_size(p,focused,RiskPatch)+128<=s.max_input_tokens else bounded_data(ev,payload,p,s,RiskPatch)
                    patch=ai.ask(p,data,RiskPatch,max_output=min(s.max_output_tokens,max(2200,900*len(ids))))
                except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
                except AIError as exc:
                    ai.report.setdefault('risk_record_repairs',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'requested_ids':ids,'accepted_ids':[],'reason':str(exc)})
                    continue
                counts=Counter(x.risk_id for x in patch.risk_checks); kept=[]
                prior_errors=errors(result,a,ev)
                # A conflicting or unexpected negative is a blocking
                # judgment, not a positive record to discard on merge.
                negatives=[x for x in patch.risk_checks if x.verdict in ('contradicted','insufficient')]
                for item in negatives:
                    result.risk_checks=[x for x in result.risk_checks if x.risk_id!=item.risk_id]+[item]
                    if item.risk_id in ids: kept.append(item.risk_id)
                for item in patch.risk_checks:
                    if item.risk_id not in ids or counts[item.risk_id]!=1 or any(x.risk_id==item.risk_id for x in negatives): continue
                    target=next(x for x in targets if x['risk_id']==item.risk_id)
                    row=resolve(item,target['options'])
                    if row is None: continue
                    candidate=result.model_copy(deep=True)
                    candidate.risk_checks=[x for x in candidate.risk_checks if x.risk_id!=row.risk_id]+[row]
                    issues=errors(candidate,a,ev)
                    # Real negative decisions are substantive and may only be
                    # resolved by editing the manuscript + reviewing it anew.
                    if row.verdict in ('contradicted','insufficient') or (not any(e.endswith(': '+row.risk_id) for e in issues) and not set(issues)-set(errors(result,a,ev))):
                        result=candidate; kept.append(row.risk_id)
                checkpoint(root,ai.run_id,t,ev,ai.stage,patch,ai.report,errors(result,a,ev))
                ai.report.setdefault('risk_record_repairs',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'article_digest':digest(a.model_dump()),'requested_ids':ids,'accepted_ids':kept,'before_errors':prior_errors,'after_errors':errors(result,a,ev),'manuscript_changed':False})
                mark=getattr(ai,'mark_contract',None)
                if mark: mark(set(kept)==set(ids))
                if len(kept)!=len(ids):
                    discard=getattr(ai,'discard_last_cached_response',None)
                    if discard: discard()
    finally:
        ai.stage=original_stage
    return result


def record_contexts(t,a,ev,brief,plan):
    """Exact dependencies of a scoped risk decision; no cross-run persistence.

    Include the complete block/claims, neighboring blocks, metadata, limitations,
    topic, brief, plan and current source snapshots. Holistic quality and every
    holistic strict gate still run again after any text edit.
    """
    from .integrity import article_manifest
    from .content_audit import EDITORIAL_VERSION
    manifest=article_manifest(a); blocks=manifest['blocks']
    byid={b['block_id']:i for i,b in enumerate(blocks)}
    base=digest([EDITORIAL_VERSION,t.model_dump(),brief.model_dump() if brief else None,
                 plan.model_dump() if plan else None,[(e.public(),digest(e.text)) for e in ev],
                 blocks[0],a.limitations])
    return {r['risk_id']:digest([base,r,blocks[max(0,byid[r['block_id']]-1):byid[r['block_id']]+2],
             [c for c in manifest['claims'] if c['block_id']==r['block_id']]]) for r in inventory(a,ev)}


def reusable_records(ai,contexts):
    memory=getattr(ai,'_current_risk_records',{})
    return {rid:RiskDecision.model_validate(memory[(ai.run_id,ctx)]) for rid,ctx in contexts.items() if (ai.run_id,ctx) in memory}


def remember_records(ai,review,a,ev,contexts):
    if not hasattr(ai,'_current_risk_records'): ai._current_risk_records={}
    memory=ai._current_risk_records; counts=Counter(x.risk_id for x in review.risk_checks)
    blockers=errors(review,a,ev)
    for row in review.risk_checks:
        ctx=contexts.get(row.risk_id)
        if ctx is None: continue
        key=(ai.run_id,ctx); old=memory.get(key)
        if row.verdict in ('contradicted','insufficient'):
            memory[key]=row.model_dump(); continue
        if old and old.get('verdict') in ('contradicted','insufficient'): continue
        if counts[row.risk_id]==1 and not any(e.endswith(': '+row.risk_id) for e in blockers):
            memory[key]=row.model_dump()


def merge_reusable(review,reusable):
    """Fill only missing exact-context records; never suppress a fresh negative.

    Old negatives remain binding for identical context. A changed context must
    receive a new independent review, not inherited approval.
    """
    result=review.model_copy(deep=True); kept=[]
    for rid,old in reusable.items():
        current=[x for x in result.risk_checks if x.risk_id==rid]
        if not current:
            result.risk_checks.append(old);kept.append(rid)
        elif old.verdict in ('contradicted','insufficient') and not any(x.verdict in ('contradicted','insufficient') for x in current):
            result.risk_checks=[x for x in result.risk_checks if x.risk_id!=rid]+[old];kept.append(rid)
    return result,kept
