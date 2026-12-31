"""Targeted repair of malformed independent QA records (not prose rewriting).
Only current-run records are used; every result is validated before release.
A negative assessment remains negative until a changed manuscript is reviewed.
"""
from collections import Counter
from .schemas import Strict, QADecision
from .release_qa import CRITERIA, contract, invalid_decisions
from .ai import AIError, QuotaExhausted, RateLimited, RequestBudget, ProviderUnavailable, InvalidRequest, CandidateBudget
from .storage import digest
from .intelligence import topic_key


class QARecord(Strict):
    criterion_id: str
    decision: QADecision


class QARecordResponse(Strict):
    decisions: list[QARecord]


def repair_publication(root,s,t,a,ev,review,ai,bounded_data,checkpoint):
    """Recover only invalid positive/negative locators, never choose a PASS.

    Unknown/duplicate negative judgments are quarantined as blocking conflicts.
    Keep every valid original decision and every negative. Two bounded waves.
    """
    if not invalid_decisions(review,a) or not s.max_repairs:
        return review,[]
    from .integrity import article_manifest
    result=review.model_copy(deep=True); errors=[]; oldstage=ai.stage
    p=(root/'prompts'/'publication_record_repair.md').read_text(encoding='utf-8')
    old_digest=digest(a.model_dump())
    try:
        for wave in (1,2):
            ids=invalid_decisions(result,a)
            if not ids: break
            for start in range(0,len(ids),3 if wave==1 else 1):
                part=ids[start:start+(3 if wave==1 else 1)]
                ai.stage=f'publication_record_repair_{wave}_{start+1}'
                payload={'article':a.model_dump(),'manifest':article_manifest(a)['blocks'],'topic':t.model_dump(),
                         'criteria':{k:CRITERIA[k] for k in part},'requested_ids':part,'valid_block_ids':contract(a)['block_ids'],
                         'previous_records':{k:getattr(result.publication_qa,k).model_dump() for k in part},
                         'article_digest':old_digest,'repair_wave':wave}
                try: response=ai.ask(p,bounded_data(ev,payload,p,s,QARecordResponse),QARecordResponse,max_output=2500)
                except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
                except AIError:
                    ai.report.setdefault('publication_record_recovery',[]).append({'topic_id':topic_key(t),'requested':part,'retained':[],'outcome':'request_failed','article_digest':old_digest});continue
                counts=Counter(x.criterion_id for x in response.decisions); kept=[]
                for x in response.decisions:
                    k=x.criterion_id; v=x.decision
                    if k not in part or counts[k]!=1:
                        if v.verdict=='revise':
                            errors.append('Publication QA conflicting negative record: '+k[:80])
                            if k in CRITERIA and getattr(result.publication_qa,k).verdict=='pass': setattr(result.publication_qa,k,v)
                        continue
                    prior=getattr(result.publication_qa,k)
                    if prior.verdict=='revise' and v.verdict=='pass': continue
                    if prior.verdict=='revise':
                        # Repair the locator, but do not replace original criticism.
                        v=v.model_copy(update={'reason':prior.reason+'; '+v.reason})
                    trial=result.model_copy(deep=True);setattr(trial.publication_qa,k,v)
                    if v.verdict=='revise' or k not in invalid_decisions(trial,a):
                        result=trial; kept.append(k)
                remaining=invalid_decisions(result,a)
                ok=not errors and all(k not in remaining for k in part) and set(counts)==set(part) and all(n==1 for n in counts.values())
                mark=getattr(ai,'mark_contract',None)
                if mark: mark(ok)
                if not ok:
                    discard=getattr(ai,'discard_last_cached_response',None)
                    if discard: discard()
                checkpoint(root,ai.run_id,t,ev,ai.stage,{'requested':part,'raw':response.model_dump(),'retained':kept,'remaining':remaining,'conflicts':errors},ai.report)
                ai.report.setdefault('publication_record_recovery',[]).append({'topic_id':topic_key(t),'article_digest':old_digest,'requested':part,'retained':kept,'remaining':remaining,'conflicts':list(errors),'stage':ai.stage})
    finally: ai.stage=oldstage
    return result,list(dict.fromkeys(errors))
