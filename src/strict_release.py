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
from .ai import PayloadTooLarge, AIError, QuotaExhausted, RateLimited, RequestBudget, ProviderUnavailable

POLICY='strict-release-3.2.5'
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

class UnitCheck(Strict):
    unit_id:str
    verdict:Literal['pass','revise']
    classification:Literal['factual','mixed','editorial']
    claims:list[ClaimCheck]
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
    product_name:str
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
    def err(code,block,reason,correction=''):
        out.append({'code':code,'block_id':block,'reason':reason,'correction':correction})
    uc=[x for b in batches for x in b.units]; gc=[x for b in batches for x in b.gates]
    if Counter(x.unit_id for x in uc)!=Counter(byunit.keys()): err('UNIT_COVERAGE','metadata','Missing, duplicate or unknown manuscript unit decisions.')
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
            for span in material_spans(row['text']):
                if not any(normalized(c.article_excerpt) in normalized(span) or normalized(span) in normalized(c.article_excerpt) for c in x.claims if c.article_excerpt):
                    err('UNMAPPED_CAPABILITY_SENTENCE',block,'Explicit material assertion has no matching claim excerpt.',span[:400])
        if x.classification=='editorial' and x.claims: err('INCONSISTENT_CLASSIFICATION',block,'Editorial-only unit contains declared factual claims.')
        if len({normalized(c.article_excerpt) for c in x.claims})!=len(x.claims): err('DUPLICATE_CLAIM',block,'Duplicate claim anchors do not establish coverage.')
        for c in x.claims:
            if not _quote(c.article_excerpt,row['text']): err('CLAIM_ARTICLE_ANCHOR',block,'Claim excerpt does not occur in the reviewed unit.'); continue
            if len(words(c.reason))<5: err('CLAIM_RATIONALE',block,'Missing substantive claim reasoning.')
            if c.verdict!='supported': err('UNSUPPORTED_CLAIM',block,c.reason,c.correction); continue
            source=index.get(c.source_id)
            if not source or not _quote(c.source_excerpt,source.text): err('CLAIM_SOURCE_ANCHOR',block,'Supporting evidence is missing or not a contiguous source span.'); continue
            # A literal source action is necessary, not sufficient, for a write
            # claim. The semantic reviewer must check the object and mechanism.
            cv=fold(c.article_excerpt); sv=fold(c.source_excerpt)
            if (c.operation=='write' or WRITE_ART.search(cv)) and not WRITE_SOURCE.search(sv): err('READ_TO_WRITE',block,'Source quote does not describe a write/execute action.', 'Narrow to the documented action or add appropriate evidence.')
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
    scopes=[f for b in batches for f in b.features]
    scope_names=[fold(f.name) for f in scopes]
    if len(scope_names)!=len(set(scope_names)):
        err('FEATURE_SCOPE_DUPLICATE','metadata','Duplicate feature records do not establish coverage.')
    for name in required_features:
        if fold(name) not in scope_names:
            err('FEATURE_SCOPE_MISSING','metadata','No independent feature-specific conditions for '+name,'Research and qualify the exact feature, or remove its recommendation.')
    for f in scopes:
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
        if not profile.product_name.strip() or fold(profile.product_name) not in corpus or len(words(profile.rationale))<5:
            err('SEO_PRODUCT_IDENTITY','metadata','SEO product identity or rationale is not grounded.')
        for field in ('semantic_keywords','long_tail_keywords','related_entities'):
            vals=getattr(profile,field)
            if not vals or any(not x.strip() for x in vals) or len({fold(x) for x in vals})!=len(vals):
                err('SEO_PROFILE_INCOMPLETE','metadata','Missing, blank or duplicate values in '+field)
        if any(fold(x) not in corpus for x in profile.related_entities if x.strip()):
            err('SEO_ENTITY_UNGROUNDED','metadata','Related entity not found in manuscript or source context.')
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


def run_audit(root,s,t,a,ev,brief,ai,bounded_data,checkpoint):
    rows=units(a); p=(root/'prompts'/'strict_release.md').read_text(encoding='utf-8')
    batches=[]; failures=local_issues(a)
    def ask(batch,gates,whole=False):
        payload={'target_audience':'Vietnamese readers, primarily in Vietnam', 'topic':t.model_dump(),
                 'reader_questions':list(dict.fromkeys([*t.user_questions,*brief.must_answer])),
                 'search_intent':brief.seo_search_intent,'required_features':named_features(a,ev) if gates else [],'source_policy':'Evaluate official/technical evidence and exact feature conditions; do not infer from generic marketing.',
                 'manuscript_units':batch,'mandatory_gates':{k:GATES[k] for k in gates},
                 'mode':('holistic_only' if batches else 'combined') if whole else 'unit_batch'}
        ai.stage='strict_release_'+str(len(batches)+1)
        result=ai.ask(p,bounded_data(ev,payload,p,s,ReleaseBatch),ReleaseBatch,max_output=min(s.max_output_tokens,12000))
        batches.append(result)
        checkpoint(root,ai.run_id,t,ev,ai.stage,result,ai.report)
    # All content is checked in small batches; a separate whole-manuscript
    # holistic decision checks intent, scope, density and cross-block conflicts.
    # A size failure splits units, never drops one or drops the holistic check.
    def checked(group):
        try: ask(group,[])
        except PayloadTooLarge:
            if len(group)<2: raise
            mid=len(group)//2; checked(group[:mid]); checked(group[mid:])
    try:
        # Common articles fit a single combined audit. Avoid oversized output
        # by batching when the unit count is large.
        if len(rows)<=18:
            try: ask(rows,list(GATES),True)
            except PayloadTooLarge:
                for i in range(0,len(rows),6): checked(rows[i:i+6])
                ask(rows,list(GATES),True)
        else:
            for i in range(0,len(rows),8): checked(rows[i:i+8])
            # Whole context retained; in this request only gates are requested.
            # Unit text is not summarized or removed.
            ask(rows,list(GATES),True)
        # A holistic call after unit batches must return only gate decisions;
        # the prompt is explicit via mode below; normalize nothing silently.
        failures+=_issues(a,ev,rows,batches,GATES.keys())+topic_issues(t,batches)
    except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable): raise
    except AIError as exc:
        failures.append({'code':'RELEASE_AUDIT_INCOMPLETE','block_id':'metadata','reason':type(exc).__name__+': '+str(exc)})
    result={**identity(a,t,brief,ev),'verified_at':stamp(),'passed':not failures,'issues':failures,
            'batches':[b.model_dump() for b in batches],'unit_count':len(rows),'mandatory_gates':list(GATES)}
    ai.report.setdefault('strict_release_audits',[]).append({'topic_id':__import__('src.intelligence',fromlist=['topic_key']).topic_key(t),**result})
    checkpoint(root,ai.run_id,t,ev,'strict_release_result',result,ai.report,[f"{x['code']} {x['block_id']}: {x['reason']}" for x in failures])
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
