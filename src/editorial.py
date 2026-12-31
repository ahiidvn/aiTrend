from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit
import re,html,tempfile,os,shutil
import yaml,bleach
from bs4 import BeautifulSoup
from markdown_it import MarkdownIt
from .network import canonical_url,FetchError
from .storage import atomic_text,atomic_json,safe_path,slug,digest,stamp
from .intelligence import words,similarity,weighted,QUALITY_MAX,duplicate,fingerprint,topic_key
from .research import PROMPT_TYPES,is_prompt_topic,independent_sources,dossier_info,source_policy,coverage_errors,PRIMARY_POLICIES
from .evidence_ids import grounded
from .content_audit import EDITORIAL_VERSION
from .config import fresh_only

MD=MarkdownIt('commonmark',{'html':False,'linkify':False,'typographer':False}).enable('table')
ALLOWED=['p','h2','h3','h4','strong','em','ul','ol','li','blockquote','table','thead','tbody','tr','th','td','pre','code','a','hr','br','div']

def markdown_escape(text):
    text=' '.join(str(text).split()); return re.sub(r'([\\`*_\[\]<>#])',r'\\\1',text)
def sections_text(a): return [a.introduction,*[s.markdown for s in a.sections],a.conclusion,*[x for step in a.workflow_steps for x in (step.title,step.input,step.prompt,step.expected_output,step.validation,step.handoff)]]
def all_claims(a): return [*a.introduction_claims,*[c for s in a.sections for c in s.claims],*a.conclusion_claims]
def plain(text): return BeautifulSoup(MD.render(text),'html.parser').get_text(' ',strip=True)
def validate_claims(a,evidence):
    errors=[]; index={e.id:e for e in evidence}; claims=all_claims(a)
    if not claims: errors.append('No mapped factual claims')
    for c in claims:
        if c.source_id not in index: errors.append('Unknown claim evidence ID'); continue
        if not grounded(c.excerpt,index[c.source_id]): errors.append('Claim excerpt not present verbatim or outside length bounds')
        if not c.claim.strip(): errors.append('Empty claim')
    return errors

def _code_urls_allowed(text,evidence,*,allow_loopback=False):
    allowed=set()
    for e in evidence:
        try:
            u=canonical_url(e.url); allowed.add(u)
            path=urlsplit(u).path.strip('/')
            if urlsplit(u).hostname=='github.com' and re.fullmatch(r'[\w.-]+/[\w.-]+',path):
                allowed.add('https://github.com/'+path.removesuffix('.git')+'.git')
        except FetchError: continue
    for raw in re.findall(r'https?://[^\s\"\'<>`]+',text,re.I):
        try:
            if allow_loopback:
                u=urlsplit(raw)
                if u.hostname in ('localhost','127.0.0.1','::1') and u.scheme in ('http','https') and not u.username and not u.password and '\\' not in raw:
                    # Only a literal code example; network.Fetcher still rejects loopback.
                    if u.port is None or 1<=u.port<=65535: continue
            u=urlsplit(raw)
            if u.username or u.password or '\\' in raw: return False
            canon=canonical_url(raw)
            if canon not in allowed:
                # Artifact URL must occur literally in a collected document.
                # Do not treat Markdown links or arbitrary same-host URLs as permission.
                if u.scheme!='https' or not any(raw in re.findall(r'https?://[^\s\"\'<>`]+',e.text,re.I) for e in evidence): return False
        except (FetchError,ValueError): return False
    return True


def _prose_without_code(text):
    lines=text.splitlines()
    for tok in MD.parse(text):
        if tok.type in ('fence','code_block') and tok.map:
            for i in range(*tok.map): lines[i]=''
    return '\n'.join(lines)

def _allowed_markdown_content(text,evidence,*,adaptive=False):
    """Validate links separately from displayed code. Never fetch literal code URLs."""
    visible=[]
    for token in MD.parse(text):
        if token.type in ('fence','code_block'):
            if not _code_urls_allowed(token.content,evidence,allow_loopback=adaptive): return False
        elif token.type=='inline':
            for child in token.children or []:
                if child.type=='code_inline':
                    if not _code_urls_allowed(child.content,evidence,allow_loopback=adaptive): return False
                elif child.type in ('link_open','image','html_inline'):
                    return False
                else:
                    visible.append(child.content if child.type not in ('softbreak','hardbreak') else ' ')
    return not re.search(r'https?://|\[[^\]]*\]\s*\(|<\s*/?\s*(?:script|iframe|img|div|p|a|h[1-6]|style|form|object|svg)\b',''.join(visible),re.I)


def workflow_format_reason(step,field,evidence):
    value=getattr(step,field)
    if '\r' in value or re.search(r'<\s*/?\s*(?:script|iframe|img|style|object|svg|form|a)\b',value,re.I): return 'Unsafe workflow markup'
    if field!='prompt' and '```' in value: return 'Fence outside workflow prompt'
    if step.kind=='action' and field=='prompt' and ('```' in value or re.search(r'https?://',value,re.I)): return 'Action must not contain executable URL'
    if not re.search(r'https?://',value,re.I): return ''
    if field=='title': return 'URL in workflow title'
    if field=='prompt' and step.kind!='action':
        return '' if _code_urls_allowed(value,evidence,allow_loopback=True) else 'Unverified literal URL in workflow prompt'
    # A command duplicated in input is literal display, not a second instruction.
    from .technical_qa import logical_lines,shell_like,product_names
    if step.kind=='command' and field=='input' and logical_lines(value)==logical_lines(step.prompt) and all(shell_like(x,product_names(evidence)) for x in logical_lines(value)):
        return '' if _code_urls_allowed(value,evidence,allow_loopback=True) else 'Unverified command URL'
    # Other fields are prose: URLs must be explicitly delimited literal code.
    stripped=re.sub(r'`([^`\n]+)`',lambda m: '' if _code_urls_allowed(m[1],evidence,allow_loopback=True) else m[0],value)
    return 'Workflow URL outside approved literal context' if re.search(r'https?://',stripped,re.I) else ''


def formatting_locations(a,evidence,s):
    """Report exact fields, not ambiguous aggregate URL/HTML messages."""
    rows=[]
    blocks=[('intro',a.introduction),('conclusion',a.conclusion),*((f'section_{i}',x.markdown) for i,x in enumerate(a.sections,1))]
    for key,body in blocks:
        if not _allowed_markdown_content(body,evidence,adaptive=True):
            for i,line in enumerate(body.splitlines(),1):
                if re.search(r'https?://|<[^>]+>|\[[^\]]+\]\(',line,re.I): rows.append({'block_id':key,'line':i,'text':line[:500],'reason':'URL or HTML needs literal code or approved reference context'})
    for i,step in enumerate(a.workflow_steps,1):
        for field in ('title','input','prompt','expected_output','validation','handoff'):
            value=getattr(step,field)
            reason=workflow_format_reason(step,field,evidence)
            if reason: rows.append({'block_id':f'workflow_{i}','field':field,'text':value[:500],'reason':reason})
    return rows


def validate_article(a,t,evidence,history,s=None,*,raw_errors=False):
    errors=validate_claims(a,evidence); warnings=[]
    if a.category!=t.category: errors.append('Category differs from content plan')
    if len(a.sections)<(4 if s else 3) or len({s.heading.casefold().strip() for s in a.sections})!=len(a.sections): errors.append('Insufficient or duplicate headings')
    if not all(s.heading.strip() and '\n' not in s.heading and len(s.heading)<=160 for s in a.sections): errors.append('Invalid section heading')
    if not a.slug or slug(a.slug)!=a.slug: errors.append('Invalid SEO slug')
    if not a.title.strip() or len(a.title)>150 or not a.seo_title.strip() or len(a.seo_title)>100 or not a.description.strip() or len(a.description)>200: errors.append('Invalid SEO metadata')
    if not 140<=len(a.description)<=155: warnings.append('Meta description outside editorial target 140–155 characters')
    if not 50<=len(a.seo_title)<=65: warnings.append('SEO title outside editorial target 50–65 characters')
    if not a.tags or not a.summary or not t.primary_keyword or not t.search_intent: errors.append('Incomplete SEO metadata')
    metadata=' '.join([a.title,a.seo_title,a.description,a.slug,a.summary,*a.tags,*a.limitations,*[s.heading for s in a.sections]])
    for text in [a.introduction,*[s.markdown for s in a.sections],a.conclusion,metadata]:
        if not text.strip(): errors.append('Empty article section'); continue
        if re.search(r'\[(?:TODO|PLACEHOLDER|INSERT|TBD|điền[^\]]*)\]|\{\{[^}]+\}\}|\bLorem ipsum\b',text,re.I): errors.append('Unresolved placeholder')
        adaptive_markdown=bool(s and s.prompt_format_policy=='adaptive' and text!=metadata)
        if adaptive_markdown:
            if not _allowed_markdown_content(text,evidence,adaptive=True): errors.append('Unapproved URL or HTML in generated content')
        elif re.search(r'https?://|\[[^\]]*\]\s*\(|<\s*/?\s*(?:script|iframe|img|div|p|a|h[1-6]|style|form|object|svg)\b',text if text==metadata else _prose_without_code(text),re.I) or not all(_code_urls_allowed(tok.content,evidence) for tok in MD.parse(text) if tok.type in ('fence','code_block')): errors.append('Unapproved URL or HTML in generated content')
        prev_level=2
        for token in MD.parse(text):
            if token.type=='heading_open':
                level=int(token.tag[1:]);
                if token.tag not in ('h3','h4') or level>prev_level+1: errors.append('Invalid nested heading')
                prev_level=level
            if token.type=='inline' and any(c.type in ('link_open','image','html_inline') for c in token.children or []): errors.append('Unapproved link/image or HTML')
    count=len(words(' '.join(sections_text(a))))
    if count<(s.min_article_words if s else 350): errors.append('Article too short for useful editorial review')
    if s:
        index={e.id:e for e in evidence}
        cited={c.source_id for c in all_claims(a) if c.source_id in index and grounded(c.excerpt,index[c.source_id])}
        policy=source_policy(t,evidence,s)
        errors.extend(coverage_errors(t,evidence,[e for e in evidence if e.id in cited],s,article=True))
        if policy in PRIMARY_POLICIES and not any(re.search(r'(chưa|không)[^.]{0,150}độc lập',x,re.I) for x in a.limitations): errors.append('Disclose lack of independent verification in limitations')
        # Stop obvious filler: repeated long paragraphs and near-identical sections.
        paragraphs=[' '.join(words(p)) for section in a.sections for p in section.markdown.split('\n\n') if len(words(p))>=35]
        if len(paragraphs)!=len(set(paragraphs)): errors.append('Repeated paragraphs')
        for i,x in enumerate(a.sections):
            if any(similarity(x.markdown,y.markdown)>.94 for y in a.sections[:i]): errors.append('Near-identical sections')
        from .depth import adaptive
        flexible=adaptive(s)
        if is_prompt_topic(t) or a.workflow_steps:
            if not flexible and is_prompt_topic(t) and len(a.workflow_steps)<3: errors.append('Prompt workflow requires at least three complete steps')
            if t.content_type in PROMPT_TYPES and sum(step.kind=='ai_prompt' for step in a.workflow_steps)<(1 if flexible else 3): errors.append('AI prompt guide requires a usable AI prompt' if flexible else 'AI prompt guide requires at least three AI prompt steps')
            seen=set()
            for step in a.workflow_steps:
                if not all(x.strip() for x in (step.title,step.input,step.prompt,step.expected_output,step.validation,step.handoff)): errors.append('Incomplete prompt workflow step')
                if not flexible and step.kind=='ai_prompt' and len(words(step.prompt))<35: errors.append('Prompt step too short to be actionable')
                if not flexible and step.kind in ('command','action') and (len(words(step.input))+len(words(step.expected_output))+len(words(step.validation))+len(words(step.handoff))<20 or len(words(step.validation))<4): errors.append('Practical step lacks concrete context or verification')
                if flexible:
                    if any(workflow_format_reason(step,field,evidence) for field in ('title','input','prompt','expected_output','validation','handoff')):
                        errors.append('Invalid prompt formatting or unsafe URL')
                else:
                    if any('```' in x or '\r' in x or re.search(r'https?://|<\s*/?\s*(?:script|iframe|img|style)\b',x,re.I) for x in (step.title,step.input,step.expected_output,step.validation,step.handoff)) or '```' in step.prompt or '\r' in step.prompt or re.search(r'<\s*/?\s*(?:script|iframe|img|style)\b',step.prompt,re.I) or (not _code_urls_allowed(step.prompt,evidence) if step.kind=='command' else bool(re.search(r'https?://',step.prompt,re.I))): errors.append('Invalid prompt formatting or unsafe URL')
                if '\n' in step.title or len(step.title)>150: errors.append('Invalid workflow step title')
                key=' '.join(words(step.prompt))
                if key in seen: errors.append('Repeated workflow prompt')
                seen.add(key)
            # A non-workflow article can omit workflow steps; a workflow must render cleanly.

    from .publication import publication_checks
    from .config import fresh_only
    if s and fresh_only(s) and s.prompt_format_policy=='adaptive':
        from .citation_rendering import article_marker_errors
        from .editorial_substance import workflow_closure_errors
        errors.extend(article_marker_errors(a,evidence))
        errors.extend(workflow_closure_errors(a))
        from .strict_release import local_issues
        errors.extend(f"Strict local {x['code']} at {x['block_id']}: {x['reason']}" for x in local_issues(a))
    errors.extend(publication_checks(a,evidence,strict_commands=bool(s and s.prompt_format_policy=='adaptive' and fresh_only(s)),product=t.product)['errors'])

    ranges={'Product Introduction':(1200,2000),'New Feature Analysis':(800,1500),'AI News Analysis':(800,1500),'How-to Tutorial':(1500,2500),'In-depth Review':(1800,3000),'Advanced Guide':(1500,3000)}
    low,high=ranges.get(t.content_type,(600,2500))
    if not low<=count<=high: warnings.append(f'Word count {count} outside editorial guideline {low}–{high}; not a hard SEO requirement')
    if not a.limitations: errors.append('Missing limitations / verification caveats')
    d=duplicate(t,history,a)
    if d: errors.append(d)
    # Detect long copied substrings, excluding mapped excerpts from article body.
    # Exact technical commands and code can legitimately reproduce documentation.
    # Copy detection measures prose and authored AI prompts, not literal CLI syntax.
    from .overlap_locator import locate
    errors.extend(locate(a,evidence)['errors'])
    return (errors if raw_errors else sorted(set(errors))),warnings,count

def _post_slug(url):
    return slug(urlsplit(url).path.rsplit('/',1)[-1].removesuffix('.html'))


def sitemap_overlap(a,links):
    # A matching public permalink is a review hint, not proof of keyword cannibalization.
    return [u for u in links if _post_slug(u)==a.slug]


def find_internal(t,links,fetcher,article=None,brief=None):
    # Match final Vietnamese editorial terms, normalized like Blogger ASCII slugs.
    # Exclude generic words so 'AI' alone is not a reason to insert a link.
    stop={'ai','cong','nghe','cach','huong','dan','su','dung','tao','voi','cho','cac','moi','va','la','the','nao','mot','nhung','blog','bai','viet'}
    def terms(text): return set(slug(text).split('-'))-stop-{''}
    key=brief.seo_primary_keyword if brief else t.primary_keyword
    # slug() truncates long phrases; tokenize each field independently.
    fields=[key,t.product,article.title if article else t.title,article.slug if article else '',*(brief.seo_secondary_keywords[:4] if brief else [])]
    query=set().union(*(terms(x) for x in fields)); primary=terms(key)
    ranked=[]
    for u in links:
        candidate=_post_slug(u)
        if not candidate or (article and candidate==article.slug): continue
        match=terms(candidate); shared=query&match
        if len(shared)<2 and not (primary and primary<=match and len(primary)==1 and len(next(iter(primary)))>=6): continue
        rank=(len(shared)/max(1,len(match)))*.7+(len(primary&match)/max(1,len(primary)))*.3
        if rank>=.28: ranked.append((rank,u))
    results=[]
    for score,u in sorted(ranked,reverse=True)[:5]:
        try:
            final,_,_=fetcher.get(u)
            if urlsplit(final).hostname!=urlsplit(u).hostname or not re.search(r'/\d{4}/\d{2}/[^/]+\.html$',urlsplit(final).path): continue
            if article and _post_slug(final)==article.slug: continue
            if final not in results: results.append(final)
        except FetchError: pass
        if len(results)>=3: break
    return results

def verify_internal_links(t,links,related,fetcher,s,article,brief,report):
    """Only publish current, reachable Blogger posts with a real relevant title.

    Cached RSS rows and sitemap slugs are candidate hints, not proof of a live
    link. Failed/irrelevant links are omitted rather than forcing a draft fail.
    """
    from .collect import extract_page
    from .research import tokens
    from .publication import fold
    host=urlsplit(s.target_website).hostname
    stop=set('ai cong nghe cach huong dan su dung tao voi cho cac moi va la the nao mot nhung blog bai viet'.split())
    def terms(value): return {x for x in tokens(fold(value)) if x not in stop}
    query=terms(' '.join([t.product,article.title,article.summary,brief.seo_primary_keyword,*brief.seo_secondary_keywords]))
    def candidate(url):
        try:
            u=canonical_url(url); parts=urlsplit(u)
            return u if parts.hostname==host and re.fullmatch(r'/\d{4}/\d{2}/[^/]+\.html',parts.path) and _post_slug(u)!=article.slug else None
        except (FetchError,ValueError,TypeError): return None
    hints=[]
    for u in related:
        valid=candidate(u)
        if valid and valid not in hints: hints.append(valid)
    scored=[]
    for u in links:
        valid=candidate(u)
        if not valid: continue
        key=terms(_post_slug(valid).replace('-',' ')); common=query&key
        if len(common)>=2: scored.append((len(common)/max(1,len(key)),valid))
    for _,u in sorted(scored,reverse=True):
        if u not in hints: hints.append(u)
    result=[]
    for u in hints[:8]:
        row={'url':u,'status':'omitted'}
        try:
            final,body,_=fetcher.get(u); valid=candidate(final)
            if not valid: raise FetchError('Redirect is not a target-site post')
            page=extract_page(body,min(s.max_source_chars,5000)); title=page['title'].strip()
            if not title or len(title)<8 or len(page['text'])<180: raise FetchError('No substantive post title/body')
            actual=terms(title); body_terms=terms(page['text'])
            if len(actual&query)<2 or not (actual&body_terms&query): raise FetchError('Post relevance not established from its title and body')
            if slug(title)==_post_slug(valid) and title.casefold()==_post_slug(valid).replace('-',' '): raise FetchError('Raw slug anchor is not a verified editorial title')
            if valid not in {x['url'] for x in result}:
                result.append({'url':valid,'title':title,'verified_at':stamp(),'body_digest':digest(page['text'])})
            row.update(status='verified',title=title,final_url=valid)
        except (FetchError,ValueError,TypeError,AttributeError) as exc: row['reason']=str(exc)
        finally: report.setdefault('internal_link_checks',[]).append(row)
        if len(result)>=3: break
    return result


def fenced_literal(text,language):
    # A fence longer than any embedded run of backticks preserves arbitrary
    # Markdown/XML prompt content as literal text, never executable HTML.
    fence='`'*max(3,1+max((len(x) for x in re.findall(r'`+',text)),default=0))
    return fence+language+'\n'+text.strip()+'\n'+fence


def reference_ids(a,evidence,risk_checks=(),strict_release=None):
    from .publication import command_evidence
    # Keep the claim-to-source map in research.json and all audits. Footer
    # includes each actually mapped source plus documented CLI evidence once.
    ids=[c.source_id for c in all_claims(a)]
    ids.extend(sid for row in command_evidence(a,evidence) for sid in row['source_ids'])
    ids.extend(x['source_id'] for x in risk_checks or [] if x.get('verdict')=='supported' and x.get('source_id') in {e.id for e in evidence})
    valid={e.id for e in evidence}
    if strict_release and strict_release.get('passed'):
        for batch in strict_release.get('batches',[]):
            ids.extend(c['source_id'] for u in batch['units'] for c in u['claims'] if c['verdict']=='supported' and c['source_id'] in valid)
            ids.extend(g['source_id'] for g in batch['gates'] if g['verdict']=='pass' and g['source_id'] in valid)
            ids.extend(f['source_id'] for f in batch.get('features',[]) if f['verdict']=='pass' and f['source_id'] in valid)
    return list(dict.fromkeys(ids))


def assemble(a,t,evidence,internal,trial_rows=None,risk_checks=(),strict_release=None):
    index={e.id:e for e in evidence}; ids=reference_ids(a,evidence,risk_checks,strict_release)
    from .technical_qa import shell_language
    from .citation_rendering import render_markers,block_sources,article_marker_errors
    defects=article_marker_errors(a,evidence,strict_release,risk_checks,final=True)
    if defects: raise ValueError('; '.join(defects))
    numbers={sid:i+1 for i,sid in enumerate(ids)}
    local=block_sources(a,evidence,strict_release,risk_checks)
    def cited(block,text):return render_markers(text.strip(),numbers,index,local.get(block,set()))
    parts=[cited('intro',a.introduction)]
    for i,s in enumerate(a.sections,1): parts.extend(['## '+markdown_escape(s.heading),cited(f'section_{i}',s.markdown)])
    if a.workflow_steps:
        heading=('## Prompt thực hành' if len(a.workflow_steps)==1 else '## Bộ prompt thực hành') if all(step.kind=='ai_prompt' for step in a.workflow_steps) else ('## Bước thực hành minh họa' if len(a.workflow_steps)==1 else '## Quy trình thực hành từng bước')
        parts.extend([heading, '*Đây là hướng dẫn minh họa, chưa được chạy thử trên công cụ đích.*'])
        for i,step in enumerate(a.workflow_steps,1):
            parts.extend([f'### Bước {i}: '+markdown_escape(step.title),'**Đầu vào:** '+markdown_escape(step.input),('**Prompt AI:**\n\n'+fenced_literal(step.prompt,'text') if step.kind=='ai_prompt' else '**Lệnh thực thi:**\n\n'+fenced_literal(step.prompt,shell_language(step.prompt)) if step.kind=='command' else '**Thao tác:** '+markdown_escape(step.prompt)),'**Đầu ra mong đợi:** '+markdown_escape(step.expected_output),'**Kiểm tra:** '+markdown_escape(step.validation),'**Chuyển tiếp:** '+markdown_escape(step.handoff)])
        if trial_rows:
            passed=[str(r['index']) for r in trial_rows if r['status']=='text_trial_passed']
            if passed: parts.append('*Prompt ở bước '+', '.join(passed)+' đã được thử với dữ liệu mẫu bằng Gemini; chưa kiểm chứng trên mọi công cụ.*')
            # The preceding disclosure already covers external-only steps.
    parts.extend(['## Kết luận',cited('conclusion',a.conclusion),'## Giới hạn và lưu ý','\n'.join('- '+markdown_escape(x) for x in a.limitations)])
    links=[x for x in internal if isinstance(x,dict) and x.get('title') and x.get('url')]
    if links:
        parts.extend(['## Bài viết liên quan','\n'.join(f"- [{markdown_escape(x['title'])}](<{x['url']}>)" for x in links)])
    parts.append('*Bài viết có sử dụng AI hỗ trợ biên tập.*')
    parts.append('## Nguồn tham khảo')
    for i in ids:
        e=index[i]
        # A discovery registry name is not a publisher; a repository creation
        # date is not an article publication date. Use a reader-friendly title
        # and the actual retrieval date instead of unverified publication dates.
        title=e.title
        path=urlsplit(e.url).path.strip('/')
        if urlsplit(e.url).hostname=='github.com' and re.fullmatch(r'[\w.-]+/[\w.-]+',path):
            title=path+' — Tài liệu dự án'
        attribution=(' — '+markdown_escape(e.author)) if e.author else ''
        if e.published and not (urlsplit(e.url).hostname=='github.com' and re.fullmatch(r'[\w.-]+/[\w.-]+',path)):
            from .collect import date_parse
            if date_parse(e.published): attribution+=' — '+markdown_escape(e.published[:10])
        parts.append(f'- {numbers[i]}. [{markdown_escape(title)}](<{e.url}>){attribution} — truy cập {markdown_escape(e.accessed[:10])}.')
    return '\n\n'.join(parts)+'\n'

def render_html(body,allowed_links):
    raw=MD.render(body)
    def attrs(tag,name,value):
        if tag=='a' and name=='href':
            try: return canonical_url(value) in allowed_links
            except FetchError: return False
        if tag=='code' and name=='class': return bool(re.fullmatch(r'language-[a-zA-Z0-9_+.-]+',value))
        return False
    safe=bleach.clean(raw,tags=ALLOWED,attributes=attrs,protocols=['https','http'],strip=True)
    soup=BeautifulSoup(safe,'html.parser')
    for table in soup.find_all('table'):
        wrap=soup.new_tag('div'); wrap['style']='overflow-x:auto;max-width:100%;'; table.wrap(wrap)
    for pre in soup.find_all('pre'): pre['style']='overflow-x:auto;max-width:100%;'
    rendered=str(soup)
    if soup.find(['script','iframe','html','body','head','h1','style','img']): raise ValueError('Unsafe HTML fragment')
    if BeautifulSoup(raw,'html.parser').get_text(' ',strip=True)!=soup.get_text(' ',strip=True): raise ValueError('Markdown/HTML text mismatch')
    if any(not a.get('href') for a in soup.find_all('a')): raise ValueError('Unapproved hyperlink')
    return rendered+'\n'

def quality_markdown(report):
    r=report.get('review',{}); lines=['# Báo cáo chất lượng biên tập','',f"- Trạng thái: **{report['status']}**",('- Điểm cuối: chưa chấm (kiểm tra cục bộ chưa đạt)' if report['quality_score'] is None else f"- Điểm cuối: **{report['quality_score']}/100**"),f"- Ngưỡng: {r.get('required_threshold','theo cấu hình')}",f"- Độ dài (đếm từ xấp xỉ): {report['word_count']}",'- Kiểm duyệt con người: chưa thực hiện. Điểm AI là chỉ báo nội bộ, không phải chứng nhận chính xác hay SEO.','', '## Điểm thành phần','| Tiêu chí | Điểm | Tối đa | Điểm sàn |','|---|---:|---:|---:|']
    labels={'accuracy':'Độ chính xác','sources':'Chất lượng nguồn','depth':'Chiều sâu','utility':'Giá trị thực tế','originality':'Tính nguyên bản','seo':'SEO và search intent','vietnamese':'Tiếng Việt','formatting':'Định dạng'}
    for k,v in QUALITY_MAX.items(): lines.append(f"| {labels[k]} | {r.get('scores',{}).get(k,'—')} | {v} | {r.get('score_floors',{}).get(k,'—')} |")
    notes=r.get('criterion_notes',{})
    if notes:
        lines.extend(['','## Giải trình điểm số'])
        for k in QUALITY_MAX: lines.append('- **'+labels[k]+':** '+markdown_escape(notes.get(k,'Không có giải trình.')))
    value=r.get('reader_value',{})
    if value:
        lines.extend(['','## Kiểm tra giá trị độc giả'])
        value_labels={'answer_complete':'Giải đáp đúng nhu cầu tìm kiếm','specific_analysis':'Phân tích cụ thể, có chiều sâu','actionable':'Ví dụ, thao tác hoặc quyết định có thể áp dụng','coherent':'Mạch bài rõ, các phần không trùng ý','natural_language':'Tiếng Việt tự nhiên','metadata_faithful':'Tiêu đề và mô tả đúng nội dung'}
        for k,label in value_labels.items(): lines.append('- '+label+': **'+('Đạt' if value.get(k) is True else 'Chưa đạt')+'**')
    if r.get('publication_qa'):
        lines.extend(['','## Nghiệm thu xuất bản (không bù trừ bằng điểm số)'])
        for k,x in r['publication_qa'].items(): lines.append('- '+markdown_escape(k+': '+x['verdict']+' — '+x['block_id']+' — '+x['reason']))
    strict=r.get('strict_release') or {}
    if strict:
        lines.extend(['','## Kiểm tra phát hành độc lập v3.3.1', '- Kết quả: '+('Đạt' if strict.get('passed') else 'Không đạt'), '- Đơn vị văn bản: '+str(strict.get('unit_count',0)), '- Bản kiểm tra gắn với digest bài và nguồn; không thay thế kiểm duyệt con người.'])
        for batch in strict.get('batches',[]):
            for g in batch.get('gates',[]): lines.append('- '+markdown_escape(g['gate_id']+': '+g['verdict']+' — '+g['reason']))
            for f in batch.get('features',[]): lines.append('- '+markdown_escape(f['name']+' — Việt Nam: '+f['vietnam']+' — '+f['verdict']))
        for x in strict.get('issues',[]): lines.append('- Lỗi chặn: '+markdown_escape(x['code']+' — '+x['block_id']+' — '+x['reason']))
    audit=r.get('content_audit',{})
    if audit.get('publication_checks'):
        lines.extend(['','## Kiểm tra kỹ thuật tĩnh','- Không thực thi công cụ hay câu lệnh của bài.'])
        for x in audit['publication_checks'].get('command_evidence',[]): lines.append('- '+markdown_escape(x['block_id']+': '+x['command']+' — '+x.get('status','unconfirmed')))
        for x in audit['publication_checks'].get('errors',[]): lines.append('- Lỗi chặn: '+markdown_escape(x))
    if audit.get('depth'):
        d=audit['depth']; c=d['contract']; lines.extend(['','## Chiều sâu từng phần (không tính code, prompt, heading, danh sách)',f"- Diễn giải: {d['narrative_words']}/{c['minimum_narrative_words']} đơn vị từ",f"- Mục phát triển đầy đủ: {d['developed_sections']}/{d['required_developed_sections']}",'','| Mục | Từ | Đoạn phát triển |','|---|---:|---:|'])
        for x in d['sections']: lines.append(f"| {x['index']} | {x['words']} | {x['developed_paragraphs']} |")
        for x in d['workflow_steps']:
            if x['prompt'] is not None: lines.append(f"- Prompt {x['index']}: {x['prompt']['words']} từ; trường thiếu/yếu: "+(', '.join(x['prompt']['missing_fields']) or 'không'))
        for x in d['errors']: lines.append('- Lỗi chặn: '+markdown_escape(x))
        for x in (r.get('integrity_audit') or {}).get('depth_checks',[]): lines.append('- '+markdown_escape(x['block_id']+': '+x['verdict']+' — '+x['rationale']))
        for x in (r.get('integrity_audit') or {}).get('answer_checks',[]): lines.append('- Câu hỏi '+str(x['question_index']+1)+': '+markdown_escape(x['verdict']+' — '+x['rationale']))
    if audit:
        lines.extend(['','## Kiểm tra bằng mã nguồn (không phải điểm SEO)',f"- Phiên bản quy tắc: {audit.get('policy_version','—')}",f"- Số từ phần diễn giải, không gồm code/prompt: {audit.get('narrative_words',0)}",f"- Số từ trong bộ prompt: {audit.get('prompt_words',0)}",f"- Số câu dài bị lặp: {audit.get('repeated_long_sentence_count',0)}",f"- Đoạn văn dài gần trùng nhau: {audit.get('near_duplicate_paragraphs',0)}",f"- Tỷ lệ từ lặp trong các câu dài: {audit.get('repeated_word_ratio',0)*100:.1f}%",f"- Từ khóa dự kiến: {markdown_escape(audit.get('keyword',''))}",f"- Số lần xuất hiện cụm từ chính xác: {audit.get('exact_keyword_occurrences',0)} (chỉ để rà soát, không phải mật độ mục tiêu)"])
    voice=r.get('editorial_plan') or {}
    if voice:
        lines.extend(['','## Lập luận biên tập aHí'])
        for k,label in [('thesis','Luận đề'),('reader_decision','Quyết định của độc giả'),('counterargument','Phản đề'),('tradeoff','Đánh đổi'),('original_contribution','Đóng góp riêng'),('verification_method','Cách kiểm chứng')]:
            lines.append('- **'+label+':** '+markdown_escape(voice.get(k,'')))
        assessments=voice.get('finding_assessments',[])
        lines.extend(['','## Đối chứng trước khi viết',f"- Phát hiện được đánh giá: {len(assessments)}",f"- Phát hiện không đủ căn cứ: {sum(x.get('verdict')=='unsupported' for x in assessments)}",f"- Phát hiện phải thu hẹp: {sum(x.get('verdict')=='qualified' for x in assessments)}"])
        for x in assessments:
            lines.append('- Finding '+str(x.get('finding_index'))+' — '+markdown_escape(x.get('verdict',''))+': '+markdown_escape(x.get('rationale','')))
    integrity=r.get('integrity_audit') or {}
    if integrity:
        lines.extend(['','## Đối chứng nội dung cuối',f"- Kết quả: {'Đạt' if integrity.get('passed') else 'Không đạt'}",f"- Tuyên bố được rà soát: {integrity.get('claim_count',len(integrity.get('fact_checks',[])))}",f"- Khối nội dung được rà soát: {integrity.get('block_count',len(integrity.get('block_checks',[])))}",'- Đây là đánh giá ngữ nghĩa bằng AI trong phạm vi nguồn đã thu thập; không phải xác minh độc lập của con người.'])
        for k,label in [('thesis','Luận đề'),('counterargument','Phản biện'),('conditional_judgment','Kết luận có điều kiện'),('original_contribution','Giá trị nguyên bản')]:
            x=integrity.get(k,{})
            lines.append('- **'+label+':** '+markdown_escape(x.get('excerpt',''))+' — '+markdown_escape(x.get('rationale','')))
        for x in integrity.get('issues',[]):
            lines.append('- '+markdown_escape(x.get('block_id',''))+': '+markdown_escape(x.get('reason',''))+'; cách sửa: '+markdown_escape(x.get('correction','')))
    overlap=audit.get('source_overlap',{})
    if overlap:
        lines.extend(['','## Trùng lặp với hồ sơ nguồn',f"- Tỷ lệ từ trùng trong văn xuôi: {overlap.get('matched_ratio',0)*100:.1f}%",'- Phép đo chuỗi từ, không phát hiện toàn bộ bản dịch, diễn giải hoặc trang Internet chưa thu thập.'])
    plan=report.get('reader_brief') or {}
    if plan:
        lines.extend(['','## Mục tiêu biên tập', '- Đối tượng: '+markdown_escape(plan.get('audience','')), '- Kết quả độc giả cần đạt: '+markdown_escape(plan.get('reader_outcome','')), '- Tình huống minh họa: '+markdown_escape(plan.get('practical_scenario','')), '- Cách kiểm tra: '+markdown_escape(plan.get('verification_plan','')), '', 'Câu hỏi phải giải đáp:'])
        lines.extend('- '+markdown_escape(x) for x in plan.get('must_answer',[]))
    lines.extend(['','## Các vòng rà soát','| Vòng | Điểm | Lỗi chặn |','|---|---:|---:|'])
    for row in r.get('review_rounds',[]): lines.append(f"| {markdown_escape(row.get('stage',''))} | {row.get('quality_score',0)} | {len(row.get('gate_errors',row.get('deterministic_errors',[])))} |")
    dossier=r.get('research_dossier',{})
    lines.extend(['','## Hồ sơ nguồn',f"- Số nguồn: {dossier.get('source_count',0)}",f"- Nguồn chính thức: {dossier.get('official_count',0)}",f"- Chính sách nguồn: {r.get('source_policy','chưa ghi nhận')}",f"- Nhà xuất bản độc lập: {len(dossier.get('independent_publishers',[]))}"])
    if r.get('prompt_trials'):
        lines.extend(['','## Thử nghiệm prompt (dữ liệu giả lập)'])
        for x in r['prompt_trials']:
            lines.append(f"- Bước {x['index']}: {x['status']} — {markdown_escape(x.get('test_scope',''))}")
            for problem in x.get('failures',[]): lines.append('  - '+markdown_escape(problem))
        lines.append('Xem prompt-test-report.json để đọc đầu vào, đầu ra thực tế và nhận xét. Không phải kiểm thử trên mọi công cụ AI.')
    for heading,items in [('Lỗi chặn xuất bài',report.get('errors',[])),('Cảnh báo',report.get('warnings',[])),('Vấn đề thực tế',r.get('factual_issues',[])),('Lỗi biên tập cần xử lý',r.get('blocking_issues',[])),('Nhận xét biên tập',r.get('issues',[])),('Đề xuất cải thiện',r.get('improvements',[]))]:
        lines.extend(['','## '+heading]); lines.extend('- '+markdown_escape(x) for x in items) if items else lines.append('Không có mục được ghi nhận.')
    return '\n'.join(lines)+'\n'

def export(root,s,t,a,evidence,score,review,errors,warnings,count,internal,status='ready',brief=None):
    if status=='ready':
        if errors: raise ValueError('Cannot export an article with blocking quality errors as ready')
        from .depth import enabled
        if enabled(s) and fresh_only(s) and s.prompt_format_policy=='adaptive':
            # Defence in depth: export must not trust a stale or manually set
            # gate flag. Recheck deterministic rules and the exact score record.
            from .content_audit import audit_article, review_value_errors
            from .integrity import overlap_report
            from .schemas import Review
            from .release_qa import required as release_qa_required, errors as release_qa_errors
            from .config import load_yaml
            if review.get('quality_article_digest')!=digest(a.model_dump()):
                raise ValueError('Quality review does not cover the exact final article')
            q=Review.model_validate({k:review[k] for k in Review.model_fields if k in review})
            floors={'accuracy':s.min_accuracy_score,'sources':s.min_source_score,'depth':s.min_depth_score,
                    'utility':s.min_utility_score,'originality':s.min_originality_score,'seo':s.min_seo_score,
                    'vietnamese':s.min_vietnamese_score,'formatting':s.min_formatting_score}
            computed=weighted(q.scores,load_yaml(root,'scoring')['quality'],QUALITY_MAX)
            if computed!=review.get('quality_score') or computed<s.min_article_quality_score or any(getattr(q.scores,k)<v for k,v in floors.items()) or not q.supported or not q.original or q.fake_experience or q.factual_issues or review_value_errors(q):
                raise ValueError('Quality review fails mandatory score or semantic gates')
            if release_qa_required(s) and release_qa_errors(q,a,evidence,review.get('content_audit',{}).get('related_posts',[])):
                raise ValueError('Final article fails non-compensatory publication QA decisions')
            if (review.get('content_audit',{}).get('current_scan_overlap',{}).get('errors') or validate_article(a,t,evidence,[],s=s)[0] or audit_article(a,t,s,brief)['errors'] or overlap_report(a,evidence)['errors']):
                raise ValueError('Final article has deterministic content blockers')
            from .substance import required as substance_required,validate_record as validate_substance
            if substance_required(s,t,evidence):
                from .schemas import EditorialPlan
                plan=EditorialPlan.model_validate(review['editorial_plan']) if review.get('editorial_plan') else None
                coverage_errors_=validate_substance(review.get('source_substance'),a,t,evidence,plan)
                if coverage_errors_:raise ValueError('Source substance audit failed: '+ '; '.join(coverage_errors_))
            from .strict_release import validate_record
            blockers=validate_record(review.get('strict_release'),a,t,brief,evidence)
            if blockers:
                raise ValueError('Independent release audit failed: '+', '.join(x['code'] for x in blockers))
        from .integrity import article_manifest, integrity_errors
        from .schemas import IntegrityReview
        manifest=article_manifest(a); checked=review.get('integrity_audit') or {}
        if not review.get('gate_passed') or checked.get('passed') is not True or checked.get('errors') or checked.get('article_digest')!=manifest['article_digest']:
            raise ValueError('Ready export requires a passing integrity audit for the exact article')
        audit=IntegrityReview.model_validate({k:checked[k] for k in IntegrityReview.model_fields if k in checked})
        if integrity_errors(audit,manifest): raise ValueError('Final integrity audit is incomplete or has blocking findings')
        from .depth import enabled, measure, review_errors
        if enabled(s) and (measure(a,t,s)['errors'] or not brief or review_errors(audit,manifest,brief,adaptive=s.prompt_format_policy=='adaptive')):
            raise ValueError('Ready export requires passing section-level depth and reader-answer checks')
        if s.prompt_runtime_tests and s.prompt_format_policy=='adaptive':
            from .prompt_trials import validate_trial_records
            if validate_trial_records(a,review.get('prompt_trials',[])):
                raise ValueError('Ready export requires passing text trials or documented external checks for the exact AI steps')
    internal=[x for x in internal if isinstance(x,dict) and x.get('title') and x.get('url') and x.get('verified_at') and x.get('body_digest') and urlsplit(x['url']).hostname==urlsplit(s.target_website).hostname]
    link_urls=[x['url'] for x in internal]
    strict=review.get('strict_release') or {}
    stamp_value=stamp(); day=datetime.now(ZoneInfo(s.timezone)).date().isoformat()
    product=slug(t.product) or 'ai-product'; article_slug=slug(a.slug or a.title) or topic_key(t)
    base=root/('output' if status=='ready' else 'rejected'); target=safe_path(base,day,product,article_slug)
    if target.exists(): target=safe_path(base,day,product,article_slug+'-'+topic_key(t)[:8])
    if target.exists(): target=safe_path(base,day,product,article_slug+'-'+digest(stamp_value)[:10])
    if target.exists(): raise FileExistsError('Output already exists; refusing overwrite')
    target.parent.mkdir(parents=True,exist_ok=True)
    temp=Path(tempfile.mkdtemp(prefix='.article-',dir=target.parent))
    meta={'title':a.title,'seo_title':a.seo_title,'slug':article_slug,'description':a.description,'category':a.category,'tags':a.tags,'blogger_labels':a.tags,'primary_keyword':(brief.seo_primary_keyword if brief and brief.seo_primary_keyword else t.primary_keyword),'secondary_keywords':(brief.seo_secondary_keywords if brief and brief.seo_secondary_keywords else t.secondary_keywords),'semantic_keywords':t.semantic_keywords,'long_tail_keywords':t.long_tail_keywords,'related_entities':t.related_entities,'user_questions':brief.must_answer if brief else t.user_questions,'search_intent':(brief.seo_search_intent if brief and brief.seo_search_intent else t.search_intent),'content_type':t.content_type,'product_name':t.product,'product_id':product,'topic_id':topic_key(t),'event':t.event,'event_date':t.event_date or None,'release_status':t.release_status,'summary':a.summary,'generated_at':stamp_value,'publication_date':None,'last_verified_at':strict.get('verified_at') if status=='ready' else None,'sources':[e.url for e in evidence],'cited_sources':[e.url for e in evidence if e.id in set(reference_ids(a,evidence,review.get('risk_checks',[]),strict))],'suggested_internal_links':link_urls,'source_policy':review.get('source_policy',source_policy(t,evidence,s)),'editorial_status':'awaiting_human_review' if status=='ready' else 'rejected','ai_assisted':True,'editorial_version':EDITORIAL_VERSION,'integrity_review_passed':bool(status=='ready' and (review.get('integrity_audit') or {}).get('passed'))}
    if fresh_only(s) and evidence:
        from .trends import editorial_discovery_class
        label,reason=editorial_discovery_class(evidence[0],s)
        meta['discovery_class']=label; meta['discovery_reason']=reason
    meta['source_published_at']=evidence[0].published if evidence else None
    meta['source_updated_at']=evidence[0].updated if evidence else None
    if fresh_only(s):
        from .lifecycle import blogger_labels
        meta['blogger_labels']=blogger_labels(a.category,a.tags)
    from .schemas import Review
    from .evidence_release import errors as risk_errors
    from .release_qa import required as release_required, errors as release_errors
    q=None
    if status=='ready' and release_required(s):
        q=Review.model_validate({k:review[k] for k in Review.model_fields if k in review})
    strict_ok=status=='ready' and strict.get('passed') is True
    meta['risk_review_passed']=bool(strict_ok and q and not risk_errors(q,a,evidence))
    meta['release_state']='machine_accepted' if status=='ready' else 'machine_rejected'
    meta['publication_qa_passed']=bool(strict_ok and q and not release_errors(q,a,evidence,review.get('content_audit',{}).get('related_posts',[])))
    meta['generation_status']='completed'
    meta['quality_gate_status']='passed' if status=='ready' else 'failed'
    meta['output_validation_status']='passed' if status=='ready' else 'not_applicable'
    meta['human_approval_status']='pending' if status=='ready' else 'not_eligible'
    meta['publication_state']='unconfirmed'
    profile=next((b.get('seo') for b in strict.get('batches',[]) if b.get('seo')),None)
    if strict_ok and profile:
        for k in ('semantic_keywords','long_tail_keywords','related_entities','product_name','topic_kind'):
            meta[k]=profile[k]
    from .editorial_substance import metadata_alignment
    alignment=metadata_alignment(meta,a,t,brief)
    from .substance import required as substance_required
    meta['source_substance_required']=substance_required(s,t,evidence)
    meta['source_substance_passed']=bool(status=='ready' and review.get('source_substance',{}).get('passed')) if meta['source_substance_required'] else None
    meta['strict_release_policy']=strict.get('policy')
    meta['strict_release_audit_passed']=strict_ok
    meta['article_digest']=digest(a.model_dump())
    meta['evidence_digest']=strict.get('evidence_digest')
    meta['verified_internal_links']=internal
    report={'status':status,'topic_score':score,'quality_score':review.get('quality_score',0),'review':review,'errors':errors,'warnings':warnings,'word_count':count,'human_reviewed':False,'editorial_version':EDITORIAL_VERSION,'reader_brief':{k:getattr(brief,k) for k in ('audience','reader_outcome','must_answer','practical_scenario','verification_plan')} if brief else None}
    if review.get('prompt_trials') is not None:
        meta['prompt_trial_status']=[{'index':x['index'],'status':x['status'],'model':x.get('model')} for x in review['prompt_trials']]
    report['metadata_alignment']=alignment
    try:
        if status=='ready':
            body=assemble(a,t,evidence,internal,review.get('prompt_trials'),review.get('risk_checks',[]),strict)
            front=yaml.safe_dump(meta,allow_unicode=True,sort_keys=False,width=120)
            # H1 is archive title only; Blogger receives body fragment.
            markdown='---\n'+front+'---\n\n# '+markdown_escape(a.title)+'\n\n'+body
            html_fragment=render_html(body,{e.url for e in evidence}|set(link_urls))
            from .citation_rendering import visible_marker_errors
            leak=visible_marker_errors(body,html_fragment,{e.id for e in evidence})
            if leak:raise ValueError('; '.join(leak))
            from hashlib import sha256
            report['publication_validation']={'policy':'reader-artifacts-3.3.4','article_digest':meta['article_digest'],'markdown_sha256':sha256(markdown.encode('utf-8')).hexdigest(),'html_sha256':sha256(html_fragment.encode('utf-8')).hexdigest(),'passed':True,'source_substance_required':meta['source_substance_required']}
            atomic_text(temp/'article.md',markdown)
            atomic_text(temp/'article.html',html_fragment)
            atomic_json(temp/'manuscript.json',a.model_dump())
        else:
            atomic_json(temp/'draft.json',a.model_dump())
        if review.get('prompt_trials') is not None:
            atomic_json(temp/'prompt-test-report.json',{'article_digest':digest(a.model_dump()),'trials':review['prompt_trials'],'scope':'Text-only Gemini with synthetic inputs; external execution and other providers not tested.'})
        atomic_json(temp/'metadata.json',meta)
        atomic_json(temp/'research.json',{'topic':t.model_dump(),'claims':[c.model_dump() for c in all_claims(a)],'limitations':a.limitations,'editorial_notes':a.editorial_notes,'research_brief':brief.model_dump() if brief else None,'editorial_plan':review.get('editorial_plan'),'dossier':dossier_info(evidence),'workflow_steps':[x.model_dump() for x in a.workflow_steps]})
        atomic_json(temp/'evidence-snapshot.json',[{'source':e.public(),'text':e.text,'sha256':digest(e.text)} for e in evidence]); atomic_json(temp/'sources.json',[e.public() for e in evidence]); atomic_json(temp/'quality-report.json',report); atomic_text(temp/'quality-report.md',quality_markdown(report))
        os.replace(temp,target)
    finally:
        if temp.exists(): shutil.rmtree(temp)
    return target.relative_to(root).as_posix()

def history_entry(t,a,path,evidence,brief=None):
    return {'article_digest':digest(a.model_dump()),'review_state':'machine_reviewed','publication_state':'unconfirmed','topic_id':topic_key(t),'product_id':slug(t.product),'event_id':slug(t.event),'feature_id':slug(t.feature),'intent_id':slug(t.search_intent),'keyword':brief.seo_primary_keyword if brief else t.primary_keyword,'editorial_search_intent':brief.seo_search_intent if brief else t.search_intent,'editorial_version':EDITORIAL_VERSION,'title':a.title,'slug':a.slug,'urls':[e.url for e in evidence],'fingerprint':fingerprint(' '.join(sections_text(a))),'path':path,'created_at':stamp()}
