"""Independent, fail-closed release audit over the actual manuscript.

No model verdict alone is a publication certificate. Each unit is enumerated by
code, exact article and source spans are checked, and the audit is bound to the
manuscript, topic, reader questions and source snapshots. Entailment is still a
semantic assessment, not an independent real-world product test.
"""
from collections import Counter
import re
from typing import Literal
from pydantic import ValidationError, Field
from .schemas import Strict
from .storage import digest, stamp
from .integrity import article_manifest
from .evidence_ids import normalized
from .publication import fold
from .intelligence import words
from .claim_evidence import missing_quantities, material_quantity_spans, quantity_signatures, action_defects, write_action_present, write_supports_claim, evidence_options, targeted_context, privacy_guarantee_defects, command_effect_defects
from .ai import PayloadTooLarge, AIError, QuotaExhausted, RateLimited, RequestBudget, ProviderUnavailable,InvalidRequest,CandidateBudget

POLICY='strict-release-3.3.2'
GATES={
 'feature_scope':'Every material feature has precise capability, geography, language, account, release and prerequisite boundaries; if unknown, narrow the claim and give a usable manual alternative when relevant. Base product availability is not feature availability.',
 'privacy':'For sensitive or connected data, explain what is accessed, who may access it, permission/consent, how to disconnect or manage access, minimization and meaningful limitations. Do not invent policy; cite specific documentation.',
 'source_coverage':'Every material assertion, including assertions not mapped by the writer, is supported by appropriate source text; no AI summary as sole evidence, no extrapolation from recommendation to execution. Official promotional posts alone cannot establish undocumented technical details.',
 'reader_intent':'Answer every research and topic question, or explicitly narrow misleading promises before release. A usable example or concrete decision method, including conditions and failure handling.',
 'information_gain':'Each section adds distinct useful knowledge or reasoning; no paraphrase padding, circular conclusions, fake experience or repetitive caveats.',
 'editorial_quality':'Natural expert Vietnamese, precise terms, coherent enumerations, no internal QA jargon, no misleading headline, no manufactured experience.',
 'practical_validation':'Directly copyable prompts with relevant inputs and expected output, observable checks and alternative paths. Distinguish documented manual instructions, illustration, Gemini text trial and target execution. No unsupported external actions.',
 'topic_and_seo':'Distinguish new article/use case from release/update/trend. Match title, summary, query intent and article; no invented popularity or search volume; relevant keyword and entity metadata.'
}
class ClaimCheck(Strict):
    article_excerpt:str
    kind:Literal['capability','availability','privacy','other']
    operation:Literal['read','analyze','plan','write','none']
    verdict:Literal['supported','unsupported','overstated','uncertain']
    source_id:str
    source_excerpt:str
    reason:str
    correction:str
    statement_class:Literal['factual_claim','documented_instruction']='factual_claim'

class EditorialStatement(Strict):
    article_excerpt:str
    kind:Literal['editorial_inference','editorial_recommendation','hypothetical_example']
    reason:str

class UnitCheck(Strict):
    unit_id:str
    verdict:Literal['pass','revise']
    classification:Literal['factual','mixed','editorial']
    claims:list[ClaimCheck]
    editorial_statements:list[EditorialStatement]=Field(default_factory=list)
    reason:str
    correction:str

class GateCheck(Strict):
    gate_id:str
    verdict:Literal['pass','revise','not_applicable']
    block_id:str
    article_excerpt:str
    source_id:str
    source_excerpt:str
    reason:str
    correction:str

class SEOProfile(Strict):
    product_name:str=''
    subject_name:str=''
    subject_kind:Literal['product','technology','method','concept','person','event','topic']='product'
    topic_kind:Literal['use_case','practical_guide','technical_explainer','news_article','release','feature_update','trend','comparison']
    semantic_keywords:list[str]
    long_tail_keywords:list[str]
    related_entities:list[str]
    rationale:str

class FeatureScope(Strict):
    name:str
    block_id:str
    article_excerpt:str
    source_id:str
    source_excerpt:str
    vietnam:Literal['supported','restricted','unknown','not_relevant']
    geography:str
    language:str
    account:str
    rollout:str
    prerequisites:str
    data_access:str
    alternative:str
    verdict:Literal['pass','revise']
    reason:str

# The wire contracts are disjoint. ReleaseBatch is the persisted, resolved
# record only, not a provider response schema.
class UnitAuditResponse(Strict):
    units:list[UnitCheck]

class ClaimAnchorDecision(Strict):
    claim_id:str
    verdict:Literal['supported','unsupported','overstated','uncertain']
    anchor_id:str
    reason:str
    correction:str

class ClaimAnchorResponse(Strict):
    claims:list[ClaimAnchorDecision]

class GateAuditResponse(Strict):
    gates:list[GateCheck]

class FeatureAuditResponse(Strict):
    features:list[FeatureScope]

class SEOAuditResponse(Strict):
    seo:SEOProfile

class SEOEntityDecision(Strict):
    index:int
    anchor_id:str
    rationale:str

class SEOEntityResponse(Strict):
    entities:list[SEOEntityDecision]

class ReleaseBatch(Strict):
    units:list[UnitCheck]
    gates:list[GateCheck]
    seo:SEOProfile|None=None
    features:list[FeatureScope]=Field(default_factory=list)

# Intentionally narrow deterministic cues. Broader assertions are still subject
# to independent semantic review of every paragraph, even if no cue matches.
STRONG=re.compile(r'\b(?:co kha nang|cho phep|tu dong|da (?:ra mat|phat hanh|mo truy cap)|chi kha dung|ho tro qua|ket noi (?:truc tiep|cac ung dung|tai khoan|du lieu)|truy cap du lieu|phan tich cac giao dich|phan tich du lieu giao dich)\b')
SENSITIVE=re.compile(r'\b(?:du lieu ca nhan|thong tin ca nhan|tai khoan ngan hang|du lieu tai chinh|du lieu suc khoe|google wallet|plaid|personal intelligence|giao dich tai chinh|ket noi tai khoan|rieng tu)\b')
FEATURE=re.compile(r'\b(?:ai mode|personal intelligence|canvas|google calendar|google wallet|plaid|ket noi tai khoan|tich hop|quyen truy cap|chi kha dung|kha dung tai|rollout|preview)\b')
WRITE_ART=re.compile(r'\b(?:tu dong (?:them|cap nhat|xoa|huy|thay doi|gui|dat|dong bo)|(?:them|cap nhat|xoa|huy|thay doi|gui|dat) (?:truc tiep|tu dong)|ket noi lich trinh nay truc tiep)\b')
WRITE_SOURCE=re.compile(r'\b(?:add|adds|adding|create|creates|creating|write|writes|update|updates|updating|delete|cancel|send|book|slot|schedule|sync|modify|them|cap nhat|xoa|huy|gui|dong bo)\b',re.I)
AUTO_SOURCE=re.compile(r'\b(?:automatic(?:ally)?|auto[- ]?sync|without (?:manual|user)|tu dong)\b',re.I)


def material_spans(text):
    # Explicit caveats or hypothetical instructions are not asserted capabilities.
    # The semantic auditor still reads them and can reject misleading conditions.
    out=[]
    for part in re.split(r'(?<=[.!?])\s+|\n+',text):
        v=fold(part)
        if not STRONG.search(v): continue
        if re.match(r'^(?:hay|dung|khong nen|can kiem tra|kiem tra|chua xac nhan|khong gia dinh|neu )\b',v.strip()) or re.search(r'\b(?:chua xac nhan|khong can khang dinh|khong mac dinh|khong gia dinh|khong dong nghia)\b',v): continue
        out.append(part)
    return out


def atomic_material_spans(text):
    """Exact clause anchors for explicit factual premises in mixed sentences.

    Keep the whole original sentence for all other assertions. Do not remove
    conditions, negatives or numerical modifiers. The independent reviewer
    still reads the complete unit and detects other unmapped propositions.
    """
    for span in material_spans(text):
        # Vietnamese first-person framing without an independent proposition.
        m=re.match(r'(?i)^\s*(?:điều (?:mình|tôi) quan tâm (?:là|chính là) (?:cách )?|(?:mình|tôi) (?:nhận thấy|cho rằng|nghĩ rằng)\s+)',span)
        tail=span[m.end():] if m else span
        core=tail if m and STRONG.search(fold(tail)) and len(normalized(tail))>=12 else span
        # Split independently asserted coordinated capabilities. Keep original
        # characters and avoid splitting on a conjunction with no new cue.
        parts=re.split(r'(?i)(?:;\s*|,?\s+và\s+)(?=(?:có khả năng|cho phép|tự động|hỗ trợ qua|kết nối trực tiếp|truy cập dữ liệu)\b)',core)
        if len(parts)>1 and all(STRONG.search(fold(part)) and len(normalized(part))>=12 for part in parts):
            yield from parts
        else: yield core


def material_mapped(span,claims):
    # A substring containing only an opinion prefix or entity name cannot
    # cover a material action. Full sentence or exact material clause accepted.
    v=normalized(span)
    return any((v in normalized(c.article_excerpt)) or (normalized(c.article_excerpt) in v and STRONG.search(fold(c.article_excerpt)) and len(normalized(c.article_excerpt).split())>=max(4,len(v.split())//2)) for c in claims if c.article_excerpt)


def units(article):
    """Enumerate every reader-facing block; retain all text, including prompts/code."""
    out=[]
    for block in article_manifest(article)['blocks']:
        key=block['block_id']; text=block['text']
        # Workflow is a single contextual unit: input, expected result and
        # handoff must be interpreted together. Other paragraphs stay distinct.
        chunks=[text] if key.startswith('workflow_') or key in ('metadata','limitations') else re.split(r'\n\s*\n',text)
        for i,p in enumerate(chunks,1):
            if not p.strip(): continue
            v=fold(p)
            out.append({'unit_id':f'{key}:{i}','block_id':key,'text':p,
                        'material_cue':bool(material_spans(p) and not key.startswith('workflow_')),
                        'sensitive_cue':bool(SENSITIVE.search(v)), 'feature_cue':bool(FEATURE.search(v))})
    return out


def named_features(article,evidence):
    """Deterministically inventory explicit vendor feature names and restrictions.

    The reviewer must add other material subfeatures, including unfamiliar
    names; this inventory is a minimum, not a product-wide knowledge base.
    """
    from .evidence_release import restrictions
    manuscript=fold(' '.join(x['text'] for x in units(article)))
    # Known product-family names are detection hints only. Availability values
    # are always taken from currently fetched documentation, not this list.
    names=['AI Mode','Personal Intelligence','Canvas','Google Calendar','Google Wallet','Plaid','Google Drive'] if 'ai mode' in manuscript or 'personal intelligence' in manuscript else []
    names+= [r['entity'] for r in restrictions(evidence)]
    selected={}
    for n in names:
        name=fold(n)
        aliases=[name]
        if name.startswith('google ') and name.split()[-1] in ('calendar','wallet','drive'): aliases.append(name.split()[-1])
        if any(re.search(r'(?<!\w)'+re.escape(v)+r'(?!\w)',manuscript) for v in aliases): selected.setdefault(name,n)
    return list(selected.values())


def invalid_feature_name(name,article,evidence,required=()):
    value=fold(name).strip()
    if value in {fold(x).strip() for x in required}: return False
    headlines={fold(x).strip() for x in [article.title,article.seo_title,*[e.title for e in evidence]] if len(words(x))>=6}
    return bool(value and value in headlines)


def seo_subject_context(article,topic,evidence):
    from .research import repository_key
    repo=any(repository_key(e) for e in evidence)
    preference='product_or_specific_technology' if repo or topic.content_type in ('Product Introduction','New Feature Analysis','Product Comparison','Free Alternatives','In-depth Review') else 'actual_subject_not_publisher'
    manuscript=' '.join(r['text'] for r in units(article)); corpus=fold(manuscript+' '+' '.join(e.title+' '+e.text for e in evidence))
    names=[topic.product,*topic.related_entities,article.title,article.seo_title,*[x.heading for x in article.sections],*[e.title for e in evidence]]
    for text in (manuscript,*[e.title for e in evidence]):
        names.extend(re.findall(r'(?<!\w)[A-Z][\w.-]*(?:[ -][A-Z][\w.-]*){0,4}',text))
    out=[]; seen=set()
    for n in names:
        f=fold(n).strip()
        if len(f)<3 or f in seen or f not in corpus: continue
        seen.add(f);out.append(n)
        if len(out)>=35:break
    # Concepts may be lower-case or Vietnamese. Keep only literal phrases
    # from the manuscript/dossier, not a generated keyword inventory.
    for n in [topic.primary_keyword,*topic.secondary_keywords] if hasattr(topic,'secondary_keywords') else [topic.primary_keyword]:
        f=fold(n).strip()
        if len(f)>=3 and f not in seen and f in corpus: out.append(n);seen.add(f)
    registry=[{'anchor_id':'@e:'+digest(fold(n))[:20],'text':n} for n in out]
    # Central subject candidates must occur in the manuscript; source-only
    # titles are eligible only as related entities, never as subject options.
    subjects=[n for n in out if fold(n).strip() in fold(manuscript)]
    subject_registry=[{'anchor_id':'@subject:'+digest(fold(n))[:20],'text':n} for n in subjects]
    return {'subject_registry':subject_registry,'subject_candidates':subjects,'subject_types':['product','technology','method','concept','person','event','topic'],'preference':preference,'literal_subject_and_entity_candidates':subjects,'entity_registry':registry,'policy':'exact_subject_and_entities_no_invented_product_or_search_volume'}


def identity(article,topic,brief,evidence):
    return {'policy':POLICY,'article_digest':digest(article.model_dump()),
            'topic_digest':digest(topic.model_dump()),'brief_digest':digest(brief.model_dump()) if brief else None,
            'evidence_digest':digest([(e.public(),digest(e.text)) for e in evidence])}


def local_issues(article):
    """Detect observable defects, not arbitrary keyword-density/style scoring."""
    result=[]
    for i,s in enumerate(article.workflow_steps,1):
        if s.kind=='ai_prompt' and re.match(r'^\s*(?:hay\s+)?(?:yeu cau|bao|noi voi)\s+[^:\n]{2,80}:',fold(s.prompt)):
            result.append({'code':'INDIRECT_PROMPT','block_id':f'workflow_{i}','reason':'Prompt contains a meta instruction rather than the directly copyable request.'})
    # Detect the concrete enumeration defect in the v3.2.4 incident, without
    # imposing fixed steps on every article. Review other numbering semantically.
    for i,s in enumerate(article.sections,1):
        v=fold(s.markdown)
        if re.search(r'\b(?:gom|bao gom|quy trinh)\s+(?:ba|3)\s+buoc\b',v) and re.search(r'\b(?:thu hai|buoc 2)\b',v) and not re.search(r'\b(?:thu ba|buoc 3|cuoi cung|sau cung|buoc cuoi)\b',v):
            result.append({'code':'INCOMPLETE_ENUMERATION','block_id':f'section_{i}','reason':'Promises three steps but never identifies a third step.'})
    return result


def _quote(value,text):
    q=normalized(value)
    return len(q)>=12 and len(q)<=1800 and q in normalized(text)


def _issues(article,evidence,rows,batches,expected_gates):
    index={e.id:e for e in evidence}; byunit={r['unit_id']:r for r in rows}; blocks={x['block_id']:x['text'] for x in article_manifest(article)['blocks']}
    out=[]
    def err(code,block,reason,correction='',**details):
        out.append({'code':code,'block_id':block,'reason':reason,'correction':correction,**details})
    uc=[x for b in batches for x in b.units]; gc=[x for b in batches for x in b.gates]
    if Counter(x.unit_id for x in uc)!=Counter(byunit.keys()):
        counts=Counter(x.unit_id for x in uc); missing=sorted(set(byunit)-set(counts)); unexpected=sorted(set(counts)-set(byunit)); duplicates=sorted(k for k,v in counts.items() if v>1)
        err('UNIT_COVERAGE','metadata',f'Missing={missing}; duplicate={duplicates}; unknown={unexpected} manuscript unit decisions.')
    if Counter(x.gate_id for x in gc)!=Counter(expected_gates): err('GATE_COVERAGE','metadata','Missing, duplicate or unknown mandatory gate decisions.')
    for x in uc:
        row=byunit.get(x.unit_id)
        if not row: continue
        block=row['block_id']
        if len(words(x.reason))<5: err('UNIT_RATIONALE',block,'Unit rationale is empty or generic.')
        if x.verdict!='pass': err('UNIT_REVISION',block,x.reason,x.correction)
        if (x.classification!='editorial' or row['material_cue']) and not x.claims:
            err('UNMAPPED_MATERIAL_CLAIM',block,'Material factual content lacks a source-mapped assertion.', 'Map all factual assertions or revise the prose to a clearly qualified recommendation.')
        if row['material_cue']:
            for span in atomic_material_spans(row['text']):
                if not material_mapped(span,x.claims):
                    err('UNMAPPED_CAPABILITY_SENTENCE',block,'Explicit material assertion has no matching claim excerpt.',span[:400],unit_id=x.unit_id,missing_span=span,span_start=row['text'].find(span),span_end=row['text'].find(span)+len(span))
        if not block.startswith('workflow_'):
            for span in material_quantity_spans(row['text']):
                covered=set().union(*(quantity_signatures(c.article_excerpt) for c in x.claims if _quote(c.article_excerpt,span)))
                if quantity_signatures(span)-covered: err('UNMAPPED_QUANTITY_SENTENCE',block,'Material quantity has no matching claim excerpt.',span[:400],unit_id=x.unit_id,missing_span=span,span_start=row['text'].find(span),span_end=row['text'].find(span)+len(span))
        if x.classification=='editorial' and x.claims: err('INCONSISTENT_CLASSIFICATION',block,'Editorial-only unit contains declared factual claims.')
        for e in x.editorial_statements:
            if not _quote(e.article_excerpt,row['text']) or len(words(e.reason))<5:
                err('EDITORIAL_STATEMENT_ANCHOR',block,'Editorial statement lacks a precise manuscript anchor or specific explanation.')
            if any(normalized(e.article_excerpt)==normalized(c.article_excerpt) for c in x.claims):
                err('INCONSISTENT_CLASSIFICATION',block,'Same exact assertion labelled both factual and editorial.',e.article_excerpt,unit_id=x.unit_id,missing_span=e.article_excerpt)

        if len({normalized(c.article_excerpt) for c in x.claims})!=len(x.claims): err('DUPLICATE_CLAIM',block,'Duplicate claim anchors do not establish coverage.')
        for c in x.claims:
            if c.verdict!='supported': err('UNSUPPORTED_CLAIM',block,c.reason,c.correction)
            if not _quote(c.article_excerpt,row['text']): err('CLAIM_ARTICLE_ANCHOR',block,'Claim excerpt does not occur in the reviewed unit.'); continue
            if len(words(c.reason))<5: err('CLAIM_RATIONALE',block,'Missing substantive claim reasoning.')
            if c.verdict!='supported': continue
            source=index.get(c.source_id)
            if not source or not _quote(c.source_excerpt,source.text): err('CLAIM_SOURCE_ANCHOR',block,'Supporting evidence is missing or not a contiguous source span.'); continue
            # A literal source action is necessary, not sufficient, for a write
            # claim. The semantic reviewer must check the object and mechanism.
            cv=fold(c.article_excerpt); sv=fold(c.source_excerpt)
            missing=missing_quantities(c.article_excerpt,c.source_excerpt)
            if missing: err('CLAIM_QUANTITY_ANCHOR',block,'Cited passage does not contain matching typed quantities: '+', '.join(missing),c.article_excerpt,unit_id=x.unit_id,missing_span=c.article_excerpt,source_id=c.source_id)
            actions=action_defects(c.article_excerpt,c.source_excerpt) if c.operation=='write' or c.kind=='capability' else []
            if actions: err('CLAIM_ACTION_ANCHOR',block,'Cited passage does not establish requested action/output: '+', '.join(actions),c.article_excerpt,unit_id=x.unit_id,missing_span=c.article_excerpt,source_id=c.source_id)
            if (c.operation=='write' or WRITE_ART.search(cv)) and not write_supports_claim(c.article_excerpt,c.source_excerpt,c.statement_class): err('READ_TO_WRITE',block,'Source quote does not describe a write/execute action.', 'Narrow to the documented action or add appropriate evidence.',unit_id=x.unit_id,missing_span=c.article_excerpt,source_id=c.source_id)
            effect_defects=command_effect_defects(c.article_excerpt,c.source_excerpt)
            if effect_defects: err('CLAIM_EFFECT_ENTAILMENT',block,'Documented action does not establish the claimed result: '+', '.join(effect_defects),c.article_excerpt,unit_id=x.unit_id,missing_span=c.article_excerpt)
            privacy_defects=privacy_guarantee_defects(c.article_excerpt,c.source_excerpt)
            if privacy_defects: err('CLAIM_PRIVACY_ENTAILMENT',block,'Strong privacy assertion lacks specific supporting language: '+', '.join(privacy_defects),c.article_excerpt,unit_id=x.unit_id,missing_span=c.article_excerpt)
            if WRITE_ART.search(cv) and re.search(r'\btu dong\b',cv) and not AUTO_SOURCE.search(sv): err('AUTOMATION_EXTRAPOLATION',block,'Automatic execution is not established by the cited passage.', 'Remove automatic execution or cite explicit documentation.')
    required_features=named_features(article,evidence)
    feature=bool(required_features) or any(x['feature_cue'] for x in rows) or any(c.kind in ('capability','availability') for x in uc for c in x.claims)
    sensitive=any(x['sensitive_cue'] and (x['feature_cue'] or x['material_cue']) for x in rows)
    for x in gc:
        block=x.block_id if x.block_id in blocks else 'metadata'
        if x.block_id not in blocks or len(words(x.reason))<5 or not _quote(x.article_excerpt,blocks.get(x.block_id,'')):
            err('GATE_ARTICLE_ANCHOR',block,'Gate '+x.gate_id+' lacks a traceable manuscript passage and rationale.')
        if x.verdict=='revise': err('GATE_'+x.gate_id.upper(),block,x.reason,x.correction)
        if x.verdict=='not_applicable' and (x.gate_id not in ('privacy','feature_scope','practical_validation') or (x.gate_id=='privacy' and sensitive) or (x.gate_id=='feature_scope' and feature) or (x.gate_id=='practical_validation' and article.workflow_steps)):
            err('INVALID_NOT_APPLICABLE',block,'Mandatory or triggered gate cannot be marked not applicable: '+x.gate_id)
        if x.source_id or x.source_excerpt or (x.verdict=='pass' and ((x.gate_id=='privacy' and sensitive) or (x.gate_id=='feature_scope' and feature))):
            source=index.get(x.source_id)
            if not source or not _quote(x.source_excerpt,source.text): err('GATE_SOURCE_ANCHOR',block,'Gate '+x.gate_id+' lacks grounded documentation.')
        if x.gate_id=='privacy' and x.verdict=='pass':
            missing=privacy_guarantee_defects(x.reason+' '+x.article_excerpt,x.source_excerpt)
            if missing: err('GATE_PRIVACY_ENTAILMENT',block,'Privacy rationale or manuscript asserts a guarantee absent from the selected source: '+', '.join(missing),'Reassess actual data handling; cite specific documentation or acknowledge uncertainty. Do not invent a policy.')

    scopes=[f for b in batches for f in b.features]
    scope_names=[fold(f.name) for f in scopes]
    if len(scope_names)!=len(set(scope_names)):
        err('FEATURE_SCOPE_DUPLICATE','metadata','Duplicate feature records do not establish coverage.')
    for name in required_features:
        if fold(name) not in scope_names:
            err('FEATURE_SCOPE_MISSING','metadata','No independent feature-specific conditions for '+name,'Research and qualify the exact feature, or remove its recommendation.')
    for f in scopes:
        if invalid_feature_name(f.name,article,evidence,required_features):
            err('FEATURE_INVENTORY_IDENTITY','metadata','An article headline is not a named product feature.')
        key=f.block_id if f.block_id in blocks else 'metadata'
        source=index.get(f.source_id)
        if not _quote(f.article_excerpt,blocks.get(f.block_id,'')) or len(words(f.reason))<5:
            err('FEATURE_SCOPE_ANCHOR',key,'Feature '+f.name+' has no exact manuscript passage or adequate rationale.')
        if not source or not _quote(f.source_excerpt,source.text):
            err('FEATURE_SCOPE_SOURCE',key,'Feature '+f.name+' has no exact supporting documentation.')
        if not all(getattr(f,k).strip() for k in ('name','geography','language','account','rollout','prerequisites','data_access','alternative')):
            err('FEATURE_SCOPE_INCOMPLETE',key,'Feature '+f.name+' lacks an explicit condition or unknown/not-applicable explanation.')
        if f.verdict!='pass':
            err('FEATURE_SCOPE_REVISION',key,f.reason,'Narrow the feature claim, qualify its access/data limits and provide a usable alternative when needed.')
        # If a documented geography restriction is explicit, a positive VN
        # label or absence of a local caveat must not contradict the source.
        from .evidence_release import restrictions
        relevant=[r for r in restrictions(evidence) if fold(r['entity'])==fold(f.name)]
        for r in relevant:
            if re.search(r'\b(?:the us|the u\.s\.|united states)\b',fold(r['passage'])) and f.vietnam=='supported':
                err('FEATURE_SCOPE_CONFLICT',key,'Vietnam supported label conflicts with a US-scoped document for '+f.name)
    profiles=[b.seo for b in batches if b.seo is not None]
    if len(profiles)!=1:
        err('SEO_PROFILE_COVERAGE','metadata','Exactly one independently reviewed SEO profile is required.')
    else:
        profile=profiles[0]
        manuscript=fold(' '.join(x['text'] for x in rows))
        corpus=manuscript+' '+fold(' '.join(e.title+' '+e.text for e in evidence))
        subject=profile.subject_name.strip() or profile.product_name.strip()
        if not subject or fold(subject) not in corpus or len(words(profile.rationale))<5:
            err('SEO_PRODUCT_IDENTITY','metadata','SEO central subject identity or rationale is not grounded.')
        if profile.subject_kind!='product' and (not profile.subject_name.strip() or fold(subject) not in manuscript):
            err('SEO_SUBJECT_SCOPE','metadata','Non-product subject must be explicitly present in the reader-facing manuscript.')
        if profile.subject_kind!='product' and profile.product_name.strip():
            err('SEO_SUBJECT_SCOPE','metadata','Non-product profile must not invent a product identity.')
        for field in ('semantic_keywords','long_tail_keywords','related_entities'):
            vals=getattr(profile,field)
            if not vals or any(not x.strip() for x in vals) or len({fold(x) for x in vals})!=len(vals):
                err('SEO_PROFILE_INCOMPLETE','metadata','Missing, blank or duplicate values in '+field)
        invalid=[(i,x) for i,x in enumerate(profile.related_entities) if x.strip() and fold(x) not in corpus]
        if invalid:
            err('SEO_ENTITY_UNGROUNDED','metadata','Related entity not found in manuscript or source context: '+str([(i,x[:120]) for i,x in invalid]))
    return out


def validate_record(record,article,topic,brief,evidence):
    """Recompute coverage and evidence checks at the final atomic export."""
    if not isinstance(record,dict) or any(record.get(k)!=v for k,v in identity(article,topic,brief,evidence).items()):
        return [{'code':'MISSING_OR_STALE_RELEASE_AUDIT','block_id':'metadata','reason':'Missing independent release audit or manuscript/topic/brief/source digest mismatch.'}]
    try: batches=[ReleaseBatch.model_validate(x) for x in record['batches']]
    except (KeyError,TypeError,ValueError,ValidationError): return [{'code':'INVALID_RELEASE_RECORD','block_id':'metadata','reason':'Independent audit schema invalid.'}]
    found=local_issues(article)+_issues(article,evidence,units(article),batches,GATES.keys())+topic_issues(topic,batches)
    if record.get('passed') is not True or record.get('issues') or not record.get('verified_at'):
        found.append({'code':'RELEASE_AUDIT_NOT_PASSED','block_id':'metadata','reason':'Independent release audit has not passed.'})
    return found


def topic_issues(topic,batches):
    out=[]
    for b in batches:
        if b.seo and b.seo.topic_kind in ('release','feature_update') and (not topic.event_date or topic.release_status in ('unknown','evergreen','rumor')):
            out.append({'code':'UNCONFIRMED_RELEASE_LABEL','block_id':'metadata','reason':'New source date does not establish an actual release or update.', 'correction':'Classify the supported use case or explainer, not an unconfirmed release.'})
    return out


# Only record-contract defects are eligible for a same-manuscript retry. A
# negative semantic judgment is never silently removed by a positive retry.
AUDIT_CODES=frozenset({'UNIT_COVERAGE','GATE_COVERAGE','UNIT_RATIONALE','CLAIM_RATIONALE',
 'CLAIM_ARTICLE_ANCHOR','CLAIM_SOURCE_ANCHOR','CLAIM_QUANTITY_ANCHOR','CLAIM_ACTION_ANCHOR','READ_TO_WRITE','GATE_ARTICLE_ANCHOR','GATE_SOURCE_ANCHOR',
 'GATE_PRIVACY_ENTAILMENT','UNMAPPED_MATERIAL_CLAIM','UNMAPPED_CAPABILITY_SENTENCE','UNMAPPED_QUANTITY_SENTENCE','INCONSISTENT_CLASSIFICATION',
 'DUPLICATE_CLAIM','EDITORIAL_STATEMENT_ANCHOR','FEATURE_INVENTORY_IDENTITY','SEO_SUBJECT_SCOPE','FEATURE_SCOPE_MISSING','FEATURE_SCOPE_DUPLICATE','FEATURE_SCOPE_ANCHOR',
 'FEATURE_SCOPE_SOURCE','FEATURE_SCOPE_INCOMPLETE','SEO_PROFILE_COVERAGE','SEO_PRODUCT_IDENTITY',
 'SEO_PROFILE_INCOMPLETE','SEO_ENTITY_UNGROUNDED','RELEASE_AUDIT_INCOMPLETE','INVALID_NOT_APPLICABLE',
 'AUDIT_UNEXPECTED_RECORD','AUDIT_NEGATIVE_CONFLICT'})


def audit_contract_issue(issue):
    return issue.get('code') in AUDIT_CODES


def content_issues(record):
    return [x for x in record.get('issues',[]) if not audit_contract_issue(x)]


# Only reader-facing, evidence-sensitive unit defects are eligible for a bounded
# semantic alternative. Missing coverage/IDs/gate-only rationale are not reasons
# to rewrite an otherwise good article.
ESCALATABLE=frozenset({'READ_TO_WRITE','CLAIM_ACTION_ANCHOR','CLAIM_QUANTITY_ANCHOR',
    'UNMAPPED_MATERIAL_CLAIM','UNMAPPED_CAPABILITY_SENTENCE','UNMAPPED_QUANTITY_SENTENCE','INCONSISTENT_CLASSIFICATION'})

def unresolved_content_targets(record):
    out=[]
    for unit_id,entry in record.get('unresolved_records',{}).get('unit_batch',{}).items():
        for detail in entry.get('details',[]):
            if detail.get('code') not in ESCALATABLE: continue
            block=unit_id.split(':',1)[0]
            if detail.get('block_id')!=block: continue
            row={**detail,'unit_id':unit_id,'repair_type':'unresolved_evidence_or_classification',
                 'reason':'Audit recovery exhausted: independently inspect this exact assertion; repair unsupported scope or clarify the factual/editorial boundary, not the reviewer label. '+detail.get('reason','')}
            if not row.get('missing_span'):
                row['candidate_claims']=[c.get('article_excerpt','') for c in (entry.get('record') or {}).get('claims',[])]
            out.append(row)
    return out


def repairable_content_issues(record):
    return [*content_issues(record),*unresolved_content_targets(record)]


def _negative(record):
    return getattr(record,'verdict',None)=='revise' or any(c.verdict!='supported' for c in getattr(record,'claims',[]))


def run_audit(root,s,t,a,ev,brief,ai,bounded_data,checkpoint):
    from .audit_anchors import prepare, resolve
    from .ai import OutputTruncated
    from .intelligence import topic_key
    from .payload import request_size
    exact=identity(a,t,brief,ev)
    for prior in reversed(ai.report.get('strict_release_audits',[])):
        if prior.get('topic_id')==topic_key(t) and prior.get('passed') is True and all(prior.get(k)==v for k,v in exact.items()) and not validate_record(prior,a,t,brief,ev):
            ai.report.setdefault('audit_reuses',[]).append({'topic_id':topic_key(t),'article_digest':exact['article_digest'],'policy':'same_run_exact_validated_digest'})
            return prior,[]
    manuscript=article_manifest(a)
    # Replay artifact: exact current-run source snapshot/manuscript, keyed by
    # identity. No request headers, API credentials, or past drafts are read.
    replay_key=digest(exact)[:20]
    if replay_key not in ai.report.setdefault('release_replay_keys',[]):
        checkpoint(root,ai.run_id,t,ev,'release_replay_'+replay_key,{'identity':exact,'manuscript':a.model_dump(),'brief':brief.model_dump(),'evidence':[{'metadata':e.public(),'text':e.text} for e in ev]},ai.report)
        ai.report['release_replay_keys'].append(replay_key)
    rows=units(a); required=named_features(a,ev)
    p=(root/'prompts'/'strict_release.md').read_text(encoding='utf-8')
    failures=local_issues(a); batches=[]; telemetry=[]; serial=0; interrupted_stage=None; unresolved_records={}
    unit_records=[]; gate_records=[]; feature_records=[]; seo_records=[]
    # Same-run exact article/topic/brief/dossier only. Never read disk caches or
    # historical checkpoints. Revalidate every retained record and preserve
    # negative judgments. A changed manuscript receives a fresh holistic audit.
    prior=next((x for x in reversed(ai.report.get('strict_release_audits',[])) if x.get('topic_id')==topic_key(t) and all(x.get(k)==v for k,v in exact.items())),None)
    seed=None
    if prior:
        try: seed=ReleaseBatch.model_validate(prior['batches'][0])
        except (KeyError,IndexError,TypeError,ValueError): seed=None
    if seed:
        failures.extend(x for x in prior.get('issues',[]) if x.get('code')=='AUDIT_NEGATIVE_CONFLICT')
    inventory_complete=bool(seed and prior.get('feature_inventory_complete'))
    # Unit-local records can survive a different article digest ONLY when
    # their exact text, mapped claims, topic, brief and dossier are unchanged.
    # Every holistic gate, SEO and feature inventory is independently rerun
    # after any manuscript edit. No cross-run state/cache is consulted.
    unit_digests={r['unit_id']:digest([POLICY,exact['topic_digest'],exact['brief_digest'],exact['evidence_digest'],r,
                  [c for c in manuscript['claims'] if c['block_id']==r['block_id']]]) for r in rows}
    unit_seed={}
    for old in reversed(ai.report.get('strict_release_audits',[])):
        if old.get('topic_id')!=topic_key(t) or any(old.get(k)!=exact[k] for k in ('policy','topic_digest','brief_digest','evidence_digest')): continue
        try: old_batch=ReleaseBatch.model_validate(old['batches'][0])
        except (KeyError,IndexError,TypeError,ValueError): continue
        old_digests=old.get('unit_digests',{})
        for u in old_batch.units:
            if u.unit_id not in unit_digests or old_digests.get(u.unit_id)!=unit_digests[u.unit_id]: continue
            # If a negative was observed for identical text, it cannot be
            # overwritten by an earlier positive or by retry sampling.
            if u.unit_id not in unit_seed or _negative(u): unit_seed[u.unit_id]=u
    if seed:
        for u in seed.units:
            if u.unit_id not in unit_seed: unit_seed[u.unit_id]=u

    audit_round=1+sum(x.get('topic_id')==topic_key(t) for x in ai.report.get('strict_release_audits',[]))
    common={'target_audience':'Vietnamese readers, primarily in Vietnam','topic':t.model_dump(),
            'reader_questions':list(dict.fromkeys([*t.user_questions,*brief.must_answer])),
            'search_intent':brief.seo_search_intent,'source_policy':'Check exact evidence, version, access and conditions; no unsupported inference.'}
    def error(code,reason,block='metadata'):
        failures.append({'code':code,'block_id':block,'reason':reason,'correction':''})
    def ask(mode,group,ids,schema,wave,feedback=()):
        nonlocal serial
        serial+=1; ai.stage=f'strict_release_{mode}_{audit_round}_{serial}'
        payload={**common,'mode':mode,'manuscript_units':group,
                 'mandatory_gates':{k:GATES[k] for k in ids} if mode=='gate_batch' else {},
                 'required_features':[next((n for n in required if fold(n)==k),k) for k in ids] if mode=='feature_batch' else [],
                 'requested_ids':list(ids),'repair_wave':wave,'record_errors':list(feedback),
                 'mapped_claim_candidates':[c for c in manuscript['claims'] if c['block_id'] in {r['block_id'] for r in group}],
                 'verified_research_findings':[f.model_dump() for f in brief.findings]}
        if mode=='seo_only':
            payload['seo_subject_contract']=seo_subject_context(a,t,ev)
            if any(any(e.startswith(('SEO_SUBJECT_SCOPE:','SEO_PRODUCT_IDENTITY:')) for e in f.get('issues',[])) for f in feedback):
                payload['seo_repair_target']='central_subject_only_if_other_fields_valid'
                payload['seo_subject_contract']['preference']='actual_manuscript_subject_not_source_title'

        if mode=='unit_batch' and (wave>0 or feedback):
            payload['atomic_material_spans']={r['unit_id']:list(atomic_material_spans(r['text'])) for r in group}
            payload['claim_mapping_rule']='For each material clause select a distinct precise article substring; separate human commands and setup from product capabilities. For READ_TO_WRITE inspect both action type and statement_class; if a claim still overstates the source, return revise. For inconsistent classification use one factual claim for the technical proposition, not the same proposition as editorial. Never duplicate an entire paragraph for unrelated claims.'
        if mode=='gate_batch' and feedback: payload['gate_recovery_rule']='Use a current gate_anchor_registry entry for the actual criterion; copy its ID and block or leave block_id empty when using @g:. Do not repeat a stale or contradictory locator. For privacy, a safety notice/local launch does not establish no data collection. If unknown, assess actual manuscript limitations or revise.'
        if mode=='feature_batch': payload['feature_inventory_contract']='Only actual specific product capabilities with manuscript anchors; a source/article headline, a person, method or generic discussion is not itself a feature. Empty list is correct when no material named feature exists.'
        # The registry is scoped to what this request can actually see. It
        # never guesses a source or rewrites a provider-selected quote.
        # Unit calls need scoped evidence, not copies of the full dossier and
        # full registry. Holistic source coverage still sees all resolved pairs.
        if mode=='unit_batch':
            focused={**payload,'evidence':targeted_context(payload,ev,group),'context_policy':'unit_scoped_exact_passages'}
            data=focused if request_size(p,focused,schema)+128<=s.max_input_tokens else bounded_data(ev,payload,p,s,schema)
        else:
            if mode=='gate_batch' and 'source_coverage' in ids:
                payload['resolved_claim_pairs']=[{'unit_id':u.unit_id,**c.model_dump()} for u in unit_records for c in u.claims]
            data=bounded_data(ev,payload,p,s,schema)
        # Prioritize targeted source pairs before spending optional registry
        # space on broad anchors. Keep exact full manuscript and required data.
        narrow_anchors=({}, {})
        if mode=='gate_batch' and feedback:
            from .audit_anchors import prepare_gate_source_choices
            data,narrow_anchors=prepare_gate_source_choices(data,narrow_anchors,feedback,ev,p,s,schema,request_size)
        data,anchors=prepare(data,ev,group,p,s,schema,request_size) if mode!='seo_only' else (data,({},{}))
        anchors=({**narrow_anchors[0],**anchors[0]},{**narrow_anchors[1],**anchors[1]})
        if mode=='gate_batch':
            from .audit_anchors import prepare_gate_choices
            data,anchors=prepare_gate_choices(data,anchors,manuscript['blocks'],ids,p,s,schema,request_size)
        cap={'unit_batch':min(12000, max(3800,1800*len(ids)+1200)),
             'gate_batch':min(10000,1100*len(ids)+1000),
             'feature_batch':9000,'seo_only':1800}[mode]
        response=ai.ask(p,data,schema,max_output=min(s.max_output_tokens,cap))
        resolved,anchor_diagnostics=resolve(response,anchors,diagnostics=True)
        if anchor_diagnostics:
            checkpoint(root,ai.run_id,t,ev,ai.stage+'_anchor_replay',{'identity':exact,'requested_ids':list(ids),'article_registry':anchors[0],'source_registry':anchors[1],'raw_response':response.model_dump(),'diagnostics':anchor_diagnostics},ai.report)

        if anchor_diagnostics:
            telemetry.append({'mode':mode,'stage':ai.stage,'anchor_resolution_failures':anchor_diagnostics})
        if mode=='seo_only':
            registry={x['anchor_id']:x['text'] for x in data.get('seo_subject_contract',{}).get('entity_registry',[])}
            resolved.seo.related_entities=[registry.get(x,x) for x in resolved.seo.related_entities]
            subjects={x['anchor_id']:x['text'] for x in data.get('seo_subject_contract',{}).get('subject_registry',[])}
            resolved.seo.subject_name=subjects.get(resolved.seo.subject_name,resolved.seo.subject_name)
            resolved.seo.product_name=subjects.get(resolved.seo.product_name,resolved.seo.product_name)
        checkpoint(root,ai.run_id,t,ev,ai.stage,{'requested_ids':list(ids),'mode':mode,'raw':response.model_dump(),'resolved':resolved.model_dump(),'anchor_resolution_failures':anchor_diagnostics,'request_anchor_registries':{k:v for k,v in data.items() if k in ('article_anchor_registry','source_anchor_registry','gate_anchor_registry','gate_source_choices','seo_subject_contract')}},ai.report)
        return resolved,ai.stage
    def view():
        return ReleaseBatch(units=unit_records,gates=gate_records,features=feature_records,seo=seo_records[0] if len(seo_records)==1 else None)
    def record_defects(mode,x):
        # Test each record in context, not against incomplete global coverage.
        if mode=='unit_batch':
            group=[r for r in rows if r['unit_id']==x.unit_id]
            issues=_issues(a,ev,group,[ReleaseBatch(units=[x],gates=[])],[])
            prefixes=('UNIT_','CLAIM_','UNMAPPED_','INCONSISTENT_','DUPLICATE_CLAIM','EDITORIAL_STATEMENT_')
            return [v for v in issues if (v['code'].startswith(prefixes) and v['code']!='UNIT_COVERAGE') or v['code'] in ('READ_TO_WRITE','AUTOMATION_EXTRAPOLATION','UNSUPPORTED_CLAIM')]
        if mode=='gate_batch':
            issues=_issues(a,ev,rows,[ReleaseBatch(units=unit_records,gates=[x])],[x.gate_id])
            return [v for v in issues if v['code'].startswith('GATE_') or v['code']=='INVALID_NOT_APPLICABLE']
        if mode=='feature_batch':
            issues=_issues(a,ev,rows,[ReleaseBatch(units=[],gates=[],features=[x])],[])
            return [v for v in issues if (v['code'].startswith('FEATURE_SCOPE_') and v['code']!='FEATURE_SCOPE_MISSING') or v['code']=='FEATURE_INVENTORY_IDENTITY']
        return [v for v in _issues(a,ev,rows,[ReleaseBatch(units=[],gates=[],seo=x)],[]) if v['code'].startswith('SEO_')]+topic_issues(t,[ReleaseBatch(units=[],gates=[],seo=x)])
    def repair_claim_records(unit, defects):
        # Restrict to an exact existing claim excerpt and one positive mapping
        # that failed source/typed-quantity validation. Never retry a negative
        # semantic verdict. Preserve the rest of the unit unchanged.
        nonlocal serial
        allowed={'CLAIM_SOURCE_ANCHOR','CLAIM_QUANTITY_ANCHOR','CLAIM_ACTION_ANCHOR','READ_TO_WRITE'}
        if _negative(unit) or not defects or any(d['code'] not in allowed for d in defects): return unit
        row=next(r for r in rows if r['unit_id']==unit.unit_id)
        targets=[]; options={}
        for i,c in enumerate(unit.claims):
            e=next((e for e in ev if e.id==c.source_id),None)
            if e and _quote(c.source_excerpt,e.text) and not missing_quantities(c.article_excerpt,c.source_excerpt) and not (action_defects(c.article_excerpt,c.source_excerpt) if c.operation=='write' or c.kind=='capability' else []) and not ((c.operation=='write' or WRITE_ART.search(fold(c.article_excerpt))) and not write_supports_claim(c.article_excerpt,c.source_excerpt,c.statement_class)): continue
            cid=digest([unit.unit_id,i,c.article_excerpt])[:20]
            opts=evidence_options(c.article_excerpt,ev,[c.source_id])
            if not opts: continue
            signature=digest([exact,unit.unit_id,c.article_excerpt,c.operation,c.kind,c.statement_class,c.source_id,c.source_excerpt,[o['anchor_id'] for o in opts]])
            attempted=ai.report.setdefault('claim_repair_signatures',[])
            if signature in attempted:
                telemetry.append({'mode':'claim_anchor','requested':[cid],'outcome':'same_claim_evidence_repair_already_attempted'})
                continue
            targets.append({'claim_id':cid,'claim':c.model_dump(),'options':opts,'repair_signature':signature});options[cid]=(i,opts)

        if not targets: return unit
        candidate=unit.model_copy(deep=True)
        # One narrow request per at most two claims; use the same immutable
        # source snapshot and unit context. Full gate reruns after recovery.
        for start in range(0,min(len(targets),6),2):
            group=targets[start:start+2]; ids={x['claim_id'] for x in group}
            serial+=1; ai.stage=f'strict_release_claim_anchor_{audit_round}_{serial}'
            repair_prompt=(root/'prompts'/'strict_claim_repair.md').read_text(encoding='utf-8')
            payload={'unit_id':unit.unit_id,'unit_text':row['text'],'targets':group,
                     'source_constraints':targeted_context({},ev,[row])}
            if request_size(repair_prompt,payload,ClaimAnchorResponse)+128>s.max_input_tokens:
                telemetry.append({'mode':'claim_anchor','requested':sorted(ids),'outcome':'PayloadTooLarge'});continue
            ai.report.setdefault('claim_repair_signatures',[]).extend(x['repair_signature'] for x in group)
            try: patch=ai.ask(repair_prompt,payload,ClaimAnchorResponse,max_output=2400)
            except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
            except AIError: continue
            counts=Counter(x.claim_id for x in patch.claims); accepted=[]
            for x in patch.claims:
                if x.claim_id not in ids:
                    if x.verdict!='supported': error('AUDIT_NEGATIVE_CONFLICT','Foreign negative claim judgment requires independent resolution.',row['block_id'])
                    continue
                i,opts=options[x.claim_id]; c=candidate.claims[i]
                if x.verdict!='supported':
                    c.verdict=x.verdict;c.reason=x.reason;c.correction=x.correction;candidate.verdict='revise';accepted.append(x.claim_id);continue
                if counts[x.claim_id]!=1 or c.verdict!='supported' or len(words(x.reason))<5: continue
                selected=next((o for o in opts if o['anchor_id']==x.anchor_id),None)
                if not selected or missing_quantities(c.article_excerpt,selected['excerpt']) or ((c.operation=='write' or c.kind=='capability') and action_defects(c.article_excerpt,selected['excerpt'])) or ((c.operation=='write' or WRITE_ART.search(fold(c.article_excerpt))) and not write_supports_claim(c.article_excerpt,selected['excerpt'],c.statement_class)): continue
                c.source_id=selected['source_id'];c.source_excerpt=selected['excerpt'];c.reason=x.reason;c.correction=x.correction;accepted.append(x.claim_id)
            checkpoint(root,ai.run_id,t,ev,ai.stage,patch,ai.report)
            telemetry.append({'mode':'claim_anchor','requested':sorted(ids),'retained':accepted,'stage':ai.stage})
            mark=getattr(ai,'mark_contract',None)
            if mark: mark(set(accepted)==ids)
            if set(accepted)!=ids:
                discard=getattr(ai,'discard_last_cached_response',None)
                if discard: discard()
        return candidate
    def repair_seo_entities(profile):
        nonlocal serial
        registry=seo_subject_context(a,t,ev)['entity_registry']; options={x['anchor_id']:x['text'] for x in registry}
        corpus=fold(' '.join(r['text'] for r in rows)+' '+' '.join(e.title+' '+e.text for e in ev))
        targets=[{'index':i,'invalid_value':v} for i,v in enumerate(profile.related_entities) if v.strip() and fold(v) not in corpus]
        if not targets or not options: return profile
        serial+=1; ai.stage=f'strict_release_seo_entities_{audit_round}_{serial}'
        pp=(root/'prompts'/'seo_entity_repair.md').read_text(encoding='utf-8')
        payload={**common,'manuscript_units':rows,'previous_profile':profile.model_dump(),'targets':targets,'entity_registry':registry}
        try: response=ai.ask(pp,bounded_data(ev,payload,pp,s,SEOEntityResponse),SEOEntityResponse,max_output=1600)
        except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
        except AIError: return profile
        updated=profile.model_copy(deep=True); counts=Counter(x.index for x in response.entities); retained=[]; ids={x['index'] for x in targets}
        for d in response.entities:
            if d.index not in ids or counts[d.index]!=1 or d.anchor_id not in options or len(words(d.rationale))<5: continue
            text=options[d.anchor_id]
            if fold(text) not in corpus or any(fold(x)==fold(text) for j,x in enumerate(updated.related_entities) if j!=d.index): continue
            updated.related_entities[d.index]=text;retained.append(d.index)
        ok=set(retained)==ids
        mark=getattr(ai,'mark_contract',None)
        if mark: mark(ok)
        if not ok:
            discard=getattr(ai,'discard_last_cached_response',None)
            if discard: discard()
        checkpoint(root,ai.run_id,t,ev,ai.stage,{'raw':response.model_dump(),'targets':targets,'retained':retained,'resolved':updated.model_dump()},ai.report)
        telemetry.append({'mode':'seo_entities','stage':ai.stage,'requested':sorted(ids),'retained':retained})
        return updated

    def material_stall_key(mode,k):
        return digest([exact,mode,k])

    def track_stall(mode,k,v,defects):
        if mode!='unit_batch' or not defects or not all(d['code'] in ESCALATABLE for d in defects): return
        # Count stable material failures, excluding model wording variation.
        # ID/quote-only/transport issues retain their independent retry path.
        signature=digest([v.classification,[(c.article_excerpt,c.kind,c.operation,c.verdict,c.source_id,c.source_excerpt,c.statement_class) for c in v.claims],[(e.article_excerpt,e.kind) for e in v.editorial_statements],sorted({d['code'] for d in defects})])
        key=material_stall_key(mode,k); state=ai.report.setdefault('material_recovery_progress',{})
        old=state.get(key,{})
        count=old.get('consecutive',0)+1 if old.get('signature')==signature else 1
        state[key]={'signature':signature,'consecutive':count,'unit_id':k,'article_digest':exact['article_digest']}

    def stalled(mode,k):
        return mode=='unit_batch' and ai.report.get('material_recovery_progress',{}).get(material_stall_key(mode,k),{}).get('consecutive',0)>=2

    def collect(mode,ids,group,schema,field,dest,key,*,extras=False):
        """Recover only missing/invalid positive records, retaining all negatives.

        A conflicting/foreign negative is not trusted as valid coverage, but
        remains a blocking finding. No best-of-many approval selection.
        """
        nonlocal inventory_complete
        expected=list(ids); accepted={}; problems={}; defect_details={}; invalid_records={}; conflicts=[]; unexpected=set(); completed_inventory=bool(extras and inventory_complete)
        if seed or (mode=='unit_batch' and unit_seed):
            vals=list(unit_seed.values()) if mode=='unit_batch' else getattr(seed,field)
            vals=vals if isinstance(vals,list) else [vals] if vals is not None else []
            for v in vals:
                k=key(v)
                if k not in expected and extras: expected.append(k)
                if k not in expected: continue
                defects=record_defects(mode,v)
                if _negative(v) or not defects or any(not audit_contract_issue(i) for i in defects): accepted[k]=v
                else:
                    problems[k]=[i['code']+': '+i['reason'] for i in defects]
                    defect_details[k]=defects
                    invalid_records[k]=v.model_dump()
            if accepted: telemetry.append({'mode':mode,'reused_exact_digest':list(accepted),'scope':'unit_text_claims_topic_brief_evidence' if mode=='unit_batch' else 'full_article_topic_brief_evidence'})
        # Keep unresolved discovered feature IDs and malformed records from
        # the previous audit on the same digest. Do not silently lose them.
        if seed:
            for k,detail in prior.get('unresolved_records',{}).get(mode,{}).items():
                if extras and k not in expected: expected.append(k)
                if k not in expected or k in accepted: continue
                problems[k]=detail.get('issues',[])
                defect_details[k]=detail.get('details',[])
                if detail.get('record') is not None: invalid_records[k]=detail['record']
        pending=[k for k in expected if k not in accepted]

        def request(part,wave):
            nonlocal completed_inventory
            skipped=[k for k in part if k in invalid_records and stalled(mode,k)]
            if skipped:
                telemetry.append({'mode':mode,'requested':skipped,'wave':wave,'outcome':'stable_material_defect_escalate_without_equivalent_retry'})
                part=[k for k in part if k not in skipped]
            if not part and (not extras or completed_inventory): return
            scope=[r for r in group if r['unit_id'] in part] if mode=='unit_batch' else group
            try:
                narrow_seo=mode=='seo_only' and part==['seo'] and 'seo' in invalid_records and problems.get('seo') and all(x.startswith('SEO_ENTITY_UNGROUNDED:') for x in problems['seo'])
                if narrow_seo:
                    # Keep the original subject, keywords, rationale and all
                    # good entity slots. A failed slot is not a new SEO profile.
                    result=SEOAuditResponse(seo=repair_seo_entities(SEOProfile.model_validate(invalid_records['seo'])))
                    stage=ai.stage
                else:
                    from .audit_anchors import sanitize_retry_record
                    result,stage=ask(mode,scope,part,schema,wave,[{'id':k,'issues':problems.get(k,[]),'defects':defect_details.get(k,[]),**({'previous_invalid_record':sanitize_retry_record(invalid_records[k])} if k in invalid_records else {})} for k in part if k in problems])
            except (PayloadTooLarge,OutputTruncated) as exc:
                if len(part)>1 and mode in ('unit_batch','gate_batch','feature_batch'):
                    mid=len(part)//2; request(part[:mid],wave); request(part[mid:],wave); return
                telemetry.append({'mode':mode,'requested':part,'wave':wave,'outcome':type(exc).__name__})
                return
            except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
            except AIError as exc:
                telemetry.append({'mode':mode,'requested':part,'wave':wave,'outcome':type(exc).__name__})
                return
            if extras and wave==0: completed_inventory=True
            values=getattr(result,field); values=values if isinstance(values,list) else [values]
            grouped={}
            for v in values:
                k=key(v); grouped.setdefault(k,[]).append(v)
            good=[]; bad=[]; negative_ids=set()
            for k,vs in grouped.items():
                negatives=[v for v in vs if _negative(v)]
                if not negatives: continue
                if k not in part and not (extras and wave==0 and k not in expected):
                    conflicts.append(k);negative_ids.add(k);continue
                if k in accepted or len(vs)!=1: conflicts.append(k)
                if extras and k not in expected: expected.append(k)
                accepted[k]=negatives[0];negative_ids.add(k);good.append(k)
            # Every request owns its IDs; unrequested positives cannot fill a
            # hole and unrequested negatives cannot vanish silently.
            for k,vs in grouped.items():
                if k in negative_ids: continue
                if k not in part and not (extras and wave==0 and k not in expected):
                    if any(_negative(v) for v in vs): conflicts.append(k)
                    else: bad.append(k); unexpected.add(k)
                    continue
                if extras and mode=='feature_batch' and all(not _negative(v) for v in vs) and any(invalid_feature_name(v.name,a,ev,required) for v in vs):
                    bad.append(k); unexpected.add(k); completed_inventory=False
                    continue
                if extras and k not in expected: expected.append(k)
                if k in accepted:
                    if any(_negative(v) for v in vs): conflicts.append(k)
                    continue
                if len(vs)!=1:
                    problems[k]=['Duplicate response records']; bad.append(k)
                    if any(_negative(v) for v in vs):
                        conflicts.append(k); accepted[k]=next(v for v in vs if _negative(v))
                    continue
                v=vs[0]; defects=record_defects(mode,v)
                if mode=='seo_only' and not narrow_seo and defects and all(i['code']=='SEO_ENTITY_UNGROUNDED' for i in defects):
                    v=repair_seo_entities(v); defects=record_defects(mode,v)
                if mode=='unit_batch' and (wave>0 or any(i['code'] in ('CLAIM_QUANTITY_ANCHOR','CLAIM_ACTION_ANCHOR','READ_TO_WRITE') for i in defects)):
                    if defects and all(i['code'] in ('CLAIM_SOURCE_ANCHOR','CLAIM_QUANTITY_ANCHOR','CLAIM_ACTION_ANCHOR','READ_TO_WRITE') for i in defects):
                        for attempt in reversed(ai.report.get('model_attempts',[])):
                            if attempt.get('stage')==stage and attempt.get('outcome')=='success': attempt['contract_valid']=False;break
                        discard=getattr(ai,'discard_last_cached_response',None)
                        if discard: discard()
                        v=repair_claim_records(v,defects); defects=record_defects(mode,v)
                if _negative(v) or any(not audit_contract_issue(i) for i in defects):
                    accepted[k]=v; good.append(k) # retain negative, including malformed anchors
                elif defects:
                    problems[k]=[i['code']+': '+i['reason'] for i in defects]; defect_details[k]=defects; invalid_records[k]=v.model_dump(); bad.append(k)
                    track_stall(mode,k,v,defects)
                else:
                    accepted[k]=v; good.append(k)
            for k in part:
                if k not in grouped: problems[k]=['Missing requested record']; bad.append(k)
            telemetry.append({'mode':mode,'stage':stage,'wave':wave,'requested':part,'returned':list(grouped),'retained':good,'invalid_or_missing':bad,'negative_conflicts':list(conflicts)})
            mark=getattr(ai,'mark_contract',None)
            if getattr(ai,'stage',None)==stage:
                if mark: mark(not bad and not conflicts)
                if bad or conflicts:
                    discard=getattr(ai,'discard_last_cached_response',None)
                    if discard: discard()
            else:
                # Nested claim repair has already recorded its own contract.
                # Mark the parent transport, without touching its child cache.
                for attempt in reversed(ai.report.get('model_attempts',[])):
                    if attempt.get('stage')==stage and attempt.get('outcome')=='success':
                        attempt['contract_valid']=attempt.get('contract_valid',True) and not bad and not conflicts;break
        try:
            request(pending,0)
            if extras and not completed_inventory:
                pending=[k for k in expected if k not in accepted]
                request(pending,0)
            # Two bounded recovery waves, with single-record requests on the
            # last wave. Only unresolved IDs are sent again.
            for wave in (1,2):
                pending=[k for k in expected if k not in accepted]
                if not pending: break
                size=3 if wave==1 else 1
                if mode=='gate_batch':
                    targeted=[k for k in pending if any(x.startswith(('GATE_SOURCE_ANCHOR:','GATE_ARTICLE_ANCHOR:','GATE_PRIVACY_ENTAILMENT:')) for x in problems.get(k,[]))]
                    for k in targeted: request([k],wave)
                    pending=[k for k in pending if k not in targeted]
                for start in range(0,len(pending),size): request(pending[start:start+size],wave)
        finally:
            dest.extend(accepted[k] for k in expected if k in accepted)
            remaining=[k for k in expected if k not in accepted]
            if remaining:
                error('RELEASE_AUDIT_INCOMPLETE',f'{mode}: unresolved record IDs {remaining}; '+str({k:problems.get(k,[]) for k in remaining}))
                unresolved_records.setdefault(mode,{}).update({k:{'issues':problems.get(k,[]),'details':defect_details.get(k,[]),'record':invalid_records.get(k)} for k in remaining})
            if extras:
                inventory_complete=completed_inventory
                if not completed_inventory: error('RELEASE_AUDIT_INCOMPLETE','Feature inventory was not completed.')
            # Unrequested positive records are explicitly quarantined, never
            # counted as coverage. Foreign/duplicate negative judgments block.
            if unexpected: telemetry.append({'mode':mode,'discarded_unrequested_positive':sorted(unexpected)})
            if conflicts: error('AUDIT_NEGATIVE_CONFLICT',f'{mode}: duplicate or unrequested negative decisions {sorted(set(conflicts))}; independent resolution required.')
    original_stage=getattr(ai,'stage','final_review')
    try:
        # Fixed-size unit batches avoid the previous 16-unit/3-decision
        # failure. Holistic checks always see the *entire* manuscript.
        for start in range(0,len(rows),4):
            group=rows[start:start+4]
            collect('unit_batch',[r['unit_id'] for r in group],group,UnitAuditResponse,'units',unit_records,lambda x:x.unit_id)
        collect('gate_batch',list(GATES),rows,GateAuditResponse,'gates',gate_records,lambda x:x.gate_id)
        # Even with no known feature names, independently identify unfamiliar
        # material named subfeatures. Subsequent retries target only missing IDs.
        collect('feature_batch',[fold(x) for x in required],rows,FeatureAuditResponse,'features',feature_records,lambda x:fold(x.name),extras=True)
        collect('seo_only',['seo'],rows,SEOAuditResponse,'seo',seo_records,lambda x:'seo')
    except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget) as exc:
        interrupted_stage=ai.stage
        ai.report.setdefault('audit_interruptions',[]).append({'topic_id':topic_key(t),'stage':interrupted_stage,'failure_type':type(exc).__name__})
        # Save the partial audit before the caller handles a provider deferral.
        error('RELEASE_AUDIT_INCOMPLETE','Provider or runtime budget interrupted independent audit.')
        raise
    finally:
        batches=[view()]
        failures+=_issues(a,ev,rows,batches,GATES.keys())+topic_issues(t,batches)
        # Preserve provenance and exact coverage metrics, not just score.
        result={**identity(a,t,brief,ev),'verified_at':stamp(),'passed':not failures,'issues':failures,
                'batches':[b.model_dump() for b in batches],'unit_count':len(rows),'mandatory_gates':list(GATES),
                'coverage':{'expected_units':len(rows),'reviewed_units':len({x.unit_id for x in unit_records}),
                            'expected_gates':len(GATES),'reviewed_gates':len({x.gate_id for x in gate_records}),
                            'seo_profiles':len(seo_records),'feature_records':len(feature_records)},
                'recovery':telemetry,'unresolved_records':unresolved_records,'unit_digests':unit_digests,'feature_inventory_complete':inventory_complete,'interrupted_stage':interrupted_stage,'audit_contract_issue_count':sum(audit_contract_issue(x) for x in failures),
                'content_issue_count':sum(not audit_contract_issue(x) for x in failures)}
        ai.report.setdefault('strict_release_audits',[]).append({'topic_id':topic_key(t),**result})
        diagnostics=[f"{x['code']} {x['block_id']}: {x['reason']}" for x in failures]
        checkpoint(root,ai.run_id,t,ev,f'strict_release_result_{audit_round}',result,ai.report,diagnostics)
        checkpoint(root,ai.run_id,t,ev,'strict_release_result',result,ai.report,diagnostics)
        ai.stage=original_stage
    return result,[f"Strict release {x['code']} at {x['block_id']}: {x['reason']}" for x in failures]


def enforce_live_policy(s):
    """No live full-run compatibility mode or lowered numerical floors."""
    from .config import ConfigError, fresh_only
    floors={'min_article_quality_score':90,'min_accuracy_score':18,'min_source_score':12,
            'min_depth_score':12,'min_utility_score':12,'min_originality_score':8,
            'min_seo_score':8,'min_vietnamese_score':8,'min_formatting_score':4}
    bad=[k for k,v in floors.items() if getattr(s,k)<v]
    if not fresh_only(s): bad.append('editorial_run_policy')
    if s.editorial_depth_profile!='deep': bad.append('editorial_depth_profile')
    if s.prompt_format_policy!='adaptive': bad.append('prompt_format_policy')
    if not s.prompt_runtime_tests: bad.append('prompt_runtime_tests')
    if bad: raise ConfigError('Strict publication policy rejects weaker production settings: '+', '.join(bad))
