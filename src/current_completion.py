"""Bounded, run-local recovery scheduling. No persisted drafts or quota changes."""
from dataclasses import dataclass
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


def recovery_rank(review,errors,deficit,minimum_score=90):
    """Scheduling only. None = not a plausible bounded completion candidate.

    An audit defect is not a content defect. Keep genuine negative findings
    visible and never use this rank as approval. Avoid retrying duplicate,
    rendering, fabricated-experience or fundamentally low-quality manuscripts.
    """
    if not errors or not isinstance(deficit,int) or deficit>180: return None
    if any('Render/validation failed' in e or 'duplicate' in e.lower() and 'claim' not in e.lower() and 'gate' not in e.lower() and 'record' not in e.lower() and 'unit' not in e.lower() for e in errors): return None
    if review.get('fake_experience') or any('fabricated experience' in e.lower() for e in errors): return None
    score=review.get('quality_score')
    if score is not None and score<minimum_score: return None
    if any('score below' in e.lower() or 'score below mandatory floor' in e.lower() for e in errors): return None
    strict=review.get('strict_release',{})
    substantive=content_issues(strict)
    audit_only=not substantive and all(e.startswith(('Strict release ','Publication QA record invalid:','Publication QA decisions missing','Risk evidence assessment missing','Risk evidence assessment duplicate','Risk evidence assessment unknown','Integrity audit incomplete')) for e in errors)
    if audit_only: return (0,0 if all(e.startswith(('Publication QA record invalid:','Publication QA decisions missing')) for e in errors) else 1,len(errors),deficit,-(score or 0))
    if score is None and len(errors)<=3 and deficit<=140: return (1,len(errors),deficit,0)
    if score is not None and len(substantive)<=2 and len(errors)<=6: return (2,len(substantive),len(errors),-(score or 0))
    return None


class CurrentCompletionQueue:
    def __init__(self,run_id,limit=3):
        self.run_id=run_id; self.limit=limit;self.items={};self.attempted=set()

    def offer(self,score,t,evidence,article,brief,plan,review,errors,deficit,path,minimum_score=90):
        key=topic_key(t); rank=recovery_rank(review,errors,deficit,minimum_score)
        if rank is None or key in self.attempted or plan is None or brief is None: return None
        item=Candidate(score,t.model_copy(deep=True),tuple(evidence),article.model_copy(deep=True),brief.model_copy(deep=True),plan.model_copy(deep=True),review,tuple(errors),deficit,rank,path,self.run_id)
        self.items[key]=item
        return item

    def take(self,remaining_seconds):
        if len(self.attempted)>=self.limit or remaining_seconds<180 or not self.items: return None
        key,item=min(self.items.items(),key=lambda kv:(kv[1].rank,kv[0]))
        if item.run_id!=self.run_id: raise ValueError('Foreign current-run candidate')
        del self.items[key];self.attempted.add(key)
        return item

    @staticmethod
    def detail(item):
        return {'topic_id':topic_key(item.topic),'article_digest':digest(item.article.model_dump()),'rank':list(item.rank),'remaining_deficit':item.deficit,'previous_path':item.path,'run_id':item.run_id}
