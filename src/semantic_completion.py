"""Current-run semantic correction. Do not let a full rewrite erase good sections.

A patch is a candidate change, not approval. The caller must rerun the complete
quality, runtime and integrity checks on the changed article before export.
"""
from .local_completion import LocalPatch, _edits, _apply, diagnostics
from .completion import _compact_context, _record_progress, local_errors
from .ai import AIError, QuotaExhausted, RateLimited, RequestBudget, ProviderUnavailable
from .intelligence import topic_key
from .depth import measure
import re


def reviewed_targets(review,article):
    audit=review.get('integrity_audit') or {}; found=[]
    def add(block):
        if block not in found: found.append(block)
    for x in audit.get('issues',[]): add(x.get('block_id'))
    from .strict_release import content_issues
    for x in content_issues(review.get('strict_release',{})): add(x.get('block_id'))
    for x in audit.get('fact_checks',[]):
        if x.get('verdict')!='supported': add(str(x.get('claim_id','')).split(':',1)[0])
    for group in ('block_checks','depth_checks','answer_checks'):
        for x in audit.get(group,[]):
            if x.get('verdict') not in ('pass','answered') or x.get('source_use') in ('derivative','uncertain') or x.get('missing'):
                add(x.get('block_id'))
    for block in review.get('content_audit',{}).get('current_scan_overlap',{}).get('blocking_blocks',[]): add(block)
    for item in review.get('risk_checks',[]):
        if item.get('verdict') in ('contradicted','insufficient'): add(item.get('risk_id','').split(':',1)[0])
    for item in review.get('content_audit',{}).get('access_conflicts',[]): add(item.get('block_id'))
    for item in review.get('related_checks',[]):
        if item.get('verdict')!='distinct':
            for related in review.get('content_audit',{}).get('related_posts',[]):
                if related['related_id']==item.get('related_id'):
                    for block in related['blocks']: add(block)
    for note in review.get('gate_errors',[]):
        if note.startswith(('Risk evidence requires revision','Risk evidence misclassified as editorial','Risk token benchmark extrapolated','Restricted access')):
            for m in re.finditer(r'\b(?:section_\d+|workflow_\d+|metadata|intro|conclusion|limitations)\b',note): add(m.group())
    for item in (review.get('publication_qa') or {}).values():
        if item.get('verdict')!='pass': add(item.get('block_id'))
    for note in [*review.get('blocking_issues',[]),*review.get('factual_issues',[])]:
        for m in re.finditer(r'\b(section|workflow)[_ ](\d+)\b|\b(intro|conclusion|metadata|limitations)\b',str(note),re.I):
            add(m.group(1).lower()+'_'+m.group(2) if m.group(1) else m.group(3).lower())
    valid={'metadata','intro','conclusion','limitations',*[f'section_{i}' for i in range(1,len(article.sections)+1)],*[f'workflow_{i}' for i in range(1,len(article.workflow_steps)+1)]}
    found=[x for x in found if x in valid]
    return found


def repair_groups(review,article):
    targets=reviewed_targets(review,article)
    if not targets:
        from .strict_release import content_issues
        if review.get('strict_release',{}).get('issues') and not content_issues(review['strict_release']): return []
        return [[]]
    return [targets[i:i+3] for i in range(0,len(targets),3)]


def targeted_feedback(feedback,targets):
    if not targets: return feedback
    allowed=set(targets)
    out=dict(feedback)
    for key in ('strict_release_issues','risk_passages','access_conflicts'):
        if key in out: out[key]=[x for x in out[key] if x.get('block_id') in allowed]
    if 'risk_checks' in out: out['risk_checks']=[x for x in out['risk_checks'] if x.get('risk_id','').split(':',1)[0] in allowed]
    if 'publication_qa' in out and out['publication_qa']: out['publication_qa']={k:v for k,v in out['publication_qa'].items() if v.get('block_id') in allowed}
    if 'integrity_audit' in out:
        out['integrity_audit']={k:[x for x in v if not isinstance(x,dict) or x.get('block_id',str(x.get('claim_id','')).split(':',1)[0]) in allowed] if isinstance(v,list) else v for k,v in out['integrity_audit'].items()}
    from .strict_release import AUDIT_CODES
    if 'gate_errors' in out:
        out['gate_errors']=[x for x in out['gate_errors'] if not any(x.startswith('Strict release '+code+' ') for code in AUDIT_CODES) and (not re.search(r'\b(?:section_\d+|workflow_\d+|metadata|intro|conclusion|limitations)\b',x) or any(re.search(r'\b'+re.escape(b)+r'\b',x) for b in allowed))]
    return out


def semantic_patch(root,s,t,a,ev,brief,plan,ai,history,review,feedback,prompt,bounded_data,checkpoint,attempt,targets=None):
    allowed=reviewed_targets(review,a)[:3] if targets is None else targets; ai.stage=f'semantic_block_patch_{attempt}'
    p=prompt(root,'semantic_patch')
    payload={**_compact_context(t,brief,plan),'article':a.model_dump(),'review_feedback':targeted_feedback(feedback,allowed),
             'explicit_targets':allowed,'maximum_changed_blocks':3,'writing_contract':measure(a,t,s)['contract'],
             'attempt':attempt}
    try:
        patch=ai.ask(p,bounded_data(ev,payload,p,s,LocalPatch),LocalPatch,max_output=6500)
    except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable): raise
    except AIError:
        ai.report.setdefault('semantic_patch_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'accepted':False,'reason':'AI patch request failed'})
        return a
    reason=''; candidate=a; keys=[]
    try:
        before=diagnostics(a,t,ev,history,s,brief)
        ops=[op for op in _edits(a,patch,before,ev,t.product) if op[0]!='editorial_notes']
        if patch.additional_sections or patch.additional_steps: raise ValueError('Semantic patch cannot add structural slots')
        groups=[]
        for key,kind,_ in ops:
            group='metadata' if key in ('title','seo_title','slug','description','summary','tags') else key
            groups.append(group)
        if not ops or len(set(groups))>3: raise ValueError('Patch must change one to three reader-facing blocks')
        if allowed and not set(groups)<=set(allowed): raise ValueError('Patch changes a block outside explicit review feedback')
        proposed=_apply(a,ops,ev)
        if proposed==a: raise ValueError('No content change')
        if local_errors(proposed,t,ev,history,s,brief): raise ValueError('Patch introduces deterministic content blockers')
        old,new=before['depth'],measure(proposed,t,s)
        if new['narrative_words']<min(old['narrative_words'],old['contract']['minimum_narrative_words']) or new['developed_sections']<min(old['developed_sections'],old['required_developed_sections']) or new['deficit']>old['deficit']:
            raise ValueError('Patch loses required editorial depth')
        candidate=proposed; keys=list(dict.fromkeys(groups))
    except ValueError as exc:
        reason=str(exc)
    checkpoint(root,ai.run_id,t,ev,ai.stage,patch,ai.report,[reason] if reason else [])
    ai.report.setdefault('semantic_patch_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'accepted':candidate!=a,'changed_blocks':keys,'requested_blocks':allowed,'reason':reason})
    if candidate!=a:
        _record_progress(root,s,t,candidate,ev,brief,ai,history,checkpoint)
    else:
        discard=getattr(ai,'discard_last_cached_response',None)
        if discard: discard()
    return candidate
