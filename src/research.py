"""Build a bounded, source-diverse research dossier; never trust URLs invented by AI."""
from urllib.parse import urlsplit
from dataclasses import replace
from .intelligence import similarity,words,jaccard,fingerprint
from .schemas import ResearchBrief
from .ai import AIError

PROMPT_TYPES={'AI Prompt Guide','Prompt Workflow'}
def is_prompt_topic(t): return t.category=='prompts' or t.content_type in PROMPT_TYPES

def publisher(e):
    if e.publisher: return e.publisher
    h=(urlsplit(e.url).hostname or '').removeprefix('www.')
    if h=='github.com': return 'github:'+urlsplit(e.url).path.strip('/').split('/')[0].lower()
    return '.'.join(h.split('.')[-2:])

def independent_sources(evidence): return len({publisher(e) for e in evidence})

PRIMARY_SCOPE={'How-to Tutorial','Technology Explained','AI Prompt Guide','Prompt Workflow','Practical Workflow','Tips & Tricks','Best Practices','Beginner Guide','Advanced Guide'}
def source_policy(t,evidence,s):
    """Multi-source preferred. Narrow primary-source analysis is allowed, never a claim of independent verification."""
    n=independent_sources(evidence)
    if n>=s.min_independent_sources and (any(e.official for e in evidence) or n>=max(3,s.min_independent_sources)):
        return 'multi_source'
    if s.allow_primary_source_articles and t.content_type in PRIMARY_SCOPE and t.release_status in ('evergreen','unknown') and any(e.official and e.reliability>=90 and len(e.text)>=1400 and len(set(words(e.text)))>=80 for e in evidence):
        return 'official_primary_only'
    return 'insufficient'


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
        normalized=' '.join(words(f.statement))
        if not normalized or normalized in statements: errors.append('Duplicate or empty research finding')
        statements.add(normalized)
        ids=set(f.evidence_ids); used.add(f.excerpt_source_id)
        if not ids or not ids<=index.keys() or f.excerpt_source_id not in ids:
            errors.append('Research finding references unknown or missing evidence'); continue
        quote=' '.join(f.excerpt.split()); body=' '.join(index[f.excerpt_source_id].text.split())
        if len(quote)<12 or len(quote.split())>20 or quote not in body: errors.append('Research evidence excerpt is not grounded')
        key=(f.excerpt_source_id,quote)
        if key in excerpts: errors.append('Research findings reuse the same evidence excerpt')
        excerpts.add(key)
    used_ev=[index[i] for i in used if i in index]
    policy=source_policy(t,evidence,s)
    if policy=='multi_source' and source_policy(t,used_ev,s)!='multi_source': errors.append('Research brief lacks independent source coverage')
    if policy=='official_primary_only' and source_policy(t,used_ev,s)=='insufficient': errors.append('Research brief must ground findings in substantive official primary source')
    if policy=='insufficient': errors.append('Research requires sufficient relevant sources')
    unique_outline={x.strip().casefold() for x in brief.outline if x.strip()}
    if len(unique_outline)<4 or not brief.reader_problem.strip() or not any(x.strip() for x in brief.practical_examples): errors.append('Research brief lacks editorial structure or practical examples')
    if not all(x.strip() for x in (brief.audience,brief.distinct_angle,brief.reader_outcome,brief.practical_scenario,brief.verification_plan)) or len({x.strip().casefold() for x in brief.must_answer if x.strip()})<2:
        errors.append('Research brief lacks concrete reader outcome, questions, scenario or verification plan')
    if not brief.seo_primary_keyword.strip() or not brief.seo_search_intent.strip(): errors.append('Research brief lacks search intent or primary keyword')
    if is_prompt_topic(t) and (not brief.workflow_goal.strip() or len(brief.workflow_plan)<3): errors.append('Prompt research requires a concrete goal and at least three workflow stages')
    return sorted(set(errors))

def dossier_info(evidence):
    return {'source_count':len(evidence),'independent_publishers':sorted({publisher(e) for e in evidence}),'official_count':sum(e.official for e in evidence),'observed_signals':[{'source_id':e.id,'type':e.signal_type,'count':e.signal,'observed_at':e.accessed,'signal_url':e.signal_url or e.url} for e in evidence if e.signal and e.signal_type]}
