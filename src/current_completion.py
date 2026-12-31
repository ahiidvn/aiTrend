"""Bounded, run-local recovery scheduling. No persisted drafts or quota changes."""
from dataclasses import dataclass
from copy import deepcopy
from enum import Enum
from .storage import digest
from .intelligence import topic_key
from .strict_release import content_issues


@dataclass
class Candidate:
    score: float
    topic: object
    evidence: tuple
    article: object
    brief: object
    plan: object
    review: dict
    errors: tuple
    deficit: int
    rank: tuple
    path: str
    run_id: str


class ErrorKind(str, Enum):
    PUBLISHED_DUPLICATE='published_duplicate'
    RENDER_FAILURE='render_failure'
    FABRICATED_EXPERIENCE='fabricated_experience'
    SCORE_FLOOR='score_floor'
    RISK_RECORD='risk_record'
    AUDIT_RECORD='audit_record'
    CONTENT='content'


# Exact duplicate outcomes emitted by intelligence.duplicate; no substring
# matching of the word duplicate in reviewer coverage or manuscript headings.
DUPLICATE_OUTCOMES=frozenset({'same topic identity','same product/event/intent','near-duplicate title','near-duplicate content','duplicate slug; editorial update needed'})


def error_kind(error):
    e=error.strip(); low=e.lower()
    if low in DUPLICATE_OUTCOMES: return ErrorKind.PUBLISHED_DUPLICATE
    if e.startswith('Render/validation failed:'): return ErrorKind.RENDER_FAILURE
    if 'fabricated experience' in low: return ErrorKind.FABRICATED_EXPERIENCE
    if 'score below' in low: return ErrorKind.SCORE_FLOOR
    if e.startswith(('Risk evidence assessment missing or duplicate:','Risk evidence assessment unknown ID:','Risk evidence quote invalid:','Risk evidence rationale missing:','Risk metric absent from cited context:','Risk metric unit missing from cited context:')): return ErrorKind.RISK_RECORD
    if e.startswith(('Strict release ','Publication QA record invalid:','Publication QA decisions missing','Integrity audit incomplete','Source substance record ')): return ErrorKind.AUDIT_RECORD
    return ErrorKind.CONTENT


def recovery_rank(review,errors,deficit,minimum_score=90):
    """Scheduling only. None = not a plausible bounded completion candidate.

    An audit defect is not a content defect. Keep genuine negative findings
    visible and never use this rank as approval. Avoid retrying duplicate,
    rendering, fabricated-experience or fundamentally low-quality manuscripts.
    """
    if not errors or not isinstance(deficit,int): return None
    if any(error_kind(e) in (ErrorKind.PUBLISHED_DUPLICATE,ErrorKind.RENDER_FAILURE,ErrorKind.FABRICATED_EXPERIENCE,ErrorKind.SCORE_FLOOR) for e in errors): return None
    if review.get('fake_experience') or any('fabricated experience' in e.lower() for e in errors): return None
    score=review.get('quality_score')
    if score is not None and score<minimum_score: return None
    if any('score below' in e.lower() or 'score below mandatory floor' in e.lower() for e in errors): return None
    if deficit>180:
        from .editorial_convergence import depth_recoverable
        return (1,len(errors),deficit,0) if depth_recoverable(review,errors,deficit) else None
    strict=review.get('strict_release',{})
    substantive=[*content_issues(strict),*[x for x in review.get('source_substance',{}).get('issues',[]) if not x.get('contract')]]
    audit_only=not substantive and all(error_kind(e) in (ErrorKind.AUDIT_RECORD,ErrorKind.RISK_RECORD) for e in errors)
    if audit_only: return (0,0 if all(e.startswith(('Publication QA record invalid:','Publication QA decisions missing')) for e in errors) else 1,len(errors),deficit,-(score or 0))
    if score is None and len(errors)<=3 and deficit<=140: return (1,len(errors),deficit,0)
    blocks={x.get('block_id') for x in substantive if x.get('block_id')}
    if score is not None and ((substantive and len(blocks)<=2 and len(substantive)<=12 and len(errors)<=16) or (not substantive and len(errors)<=6)):
        return (2,len(blocks) if substantive else 1,len(errors),-(score or 0))
    return None


class CurrentCompletionQueue:
    def __init__(self,run_id,limit=3):
        self.run_id=run_id; self.limit=limit;self.items={};self.attempted=set()

    def offer(self,score,t,evidence,article,brief,plan,review,errors,deficit,path,minimum_score=90):
        key=topic_key(t); rank=recovery_rank(review,errors,deficit,minimum_score)
        if rank is None or key in self.attempted or plan is None or brief is None: return None
        item=Candidate(score,t.model_copy(deep=True),tuple(evidence),article.model_copy(deep=True),brief.model_copy(deep=True),plan.model_copy(deep=True),deepcopy(review),tuple(errors),deficit,rank,path,self.run_id)
        self.items[key]=item
        return item

    def take(self,remaining_seconds):
        if len(self.attempted)>=self.limit or remaining_seconds<180 or not self.items: return None
        from .editorial_convergence import recovery_seconds
        eligible={k:v for k,v in self.items.items() if remaining_seconds>=recovery_seconds(v.rank,v.deficit)}
        if not eligible:return None
        key,item=min(eligible.items(),key=lambda kv:(kv[1].rank,kv[0]))
        if item.run_id!=self.run_id: raise ValueError('Foreign current-run candidate')
        del self.items[key];self.attempted.add(key)
        return item

    @staticmethod
    def detail(item):
        return {'topic_id':topic_key(item.topic),'error_kinds':[error_kind(e).value for e in item.errors],'article_digest':digest(item.article.model_dump()),'rank':list(item.rank),'remaining_deficit':item.deficit,'previous_path':item.path,'run_id':item.run_id}


def priority_work_items(scored,queue,*,recovery_enabled,remaining_seconds,goal_met,fresh_allowed,provider_admission,events):
    """Dispatch at every candidate boundary, not after draining fresh work.

    The callback checks provider availability without making an API call.
    A blocked fresh cycle does not close eligible completion work. Every
    decision is bounded by the existing queue and runner deadline.
    """
    fresh=iter(scored)
    while not goal_met():
        if recovery_enabled and queue.items and len(queue.attempted)<queue.limit:
            allowed,reason=provider_admission(True)
            if allowed:
                item=queue.take(remaining_seconds())
                if item is not None:
                    events.append({'action':'dispatch_completion_first',**queue.detail(item)})
                    yield item.score,item.topic,list(item.evidence),item
                    continue
                reason='insufficient_completion_runtime'
            events.append({'action':'completion_not_admitted','reason':reason,'queued':list(queue.items)})
        if not fresh_allowed(): break
        allowed,reason=provider_admission(False)
        if not allowed:
            events.append({'action':'fresh_not_admitted','reason':reason,'queued':list(queue.items)})
            break
        row=next(fresh,None)
        if row is None: break
        yield *row,None
