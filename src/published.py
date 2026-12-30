"""Blogger publication index: public feed, bounded crawl, no Gemini requests.

Content is untrusted comparison data, never research evidence or instructions.
Only strong lexical matches are hard blocks; ambiguity is reported separately.
"""
from dataclasses import dataclass, asdict
from urllib.parse import urlsplit, urlunsplit, urljoin, urlencode, unquote
import json
import re
import time
import unicodedata
from bs4 import BeautifulSoup
from defusedxml import ElementTree as ET
from defusedxml.common import DefusedXmlException
from .network import canonical_url, FetchError
from .collect import local, first, date_iso, date_parse
from .storage import atomic_json, stamp, digest, now
from datetime import timedelta

POST_PATH = re.compile(r'^/\d{4}/\d{2}/[^/]+\.html$')
INDEX_VERSION = 1
PAGE_SIZE = 20
# Deliberately limited bilingual normalization; not an embedding model.
PHRASES = {
    'tro chuyen bang giong noi':'voice chat', 'hoi thoai bang giong noi':'voice chat',
    'tro chuyen giong noi':'voice chat', 'hoi thoai giong noi':'voice chat',
    'chat giong noi':'voice chat', 'dam thoai giong noi':'voice chat',
    'ky thuat prompt':'prompt engineering', 'ky nghe prompt':'prompt engineering',
    'ky thuat cau lenh':'prompt engineering', 'chuoi prompt':'prompt chaining',
    'tao video ngan':'short video', 'video ngan':'short video',
    'tu dong hoa':'automation', 'tu dong':'automatic', 'tac nhan':'agent',
    'cai dat':'install', 'trien khai':'deploy', 'tu luu tru':'self host',
    'tu host':'self host', 'self-host':'self host', 'cau hinh':'configure',
    'so sanh':'comparison', 'khac phuc su co':'troubleshooting', 'sua loi':'troubleshooting',
    'huong dan':'tutorial', 'cach su dung':'tutorial', 'cach dung':'tutorial',
    'gioi thieu':'introduction', 'tong quan':'introduction', 'cap nhat':'update',
    'tinh nang moi':'new feature', 'mien phi':'free', 'quy trinh':'workflow',
    'tips and tricks':'tips', 'thu thuat':'tips', 'meo hay':'tips',
    'best practices':'bestpractice', 'thuc hanh tot nhat':'bestpractice',
    'giai thich':'explained', 'tim hieu':'explained', 'ma nguon mo':'open source',
}
STOP = set('a an the and with for of to in is on by from or as at how what why this that your you use using guide tutorial introduction explained overview complete ultimate new feature ai tool tools product official changelog github blog source open version viet nam ah i ahi cua va voi cho ve trong tu den tren bang la mot cac nhung khi de nhu tai co duoc nao cach huong dan chi tiet hieu qua tot nhat nguoi dung moi nhat hien nay'.split())
# "agent" and "prompt" are retained, but broad vocabulary alone cannot block.
GENERIC = set('ai agent agents prompt prompts engineering workflow workflows automation automatic model models chat code coding assistant software tool tools free platform research'.split())
INTENTS = {
    'compare': {'comparison','compare','versus','vs','alternative','alternatives'},
    'troubleshoot': {'troubleshooting','debug','fix'},
    'update': {'update','release','changelog'},
    'install': {'install','installation','configure','configuration','deploy','setup','host'},
    'tips': {'tips','bestpractice'},
}


def fold(text):
    text = unicodedata.normalize('NFKD', str(text or '').casefold().replace('đ','d'))
    return ''.join(c for c in text if not unicodedata.combining(c))


def normalized(text):
    text = ' '.join(re.findall(r'[a-z0-9]+', fold(text)))
    for a,b in sorted(PHRASES.items(), key=lambda x:-len(x[0])):
        text = re.sub(r'\b'+re.escape(a)+r'\b', b, text)
    return ' '.join(text.split())


def terms(text):
    singular={'agents':'agent','prompts':'prompt','workflows':'workflow','models':'model','videos':'video','installation':'install','configuration':'configure','deploying':'deploy'}
    return {singular.get(w,w) for w in normalized(text).split() if w not in STOP and len(w)>=2}


def intent(text):
    w=set(normalized(text).split()); return {i for i,v in INTENTS.items() if w&v}


def versions(text):
    # Different explicit numbered releases must not be blocked merely because
    # their product name and feature are shared.
    return {v.removeprefix('v') for v in re.findall(r'(?<!\w)v?\d+(?:\.\d+){1,3}(?!\w)',fold(text))}


def site_host(url):
    return (urlsplit(canonical_url(url)).hostname or '').removeprefix('www.')


def same_site(url,website):
    try: return site_host(url)==site_host(website)
    except FetchError: return False


def post_url(raw,website):
    try:
        u=urlsplit(canonical_url(urljoin(website.rstrip('/')+'/',raw)))
        if not same_site(u.geturl(),website) or not POST_PATH.fullmatch(u.path): return ''
        # m=1, tracking and fragments do not create another published post.
        return urlunsplit(('https',site_host(website),u.path,'',''))
    except (FetchError,ValueError): return ''


def source_url(raw):
    try:
        u=urlsplit(canonical_url(raw)); path=unquote(u.path).rstrip('/') or '/'
        if u.hostname=='github.com': path=path.casefold().removesuffix('.git')
        return urlunsplit(('https',u.netloc,path,u.query,''))
    except (FetchError,ValueError): return ''


def text_from_html(value):
    soup=BeautifulSoup(value or '', 'html.parser')
    for tag in soup.select('script,style,noscript,iframe,svg,form,nav,footer,button,[hidden],.related-posts,.post-share,.post-footer'):
        tag.decompose()
    for tag in soup.select('pre'): tag.decompose()
    headings=[' '.join(h.get_text(' ',strip=True).split())[:200] for h in soup.select('h1,h2,h3,h4')][:30]
    links=list(dict.fromkeys(u for a in soup.select('a[href]') if (u:=source_url(a.get('href',''))) and not a.find('img') and 'blogger.googleusercontent.com' not in u))[:80]
    return ' '.join(soup.get_text(' ',strip=True).split())[:30000],headings,links


def code_samples(value):
    soup=BeautifulSoup(value or '', 'html.parser')
    for node in soup.select('script,style,noscript,iframe,svg,form,nav,footer,[hidden]'): node.decompose()
    result=[]
    for node in soup.select('pre')[:30]:
        text=node.get_text('',strip=False).strip()[:5000]
        if text: result.append(text)
    return result


@dataclass
class Post:
    url:str
    title:str
    text:str=''
    headings:list=None
    links:list=None
    labels:list=None
    published:str|None=None
    updated:str|None=None
    content_kind:str='summary'
    feed_signature:str=''
    body_fetched_at:str|None=None
    code_samples:list=None
    def __post_init__(self):
        self.headings=self.headings or []; self.links=list(dict.fromkeys(u for link in (self.links or []) if (u:=source_url(link)))); self.labels=self.labels or []; self.code_samples=self.code_samples or []
    @property
    def slug(self): return unquote(urlsplit(self.url).path.rsplit('/',1)[-1].removesuffix('.html'))


def parse_feed(body,website):
    root=ET.fromstring(body)
    if local(root.tag) not in ('rss','feed','RDF'): raise ValueError('Not RSS/Atom')
    rows=[]; invalid=0; nodes=[x for x in root.iter() if local(x.tag) in ('item','entry')]
    for item in nodes:
        raw=first(item,'link')
        for child in item:
            if local(child.tag)=='link' and child.get('href') and child.get('rel','alternate')=='alternate': raw=child.get('href'); break
        url=post_url(raw,website) if raw else ''
        title=' '.join(BeautifulSoup(first(item,'title'),'html.parser').get_text(' ',strip=True).split())[:300]
        if not url or not title: invalid+=1; continue
        value=''; kind='summary'
        for child in item:
            if local(child.tag) in ('encoded','content') and not child.get('src') and (child.text or len(child)):
                value=(child.text or '')+''.join(ET.tostring(x,encoding='unicode') for x in child); kind='feed_content'; break
        if not value:
            value=first(item,'description','summary')
            # RSS may carry the entire post in description, not content:encoded.
            # Long descriptions are useful but are not guaranteed full bodies.
            if len(text_from_html(value)[0].split())>=150: kind='feed_description'
        text,headings,links=text_from_html(value)
        labels=[(x.get('term') or x.text or '').strip()[:100] for x in item if local(x.tag)=='category'][:30]
        published=date_iso(first(item,'published','pubDate')); updated=date_iso(first(item,'updated','modified'))
        rows.append(Post(url,title,text,headings,links,labels,published,updated,kind,digest([title,value,published,updated]),code_samples=code_samples(value)))
    container=next((x for x in root if local(x.tag)=='channel'),root)
    total=first(container,'totalResults')
    next_url=next((x.get('href','') for x in container if local(x.tag)=='link' and x.get('rel')=='next'),'')
    return rows,len(nodes),invalid,int(total) if total.isdigit() else None,next_url


def load_index(root,website):
    try:
        path=root/'state'/'published-posts.json'
        if path.stat().st_size>75_000_000: return {},None
        data=json.loads(path.read_text(encoding='utf-8'))
        if data.get('version')!=INDEX_VERSION or data.get('site')!=site_host(website): return {},None
        rows={}
        for x in data['posts']:
            if not isinstance(x,dict): continue
            p=Post(**x)
            if post_url(p.url,website)==p.url and isinstance(p.title,str) and isinstance(p.text,str) and all(isinstance(a,list) and all(isinstance(v,str) for v in a) for a in (p.headings,p.links,p.labels)): rows[p.url]=p
        return rows,data.get('last_complete_sync')
    except (OSError,ValueError,TypeError,KeyError,AttributeError): return {},None


def sync(root,s,fetcher,report):
    website=s.target_website; old,last_complete=load_index(root,website)
    info={'enabled':s.published_dedup_enabled,'status':'disabled','posts_indexed':0,'pages':0,'feed_posts':0,'full_text_posts':0,'summary_posts':0,'sitemap_only_posts':0,'fallback_posts':0,'errors':[],'last_complete_sync':last_complete}
    report['published_feed']=info
    report.setdefault('warnings',[])
    if not s.published_dedup_enabled: return []
    started=time.monotonic(); expired=lambda:time.monotonic()-started>=s.published_sync_seconds
    current={}; complete=False; feed_type=None
    for kind in ('rss','atom'):
        if current or complete or expired(): break
        start_index=1
        for page in range(s.published_feed_max_pages):
            if expired(): info['errors'].append('Feed sync time window reached'); break
            query={'max-results':PAGE_SIZE,'start-index':start_index,'redirect':'false'}
            if kind=='rss': query['alt']='rss'
            url=website.rstrip('/')+'/feeds/posts/default?'+urlencode(query)
            try:
                actual,body,_=fetcher.get(url)
                if not same_site(actual,website): raise FetchError('Feed redirected outside target site')
                rows,n,invalid,total,next_url=parse_feed(body,website)
                info['pages']+=1; feed_type=kind
                if invalid: info['errors'].append(f'{kind}: {invalid} entries lacked a valid same-site post URL or title')
                before=len(current)
                for p in rows: current[p.url]=p
                if n and len(current)==before: info['errors'].append(f'{kind}: repeated pagination page'); break
                if invalid: break
                start_index+=n
                # RSS descriptions can be truncated; never interpret a disabled
                # or malformed feed as proof that no published posts exist.
                if (total is not None and len(current)>=total) or (not next_url and n<PAGE_SIZE and total is None):
                    complete=True; break
                if not n:
                    if total is not None and len(current)<total: info['errors'].append(f'{kind}: incomplete feed total')
                    else: complete=True
                    break
            except (FetchError,ValueError,OSError,AttributeError,TypeError,ET.ParseError,DefusedXmlException) as exc:
                info['errors'].append(f'{kind}: {type(exc).__name__}: {str(exc)[:120] if isinstance(exc,FetchError) else "feed unavailable or invalid"}'); break
        else: info['errors'].append(f'{kind}: pagination limit reached')
    info['feed_type']=feed_type; info['feed_posts']=len(current)
    # Sitemap is a fallback and cross-check, not proof of full content coverage.
    rows=current if complete else {**old,**current}
    from .collect import sitemap_links
    if not expired():
        for raw in sitemap_links(fetcher,website):
            url=post_url(raw,website)
            if not url or url in rows: continue
            if url in old: rows[url]=old[url]
            else: rows[url]=Post(url,unquote(urlsplit(url).path.rsplit('/',1)[-1].removesuffix('.html')).replace('-',' '),content_kind='sitemap_only')
            complete=False
    # Fetch only the actual post body when feed content is missing or short.
    # Prefer fresh feed rows, then sitemap-only entries; never use page chrome.
    hydrated=0
    for url,p in sorted(rows.items(),key=lambda item:item[0] not in current):
        prev=old.get(url)
        fetched=date_parse(prev.body_fetched_at) if prev else None
        unchanged=bool(prev and p.feed_signature and p.feed_signature==prev.feed_signature and fetched and fetched>now()-timedelta(days=7))
        if p.content_kind not in ('feed_content','page_content') and prev and prev.content_kind=='page_content' and unchanged:
            p.text,p.headings,p.links,p.content_kind,p.body_fetched_at,p.code_samples=prev.text,prev.headings,prev.links,prev.content_kind,prev.body_fetched_at,prev.code_samples
        needs=p.content_kind in ('summary','sitemap_only','feed_description') or len(p.text.split())<150
        if not needs or hydrated>=s.published_page_fetch_limit or expired(): continue
        hydrated+=1
        try:
            actual,body,_=fetcher.get(url)
            if post_url(actual,website)!=url: raise FetchError('Post redirected elsewhere')
            soup=BeautifulSoup(body,'html.parser')
            node=soup.select_one('[itemprop="articleBody"], .post-body, .entry-content, article .article-content')
            if node is None: continue
            text,heads,links=text_from_html(str(node))
            if text and (len(text)>len(p.text) or (p.content_kind=='feed_description' and len(text)>=len(p.text)*.85)):
                p.text,p.headings,p.links,p.content_kind,p.body_fetched_at=text,heads,links,'page_content',stamp()
                p.code_samples=code_samples(str(node))
                title=soup.select_one('h1.post-title, h1.entry-title, [itemprop="headline"], article h1, h1')
                if title is not None and title.get_text(strip=True): p.title=' '.join(title.get_text(' ',strip=True).split())[:300]
        except (FetchError,ValueError,OSError,AttributeError,TypeError): info['errors'].append('Post body unavailable: '+url)
    if len(rows)>2000:
        rows=dict(sorted(rows.items(),key=lambda x:x[1].published or x[0],reverse=True)[:2000]); complete=False
        info['errors'].append('Published index safety limit reached (2000 records)')
    if complete: last_complete=stamp()
    info.update(status='synced' if complete else 'partial' if current else 'cached' if old and rows else 'sitemap_fallback' if rows else 'unavailable',posts_indexed=len(rows),full_text_posts=sum(p.content_kind in ('feed_content','page_content') for p in rows.values()),feed_description_posts=sum(p.content_kind=='feed_description' for p in rows.values()),body_text_posts=sum(p.content_kind in ('feed_content','feed_description','page_content') for p in rows.values()),summary_posts=sum(p.content_kind=='summary' for p in rows.values()),sitemap_only_posts=sum(p.content_kind=='sitemap_only' for p in rows.values()),fallback_posts=len(set(rows)-set(current)),last_complete_sync=last_complete)
    info['coverage_note']='Index coverage is limited to fetched public feed pages, available post bodies and sitemap URLs; a successful feed sync does not prove every older post or full body was accessible.'
    if not complete: report['warnings'].append('Published-post index incomplete; using available feed/cache/sitemap coverage only')
    if any(p.content_kind in ('summary','sitemap_only','feed_description') for p in rows.values()): report['warnings'].append('Some published posts have RSS-description, summary or permalink coverage; full-body comparison is not established')
    if rows or complete:
        atomic_json(root/'state'/'published-posts.json',{'version':INDEX_VERSION,'site':site_host(website),'last_sync':stamp(),'last_complete_sync':last_complete,'posts':[asdict(p) for p in rows.values()]})
    return list(rows.values())


def title_match(a,b):
    a0,b0=normalized(a),normalized(b)
    if not a0 or not b0: return 0.0,False
    x,y=terms(a),terms(b); shared=x&y
    if not shared: return 0.0,False
    # Different explicit releases or different explicit tasks are related, not duplicates.
    va,vb=versions(a),versions(b); ia,ib=intent(a),intent(b)
    conflict=bool(va and vb and va.isdisjoint(vb) or ia and ib and ia.isdisjoint(ib))
    score=len(shared)/max(1,len(x|y)); containment=len(shared)/max(1,min(len(x),len(y)))
    specific=bool(shared-GENERIC)
    exact=a0==b0 and len(x)>=2
    strong=not conflict and (exact or specific and ( len(shared)>=3 and containment>=.85 and score>=.60 or len(shared)==2 and x==y and len(x-GENERIC)>=1))
    return round(max(score,containment*.75),3),strong


def grams(text,n=5):
    w=re.findall(r'[a-z0-9]+',fold(text)); return {tuple(w[i:i+n]) for i in range(max(0,len(w)-n+1))}


def article_text(a):
    from .editorial import plain,_prose_without_code
    return ' '.join(plain(_prose_without_code(x)) for x in [a.introduction,*[sec.markdown for sec in a.sections],a.conclusion,*a.limitations])


def match(t,posts,anchor_url='',article=None):
    """Return strongest match and conservative decision; no product-only ban."""
    fields=[t.title,t.event,t.feature] if article is None else [article.title,article.seo_title,article.slug]
    anchor=source_url(anchor_url); best=None
    body=grams(article_text(article)) if article is not None else set()
    for p in posts:
        tests=[title_match(f,k) for f in fields for k in (p.title,p.slug) if f and k]
        title_score=max((x[0] for x in tests),default=0); title_strong=any(x[1] for x in tests)
        same_slug=bool(article is not None and article.slug and article.slug.casefold()==p.slug.casefold())
        shared_source=bool(anchor and anchor in p.links)
        # Permalinks lose punctuation (e.g. version 2.3 -> 2-3). Do not let a
        # slug-only lexical match override an explicit version/intent conflict.
        v1,v2=versions(fields[0]),versions(p.title); i1,i2=intent(fields[0]),intent(p.title)
        if (v1 and v2 and v1.isdisjoint(v2)) or (i1 and i2 and i1.isdisjoint(i2)): title_strong=False
        overlap=0.0; matched=0
        if body and p.text:
            old=grams(p.text); matched=len(body&old); overlap=matched/max(1,min(len(body),len(old)))
        strong_body=matched>=60 and overlap>=.45 and matched/max(1,len(body))>=.25
        # Exact source link is supporting evidence, not proof of same subject.
        # A translated title can still be recognized via normalized feature terms.
        # For a repository-wide tutorial, a specific repo name plus its exact
        # primary URL and an existing installation guide is a strong match.
        # Never apply this shortcut to releases, comparisons or other features.
        u=urlsplit(anchor); repo_parts=u.path.strip('/').split('/')
        repo_name=repo_parts[-1] if u.hostname=='github.com' and len(repo_parts)==2 else ''
        old_title=terms(p.title+' '+p.slug)
        candidate_intent=intent(t.title+' '+t.event)
        old_intent=intent(p.title)
        repo_title=bool(repo_name and (t.title.casefold().startswith('github - '+u.path.strip('/').casefold()) or t.title.casefold().strip()==u.path.strip('/').casefold()))
        repo_match=bool(article is None and repo_title and shared_source and len(repo_name)>=4 and bool(terms(repo_name)) and terms(repo_name)<=old_title and
                        t.search_intent.casefold()=='tutorial' and 'install' in old_intent and
                        not (candidate_intent-{'install'}) and not (old_intent-{'install'}) and not versions(t.title+' '+p.title))
        same_topic=title_strong or same_slug or strong_body or repo_match
        reason='same_permalink_slug' if same_slug else 'substantial_body_overlap' if strong_body else 'same_normalized_topic' if title_strong else 'repository_tutorial_already_covered' if repo_match else 'related_topic' if title_score>=.55 or shared_source else ''
        if not reason: continue
        row={'decision':'duplicate' if same_topic else 'related','reason':reason,'url':p.url,'published_title':p.title,'title_similarity':title_score,'body_overlap':round(overlap,3),'matched_5grams':matched,'same_source_link':shared_source,'content_kind':p.content_kind}
        weight=(same_topic,max(title_score,overlap),shared_source)
        if best is None or weight>best[0]: best=(weight,row)
    return best[1] if best else None


def check(t,posts,report,stage,anchor_url='',article=None):
    from .intelligence import topic_key
    result=match(t,posts,anchor_url,article)
    report['published_candidates_checked']=report.get('published_candidates_checked',0)+1
    if result:
        report.setdefault('published_duplicate_checks',[]).append({'topic_id':topic_key(t),'topic':t.title,'stage':stage,**result})
        return result if result['decision']=='duplicate' else None
    return None

# Entity-aware related-post discovery. This is a candidate generator for the
# semantic novelty review, not an embedding similarity score or plagiarism proof.
def named_phrases(title):
    pattern=r'(?<![\w])(?:[A-Z][A-Za-z0-9.-]*)(?:[ \t]+(?:[A-Z][A-Za-z0-9.-]*|\d+(?:\.\d+)*)){1,3}\b'
    generic=GENERIC|STOP|{'google','microsoft','openai','github','api','2026','2027','ai','seo','core','update','chat','app','new','pro','max','cli','studio','html','css'}
    result=[]
    for m in re.finditer(pattern,title):
        seq=normalized(m.group()).split()
        # Keep contiguous subnames from longer titles, not only the longest span.
        for n in range(2,min(4,len(seq))+1):
            for i in range(len(seq)-n+1):
                part=seq[i:i+n]
                if any(x not in generic and not x.isdigit() for x in part) and not all(x.isdigit() for x in part):
                    result.append(' '.join(part))
    return sorted(set(result),key=lambda x:(-len(x.split()),x))


def related_sections(article,posts):
    blocks=[('metadata',article.title+' '+article.seo_title),('intro',article.introduction),*((f'section_{i}',s.heading+' '+s.markdown) for i,s in enumerate(article.sections,1)),('conclusion',article.conclusion)]
    rows=[]
    for post in posts:
        phrases=named_phrases(post.title)
        matches={}; entities=set()
        for key,body in blocks:
            text=' '+normalized(body)+' '
            hit=[p for p in phrases if ' '+p+' ' in text]
            if hit: matches[key]=hit; entities.update(hit)
        if not matches: continue
        # Show a bounded, representative old article excerpt and all headings.
        # Full old prose remains in the local index; this is not research evidence.
        rows.append({'related_id':digest(post.url)[:16],'url':post.url,'title':post.title,'entities':sorted(entities),'blocks':list(matches),'headings':post.headings[:15],'excerpt':post.text[:1500],'content_kind':post.content_kind})
    return sorted(rows,key=lambda r:(-len(r['blocks']),-len(r['entities']),r['url']))[:6]


def research_related(t,evidence,posts):
    # Use actual current source text to identify existing subtopics before writing.
    class Candidate:
        title=t.title; seo_title=t.event; introduction=' '.join(e.text[:10000] for e in evidence); conclusion=''; sections=[]
    return related_sections(Candidate(),posts)


def related_review_errors(review,rows):
    from collections import Counter
    expected={r['related_id'] for r in rows}; checks=getattr(review,'related_checks',[])
    counts=Counter(x.related_id for x in checks); out=[]
    for key in expected:
        if counts[key]!=1: out.append('Related-post novelty assessment missing or duplicate: '+key)
    for x in checks:
        if x.related_id not in expected or x.verdict!='distinct' or len(x.contribution.split())<8:
            out.append('Related-post novelty requires revision: '+x.related_id)
    return out
