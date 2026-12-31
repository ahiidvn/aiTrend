"""Deterministic closure and publication metadata checks, not semantic SEO claims."""
import re
from .publication import fold
from .intelligence import words


def workflow_closure_errors(a):
    if not a.workflow_steps:return []
    last=fold(a.workflow_steps[-1].handoff)
    next_stage=re.search(r'\b(?:chuyen(?: tiep)? (?:sang|den|qua)|tiep tuc (?:sang|voi)|proceed to|move to|continue to)\s+(?:(?:giai doan|buoc|phase|step)\b)',last)
    terminal=re.search(r'\b(?:hoac nghiem thu|hoac ket thuc|or finish|or conclude|or sign.off|ket thuc quy trinh)\b',last)
    errors=[]
    if next_stage and not terminal:errors.append(f'Workflow closure missing at workflow_{len(a.workflow_steps)}: final handoff promises an absent next stage')
    for i,step in enumerate(a.workflow_steps,1):
        for num in re.findall(r'\b(?:buoc|step)\s+(\d+)\b',fold(step.handoff)):
            if int(num)>len(a.workflow_steps):errors.append(f'Workflow closure missing at workflow_{i}: handoff references nonexistent step {num}')
    return sorted(set(errors))


def metadata_alignment(meta,a,t,brief):
    from .editorial import plain
    from .substance import has_term
    body='\n'.join(plain(x) for x in [a.introduction,*[s.markdown for s in a.sections],a.conclusion,*a.limitations])
    headline=a.title+' '+a.seo_title;visible=headline+'\n'+body
    before=meta['primary_keyword'];original={k:list(meta[k]) for k in ('semantic_keywords','secondary_keywords','related_entities','long_tail_keywords')}
    candidates=[before,*meta['secondary_keywords'],*meta['long_tail_keywords'],t.primary_keyword]
    options=list(dict.fromkeys(x.strip() for x in candidates if x and x.strip() and len(words(x))>=2))
    options=[x for x in options if has_term(headline,x) and has_term(body,x)]
    if before and has_term(visible,before):primary=before
    elif options:primary=options[0]
    else:primary=a.seo_title or a.title
    meta['primary_keyword']=primary
    for key in ('semantic_keywords','secondary_keywords','related_entities'):
        meta[key]=list(dict.fromkeys(x for x in meta[key] if x.strip() and has_term(visible,x)))
    stop=set('cach va cua la cho voi tai ve khi nhu the nao lam sao how to with in of and the for a an'.split())
    tokens=set(words(fold(visible)))
    def query_related(q):
        qs=set(words(fold(q)))-stop
        return bool(qs and len(qs&tokens)/len(qs)>=.7)
    meta['long_tail_keywords']=list(dict.fromkeys(q for q in meta['long_tail_keywords'] if query_related(q)))
    raw_topic=' '.join([a.title,t.title,t.product,t.feature,t.angle,t.event]);topic_text=fold(raw_topic)
    ai=bool(re.search(r'\bAI\b',raw_topic) or re.search(r'\b(?:llms?|agentic|ai agents?|chatgpt|gemini|claude|copilot|prompt engineering|generative ai|tri tue nhan tao|mo hinh ngon ngu)\b',topic_text))
    if ai or t.content_type in ('AI Prompt Guide','Prompt Workflow','AI News Analysis'):lane='ai_and_prompt'
    elif a.category=='coding':lane='engineering_and_programming'
    elif t.release_status=='evergreen':lane='evergreen_technology'
    else:lane='general_technology'
    meta['editorial_lane']=lane
    return {'policy':'visible_metadata_alignment','primary_keyword_before':before,'primary_keyword_after':primary,'removed':{k:[v for v in vals if v not in meta[k]] for k,vals in original.items()},'editorial_lane':lane,'search_volume_verified':False}
