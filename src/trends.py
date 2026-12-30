"""Fresh public discovery signals, separate from factual research evidence.

Stars measure accumulated attention, not active users. A push is repository
activity, not a product release. Search spikes are regional observations only.
"""
from dataclasses import replace
from datetime import timedelta
from defusedxml import ElementTree as ET
import math,re
from .storage import now


def discovery_sources(categories):
    from .config import Source
    rows=[
        ('v30_workflows_recent','AI automation projects recently pushed','github','prompts','topic:workflow-automation pushed:>={cutoff} stars:>30 archived:false fork:false'),
        ('v30_prompts_recent','Prompt engineering projects recently pushed','github','prompts','topic:prompt-engineering pushed:>={cutoff} stars:>30 archived:false fork:false'),
        ('v30_agents_recent','Agent applications recently pushed','github','coding','topic:ai-agents pushed:>={cutoff} stars:>30 archived:false fork:false'),
        ('v30_ai_new','New AI open-source utilities','github','emerging','topic:artificial-intelligence created:>={cutoff} stars:>10 archived:false fork:false'),
        ('v30_hn_automation','Recent automation discussions','hn','productivity','AI workflow'),
        ('v30_hn_tools','Recent AI tools discussions','hn','general','AI tool'),
        ('v30_hn_prompt','Recent prompt discussions','hn','prompts','prompt engineering'),
        ('v30_hn_free','Recent free and open AI tools discussions','hn','general','free AI tools'),
    ]
    sources=[Source(id=i,name=n,url='https://api.github.com/search/repositories' if typ=='github' else 'https://hn.algolia.com/api/v1/search',type=typ,category=c,language='en',reliability=75,priority=7,official=False,enabled=True,interval_hours=0,query=q,evergreen=typ=='github') for i,n,typ,c,q in rows if c in categories]
    if 'prompts' in categories:
        sources.append(Source(id='v30_n8n_releases',name='n8n official release notes',url='https://github.com/n8n-io/n8n/releases',type='links',category='prompts',language='en',reliability=95,priority=8,official=True,enabled=True,interval_hours=0,link_pattern=r'^/n8n-io/n8n/releases/tag/[^/]+$'))
    return sources


def _key(value):
    return ' '.join(re.findall(r'\w+',value.casefold()))


def search_spikes(fetcher,report):
    result=[]; checks=[]
    for geo in ('VN','US'):
        url='https://trends.google.com/trending/rss?geo='+geo
        try:
            _,body,_=fetcher.get(url)
            root=ET.fromstring(body)
            if root.tag.rsplit('}',1)[-1]!='rss': raise ValueError('not RSS')
            n=0
            for item in root.iter('item'):
                title=(item.findtext('title') or '').strip()
                if not title or len(title)>180: continue
                traffic=next((str(x.text or '').strip() for x in item if x.tag.rsplit('}',1)[-1]=='approx_traffic'),'')
                # Preserve the bucket text, never convert it to precise volume.
                result.append({'query':title,'region':geo,'traffic_bucket':traffic[:30] if re.fullmatch(r'[\d,.+KkMm ]{1,30}',traffic) else '',
                               'source_url':url,'published':(item.findtext('pubDate') or '')[:80]})
                n+=1
            checks.append({'region':geo,'status':'fetched','items':n,'source_url':url})
        except Exception as exc:
            checks.append({'region':geo,'status':'unavailable','reason':type(exc).__name__,'source_url':url})
    report['search_trends_sources']=checks
    return result


def refresh_signals(evidence,state,fetcher,report,s):
    from .collect import date_parse
    spikes=search_spikes(fetcher,report)
    at=now(); previous=state.data.setdefault('trend_observations',{})
    report['trend_observations']=[]; result=[]
    for e in evidence:
        detail=dict(e.signal_details)
        old=previous.get(e.url,{})
        if e.signal_type=='github_repository_stars' and detail.get('fresh_observation'):
            before=date_parse(old.get('at'))
            hours=(at-before).total_seconds()/3600 if before else None
            if hours is not None and 0.5<=hours<=168 and isinstance(old.get('stars'),int):
                detail.update(star_change=e.signal-old['stars'],observation_hours=round(hours,2))
            # Preserve the baseline for near-immediate reruns so a failed run
            # doesn't consume the entire comparison window.
            if not before or hours is None or hours>=.5:
                previous[e.url]={'stars':e.signal,'at':at.isoformat()}
        title=' '+_key(e.title)+' '; name=' '+_key(e.url.rsplit('/',1)[-1])+' '
        matches=[]
        for spike in spikes:
            q=_key(spike['query'])
            # Exact distinctive phrase only; generic "AI" or one common word
            # is not enough to establish a link to a product/article.
            if len(q)>=5 and len(q.split())>=2 and ' '+q+' ' in title:
                matches.append(spike)
            elif len(q)>=6 and ' '+q+' '==name:
                matches.append(spike)
        if matches: detail['regional_search_matches']=matches[:4]
        e=replace(e,signal_details=detail); result.append(e)
        if e.signal_type or detail.get('regional_search_matches'):
            report['trend_observations'].append({'source_id':e.id,'url':e.url,'signal_type':e.signal_type,'count':e.signal,**detail})
    for url,row in list(previous.items()):
        before=date_parse(row.get('at'))
        if not before or at-before>timedelta(days=14): previous.pop(url,None)
    for url in list(previous)[:max(0,len(previous)-3000)]: previous.pop(url,None)
    report['trend_limitations']='Public cumulative stars, recent discussion and regional search spikes are proxies; no measured global search volume, installed users, or popularity guarantee. Missing feeds are unknown, not zero demand.'
    state.save()
    return result


def rank_signals(anchor,evidence,s):
    from .collect import date_parse
    at=now(); cut=at-timedelta(days=s.discovery_lookback_days)
    published=date_parse(anchor.published)
    activity=date_parse(anchor.signal_details.get('activity_at'))
    updated=date_parse(anchor.updated) if anchor.signal_type!='github_repository_stars' else None
    dates=[d for d in (published,activity,updated) if d and d<=at+timedelta(days=1)]
    freshness=20 if any(d>=cut for d in dates) else 12 if anchor.evergreen else 7
    detail=anchor.signal_details; signal=0
    if anchor.signal_type=='github_repository_stars' and detail.get('fresh_observation'):
        # Logarithmic cumulative adoption proxy is deliberately weaker than
        # observed growth. It is not proof of current popularity.
        signal=min(7,round(math.log10(max(1,anchor.signal))*1.4))
        growth=detail.get('star_change',0)
        if isinstance(growth,int) and growth>0: signal+=min(6,round(math.log2(growth+1)))
    if anchor.signal_type=='hacker_news_points' and published and published>=cut and detail.get('fresh_observation'):
        signal=min(12,round(math.log2(1+max(0,anchor.signal))+math.log2(1+max(0,detail.get('comments',0)))))
    regional=any(e.signal_details.get('regional_search_matches') for e in evidence)
    corroboration=min(3,max(0,len({e.publisher or e.source_id for e in evidence})-1))
    return freshness,min(15,max(3,signal+corroboration+(4 if regional else 0)))


# Ranking labels describe observed signals, not guaranteed search demand. A
# recently collected cumulative star count alone cannot prove a hot trend.
SIGNAL_BANDS={'unconfirmed':0,'established':1,'recent_activity':2,'current_attention':3}


def current_signal_band(anchor,s):
    from .collect import date_parse
    detail=anchor.signal_details
    if detail.get('fresh_observation') is not True:
        return 'unconfirmed','No observation in the current scan'
    at=now(); cut=at-timedelta(days=s.discovery_lookback_days)
    def recent(value):
        d=date_parse(value)
        return bool(d and cut<=d<=at+timedelta(days=1))
    if detail.get('regional_search_matches'):
        return 'current_attention','Matched a current regional search spike'
    if anchor.signal_type=='hacker_news_points' and recent(anchor.published):
        if anchor.signal>=10 or detail.get('comments',0)>=3:
            return 'current_attention','Recent discussion with observed engagement'
    if anchor.signal_type=='github_repository_stars':
        growth=detail.get('star_change'); hours=detail.get('observation_hours')
        if isinstance(growth,int) and growth>=5 and isinstance(hours,(int,float)) and .5<=hours<=168:
            return 'current_attention','Observed repository star growth during a recent comparison window'
        if recent(detail.get('activity_at')) or recent(anchor.published):
            return 'recent_activity','Recently created or pushed repository; not necessarily a release'
        if anchor.signal>=100:
            return 'established','Observed cumulative stars, not current search volume'
    elif recent(anchor.published) or recent(anchor.updated):
        return 'recent_activity','Recent dated source publication or update'
    return 'unconfirmed','Freshly fetched source without a verified recent attention signal'


def editorial_discovery_class(anchor,s):
    """Operational editorial labels, not measured global popularity."""
    from .collect import date_parse
    d=anchor.signal_details; band,reason=current_signal_band(anchor,s)
    if band=='current_attention':
        if d.get('regional_search_matches'): return 'hot_trend','Observed matching regional search spike (not global search volume)'
        if anchor.signal_type=='hacker_news_points' and (anchor.signal>=30 or d.get('comments',0)>=10): return 'hot_trend','Observed substantial recent HN engagement'
        growth=d.get('star_change'); hours=d.get('observation_hours')
        if anchor.signal_type=='github_repository_stars' and isinstance(growth,int) and isinstance(hours,(int,float)) and .5<=hours<=168 and growth>=20 and growth/hours>=2 and (growth>=100 or growth/max(1,anchor.signal)>=.0005):
            return 'hot_trend','Observed meaningful star growth in a recent comparison window; no usage claim'
        return 'current_interest','Current attention proxy, below the conservative hot-trend threshold'
    if band=='recent_activity':
        published=date_parse(anchor.published)
        if published and now()-timedelta(days=s.discovery_lookback_days)<=published<=now()+timedelta(days=1): return 'new_discovery','Recently dated project or article; popularity not established'
        return 'recent_activity',reason
    if band=='established': return 'useful_tool','Established tool; accumulated stars do not establish current interest'
    if anchor.evergreen: return 'evergreen','Useful reference without verified current trend evidence'
    return 'unconfirmed','No verified recent attention signal'
