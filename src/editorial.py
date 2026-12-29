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
from .research import is_prompt_topic,independent_sources,dossier_info,source_policy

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
        q=' '.join(c.excerpt.split()); body=' '.join(index[c.source_id].text.split())
        if len(q)<12 or len(q.split())>20 or q not in body: errors.append('Claim excerpt not present verbatim or outside length bounds')
        if not c.claim.strip(): errors.append('Empty claim')
    return errors

def validate_article(a,t,evidence,history,s=None):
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
        if re.search(r'https?://|\[[^\]]*\]\s*\(|<\s*/?\s*(?:script|iframe|img|div|p|a|h[1-6]|style|form|object|svg)\b',text,re.I): errors.append('Unapproved URL or HTML in generated content')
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
        cited={c.source_id for c in all_claims(a)}
        policy=source_policy(t,evidence,s); cited_policy=source_policy(t,[e for e in evidence if e.id in cited],s)
        if policy=='multi_source' and cited_policy!='multi_source': errors.append('Article claims lack independent publisher coverage')
        if policy=='official_primary_only' and cited_policy=='insufficient': errors.append('Article claims lack official primary-source coverage')
        if policy=='insufficient': errors.append('Article source policy insufficient')
        if policy=='official_primary_only' and not any(re.search(r'(chưa|không)[^.]{0,150}độc lập',x,re.I) for x in a.limitations): errors.append('Disclose lack of independent verification in limitations')
        # Stop obvious filler: repeated long paragraphs and near-identical sections.
        paragraphs=[' '.join(words(p)) for section in a.sections for p in section.markdown.split('\n\n') if len(words(p))>=35]
        if len(paragraphs)!=len(set(paragraphs)): errors.append('Repeated paragraphs')
        for i,x in enumerate(a.sections):
            if any(similarity(x.markdown,y.markdown)>.94 for y in a.sections[:i]): errors.append('Near-identical sections')
        if is_prompt_topic(t):
            if len(a.workflow_steps)<3: errors.append('Prompt workflow requires at least three complete steps')
            seen=set()
            for step in a.workflow_steps:
                if not all(x.strip() for x in (step.title,step.input,step.prompt,step.expected_output,step.validation,step.handoff)): errors.append('Incomplete prompt workflow step')
                if len(words(step.prompt))<35: errors.append('Prompt step too short to be actionable')
                if any('```' in x or '\r' in x or re.search(r'https?://|<\s*/?\s*(?:script|iframe|img|style)\b',x,re.I) for x in (step.title,step.input,step.prompt,step.expected_output,step.validation,step.handoff)): errors.append('Invalid prompt formatting or unsafe URL')
                if '\n' in step.title or len(step.title)>150: errors.append('Invalid workflow step title')
                key=' '.join(words(step.prompt))
                if key in seen: errors.append('Repeated workflow prompt')
                seen.add(key)
            # A non-workflow article can omit workflow steps; a workflow must render cleanly.

    ranges={'Product Introduction':(1200,2000),'New Feature Analysis':(800,1500),'AI News Analysis':(800,1500),'How-to Tutorial':(1500,2500),'In-depth Review':(1800,3000),'Advanced Guide':(1500,3000)}
    low,high=ranges.get(t.content_type,(600,2500))
    if not low<=count<=high: warnings.append(f'Word count {count} outside editorial guideline {low}–{high}; not a hard SEO requirement')
    if not a.limitations: errors.append('Missing limitations / verification caveats')
    d=duplicate(t,history,a)
    if d: errors.append(d)
    # Detect long copied substrings, excluding mapped excerpts from article body.
    body_words=words(' '.join(sections_text(a)))
    grams={' '.join(body_words[i:i+20]) for i in range(max(0,len(body_words)-19))}
    for e in evidence:
        src_words=words(e.text)
        if any(' '.join(src_words[i:i+20]) in grams for i in range(max(0,len(src_words)-19))): errors.append('Long verbatim source overlap'); break
    return sorted(set(errors)),warnings,count

def find_internal(t,links,fetcher):
    terms=t.primary_keyword+' '+t.product+' '+t.title
    ranked=sorted([(similarity(terms,urlsplit(u).path.replace('-',' ').replace('.html','')),u) for u in links],reverse=True)
    results=[]
    for score,u in ranked[:5]:
        if score<.15: continue
        try:
            final,_,_=fetcher.get(u)
            if urlsplit(final).hostname!=urlsplit(u).hostname: continue
            results.append(final)
        except FetchError: pass
        if len(results)>=3: break
    return results

def assemble(a,t,evidence,internal):
    index={e.id:e for e in evidence}; ids=list(dict.fromkeys(c.source_id for c in all_claims(a)))
    number={i:n+1 for n,i in enumerate(ids)}
    def cite(claims):
        nums=sorted({number[c.source_id] for c in claims if c.source_id in number})
        return '\n\n*Nguồn đối chiếu: '+', '.join(f'[{n}]' for n in nums)+'.*' if nums else ''
    parts=[a.introduction.strip()+cite(a.introduction_claims)]
    for s in a.sections: parts.extend(['## '+markdown_escape(s.heading),s.markdown.strip()+cite(s.claims)])
    if a.workflow_steps:
        parts.extend(['## Bộ prompt nhiều bước: từ ý tưởng đến sản phẩm', '*Quy trình minh họa do hệ thống đề xuất, chưa được chạy thử; hãy điều chỉnh theo công cụ và kiểm tra đầu ra từng bước.*'])
        for i,step in enumerate(a.workflow_steps,1):
            parts.extend([f'### Bước {i}: '+markdown_escape(step.title),'**Đầu vào:** '+markdown_escape(step.input),'```text\n'+step.prompt.strip()+'\n```','**Đầu ra mong đợi:** '+markdown_escape(step.expected_output),'**Kiểm tra:** '+markdown_escape(step.validation),'**Chuyển tiếp:** '+markdown_escape(step.handoff)])
    parts.extend(['## Kết luận',a.conclusion.strip()+cite(a.conclusion_claims),'## Giới hạn và lưu ý','\n'.join('- '+markdown_escape(x) for x in a.limitations)])
    if internal:
        parts.extend(['## Bài viết liên quan','\n'.join(f'- [{markdown_escape(urlsplit(u).path.split("/")[-1].replace(".html","").replace("-"," "))}](<{u}>)' for u in internal)])
    parts.append('## Nguồn tham khảo')
    for i in ids:
        e=index[i]; parts.append(f'- [{number[i]}] [{markdown_escape(e.title)}](<{e.url}>) — {markdown_escape(e.source)}; truy cập {e.accessed[:10]}.' )
    parts.append('*Bài viết được hỗ trợ bởi AI từ các nguồn công khai; cần kiểm duyệt trước khi xuất bản.*')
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
    r=report.get('review',{}); lines=['# Báo cáo chất lượng biên tập','',f"- Trạng thái: **{report['status']}**",f"- Điểm cuối: **{report['quality_score']}/100**",f"- Ngưỡng: {r.get('required_threshold','theo cấu hình')}",f"- Độ dài (đếm từ xấp xỉ): {report['word_count']}",'- Kiểm duyệt con người: chưa thực hiện. Điểm AI là chỉ báo nội bộ, không phải chứng nhận chính xác hay SEO.','', '## Điểm thành phần','| Tiêu chí | Điểm | Tối đa |','|---|---:|---:|']
    labels={'accuracy':'Độ chính xác','sources':'Chất lượng nguồn','depth':'Chiều sâu','utility':'Giá trị thực tế','originality':'Tính nguyên bản','seo':'SEO và search intent','vietnamese':'Tiếng Việt','formatting':'Định dạng'}
    for k,v in QUALITY_MAX.items(): lines.append(f"| {labels[k]} | {r.get('scores',{}).get(k,'—')} | {v} |")
    lines.extend(['','## Các vòng rà soát','| Vòng | Điểm | Lỗi chặn |','|---|---:|---:|'])
    for row in r.get('review_rounds',[]): lines.append(f"| {markdown_escape(row.get('stage',''))} | {row.get('quality_score',0)} | {len(row.get('deterministic_errors',[]))} |")
    dossier=r.get('research_dossier',{})
    lines.extend(['','## Hồ sơ nguồn',f"- Số nguồn: {dossier.get('source_count',0)}",f"- Nguồn chính thức: {dossier.get('official_count',0)}",f"- Chính sách nguồn: {r.get('source_policy','chưa ghi nhận')}",f"- Nhà xuất bản độc lập: {len(dossier.get('independent_publishers',[]))}"])
    for heading,items in [('Lỗi chặn xuất bài',report.get('errors',[])),('Cảnh báo',report.get('warnings',[])),('Vấn đề thực tế',r.get('factual_issues',[])),('Nhận xét biên tập',r.get('issues',[])),('Đề xuất cải thiện',r.get('improvements',[]))]:
        lines.extend(['','## '+heading]); lines.extend('- '+markdown_escape(x) for x in items) if items else lines.append('Không có mục được ghi nhận.')
    return '\n'.join(lines)+'\n'

def export(root,s,t,a,evidence,score,review,errors,warnings,count,internal,status='ready',brief=None):
    stamp_value=stamp(); day=datetime.now(ZoneInfo(s.timezone)).date().isoformat()
    product=slug(t.product) or 'ai-product'; article_slug=slug(a.slug or a.title) or topic_key(t)
    base=root/('output' if status=='ready' else 'rejected'); target=safe_path(base,day,product,article_slug)
    if target.exists(): target=safe_path(base,day,product,article_slug+'-'+topic_key(t)[:8])
    if target.exists(): target=safe_path(base,day,product,article_slug+'-'+digest(stamp_value)[:10])
    if target.exists(): raise FileExistsError('Output already exists; refusing overwrite')
    target.parent.mkdir(parents=True,exist_ok=True)
    temp=Path(tempfile.mkdtemp(prefix='.article-',dir=target.parent))
    meta={'title':a.title,'seo_title':a.seo_title,'slug':article_slug,'description':a.description,'category':a.category,'tags':a.tags,'blogger_labels':a.tags,'primary_keyword':(brief.seo_primary_keyword if brief and brief.seo_primary_keyword else t.primary_keyword),'secondary_keywords':(brief.seo_secondary_keywords if brief and brief.seo_secondary_keywords else t.secondary_keywords),'semantic_keywords':t.semantic_keywords,'long_tail_keywords':t.long_tail_keywords,'related_entities':t.related_entities,'user_questions':t.user_questions,'search_intent':(brief.seo_search_intent if brief and brief.seo_search_intent else t.search_intent),'content_type':t.content_type,'product_name':t.product,'product_id':product,'topic_id':topic_key(t),'event':t.event,'event_date':t.event_date or None,'release_status':t.release_status,'summary':a.summary,'generated_at':stamp_value,'publication_date':None,'last_verified_at':stamp_value,'sources':[e.url for e in evidence],'suggested_internal_links':internal,'source_policy':review.get('source_policy',source_policy(t,evidence,s)),'editorial_status':'awaiting_human_review' if status=='ready' else 'rejected','ai_assisted':True}
    report={'status':status,'topic_score':score,'quality_score':review.get('quality_score',0),'review':review,'errors':errors,'warnings':warnings,'word_count':count,'human_reviewed':False}
    try:
        if status=='ready':
            body=assemble(a,t,evidence,internal)
            if meta['source_policy']=='official_primary_only': body='*Phạm vi xác minh: bài phân tích dựa trên tài liệu chính thức, chưa có đối chiếu độc lập. Các ví dụ đề xuất chưa được thử nghiệm.*\n\n'+body
            front=yaml.safe_dump(meta,allow_unicode=True,sort_keys=False,width=120)
            # H1 is archive title only; Blogger receives body fragment.
            atomic_text(temp/'article.md','---\n'+front+'---\n\n# '+markdown_escape(a.title)+'\n\n'+body)
            atomic_text(temp/'article.html',render_html(body,{e.url for e in evidence}|set(internal)))
        else:
            atomic_json(temp/'draft.json',a.model_dump())
        atomic_json(temp/'metadata.json',meta)
        atomic_json(temp/'research.json',{'topic':t.model_dump(),'claims':[c.model_dump() for c in all_claims(a)],'limitations':a.limitations,'editorial_notes':a.editorial_notes,'research_brief':brief.model_dump() if brief else None,'dossier':dossier_info(evidence),'workflow_steps':[x.model_dump() for x in a.workflow_steps]})
        atomic_json(temp/'sources.json',[e.public() for e in evidence]); atomic_json(temp/'quality-report.json',report); atomic_text(temp/'quality-report.md',quality_markdown(report))
        os.replace(temp,target)
    finally:
        if temp.exists(): shutil.rmtree(temp)
    return target.relative_to(root).as_posix()

def history_entry(t,a,path,evidence):
    return {'topic_id':topic_key(t),'product_id':slug(t.product),'event_id':slug(t.event),'feature_id':slug(t.feature),'intent_id':slug(t.search_intent),'keyword':t.primary_keyword,'title':a.title,'slug':a.slug,'urls':[e.url for e in evidence],'fingerprint':fingerprint(' '.join(sections_text(a))),'path':path,'created_at':stamp()}
