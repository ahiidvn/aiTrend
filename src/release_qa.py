"""Non-compensatory publication decisions inside the existing quality review.

No additional Gemini stage or evidence-free automatic approval. A failing
criterion is a content correction target, independent of numerical scores.
"""
import re
from .config import fresh_only
from .depth import enabled

CRITERIA={
    'technical_accuracy':'Correct capabilities, complete command/flag combinations, supported versions and inputs, prerequisites and negative constraints.',
    'reader_journey':'A reader can follow the promised scope from preparation to an observable result, with failure handling; distinguish documented examples from actual execution.',
    'data_and_cost':'Scope claims about keys, privacy, retention, security, networking and costs to the correct mode and provider; no unsupported guarantees.',
    'scope_and_title':'Title, SEO, user questions and trend claims match evidenced scope; no implied full PCB checks from netlist-only analysis or popularity from novelty.',
    'editorial_contribution':'Concrete original reasoning, fair alternatives/tradeoffs, useful scenario or decision method, not a translation, rewritten README or stitched sources.',
    'voice_and_density':'Natural Vietnamese blogger voice, distinct purpose per section; no invented experience, bureaucratic filler, generic praise or repeated ideas.'}


def required(s):
    return bool(s and fresh_only(s) and enabled(s) and s.prompt_format_policy=='adaptive')


def contract(article):
    return {'criteria':CRITERIA,'block_ids':['metadata','intro',*[f'section_{i}' for i in range(1,len(article.sections)+1)],*[f'workflow_{i}' for i in range(1,len(article.workflow_steps)+1)],'conclusion','limitations'],
            'rule':'Every decision must be pass or revise, identify a real block and a specific reason. No quotation copying, no additional word threshold, no score compensation.'}


def invalid_decisions(review,article):
    qa=getattr(review,'publication_qa',None)
    if qa is None: return list(CRITERIA)
    ids=set(contract(article)['block_ids']); out=[]
    for key in CRITERIA:
        item=getattr(qa,key)
        reason=item.reason.strip()
        if item.block_id not in ids or not reason or reason.casefold() in {'pass','ok','yes','good','đạt','tốt','hợp lệ'}: out.append(key)
    return out


def errors(review,article,evidence=None,related=None):
    qa=getattr(review,'publication_qa',None)
    if qa is None: return ['Publication QA decisions missing']
    invalid=set(invalid_decisions(review,article)); out=[]
    for key in CRITERIA:
        item=getattr(qa,key)
        if key in invalid: out.append('Publication QA record invalid: '+key)
        if item.verdict!='pass': out.append('Publication QA requires revision: '+key+' at '+item.block_id)
    if evidence is not None:
        from .evidence_release import errors as evidence_errors
        out.extend(evidence_errors(review,article,evidence))
    if related is not None:
        from .published import related_review_errors
        out.extend(related_review_errors(review,related))
    return out


def risk_diagnostics(article):
    """Cues for the reviewer, NOT a regex-based truth or stylistic verdict."""
    from .publication import fold
    from .depth import paragraphs
    blocks=[('metadata',' '.join((article.title,article.description,article.summary))),('intro',article.introduction),*((f'section_{i}',s.markdown) for i,s in enumerate(article.sections,1)),('conclusion',article.conclusion),('limitations',' '.join(article.limitations))]
    findings=[]
    pattern=re.compile(r'\b(?:api key|khoa api|bao mat|bi mat|rieng tu|luu tru|luu giu|xoa du lieu|xoa tep|gui du lieu|may chu|offline|ngoai tuyen|chi phi|mien phi|quota|han muc|bao dam|dam bao|hoan toan|tuyet doi)\b')
    for key,text in blocks:
        for p in paragraphs(text) or [text]:
            if pattern.search(fold(p)):
                findings.append({'block_id':key,'passage':p[:500]})
    return findings[:20]
