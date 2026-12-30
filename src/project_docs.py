"""Follow explicitly linked, bounded same-repository documentation as text only.

No model-supplied URLs, git checkout, source imports or third-party execution.
Supplemental docs remain the same publisher and never create independent votes.
"""
from dataclasses import replace
from urllib.parse import urlsplit,urljoin,unquote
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


def linked_docs(body,url):
    if urlsplit(url).hostname!='github.com' or len(urlsplit(url).path.strip('/').split('/'))!=2: return []
    soup=BeautifulSoup(body,'html.parser'); main=soup.select_one('article.markdown-body') or soup.find('article') or soup.find('main') or soup
    found=[]
    for a in main.select('a[href]'):
        try: target=canonical_url(urljoin(url.rstrip('/')+'/',a['href']))
        except (FetchError,ValueError): continue
        if not same_repo_doc(url,target) or target in found: continue
        found.append(target)
    def priority(u):
        name=u.casefold().rsplit('/',1)[-1]
        return (0 if any(x in name for x in ('cli','__main__','quickstart','install','usage','security','privacy','configuration','reference','architecture','backend','requirement','pyproject','package.json')) else 1 if 'readme' in name else 2)
    return sorted(found,key=priority)[:8]


def supplement(topic,evidence,fetcher,s,report):
    if not evidence: return evidence
    anchor=evidence[0]; links=getattr(anchor,'technical_links',[])
    if not links: return evidence
    result=list(evidence); checked=0; rows=report.setdefault('project_document_checks',[])
    from .collect import extract_page
    from .intelligence import topic_key
    for url in links:
        if checked>=2 or len(result)>=s.max_research_sources: break
        if not same_repo_doc(anchor.url,url) or url in {e.url for e in result}: continue
        checked+=1
        row={'topic_id':topic_key(topic),'url':url,'status':'unavailable'}
        try:
            final,body,_=fetcher.get(url)
            if not same_repo_doc(anchor.url,final): raise FetchError('Redirect outside project documentation')
            if final in {e.url for e in result}: row['status']='duplicate'; continue
            page=extract_page(body,s.max_source_chars)
            # No scraping claims from a navigation-only blob page.
            if len(page['text'])<180 or len(set(page['text'].split()))<25: row['status']='insufficient_text'; continue
            if page['text']==anchor.text or any(page['text']==x.text for x in result): row['status']='duplicate'; continue
            doc=replace(anchor,id=digest(final)[:16],url=final,title=page['title'] or url.rsplit('/',1)[-1],text=page['text'],published=page['published'],updated=page['updated'],accessed=stamp(),signal=0,signal_type='',signal_url='',signal_details={'fresh_observation':True,'supplemental_project_doc':True},technical_links=[])
            result.append(doc); row.update(status='fetched',source_id=doc.id)
        except Exception as exc:
            row['reason']=type(exc).__name__
        finally: rows.append(row)
    topic.evidence_ids=[e.id for e in result]
    return result
