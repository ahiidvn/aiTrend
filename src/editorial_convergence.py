"""Shared run-local completion policy; planning is never release approval.

Use exact manuscript identity for retry suppression. Keep requirements, safety
and final quality gates separate from estimates of remaining editing work.
"""
from math import ceil
from .storage import digest
from .intelligence import topic_key

NARRATIVE_ERRORS=frozenset({'Deep editorial prose insufficient','Too few distinct editorial sections','Too many underdeveloped sections','Section reduced to a summary or outline'})


def growth_plan(measurement,failed=(),limit=3):
    c=measurement['contract']; sections=measurement['sections']
    if not NARRATIVE_ERRORS.intersection(measurement['errors']):return [],0,{}
    gap=max(0,c['minimum_narrative_words']-measurement['narrative_words'])
    ranked=sorted(sections,key=lambda x:(x['index'] in failed,x['developed'],-x['deficit'],x['words'],x['index']))
    targets=[x for x in ranked if not x['developed'] or gap][:limit]
    additional=min(2,max(0,c['minimum_sections']-len(sections)))
    # Distribute the aggregate shortage over multiple independent slots.
    per=ceil((gap+60)/max(1,len(targets))) if gap else 0
    allocation={x['index']:max(per,x['deficit'],c['minimum_paragraph_words']*max(0,c['minimum_developed_paragraphs']-x['developed_paragraphs'])) for x in targets}
    return [x['index'] for x in targets],additional,allocation


def reserve_attempt(ai,t,a,strategy,targets):
    key=digest([topic_key(t),digest(a.model_dump()),strategy,sorted(targets)])
    ledger=getattr(ai,'editorial_convergence_attempts',set())
    if key in ledger:
        ai.report.setdefault('convergence_skips',[]).append({'topic_id':topic_key(t),'strategy':strategy,'targets':list(targets),'article_digest':digest(a.model_dump()),'reason':'equivalent_unchanged_manuscript_request'})
        return False
    ledger.add(key);ai.editorial_convergence_attempts=ledger
    return True


def preserves_knowledge(before,after,plan):
    km=getattr(plan,'knowledge_map',None)
    if km is None:return True
    from .substance import missing_terms
    return missing_terms(after,km)<=missing_terms(before,km)


def depth_recoverable(review,errors,deficit):
    depth=review.get('content_audit',{}).get('depth',{});progress=review.get('completion_progress',{})
    floor=depth.get('contract',{}).get('minimum_narrative_words',0)
    return bool(review.get('quality_score') is None and review.get('stage')=='local_preflight' and set(errors)<=NARRATIVE_ERRORS and floor>0
        and depth.get('narrative_words',0)>=floor*.55 and depth.get('developed_sections',0)>=2
        and progress.get('starting_deficit',0)>deficit and deficit<=floor*.6)


def recovery_seconds(rank,deficit):
    return 180+60*ceil(deficit/180) if rank[0]==1 and deficit>180 else 180


def fresh_candidate_extension(limit,attempts,total,active,manuscript_limit,remaining,costs):
    """Budget scheduling only: never relax source, provider or review gates."""
    costs=sorted(costs)
    estimate=max(420.,min(900.,costs[len(costs)//2])) if costs else 600.
    if attempts<limit or attempts>=total or active>=manuscript_limit or remaining<estimate:return limit,estimate
    return min(total,limit+2),estimate
