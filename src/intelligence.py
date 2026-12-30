import re, math
from collections import Counter
from datetime import timedelta
from .storage import slug,digest,now
from .collect import date_parse

def words(text): return re.findall(r'\w+',text.lower(),flags=re.UNICODE)
def similarity(a,b):
    x,y=Counter(words(a)),Counter(words(b)); denom=math.sqrt(sum(n*n for n in x.values())*sum(n*n for n in y.values()))
    return sum(n*y.get(k,0) for k,n in x.items())/denom if denom else 0

def fingerprint(text):
    w=words(text); return sorted({digest(w[i:i+4])[:16] for i in range(max(0,len(w)-3))})[:1000]
def jaccard(a,b):
    a,b=set(a),set(b); return len(a&b)/len(a|b) if a or b else 0

def topic_key(t): return digest([slug(t.product),slug(t.event),slug(t.feature),slug(t.search_intent),slug(t.angle)])[:24]

def weighted(scores,weights,default): return round(sum(getattr(scores,k)*weights[k]/v for k,v in default.items()),1)
TOPIC_MAX={'freshness':20,'trend':15,'utility':20,'search_intent':15,'reliability':15,'originality':10,'depth':5}
QUALITY_MAX={'accuracy':20,'sources':15,'depth':15,'utility':15,'originality':10,'seo':10,'vietnamese':10,'formatting':5}

def score_topic(t,evidence,weights,lookback):
    scores=t.scores.model_copy(deep=True)
    scores.reliability=min(scores.reliability,round(max(x.reliability for x in evidence)*.15))
    if not any(e.official for e in evidence): scores.reliability=min(scores.reliability,9)
    event=date_parse(t.event_date); dates=[d for e in evidence for d in [date_parse(e.published),date_parse(e.updated)] if d]
    recent=event or max(dates,default=None)
    if not recent: scores.freshness=min(scores.freshness,8)
    elif recent<now()-timedelta(days=lookback) and t.release_status!='evergreen': scores.freshness=min(scores.freshness,5)
    # Trend evidence is observed coverage and public counts, not a search metric.
    if not any(e.signal and e.signal_type for e in evidence): scores.trend=min(scores.trend,11 if len({e.publisher or e.source_id for e in evidence})>=2 else 8)
    if t.release_status=='evergreen' and not any(e.signal and e.signal_type for e in evidence): scores.freshness=min(scores.freshness,12)
    return weighted(scores,weights,TOPIC_MAX)

def duplicate(t,history,article=None):
    key=topic_key(t); title=article.title if article else t.title
    from .lifecycle import active_history
    for old in active_history(history):
        if old.get('topic_id')==key: return 'same topic identity'
        same_product=slug(t.product)==old.get('product_id')
        same_event=slug(t.event)==old.get('event_id') and slug(t.feature)==old.get('feature_id')
        same_intent=slug(t.search_intent)==old.get('intent_id')
        if same_product and same_event and same_intent: return 'same product/event/intent'
        if similarity(title,old.get('title',''))>=.9 and (same_event or same_product): return 'near-duplicate title'
        if article:
            text=' '.join([article.introduction,*[s.markdown for s in article.sections],article.conclusion])
            if jaccard(fingerprint(text),old.get('fingerprint',[]))>=.55: return 'near-duplicate content'
            if slug(article.slug)==old.get('slug'): return 'duplicate slug; editorial update needed'
    return ''

def rank_evidence(evidence,limit):
    # Interleave sources, prefer current publication and independent observed signals.
    groups={}
    for e in evidence: groups.setdefault(e.source_id,[]).append(e)
    for g in groups.values(): g.sort(key=lambda e:(e.updated or e.published or '',e.signal),reverse=True)
    result=[]
    while groups and len(result)<limit:
        for k in list(groups):
            result.append(groups[k].pop(0))
            if not groups[k]: del groups[k]
            if len(result)>=limit: break
    return result
