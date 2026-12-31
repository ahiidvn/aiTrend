"""Build a bounded, source-diverse research dossier; never trust URLs invented by AI."""
from urllib.parse import urlsplit
from dataclasses import replace
from .intelligence import similarity,words,jaccard,fingerprint
from .schemas import ResearchBrief
from .ai import AIError
from .evidence_ids import grounded, normalized

PROMPT_TYPES={'AI Prompt Guide','Prompt Workflow'}
def is_prompt_topic(t): return t.category=='prompts' or t.content_type in PROMPT_TYPES

def publisher(e):
    if e.publisher: return e.publisher
    h=(urlsplit(e.url).hostname or '').removeprefix('www.')
    if h=='github.com': return 'github:'+urlsplit(e.url).path.strip('/').split('/')[0].lower()
    return '.'.join(h.split('.')[-2:])

def independent_sources(evidence): return len({publisher(e) for e in evidence})

PRIMARY_SCOPE={'How-to Tutorial','Technology Explained','AI Prompt Guide','Prompt Workflow','Practical Workflow','Tips & Tricks','Best Practices','Beginner Guide','Advanced Guide'}
PRIMARY_POLICIES={'official_primary_only','project_primary_only'}

def repository_key(e):
    """Owner-authored repository landing page, not a third-party GitHub issue/search."""
    u=urlsplit(e.url); parts=u.path.strip('/').split('/')
    if u.hostname!='github.com' or len(parts)!=2 or not all(parts): return None
    if publisher(e).casefold()!='github:'+parts[0].casefold(): return None
    if parts[0].casefold() in {'topics','search','marketplace','orgs','users','collections','explore','trending'}: return None
    return '/'.join(parts).casefold()

def anchor_for(t,evidence):
    return next((e for e in evidence if t.evidence_ids and e.id==t.evidence_ids[0]),None)

def substantial_primary(e):
    return len(e.text)>=1400 and len(set(words(e.text)))>=80

def source_policy(t,evidence,s):
    """A project README can substantiate a scoped guide, not independent claims.
    Independent coverage remains required for broad or comparative topics."""
    n=independent_sources(evidence); anchor=anchor_for(t,evidence)
    scoped=s.allow_primary_source_articles and t.content_type in PRIMARY_SCOPE and t.release_status in ('evergreen','unknown')
    if scoped and anchor and repository_key(anchor) and anchor.reliability>=75 and substantial_primary(anchor):
        return 'project_primary_only'
    if n>=s.min_independent_sources and (any(e.official for e in evidence) or n>=max(3,s.min_independent_sources)):
        return 'multi_source'
    if scoped and any(e.official and e.reliability>=90 and substantial_primary(e) for e in evidence):
        return 'official_primary_only'
    return 'insufficient'

def coverage_errors(t,evidence,cited,s,article=False):
    policy=source_policy(t,evidence,s)
    used_policy=source_policy(t,cited,s)
    prefix='Article claims' if article else 'Research brief'
    if policy=='multi_source' and used_policy!='multi_source':
        return [prefix+(' lack independent publisher coverage' if article else ' lacks independent source coverage')]
    if policy=='project_primary_only' and not any(e.id==t.evidence_ids[0] for e in cited):
        return [prefix+' must cite the primary project repository']
    if policy=='official_primary_only' and not any(e.official and e.reliability>=90 and substantial_primary(e) for e in cited):
        return [prefix+(' lack official primary-source coverage' if article else ' must ground findings in substantive official primary source')]
    if policy=='insufficient': return ['Article source policy insufficient' if article else 'Research requires sufficient relevant sources']
    return []

def citation_contract(t,evidence,s):
    policy=source_policy(t,evidence,s)
    return {'id_field':'id','source_policy':policy,'minimum_independent_publishers':s.min_independent_sources if policy=='multi_source' else 1,
            'require_primary_repository_id':t.evidence_ids[0] if policy=='project_primary_only' else None,
            'minimum_independent_publishers_without_official':max(3,s.min_independent_sources) if policy=='multi_source' else None,
            'require_official_document':policy=='official_primary_only' or (policy=='multi_source' and independent_sources([e for e in evidence if not e.official])<max(3,s.min_independent_sources)),
            'documents':[{'id':e.id,'publisher':publisher(e),'official':e.official,'primary_project':e.id==t.evidence_ids[0] and bool(repository_key(e)) if t.evidence_ids else False} for e in evidence]}


STOP=set('ai new the a an for with and tool tools model models prompt prompts workflow workflows using use to in of on guide how from feature features update release công cụ mới hướng dẫn và cách sử dụng tạo với các một cho'.split())
def tokens(text): return {w for w in words(text) if len(w)>2 and w not in STOP}

def match_topic(t,e):
    query=t.product+' '+t.feature+' '+t.event+' '+t.angle+' '+t.primary_keyword+' '+ ' '.join(t.related_entities)
    q=tokens(query); title=tokens(e.title); body=tokens(e.text[:10000]); product=tokens(t.product)
    overlap=len(q&title)/max(1,len(q)); coverage=len(q&body)/max(1,len(q))
    product_hit=bool(product and product<=body) or bool(product&title)
    return min(1,overlap*1.4+coverage*.4+(.22 if product_hit else 0))

def diverse_evidence(t,selected,pool,s,prevalidated=False):
    """Deduplicate syndicated text, rank relevant sources and favor independent publishers."""
    kept=[]; fingerprints=[]; urls=set(); publishers=set()
    def add(e):
        if e.url in urls or not e.text.strip() or len(e.text)<180: return False
        fp=fingerprint(e.text)
        if any(jaccard(fp,x)>=.65 for x in fingerprints): return False
        kept.append(e); fingerprints.append(fp); urls.add(e.url); publishers.add(publisher(e)); return True
    # Selected evidence is a starting point, not the whole dossier. Official items first.
    for e in (selected if prevalidated else sorted(selected,key=lambda e:(e.official,e.reliability,match_topic(t,e)),reverse=True)):
        if len(kept)>=s.max_research_sources: break
        add(e)
    remaining=[e for e in pool if e.url not in urls and (prevalidated or match_topic(t,e)>=.22 or (is_prompt_topic(t) and e.category=='prompts' and e.official and match_topic(t,e)>=.08))]
    while remaining and len(kept)<s.max_research_sources:
        remaining.sort(key=lambda e:(publisher(e) not in publishers,match_topic(t,e),e.official,e.reliability),reverse=True)
        add(remaining.pop(0))
    return kept

def validate_brief(brief,t,evidence,s):
    index={e.id:e for e in evidence}; errors=[]; used=set()
    if len(brief.findings)<3: errors.append('Research brief requires at least three distinct grounded findings')
    statements=set(); excerpts=set()
    for f in brief.findings:
        statement_key=' '.join(words(f.statement))
        if not statement_key or statement_key in statements: errors.append('Duplicate or empty research finding')
        statements.add(statement_key)
        ids=set(f.evidence_ids)
        if not ids or not ids<=index.keys() or f.excerpt_source_id not in ids:
            errors.append('Research finding references unknown or missing evidence'); continue
        quote=normalized(f.excerpt)
        if not grounded(f.excerpt,index[f.excerpt_source_id]): errors.append('Research evidence excerpt is not grounded'); continue
        from .config import fresh_only
        if fresh_only(s):
            from .claim_evidence import missing_quantities
            missing=missing_quantities(f.statement,f.excerpt)
            if missing: errors.append('Research finding quantity not supported by its cited passage: '+', '.join(missing))
        used.add(f.excerpt_source_id)
        key=(f.excerpt_source_id,quote)
        if key in excerpts: errors.append('Research findings reuse the same evidence excerpt')
        excerpts.add(key)
    used_ev=[index[i] for i in used if i in index]
    errors.extend(coverage_errors(t,evidence,used_ev,s))
    unique_outline={x.strip().casefold() for x in brief.outline if x.strip()}
    if len(unique_outline)<4 or not brief.reader_problem.strip() or not any(x.strip() for x in brief.practical_examples): errors.append('Research brief lacks editorial structure or practical examples')
    if not all(x.strip() for x in (brief.audience,brief.distinct_angle,brief.reader_outcome,brief.practical_scenario,brief.verification_plan)) or len({x.strip().casefold() for x in brief.must_answer if x.strip()})<2:
        errors.append('Research brief lacks concrete reader outcome, questions, scenario or verification plan')
    if not brief.seo_primary_keyword.strip() or not brief.seo_search_intent.strip(): errors.append('Research brief lacks search intent or primary keyword')
    from .depth import adaptive
    if adaptive(s):
        if t.content_type in PROMPT_TYPES|{'Practical Workflow'} and is_prompt_topic(t) and (not brief.workflow_goal.strip() or not any(x.strip() for x in brief.workflow_plan)):
            errors.append('Prompt research requires a concrete goal and a usable plan')
    elif is_prompt_topic(t) and (not brief.workflow_goal.strip() or len(brief.workflow_plan)<3): errors.append('Prompt research requires a concrete goal and at least three workflow stages')
    return sorted(set(errors))

def dossier_info(evidence):
    return {'source_count':len(evidence),'independent_publishers':sorted({publisher(e) for e in evidence}),'official_count':sum(e.official for e in evidence),'observed_signals':[{'source_id':e.id,'type':e.signal_type,'count':e.signal,'observed_at':e.accessed,'signal_url':e.signal_url or e.url,**({'signal_details':e.signal_details} if e.signal_details else {})} for e in evidence if e.signal and e.signal_type],**({'regional_search_matches':[{'source_id':e.id,'matches':e.signal_details['regional_search_matches']} for e in evidence if e.signal_details.get('regional_search_matches')]} if any(e.signal_details.get('regional_search_matches') for e in evidence) else {})}


# v3.2.8: research transport uses exact selectable spans rather than asking
# Gemini to repeatedly transcribe the same passages. Selection is not entailment;
# prewrite integrity and independent final source coverage still apply.
from .schemas import Strict, ResearchFinding
from pydantic import Field
from typing import Literal

class FindingReplacement(Strict):
    finding_index:int=Field(ge=0)
    statement:str
    anchor_id:str
    certainty:Literal['verified','qualified','conflicting']

class FindingRepair(Strict):
    replacements:list[FindingReplacement]


def research_anchors(evidence,context,limit_per_source=10):
    from .precision_repair import windows
    from .storage import digest
    index={e.id:e for e in evidence}; out=[]
    for row in context:
        e=index.get(row.get('id'))
        if not e: continue
        fragments=[row.get('text',''),*[x.get('passage','') for x in row.get('critical_passages',[])],*row.get('technical_passages',[]),*row.get('additional_passages',[])]
        # Each selected item is verified against original full source. Spread
        # windows across fragments so first-page boilerplate cannot monopolize.
        options=[]
        for frag in fragments:
            spans=[q for q in windows(frag,18,13,5,32) if grounded(q,e)]
            if spans: options.extend(spans[::max(1,len(spans)//4)])
        seen=set()
        for q in options:
            if q in seen: continue
            seen.add(q); out.append({'anchor_id':'@r:'+digest([e.id,q])[:20],'source_id':e.id,'excerpt':q})
            if len(seen)>=limit_per_source: break
    return out


def prepare_research_request(evidence,data,prompt,s,schema):
    from .payload import request_size
    rows=research_anchors(evidence,data.get('evidence',[]))
    selected=[]
    for row in rows:
        trial={**data,'research_anchor_registry':[*selected,row]}
        if request_size(prompt,trial,schema)+128<=s.max_input_tokens: selected.append(row)
    return {**data,'research_anchor_registry':selected}


def resolve_research_anchors(brief,data,evidence):
    anchors={x['anchor_id']:x for x in data.get('research_anchor_registry',[])}
    index={e.id:e for e in evidence}; result=brief.model_copy(deep=True)
    for f in result.findings:
        row=anchors.get(f.excerpt)
        if row and row['source_id']==f.excerpt_source_id and set(f.evidence_ids)=={row['source_id']} and grounded(row['excerpt'],index[row['source_id']]):
            f.excerpt=row['excerpt']
    return result


def finding_defects(brief,evidence):
    from .claim_evidence import missing_quantities
    index={e.id:e for e in evidence}; seen_s=set();seen_q=set(); bad={}
    for i,f in enumerate(brief.findings):
        issues=[]; statement=' '.join(words(f.statement)); quote=(f.excerpt_source_id,normalized(f.excerpt))
        if not statement or statement in seen_s: issues.append('duplicate_or_empty_statement')
        if quote in seen_q: issues.append('duplicate_excerpt')
        if not f.evidence_ids or not set(f.evidence_ids)<=index.keys() or f.excerpt_source_id not in f.evidence_ids: issues.append('unknown_evidence')
        elif not grounded(f.excerpt,index[f.excerpt_source_id]): issues.append('excerpt_not_grounded')
        elif missing_quantities(f.statement,f.excerpt): issues.append('quantity_not_grounded')
        if issues: bad[i]=issues
        else: seen_s.add(statement);seen_q.add(quote)
    return bad


def repair_findings(root,s,t,brief,evidence,ai,bounded_data,checkpoint):
    from .storage import digest
    from .intelligence import topic_key
    from .precision_repair import windows
    from .claim_evidence import missing_quantities
    from .payload import request_size
    from .evidence_ids import normalize_brief
    index={e.id:e for e in evidence}; current=brief
    for wave in (1,2):
        bad=finding_defects(current,evidence)
        valid=[index[f.excerpt_source_id] for i,f in enumerate(current.findings) if i not in bad and f.excerpt_source_id in index]
        coverage=coverage_errors(t,evidence,valid,s)
        targets=list(bad)
        # One additive finding for missing primary/independent coverage or a
        # short brief. Never discard a previously validated finding to do so.
        if coverage or len(current.findings)-len(bad)<3: targets.append(len(current.findings))
        if not targets: break
        proposals=[]
        for i in targets[:6]:
            previous=current.findings[i] if i<len(current.findings) else None
            subject=tokens(previous.statement+' '+previous.excerpt) if previous else tokens(t.title+' '+t.angle)
            primary=t.evidence_ids[0] if t.evidence_ids else None
            # Rank exact short spans per document, not translated guesses. A
            # missing primary citation gets explicit anchor options from it.
            options=[]
            for e in evidence:
                ranked=[]
                for offset,q in enumerate(windows(e.text,18,9,5,32)):
                    if grounded(q,e): ranked.append((len(subject&tokens(q)),offset,q))
                ranked.sort(key=lambda x:(-x[0],x[1]))
                for _,__,q in ranked[:4]:
                    options.append({'anchor_id':'@r:'+digest([e.id,q])[:20],'source_id':e.id,'excerpt':q})
            if i==len(current.findings) and coverage and primary and any('primary project' in x for x in coverage): options=[x for x in options if x['source_id']==primary]
            if options: proposals.append({'finding_index':i,'previous':previous.model_dump() if previous else None,'defects':bad.get(i,coverage or ['insufficient_distinct_findings']),'options':options})
        if not proposals: break
        ai.stage=f'research_finding_repair_{wave}'
        p='Repair ONLY the specified research findings. Return one replacement per finding_index, select one exact anchor_id from its own options, write a distinct narrow statement supported by that passage and use the correct certainty. No invented facts or estimates. If no adequate passage exists, omit that replacement; do not guess. A new index equal to finding count is only for a missing distinct source-backed finding. Preserve all other findings and editorial plan.'
        data={'topic':t.model_dump(),'targets':proposals,'existing_valid_findings':[f.model_dump() for i,f in enumerate(current.findings) if i not in bad],'coverage_errors':coverage,'citation_contract':citation_contract(t,evidence,s)}
        # The options are actual source text and are sufficient for a narrow
        # selection; use a bounded subset rather than repeat the whole dossier.
        while request_size(p,data,FindingRepair)+128>s.max_input_tokens and len(data['targets'])>1: data['targets']=data['targets'][:-1]
        if request_size(p,data,FindingRepair)+128>s.max_input_tokens: break
        response=ai.ask(p,data,FindingRepair,max_output=2400)
        from collections import Counter
        counts=Counter(x.finding_index for x in response.replacements)
        lookup={x['finding_index']:x for x in data['targets']}; accepted=[]; rejected=[]
        for item in sorted(response.replacements,key=lambda x:x.finding_index):
            i=item.finding_index; target=lookup.get(i)
            row=next((x for x in target['options'] if x['anchor_id']==item.anchor_id),None) if target else None
            if counts[i]!=1 or not row or not item.statement.strip() or not grounded(row['excerpt'],index[row['source_id']]) or missing_quantities(item.statement,row['excerpt']):
                rejected.append({'index':i,'reason':'invalid_id_anchor_or_quantity'}); continue
            new=current.model_copy(deep=True)
            f=ResearchFinding(statement=item.statement,evidence_ids=[row['source_id']],excerpt_source_id=row['source_id'],excerpt=row['excerpt'],certainty=item.certainty)
            if i==len(new.findings): new.findings.append(f)
            elif i in bad: new.findings[i]=f
            else: rejected.append({'index':i,'reason':'out_of_scope'}); continue
            remaining=finding_defects(new,evidence)
            if i in remaining or set(remaining)-set(bad): rejected.append({'index':i,'reason':'duplicate_or_invalid_finding'}); continue
            if i==len(current.findings) and coverage:
                newly_used=[index[f.excerpt_source_id] for j,f in enumerate(new.findings) if j not in remaining]
                if len(coverage_errors(t,evidence,newly_used,s))>=len(coverage) and len(valid)>=3: rejected.append({'index':i,'reason':'no_source_coverage_progress'}); continue
            current=new; accepted.append(i)
        ai.report.setdefault('research_finding_repairs',[]).append({'topic_id':topic_key(t),'wave':wave,'requested_indices':list(lookup),'accepted_indices':accepted,'rejection_details':rejected,'remaining_errors':validate_brief(current,t,evidence,s)})
        checkpoint(root,ai.run_id,t,evidence,ai.stage,response,ai.report,validate_brief(current,t,evidence,s))
        if not validate_brief(current,t,evidence,s): break
        if not accepted:
            discard=getattr(ai,'discard_last_cached_response',None)
            if discard: discard()
            break
    return current
