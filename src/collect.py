from datetime import datetime,timezone,timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin,urlsplit,urlencode
from dataclasses import dataclass,asdict
import json,re
from bs4 import BeautifulSoup
from defusedxml import ElementTree as ET
from .network import canonical_url,FetchError
from .storage import now,digest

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
    text=' '.join(main.get_text(' ',strip=True).split())
    text=re.sub(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}', '[redacted-email]', text)
    text=re.sub(r'\b(?:AIza[0-9A-Za-z_-]{30,}|gh[pousr]_[0-9A-Za-z_]{20,}|github_pat_[0-9A-Za-z_]{20,})\b', '[redacted-token]', text)[:limit]
    return dict(title=clean(title)[:250],text=text,published=date_iso(published),updated=date_iso(updated),author=clean(author)[:150])

@dataclass
class Evidence:
    id:str; url:str; title:str; source:str; source_id:str; category:str; official:bool; reliability:int; published:str|None; updated:str|None; accessed:str; author:str; text:str; signal:int=0
    def public(self): return {k:v for k,v in asdict(self).items() if k!='text'}
    def ai(self,limit=7000): return {**{k:v for k,v in self.public().items() if k not in ('accessed','author')},'text':self.text[:limit]}

def items_for(source,fetcher,s):
    url=source.url
    if source.type=='github':
        cutoff=(now()-timedelta(days=s.discovery_lookback_days)).date().isoformat()
        url+='?'+urlencode({'q':f'topic:artificial-intelligence created:>={cutoff} stars:>10','sort':'stars','order':'desc','per_page':s.max_source_items})
    if source.type=='hn': url+='?'+urlencode({'query':'AI','tags':'story','hitsPerPage':s.max_source_items})
    final,body,_=fetcher.get(url)
    if source.type=='feed': rows=feed_items(body)
    elif source.type=='github':
        rows=[dict(title=r['full_name'],url=r['html_url'],published=date_iso(r.get('created_at')),updated=date_iso(r.get('updated_at')),summary=r.get('description') or '',signal=r.get('stargazers_count',0)) for r in json.loads(body)['items']]
    elif source.type=='hn':
        rows=[dict(title=r.get('title') or '',url=r.get('url') or '',published=date_iso(r.get('created_at')),summary='',signal=r.get('points') or 0) for r in json.loads(body)['hits']]
    else:
        soup=BeautifulSoup(body,'html.parser'); rows=[]; seen=set()
        for a in soup.select('a[href]'):
            link=urljoin(final,a['href']); u=urlsplit(link)
            if u.hostname!=urlsplit(final).hostname or not re.search(source.link_pattern,u.path) or link in seen: continue
            title=clean(a.get_text(' ',strip=True))[:250]
            if len(title)<10: continue
            seen.add(link); rows.append(dict(title=title,url=link,published=None,summary=''))
    return rows[:s.max_source_items]

def collect(s,sources,fetcher,state,report,category='',target='',topic='',force=False):
    candidates=[]; cutoff=now()-timedelta(days=s.discovery_lookback_days); pending_urls={u for p in state.data['pending'] for u in p.get('urls',[])}
    for source in sorted(sources,key=lambda x:-x.priority):
        if not source.enabled or (category and source.category!=category and source.category!='general'): continue
        cached=state.data['sources'].get(source.id,{}); last=date_parse(cached.get('at'))
        try:
            report['sources_checked']+=1
            if not force and last and now()-last<timedelta(hours=source.interval_hours) and 'rows' in cached:
                rows=cached['rows']
            else:
                rows=items_for(source,fetcher,s)
                # Persist only title/URL/date and public numeric signals, not source text.
                state.data['sources'][source.id]={'at':now().isoformat(),'rows':[{k:v for k,v in r.items() if k!='summary'} for r in rows]}
            report['sources_successful']+=1
            for row in rows:
                try: u=canonical_url(urljoin(source.url,row['url']))
                except (FetchError,KeyError): continue
                published=date_parse(row.get('published')); updated=date_parse(row.get('updated')); recent=max([d for d in (published,updated) if d],default=None)
                if recent and (recent<cutoff or recent>now()+timedelta(days=1)) and u not in pending_urls and not (target or topic): continue
                if u in state.data['processed'] and u not in pending_urls and not (target or topic):
                    previous=date_parse(state.data['processed'][u].get('updated'))
                    if not (updated and previous and updated>previous): continue
                candidates.append((source,row,u))
        except Exception as e:
            report['sources_failed']+=1; report['warnings'].append(f'{source.id}: {type(e).__name__}: {str(e)[:120] if isinstance(e,FetchError) else "source parse failed"}')
    # Retry pending evidence even if it has already fallen out of an RSS feed.
    registry={source.id:source for source in sources if source.enabled}
    for pending in state.data['pending']:
        for ref in pending.get('refs',[]):
            source=registry.get(ref.get('source_id'))
            if not source or (category and source.category!=category and source.category!='general'): continue
            try: u=canonical_url(ref['url'])
            except (FetchError,KeyError): continue
            candidates.append((source,{'title':ref.get('title',''),'published':ref.get('published'),'updated':ref.get('updated'),'signal':ref.get('signal',0)},u))
    # Round-robin across registries; targeted title matches and pending work first.
    seen=set(); unique=[]; per={}
    for source,row,u in candidates:
        if u in seen: continue
        seen.add(u); rank=per.get(source.id,0); per[source.id]=rank+1
        query=' '.join([target,topic]).lower().strip(); title=row.get('title','').lower(); match=sum(w in title for w in query.split() if len(w)>2)
        unique.append(((-int(u in pending_urls),-match,rank,-source.priority),source,row,u))
    evidence=[]
    for _,source,row,u in sorted(unique,key=lambda x:x[0])[:s.max_fetch_pages]:
        try:
            final,body,headers=fetcher.get(u); page=extract_page(body,s.max_source_chars)
            if len(page['text'])<180: continue
            published=page['published'] or row.get('published'); updated=page['updated'] or row.get('updated'); recent=max([d for d in (date_parse(published),date_parse(updated)) if d],default=None)
            if recent and (recent<cutoff or recent>now()+timedelta(days=1)) and u not in pending_urls and not (target or topic): continue
            if any(e.url==final for e in evidence): continue
            evidence.append(Evidence(digest(final)[:16],final,page['title'] or row['title'],source.name,source.id,source.category,source.official and urlsplit(final).hostname.removeprefix('www.')==urlsplit(source.url).hostname.removeprefix('www.'),source.reliability,published,updated,now().isoformat(),page['author'] or row.get('author',''),page['text'],int(row.get('signal') or 0)))
        except Exception as e: report['warnings'].append(f'{source.id} article fetch skipped: {type(e).__name__}')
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
