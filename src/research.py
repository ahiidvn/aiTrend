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
