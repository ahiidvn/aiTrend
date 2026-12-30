"""Follow explicitly linked, bounded same-repository documentation as text only.

No model-supplied URLs, git checkout, source imports or third-party execution.
Supplemental docs remain the same publisher and never create independent votes.
"""
from dataclasses import replace
from urllib.parse import urlsplit,urljoin,unquote,parse_qsl
from bs4 import BeautifulSoup
from .network import canonical_url,FetchError
from .storage import digest,stamp
import re


def same_repo_doc(anchor,url):
    try:
        base=urlsplit(anchor); u=urlsplit(url)
        a=base.path.strip('/').split('/'); p=unquote(u.path).strip('/').split('/')
        if base.hostname!='github.com' or u.hostname!='github.com' or u.scheme!='https' or len(a)!=2 or len(p)<5 or [x.casefold() for x in p[:2]]!=[x.casefold() for x in a] or p[2]!='blob' or u.query or any(x in ('','.','..') or '\\' in x for x in p): return False
        # README/changelog/install/usage/security/architecture and docs files.
        # Read CLI/config source only when explicitly linked and specifically
        # useful for parser constraints. Never execute or fetch binaries.
        name=p[-1].casefold()
        return bool(name.endswith(('.md','.rst','.txt')) or name in ('pyproject.toml','package.json','__main__.py','cli.py','cli.ts','cli.js'))
    except (ValueError,TypeError): return False


def official_doc(anchor,url):
    try:
        a,u=urlsplit(anchor),urlsplit(url)
        host=(a.hostname or '').removeprefix('www.'); dest=(u.hostname or '').removeprefix('www.')
        # Same host or subdomain of a known vendor root; no arbitrary shared TLD.
        roots=('google','google.com','deepmind.google','developers.googleblog.com','github.com','openai.com','anthropic.com','claude.com','cursor.com','microsoft.com')
        root=next((x for x in roots if host==x or host.endswith('.'+x)),None)
        same=dest==host or bool(root and (dest==root or dest.endswith('.'+root)))
        google_family=lambda h: any(h==r or h.endswith('.'+r) for r in ('google','google.com','google.dev','googleblog.com'))
        same=same or (google_family(host) and google_family(dest))
        if dest=='github.com': return False
        if not same or u.scheme!='https' or u.username or u.password or any(k not in ('hl','co') for k,_ in parse_qsl(u.query)) or len(u.path)<5 or any(x in ('..','.') for x in unquote(u.path).split('/')): return False
        return bool(re.search(r'(?:docs?|support|help|/answer/|privacy|permission|developer|pricing|model|gemini|release|announc|update|launch|introduc|safety|access|availability|lyria|nano-banana|api|guide|security|changelog|reference)',dest+u.path,re.I)) and not re.search(r'\.(?:zip|exe|png|jpg|pdf|mp4|tar|gz)$',u.path,re.I)
    except (ValueError,TypeError): return False


def linked_docs(body,url,official=False):
    repo=urlsplit(url).hostname=='github.com' and len(urlsplit(url).path.strip('/').split('/'))==2
    if not repo and not official: return []
    soup=BeautifulSoup(body,'html.parser'); main=soup.select_one('article.markdown-body') or soup.find('article') or soup.find('main') or soup
    found=[]
    for a in main.select('a[href]'):
        try: target=canonical_url(urljoin(url.rstrip('/')+'/' if repo else url,a['href']))
        except (FetchError,ValueError): continue
        if target==url or target in found or not (same_repo_doc(url,target) if repo else official_doc(url,target)): continue
        found.append(target)
    def priority(u):
        name=u.casefold()
        return (0 if any(x in name for x in ('pricing','availability','access','cli','quickstart','install','security','privacy','configuration','reference','architecture','backend','requirement','pyproject','package.json','model','gemini','lyria','nano-banana')) else 1 if 'readme' in name else 2)
    return sorted(found,key=priority)[:12]


def supplement(topic,evidence,fetcher,s,report):
    if not evidence: return evidence
    anchor=evidence[0]; repo=urlsplit(anchor.url).hostname=='github.com' and len(urlsplit(anchor.url).path.strip('/').split('/'))==2
    links=getattr(anchor,'technical_links',[])
    allowed=lambda u:same_repo_doc(anchor.url,u) if repo else anchor.official and official_doc(anchor.url,u)
    # Verified stable documentation entry points; fetch current content every run.
    # These are scoped source seeds, not stored facts or discovered trend topics.
    # Additional vendor pages can be collected through the same verified-link path.
    links=list(links); seeds=[]
    if anchor.official and (urlsplit(anchor.url).hostname or '').endswith(('.google','.google.com')):
        subject=(anchor.title+' '+anchor.text[:18000]).casefold()
        # Do not expand generic multi-product recaps into unrelated Search docs.
        focus=(anchor.title+' '+topic.product+' '+topic.feature+' '+topic.event).casefold()
        if 'ai mode' in subject and ('ai mode' in focus or '/search/' in anchor.url):
            seeds=['https://support.google.com/websearch/answer/16011537?hl=en']
            if any(x in subject for x in ('personal intelligence','calendar','wallet','connected apps','connect your')):
                seeds.insert(0,'https://support.google.com/websearch/answer/16859283?hl=en')
            if 'canvas' in subject: seeds.insert(0,'https://support.google.com/websearch/answer/16562967?hl=en')
            if 'connected apps' in subject: seeds.append('https://support.google.com/websearch/answer/17265703?hl=en')
            links=list(dict.fromkeys(seeds+links))
    if not links: return evidence
    result=list(evidence); checked=0; rows=report.setdefault('project_document_checks',[])
    # Reserve room for explicit high-value feature documentation before generic
    # same-topic articles exhaust the dossier. Only replace redundant publisher
    # material after a real document was fetched, never remove the anchor.
    from .research import publisher
    from .collect import extract_page
    from .intelligence import topic_key
    for url in links:
        if checked>=(2 if repo else 6): break
        replace_index=None
        if len(result)>=s.max_research_sources:
            if url not in seeds: continue
            replace_index=next((i for i in range(len(result)-1,0,-1) if publisher(result[i])==publisher(anchor) and not result[i].signal_details.get('supplemental_official_doc')),None)
            if replace_index is None: continue
        if not allowed(url) or url in {e.url for e in result}: continue
        checked+=1
        row={'topic_id':topic_key(topic),'url':url,'status':'unavailable'}
        try:
            final,body,_=fetcher.get(url)
            if not allowed(final): raise FetchError('Redirect outside project documentation')
            if final in {e.url for e in result}: row['status']='duplicate'; continue
            page=extract_page(body,s.max_source_chars)
            # No scraping claims from a navigation-only blob page.
            if len(page['text'])<180 or len(set(page['text'].split()))<25: row['status']='insufficient_text'; continue
            if page['text']==anchor.text or any(page['text']==x.text for x in result): row['status']='duplicate'; continue
            doc=replace(anchor,id=digest(final)[:16],url=final,title=page['title'] or url.rsplit('/',1)[-1],text=page['text'],published=page['published'],updated=page['updated'],accessed=stamp(),signal=0,signal_type='',signal_url='',signal_details={'fresh_observation':True,'supplemental_project_doc':repo,'supplemental_official_doc':not repo,'document_role':'project_documentation' if repo else 'official_support' if 'support.' in (urlsplit(final).hostname or '') else 'official_documentation'},technical_links=[])
            if replace_index is not None:
                row['replaced_source_id']=result[replace_index].id; result[replace_index]=doc
            else: result.append(doc)
            row.update(status='fetched',source_id=doc.id)
        except Exception as exc:
            row['reason']=type(exc).__name__
        finally: rows.append(row)
    topic.evidence_ids=[e.id for e in result]
    return result
