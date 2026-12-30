"""Evidence-first shortlist. Editorial planning is done by the research brief, not a quota-consuming topic batch."""
from datetime import timedelta
import re
from .collect import date_parse
from .storage import now, slug, digest
from .schemas import Topic, TopicScores
from .research import diverse_evidence, source_policy, publisher, dossier_info, tokens, repository_key
from .intelligence import duplicate, weighted, TOPIC_MAX, topic_key, similarity
from .content_audit import EDITORIAL_VERSION
from .config import fresh_only

# Avoid pretending that observed coverage is measured SEO demand.
PROMPT_TERMS = {'prompt','prompting','prompts','chaining','workflow','workflows','agent','agents','context','engineering','instruction','instructions'}

def substantive(e):
    return len(e.text.strip()) >= 400 and len(tokens(e.text)) >= 20 and len(e.title.strip()) >= 8 and e.reliability >= 65

def matches_filters(e, category, product, topic):
    if category and e.category != category and e.category != 'general': return False
    text=' '.join((e.title,e.source,e.url,e.text[:12000])).casefold()
    for query in (product,topic):
        if query and query.casefold() not in text:
            terms=tokens(query)
            if not terms or not terms <= tokens(text): return False
    return True

def related(anchor, other):
    if anchor.id == other.id or not substantive(other): return False
    a=tokens(anchor.title); b=tokens(other.title); body=tokens(other.text[:10000]); overlap=a&b
    repo=repository_key(anchor)
    if repo:
        # Broad "prompt / agent" vocabulary does not corroborate a repository.
        # Require the specific repository name or full slug in another source.
        name=repo.split('/')[-1]
        return repo in (other.url+' '+other.title+' '+other.text[:10000]).casefold() or (len(name)>=5 and name in other.title.casefold() and bool(overlap))
    # A generic agent/workflow description is not corroboration of another product.
    # Require explicit repository identity if the supporting document is a repo.
    other_repo=repository_key(other)
    if other_repo and other_repo not in (anchor.url+' '+anchor.title+' '+anchor.text[:10000]).casefold():
        return False
    return (len(overlap)>=2 and len(overlap)/max(1,min(len(a),len(b)))>=.35) or (len(a)>=3 and len(a&body)/len(a)>=.7 and bool(overlap))

def content_type_for(anchor,category):
    if category=='prompts':
        # A category is not a content type. Repository installation and API
        # tutorials are practical workflows; actual prompting techniques use AI prompts.
        if repository_key(anchor) or re.search(r'\bapi\b',anchor.title,re.I):
            return 'Practical Workflow'
        if re.search(r'prompt(?:ing|s)?[ -]+(?:chaining|techniques|strategies|best practices|engineering)|\bprompt chaining\b',anchor.title,re.I):
            return 'Prompt Workflow'
        return 'Practical Workflow'
    return 'How-to Tutorial' if anchor.evergreen else 'Technology Explained'


def make_topic(anchor, args, cats):
    category=args.category or anchor.category
    if category not in cats: category='general'
    is_prompt=category=='prompts'
    product=args.product or repository_key(anchor) or anchor.source
    if is_prompt and anchor.evergreen and not args.product: product=repository_key(anchor) or 'AI Prompt Engineering'
    # Source title is the stable event identity; no fabricated release date or status.
    content_type=content_type_for(anchor,category)
    intent='Tutorial' if is_prompt or anchor.evergreen else 'Informational'
    event=anchor.title.strip()[:220]
    return Topic(product=product,event=event,feature=event,event_date='',release_status='evergreen' if anchor.evergreen else 'unknown',title=event,category=category,content_type=content_type,search_intent=intent,primary_keyword=args.topic or event,secondary_keywords=[],semantic_keywords=[],long_tail_keywords=[],related_entities=[anchor.source],user_questions=['Có thể áp dụng vào việc gì và cần kiểm tra điều gì?'],angle='Quy trình thực hành và giới hạn có căn cứ' if intent=='Tutorial' else 'Phân tích thông tin nguồn, giá trị thực tế và giới hạn',evidence_ids=[anchor.id],scores=TopicScores(freshness=0,trend=0,utility=0,search_intent=0,reliability=0,originality=0,depth=0),rationale='Evidence-first: editorial relevance estimate, not measured search volume.')

def rank_topic(t,ev,s,weights):
    dates=[d for e in ev for d in (date_parse(e.published),date_parse(e.updated)) if d]
    fresh=any(now()-timedelta(days=s.discovery_lookback_days)<=d<=now()+timedelta(days=1) for d in dates)
    n=len({publisher(e) for e in ev}); total=sum(len(e.text) for e in ev)
    t.scores=TopicScores(freshness=20 if fresh else 12 if t.release_status=='evergreen' else 7,trend=13 if any(e.signal and e.signal_type for e in ev) else min(10,4+2*n),utility=19 if t.content_type in ('Prompt Workflow','How-to Tutorial') else 16,search_intent=13,reliability=round(max(e.reliability for e in ev)*.15),originality=8,depth=5 if total>=3500 else 3)
    if s.fresh_discovery or fresh_only(s):
        from .trends import rank_signals
        t.scores.freshness,t.scores.trend=rank_signals(ev[0],ev,s)
    return weighted(t.scores,weights,TOPIC_MAX)

def editorial_feasibility(t,ev,related_count=0):
    """Heuristic for scheduling, not a score or automatic approval of content."""
    anchor=ev[0]; title=anchor.title.casefold(); text=anchor.text[:16000]
    recap=bool(re.search(r'\b(?:recap|announcements|roundup|updates|year in review|latest .* news)\b',title))
    numeric=len(re.findall(r'\d+(?:[.,]\d+)?\s*(?:%|×|x\b|minutes?|hours?|usd|tokens?\b)',text,re.I))
    high_risk=len(re.findall(r'\b(?:benchmark|pricing|preview|restricted|partners|privacy|sensitive data|rollout|availability)\b',text,re.I))
    # Favor concrete documentation and a bounded scope, without displacing a
    # stronger current signal band or using this to reject any topic.
    support=min(35,len(text)//300)+min(20,8*len(ev))+int(bool(anchor.official or repository_key(anchor)))*15
    complexity=min(30,(18 if recap else 0)+min(12,numeric*2)+min(12,high_risk))
    score=max(0,min(100,40+support-complexity-min(12,related_count*4)))
    return {'score':score,'multi_feature_recap':recap,'numeric_cues':numeric,'restriction_cues':high_risk,'related_post_count':related_count,'policy':'scheduling_only_not_quality'}

def select_candidates(ev,state,s,cats,scoring,args,report):
    ranked=[]; seen=set(); decisions=report.setdefault('topic_decisions',[])
    byid={e.id:e for e in ev}; byurl={e.url:e for e in ev}
    proposals=[]
    # Restore the exact topic from a prior run, but re-fetch evidence and re-check policy.
    clean_run=fresh_only(s)
    for p in ([] if clean_run else state.data['pending']):
        if not p.get('topic'): continue
        try: t=Topic.model_validate(p['topic'])
        except ValueError: continue
        available=[byurl[u] for u in p.get('urls',[]) if u in byurl]
        if available:
            anchor=next((e for e in available if e.id==t.evidence_ids[0]),None) if t.evidence_ids else None
            if anchor is None: continue
            available=[anchor,*[e for e in available if related(anchor,e)]]
        if not available or not any(matches_filters(e,args.category,args.product,args.topic) for e in available): continue
        if args.category and t.category!=args.category: continue
        # Migrate old evidence-first topics without changing their identity.
        if t.rationale.startswith('Evidence-first:') and t.category=='prompts':
            t.content_type=content_type_for(available[0],t.category)
        proposals.append((t,available[0],available,True))
    for anchor in sorted(ev,key=lambda e:(e.official, e.reliability, bool(e.signal),e.updated or e.published or '',len(e.text)),reverse=True):
        if not matches_filters(anchor,args.category,args.product,args.topic): continue
        t=make_topic(anchor,args,cats)
        proposals.append((t,anchor,[anchor],False))
    for t,anchor,seed,resumed in proposals:
        key=topic_key(t)
        if key in seen: continue
        seen.add(key)
        row={'topic_id':key,'topic':t.title,'anchor_url':anchor.url,'category':t.category,'resumed':resumed}
        decisions.append(row)
        if clean_run and anchor.signal_details.get('fresh_observation') is not True:
            row.update(status='rejected',reason='not observed in current discovery scan'); report['rejected_topics']+=1; continue
        if not substantive(anchor):
            row.update(status='rejected',reason='insufficient substantive source text'); report['rejected_topics']+=1; continue
        d=duplicate(t,state.data['history'])
        if not d and any(anchor.url in h.get('urls',[]) and slug(t.event)==h.get('event_id') for h in state.data['history'] if h.get('review_state') not in ('qa_rejected','withdrawn')): d='source event already covered'
        if d: row.update(status='duplicate',reason=d); report['duplicate_topics']+=1; continue
        from .published import check
        published=check(t,getattr(state,'published_posts',[]),report,'selection',anchor.url)
        if published:
            row.update(status='duplicate',reason='already published on target blog',published_match=published)
            report['duplicate_topics']+=1
            report['published_duplicates_skipped']=report.get('published_duplicates_skipped',0)+1
            continue
        related_pool=[e for e in ev if (not clean_run or e.signal_details.get('fresh_observation') is True) and related(anchor,e)]
        # Keep anchor first; related sources are independently screened. No unrelated source padding.
        evidence=diverse_evidence(t,seed,[] if resumed and len(seed)==len(t.evidence_ids) else related_pool,s,prevalidated=True)
        if anchor.id not in {e.id for e in evidence}:
            row.update(status='rejected',reason='anchor missing from research dossier'); report['rejected_topics']+=1; continue
        t.evidence_ids=[e.id for e in evidence]
        policy=source_policy(t,evidence,s)
        row.update(dossier_info(evidence),source_policy=policy)
        if policy=='insufficient':
            row.update(status='rejected',reason='insufficient independent sources and no substantive official primary-source scope'); report['rejected_topics']+=1; continue
        t.evidence_ids=[e.id for e in evidence]
        score=weighted(t.scores,scoring['topic'],TOPIC_MAX) if resumed and not s.fresh_discovery else rank_topic(t,evidence,s,scoring['topic'])
        row['score']=score
        fingerprint=digest([(e.id,digest(e.text)) for e in evidence]); previous=state.data.get('editorial_rejections',{}).get(key,{})
        if not clean_run and previous.get('editorial_version')==EDITORIAL_VERSION and previous.get('fingerprint')==fingerprint and (date_parse(previous.get('at')) or now()-timedelta(days=2))>now()-timedelta(hours=24):
            row.update(status='deferred',reason='unchanged evidence; recently rejected editorial review'); continue
        # Ranking threshold is advisory: select defensible lower-ranked topics rather than bypass quality checks.
        row.update(status='eligible',reason='priority' if score>=s.min_topic_score else 'evidence-qualified, below ranking target')
        if clean_run:
            from .trends import current_signal_band, editorial_discovery_class
            band,reason=current_signal_band(anchor,s)
            discovery_class,class_reason=editorial_discovery_class(anchor,s)
            from .published import research_related
            row['editorial_feasibility']=editorial_feasibility(t,evidence,len(research_related(t,evidence,getattr(state,'published_posts',[]))))
            row.update(current_signal_band=band,current_signal_reason=reason,editorial_discovery_class=discovery_class,editorial_discovery_reason=class_reason,discovery_origin='current_scan')
        ranked.append((resumed,score,t,evidence,row))
    if clean_run:
        from .trends import SIGNAL_BANDS
        ranked.sort(key=lambda x:(x[4].get('editorial_discovery_class')=='hot_trend',SIGNAL_BANDS[x[4]['current_signal_band']],x[1],x[4]['source_policy']=='multi_source'),reverse=True)
    else:
        ranked.sort(key=lambda x:(x[0],x[1]>=s.min_topic_score,x[1],x[4]['source_policy']=='multi_source') if s.fresh_discovery else (x[0],x[1]>=s.min_topic_score,x[4]['source_policy']=='multi_source',x[1]),reverse=True)
    result=[]; anchors=[]
    for resumed,score,t,evidence,row in ranked:
        # Related titles / same method and same anchor do not monopolize the queue.
        if any(similarity(t.event,x.event)>=.86 and t.category==x.category for x in anchors):
            row.update(status='duplicate',reason='near-identical candidate title'); report['duplicate_topics']+=1; continue
        if len(result)>=s.max_candidate_topics:
            row.update(status='deferred',reason='candidate limit'); continue
        if clean_run:
            # Collapse recap siblings sharing the same publisher, scope and
            # substantive source corpus, not every article from a vendor.
            def recap(e):
                return bool(re.search(r'\b(?:recap|announcements|updates|year in review|roundup)\b',e.title,re.I))
            if recap(evidence[0]) and any(recap(old_ev[0]) and publisher(old_ev[0])==publisher(evidence[0]) and len({e.id for e in old_ev}&{e.id for e in evidence})>=2 for _,_,old_ev in result):
                row.update(status='duplicate',reason='same publisher recap cluster'); report['duplicate_topics']+=1; continue
        anchors.append(t); row['status']='selected'
        if clean_run: row['discovery_rank']=len(result)+1
        result.append((score,t,evidence))
    report['qualified_topics']=len(result)
    return result


def diversify_attempts(scored, decisions):
    """Keep hottest first; reserve an early alternative with different evidence.

    This changes the *attempt order*, never discovery eligibility or source
    standards. Use only current-attention/recent-activity alternatives when
    the first topic is current. No stale candidate is brought back.
    """
    if len(scored)<2: return scored
    rows={x['topic_id']:x for x in decisions}
    # Preserve discovery order across different signal bands. Within the same
    # band, add at most six points of feasibility to topic rank. Existing hot
    # trends cannot be displaced by stale or evergreen material.
    if any('editorial_feasibility' in rows.get(topic_key(t),{}) for _,t,_ in scored):
        from .trends import SIGNAL_BANDS
        def priority(item):
            score,t,_=item; row=rows.get(topic_key(t),{})
            return (row.get('editorial_discovery_class')=='hot_trend',SIGNAL_BANDS.get(row.get('current_signal_band'),0),score+.06*row.get('editorial_feasibility',{}).get('score',0))
        scored=sorted(scored,key=priority,reverse=True)
    def evidence_kind(item):
        _,t,ev=item
        row=rows.get(topic_key(t),{})
        return ('repository' if repository_key(ev[0]) else 'official' if ev[0].official else 'other', row.get('source_policy'))
    first=scored[0]; first_row=rows.get(topic_key(first[1]),{})
    band=first_row.get('current_signal_band')
    acceptable={'current_attention','recent_activity'} if band in ('current_attention','recent_activity') else {'current_attention','recent_activity','established','unconfirmed'}
    index=next((i for i,item in enumerate(scored[1:],1) if evidence_kind(item)!=evidence_kind(first) and rows.get(topic_key(item[1]),{}).get('current_signal_band') in acceptable),None)
    return [first,scored[index],*scored[1:index],*scored[index+1:]] if index is not None else scored
