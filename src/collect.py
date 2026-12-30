from datetime import datetime,timezone,timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin,urlsplit,urlencode
from dataclasses import dataclass,asdict,field
import json,re
from bs4 import BeautifulSoup
from defusedxml import ElementTree as ET
from .network import canonical_url,FetchError
from .storage import now,digest
from .config import fresh_only

def date_parse(value):
    if not value: return None
    try: d=datetime.fromisoformat(str(value).replace('Z','+00:00'))
    except ValueError:
        try: d=parsedate_to_datetime(str(value))
        except (ValueError,TypeError,OverflowError): return None
    if d.tzinfo is None: d=d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)
def date_iso(v):
    d=date_parse(v); return d.isoformat() if d else None

def clean(text): return ' '.join(BeautifulSoup(str(text or ''),'html.parser').get_text(' ',strip=True).split())

def local(tag): return tag.split('}')[-1]
def first(node,*names):
    for name in names:
        for child in node:
            if local(child.tag)==name: return ''.join(child.itertext()).strip()
    return ''

def feed_items(body):
    root=ET.fromstring(body)
    if local(root.tag) not in {'rss','feed','RDF'}: raise ValueError('Not RSS or Atom')
    result=[]
    for item in root.iter():
        if local(item.tag) not in {'item','entry'}: continue
        link=first(item,'link')
        for child in item:
            if local(child.tag)=='link' and child.attrib.get('rel','alternate')=='alternate' and child.attrib.get('href'): link=child.attrib['href']; break
        result.append(dict(title=clean(first(item,'title')),url=link,published=date_iso(first(item,'published','pubDate','date','created')),updated=date_iso(first(item,'updated','modified')),summary=clean(first(item,'summary','description','content','encoded'))[:800],author=clean(first(item,'author','creator'))[:150]))
    return result

def extract_page(body,limit):
    soup=BeautifulSoup(body,'html.parser')
    def meta(*keys):
        for k in keys:
            tag=soup.find('meta',attrs={'property':k}) or soup.find('meta',attrs={'name':k}) or soup.find('meta',attrs={'itemprop':k})
            if tag and tag.get('content'): return tag['content']
        return ''
    published=meta('article:published_time','datePublished','pubdate','date'); updated=meta('article:modified_time','dateModified'); author=meta('author')
    title=meta('og:title') or (soup.title.get_text(' ',strip=True) if soup.title else '')
    for script in soup.find_all('script',type='application/ld+json'):
        try:
            obj=json.loads(script.string or '')
            rows=obj if isinstance(obj,list) else obj.get('@graph',[obj])
            for row in rows:
                if not isinstance(row,dict): continue
                published=published or row.get('datePublished',''); updated=updated or row.get('dateModified','')
        except (ValueError,AttributeError,TypeError): pass
    for node in soup.select('script,style,nav,header,footer,aside,form,noscript,iframe,svg,[role=navigation]'): node.decompose()
    main=soup.find('article') or soup.find('main') or soup.find(attrs={'role':'main'}) or soup.body or soup
    # Preserve paragraph / list / code boundaries, avoiding repeated parent/child blocks.
    blocks=[]
    for node in main.select('h1,h2,h3,h4,p,li,pre,blockquote,table'):
        if node.find_parent(['pre','blockquote','table','li']): continue
        value=node.get_text(' ',strip=True) if node.name!='pre' else node.get_text('',strip=False).strip()
        value=' '.join(value.split()) if node.name!='pre' else value
        if value and value not in blocks: blocks.append(value)
    text='\n\n'.join(blocks) if blocks else ' '.join(main.get_text(' ',strip=True).split())
    text=re.sub(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', '[redacted-email]', text)
    text=re.sub(r'\b(?:AIza[0-9A-Za-z_-]{30,}|gh[pousr]_[0-9A-Za-z_]{20,}|github_pat_[0-9A-Za-z_]{20,})\b', '[redacted-token]', text)[:limit]
    return dict(title=clean(title)[:250],text=text,published=date_iso(published),updated=date_iso(updated),author=clean(author)[:150])

@dataclass
class Evidence:
    id:str; url:str; title:str; source:str; source_id:str; category:str; official:bool; reliability:int; published:str|None; updated:str|None; accessed:str; author:str; text:str; signal:int=0; publisher:str=""; signal_type:str=""; evergreen:bool=False; signal_url:str=""; signal_details:dict=field(default_factory=dict); technical_links:list[str]=field(default_factory=list)
    def public(self): return {k:v for k,v in asdict(self).items() if k!='text' and (k not in ('signal_details','technical_links') or v)}
    def ai(self,limit=7000): return {**{k:v for k,v in self.public().items() if k not in ('accessed','author')},'text':self.text[:limit]}

def items_for(source,fetcher,s):
    url=source.url
    if source.type=='page':
        # Probe static docs now, so source-success means the URL was reachable.
        final,_,_=fetcher.get(url)
        return [dict(title=source.name,url=final,published=None,summary='')]
    if source.type=='github':
        cutoff=(now()-timedelta(days=s.discovery_lookback_days)).date().isoformat()
        url+='?'+urlencode({'q':source.query.replace('{cutoff}',cutoff) if source.query else f'topic:artificial-intelligence created:>={cutoff} stars:>10','sort':'stars','order':'desc','per_page':s.max_source_items})
    if source.type=='hn': url+='?'+urlencode({'query':source.query or 'AI','tags':'story','hitsPerPage':s.max_source_items,'numericFilters':'created_at_i>'+str(int((now()-timedelta(days=s.discovery_lookback_days)).timestamp()))})
    final,body,_=fetcher.get(url)
    if source.type=='feed': rows=feed_items(body)
    elif source.type=='github':
        rows=[dict(title=r['full_name'],url=r['html_url'],published=date_iso(r.get('created_at')),updated=date_iso(r.get('updated_at')),activity_at=date_iso(r.get('pushed_at')),summary=r.get('description') or '',signal=r.get('stargazers_count',0),signal_type='github_repository_stars',signal_url=r['html_url'],publisher=r['full_name'].split('/')[0]) for r in json.loads(body)['items']]
    elif source.type=='hn':
        rows=[dict(title=r.get('title') or '',url=r.get('url') or '',published=date_iso(r.get('created_at')),summary='',signal=r.get('points') or 0,comments=int(r.get('num_comments') or 0),signal_type='hacker_news_points',signal_url='https://news.ycombinator.com/item?id='+str(r['objectID']) if str(r.get('objectID','')).isdigit() else '') for r in json.loads(body)['hits']]
    else:
        soup=BeautifulSoup(body,'html.parser'); rows=[]; seen=set()
        for a in soup.select('a[href]'):
            link=urljoin(final,a['href']); u=urlsplit(link)
            if u.hostname!=urlsplit(final).hostname or not re.search(source.link_pattern,u.path) or link in seen: continue
            title=clean(a.get_text(' ',strip=True))[:250]
            if len(title)<10: continue
            seen.add(link); rows.append(dict(title=title,url=link,published=None,summary=''))
    return rows[:s.max_source_items]

def publisher_for(source,url,row):
    u=urlsplit(url); host=(u.hostname or '').removeprefix('www.')
    if host=='github.com': return 'github:'+u.path.strip('/').split('/')[0].lower()
    if host in ('github.blog','blog.github.com'): return 'github'
    for suffix,org in [('openai.com','openai'),('google.com','google'),('google.dev','google'),('deepmind.google','google'),('claude.com','anthropic'),('anthropic.com','anthropic'),('microsoft.com','microsoft'),('aistudio.google.com','google')]:
        if host==suffix or host.endswith('.'+suffix): return org
    origin=(urlsplit(source.url).hostname or '').removeprefix('www.')
    return source.publisher if source.publisher and (host==origin or host.endswith('.'+origin)) else '.'.join(host.split('.')[-2:])

def is_official(source,url):
    if not source.official: return False
    if urlsplit(source.url).hostname=='github.com':
        return urlsplit(url).hostname=='github.com' and urlsplit(url).path.split('/')[1:3]==urlsplit(source.url).path.split('/')[1:3]
    host=(urlsplit(url).hostname or '').removeprefix('www.')
    origin=(urlsplit(source.url).hostname or '').removeprefix('www.')
    # Recognize the exact official blog alias, not arbitrary github.com subdomains.
    if origin in ('github.blog','blog.github.com') and host in ('github.blog','blog.github.com'): return True
    return host==origin or (bool(source.publisher) and publisher_for(source,url,{})==source.publisher and publisher_for(source,source.url,{})==source.publisher)

def collect(s,sources,fetcher,state,report,category='',target='',topic='',force=False):
    clean_run=fresh_only(s)
    force=force or clean_run
    pending_rows=[] if clean_run else state.data['pending']
    candidates=[]; cutoff=now()-timedelta(days=s.discovery_lookback_days); pending_urls={u for p in pending_rows for u in p.get('urls',[])}
    for source in sorted(sources,key=lambda x:-x.priority):
        if not source.enabled or (category and source.category!=category and source.category!='general'): continue
        cached=state.data['sources'].get(source.id,{}); last=date_parse(cached.get('at'))
        try:
            report['sources_checked']+=1
            if not force and last and now()-last<timedelta(hours=source.interval_hours) and 'rows' in cached:
                rows=cached['rows']; fresh=False
            else:
                rows=items_for(source,fetcher,s); fresh=True
                # Persist only title/URL/date and public numeric signals, not source text.
                state.data['sources'][source.id]={'at':now().isoformat(),'rows':[{k:v for k,v in r.items() if k!='summary'} for r in rows]}
            report['sources_successful']+=1
            for row in rows:
                try:
                    if not row.get('url'): continue
                    u=canonical_url(urljoin(source.url,row['url']))
                except (FetchError,KeyError): continue
                published=date_parse(row.get('published')); updated=date_parse(row.get('updated')); recent=max([d for d in (published,updated) if d],default=None)
                if recent and recent>now()+timedelta(days=1): continue
                if recent and recent<cutoff and u not in pending_urls and not (target or topic or source.evergreen): continue
                candidates.append((source,{**row,'fresh_observation':fresh},u))
        except Exception as e:
            report['sources_failed']+=1; report['warnings'].append(f'{source.id}: {type(e).__name__}: {str(e)[:120] if isinstance(e,FetchError) else "source parse failed"}')
    # Retry pending evidence even if it has already fallen out of an RSS feed.
    registry={source.id:source for source in sources if source.enabled}
    for pending in pending_rows:
        for ref in pending.get('refs',[]):
            source=registry.get(ref.get('source_id'))
            if not source or (category and source.category!=category and source.category!='general'): continue
            try: u=canonical_url(ref['url'])
            except (FetchError,KeyError): continue
            candidates.append((source,{'title':ref.get('title',''),'published':ref.get('published'),'updated':ref.get('updated'),'signal':ref.get('signal',0),'signal_type':ref.get('signal_type',''),'signal_url':ref.get('signal_url',''),'publisher':ref.get('publisher',''),'fresh_observation':False},u))
    # Round-robin across registries; targeted title matches and pending work first.
    seen=set(); unique=[]; per={}
    for source,row,u in candidates:
        if u in seen: continue
        seen.add(u); rank=per.get(source.id,0); per[source.id]=rank+1
        query=' '.join([target,topic]).lower().strip(); title=row.get('title','').lower(); match=sum(w in title for w in query.split() if len(w)>2)
        unique.append(((-int(u in pending_urls),-match,rank,0 if clean_run else int(u in state.data['processed']),-source.priority),source,row,u))
    evidence=[]
    ordered=sorted(unique,key=lambda x:x[0])
    if getattr(s,'fresh_discovery',False) and not clean_run:
        # Reserve space for new discovery even if many old topics are pending.
        old=[x for x in ordered if x[3] in pending_urls]; new=[x for x in ordered if x[3] not in pending_urls]
        share=min(len(old),max(1,s.max_fetch_pages//3)) if new else len(old)
        ordered=old[:share]+new+old[share:]
    for _,source,row,u in ordered[:s.max_fetch_pages]:
        try:
            final,body,headers=fetcher.get(u); page=extract_page(body,s.max_source_chars)
            if len(page['text'])<180: continue
            published=page['published'] or row.get('published'); updated=page['updated'] or row.get('updated'); recent=max([d for d in (date_parse(published),date_parse(updated)) if d],default=None)
            if recent and recent>now()+timedelta(days=1): continue
            if recent and recent<cutoff and u not in pending_urls and not (target or topic or source.evergreen): continue
            if any(e.url==final for e in evidence): continue
            evidence.append(Evidence(digest(final)[:16],final,page['title'] or row['title'],source.name,source.id,source.category,is_official(source,final),source.reliability,published,updated,now().isoformat(),page['author'] or row.get('author',''),page['text'],int(row.get('signal') or 0),publisher_for(source,final,row),row.get('signal_type',''),source.evergreen,row.get('signal_url',''),({k:v for k,v in {'fresh_observation':bool(row.get('fresh_observation')),'activity_at':row.get('activity_at'),'comments':row.get('comments',0)}.items() if v is not None} if clean_run or getattr(s,'fresh_discovery',False) else {})))
            if clean_run:
                from .project_docs import linked_docs
                evidence[-1].technical_links=linked_docs(body,final,official=evidence[-1].official)
        except Exception as e: report['warnings'].append(f'{source.id} article fetch skipped: {type(e).__name__}')
    report['evidence_collected']=len(evidence)
    report['evidence_publishers']=len({e.publisher for e in evidence})
    return evidence

def sitemap_links(fetcher,website):
    result=[]; host=urlsplit(website).hostname
    try:
        url,body,_=fetcher.get(website.rstrip('/')+'/sitemap.xml'); root=ET.fromstring(body)
        sub=[x.text for x in root.iter() if local(x.tag)=='loc' and x.text]
        if local(root.tag)=='sitemapindex':
            links=[]
            for item in sub[:3]:
                if urlsplit(canonical_url(item)).hostname!=host: continue
                _,b,_=fetcher.get(item); links += [x.text for x in ET.fromstring(b).iter() if local(x.tag)=='loc' and x.text]
            sub=links
        for link in sub[:1000]:
            try:
                u=canonical_url(link)
                if urlsplit(u).hostname==host and re.search(r'/\d{4}/\d{2}/[^/]+\.html$',u): result.append(u)
            except FetchError: continue
    except Exception: pass
    return list(dict.fromkeys(result))
