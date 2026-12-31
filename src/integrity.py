"""Editorial integrity checks for the aHi blog.

Exact quote matching is deterministic; entailment and synthesis are model
assessments, not proof of truth or exhaustive plagiarism detection.
"""
from collections import Counter
from .schemas import EditorialPlan, IntegrityReview, Strict, ScopeRevision
from .research import validate_brief
from .evidence_ids import normalized
from .content_audit import narrative_blocks
from .intelligence import words, topic_key
from .storage import digest


def verify_plan(plan, brief, topic, evidence, settings):
    """Never count a rejected finding as coverage; retain original evidence IDs."""
    result=brief.model_copy(deep=True)
    errors=[]
    assessments=plan.finding_assessments
    expected=set(range(len(brief.findings)))
    if Counter(x.finding_index for x in assessments)!=Counter(expected):
        return result,['Prewrite audit must assess each finding exactly once']
    for key in ('thesis','reader_decision','counterargument','tradeoff','original_contribution','verification_method'):
        if len(words(getattr(plan,key)))<8:
            errors.append('Insufficient editorial plan: '+key)
    retained=[]
    for x in sorted(assessments,key=lambda a:a.finding_index):
        f=result.findings[x.finding_index]
        if len(words(x.rationale))<5:
            errors.append('Missing prewrite finding rationale: '+str(x.finding_index))
        if x.verdict=='unsupported':
            result.excluded_claims.append(f.statement)
            continue
        if x.verdict=='qualified':
            if len(words(x.safe_statement))<4 or len(words(x.boundary))<5:
                errors.append('Qualified finding needs a bounded statement and caveat: '+str(x.finding_index))
            else:
                f.statement=x.safe_statement; f.certainty='qualified'
                result.uncertainties.append(x.boundary)
        elif f.certainty=='conflicting':
            errors.append('Conflicting finding cannot be promoted to supported: '+str(x.finding_index))
        # A supported finding retains the original statement. The auditor cannot
        # silently replace it with a different assertion or new citation.
        retained.append(f)
    result.findings=retained
    edits=getattr(plan,'scope_revisions',[])
    if len({x.field for x in edits})!=len(edits): errors.append('Duplicated research scope revision')
    for x in edits:
        if len(words(x.text))<8: errors.append('Insufficient research scope revision: '+x.field)
        else: setattr(result,x.field,x.text)
    result.excluded_claims=list(dict.fromkeys([*result.excluded_claims,*[x for x in plan.excluded_claims if x.strip()]]))
    errors.extend(validate_brief(result,topic,evidence,settings))
    return result,sorted(set(errors))


def article_manifest(article):
    """Stable IDs for all reader-facing text, plus the actual mapped claims."""
    blocks=[]; claims=[]
    def add(key,text,mapped=()):
        blocks.append({'block_id':key,'text':text})
        for i,c in enumerate(mapped):
            claims.append({'claim_id':f'{key}:{i+1}','block_id':key,**c.model_dump()})
    add('metadata','\n'.join([article.title,article.seo_title,article.description,article.summary,*article.tags]))
    add('intro',article.introduction,article.introduction_claims)
    for i,s in enumerate(article.sections,1):
        add(f'section_{i}',s.heading+'\n'+s.markdown,s.claims)
    for i,x in enumerate(article.workflow_steps,1):
        add(f'workflow_{i}','\n'.join([x.kind,x.title,x.input,x.prompt,x.expected_output,x.validation,x.handoff]))
    add('conclusion',article.conclusion,article.conclusion_claims)
    add('limitations','\n'.join(article.limitations))
    return {'blocks':blocks,'claims':claims,'article_digest':digest(article.model_dump())}


def integrity_errors(audit, manifest):
    errors=[]
    blocks={x['block_id']:x['text'] for x in manifest['blocks']}
    if Counter(x.claim_id for x in audit.fact_checks)!=Counter(x['claim_id'] for x in manifest['claims']):
        errors.append('Integrity audit missing or duplicating claim IDs')
    if Counter(x.block_id for x in audit.block_checks)!=Counter(blocks.keys()):
        errors.append('Integrity audit missing or duplicating reader-facing block IDs')
    for x in audit.fact_checks:
        if x.verdict!='supported': errors.append(f'Integrity claim not supported: {x.claim_id} ({x.verdict})')
        if len(words(x.rationale))<5: errors.append('Missing claim assessment rationale: '+x.claim_id)
    for x in audit.block_checks:
        if x.verdict!='pass' or x.source_use in ('derivative','uncertain'):
            errors.append('Integrity block needs revision: '+x.block_id)
        if len(words(x.rationale))<5: errors.append('Missing block assessment rationale: '+x.block_id)
    assessed={x.block_id:x for x in audit.block_checks}
    anchors=[]
    for key in ('thesis','counterargument','conditional_judgment','original_contribution'):
        x=getattr(audit,key); excerpt=normalized(x.excerpt)
        # Evidence must appear in the written argument, not just in a plan or notes.
        valid_block=x.block_id in {'intro','conclusion'} or x.block_id.startswith('section_')
        if not valid_block or x.block_id not in blocks or not 8<=len(words(excerpt))<=45 or excerpt not in normalized(blocks.get(x.block_id,'')) or len(words(x.rationale))<5:
            errors.append('Missing grounded editorial argument: '+key)
        if key=='original_contribution' and (x.block_id not in assessed or assessed[x.block_id].source_use!='original_synthesis'):
            errors.append('Original contribution must be in a synthesis block')
        anchors.append((x.block_id,excerpt))
    if len(set(anchors))!=len(anchors): errors.append('Editorial argument anchors must be distinct')
    for x in audit.issues:
        errors.append('Integrity issue requires correction: '+x.block_id)
        if not x.excerpt.strip() or x.block_id not in blocks or normalized(x.excerpt) not in normalized(blocks.get(x.block_id,'')) or not x.reason.strip() or not x.correction.strip():
            errors.append('Integrity issue lacks a traceable passage or correction')
    return sorted(set(errors))


def overlap_report(article,evidence):
    """Scoped, same-language overlap diagnostic, excluding fenced code.

    Matched positions, not raw gram counts; never claim Internet-wide originality.
    Existing 20-word hard-copy gate is still enforced by editorial.py.
    """
    n=12
    paragraphs=[words(p) for t in (article.introduction,*(s.markdown for s in article.sections),article.conclusion) for p in narrative_blocks(t)]
    total=sum(len(p) for p in paragraphs)
    covered=set(); sources=[]
    for e in evidence:
        tokens=words(e.text); grams={tuple(tokens[i:i+n]) for i in range(max(0,len(tokens)-n+1))}
        hits=set()
        for j,p in enumerate(paragraphs):
            for i in range(max(0,len(p)-n+1)):
                if tuple(p[i:i+n]) in grams: hits.update((j,k) for k in range(i,i+n))
        if hits:
            covered.update(hits); sources.append({'source_id':e.id,'matched_words':len(hits)})
    ratio=len(covered)/max(1,total)
    errors=['Material source prose overlap across collected documents'] if len(covered)>=40 and ratio>=.20 else []
    return {'method':'12-token contiguous overlap; prose only; collected evidence only',
            'narrative_tokens':total,'matched_tokens':len(covered),'matched_ratio':round(ratio,4),
            'sources':sources,'errors':errors,'limitations':'Cannot detect all translations, paraphrases or overlap with unseen Internet pages.'}


class AccessEdit(Strict):
    block_id:str
    text:str

class AccessPatch(Strict):
    edits:list[AccessEdit]


def apply_access_patch(plan,brief,t,ev,s,conflicts,patch):
    from .evidence_release import plan_issues
    allowed={x['block_id'] for x in conflicts}; counts=Counter(x.block_id for x in patch.edits)
    candidate=plan.model_copy(deep=True)
    editable={'plan:thesis','plan:reader_decision','plan:original_contribution','plan:verification_method'}
    scope={'reader_outcome','practical_scenario','verification_plan'}
    for edit in patch.edits:
        if edit.block_id not in allowed or counts[edit.block_id]!=1 or len(words(edit.text))<8:continue
        if edit.block_id in editable:setattr(candidate,edit.block_id[5:],edit.text)
        elif edit.block_id in scope:
            candidate.scope_revisions=[x for x in candidate.scope_revisions if x.field!=edit.block_id]+[ScopeRevision(field=edit.block_id,text=edit.text)]
    approved,errors=verify_plan(candidate,brief,t,ev,s)
    remaining=plan_issues(candidate,approved,ev)
    old={(x['block_id'],x['entity']) for x in conflicts};new={(x['block_id'],x['entity']) for x in remaining}
    if errors or not new<old:return plan,*verify_plan(plan,brief,t,ev,s),conflicts
    return candidate,approved,errors,remaining


def prepare_plan(root,s,t,brief,ev,ai,prompt,bounded_data,checkpoint):
    p=prompt(root,'prewrite_integrity'); ai.stage='prewrite_integrity'
    from .config import fresh_only
    from .published import research_related,related_review_errors
    related=research_related(t,ev,getattr(ai,'published_posts',[])) if fresh_only(s) and s.prompt_format_policy=='adaptive' else []
    payload={'topic':t.model_dump(),'research_brief':brief.model_dump(), 'published_related':related,'preserve_compact_primary':True}
    data=bounded_data(ev,payload,p,s,EditorialPlan)
    plan=ai.ask(p,data,EditorialPlan,max_output=6000)
    approved,errors=verify_plan(plan,brief,t,ev,s)
    from .config import fresh_only
    if fresh_only(s) and s.prompt_format_policy=='adaptive':
        from .evidence_release import plan_issues
        conflicts=plan_issues(plan,approved,ev)
        if conflicts:
            # One current-run correction of the plan, not a manuscript restart.
            from .ai import AIError,QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget
            ai.report.setdefault('prewrite_access_conflicts',[]).extend({'topic_id':topic_key(t),**x} for x in conflicts)
            ai.stage='prewrite_access_repair'
            try:
                ap=prompt(root,'access_repair')
                patch=ai.ask(ap,bounded_data(ev,{'topic':t.model_dump(),'access_conflicts':conflicts,'target_texts':{x['block_id']:getattr(plan,x['block_id'][5:]) if x['block_id'].startswith('plan:') else getattr(approved,x['block_id'],x['passage']) for x in conflicts}},ap,s,AccessPatch),AccessPatch,max_output=min(3000,s.max_output_tokens))
                plan,approved,errors,conflicts=apply_access_patch(plan,brief,t,ev,s,conflicts,patch)
                checkpoint(root,ai.run_id,t,ev,ai.stage,patch,ai.report,errors)
            except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
            except AIError: pass
            errors.extend('Prewrite access restriction omitted: '+x['block_id'] for x in conflicts)
    # The primary-source map is generated from the collected source itself,
    # not from the writer's chosen findings. Never trust a map returned in an
    # unrelated prewrite response. Short documents use the existing reviews.
    plan=plan.model_copy(update={'knowledge_map':None})
    if not errors:
        from .substance import build_map
        km,knowledge_errors=build_map(root,s,t,ev,approved,plan,ai,checkpoint)
        plan=plan.model_copy(update={'knowledge_map':km})
        errors.extend(knowledge_errors)
        ai.stage='prewrite_integrity'
    # Related-post novelty is assessed before spending tokens on a full draft.
    # Old posts are comparison material only, never a factual source. This
    # deliberately runs only for detected related posts, not every candidate.
    if related and not errors:
        from .schemas import PrewriteNovelty
        np=(root/'prompts'/'prewrite_novelty.md').read_text(encoding='utf-8')
        ai.stage='prewrite_novelty'
        novelty=ai.ask(np,bounded_data(ev,{'topic':t.model_dump(),'research_brief':approved.model_dump(),'editorial_plan':plan.model_dump(),'published_related':related},np,s,PrewriteNovelty),PrewriteNovelty,max_output=3000)
        novelty_errors=related_review_errors(novelty,related)
        checkpoint(root,ai.run_id,t,ev,ai.stage,novelty,ai.report,novelty_errors)
        ai.report.setdefault('prewrite_novelty',[]).append({'topic_id':topic_key(t),'related_count':len(related),'checks':novelty.model_dump(),'errors':novelty_errors})
        errors.extend(novelty_errors)
        ai.stage='prewrite_integrity'
    checkpoint(root,ai.run_id,t,ev,ai.stage,plan,ai.report,errors)
    ai.report.setdefault('prewrite_integrity',[]).append({'topic_id':topic_key(t),'status':'rejected' if errors else 'accepted','errors':errors,'input_findings':len(brief.findings),'retained_findings':len(approved.findings),'plan':plan.model_dump()})
    if not errors: checkpoint(root,ai.run_id,t,ev,'verified_brief',approved,ai.report)
    return approved,plan,errors


def final_integrity(root,s,t,a,ev,brief,plan,ai,prompt,bounded_data,checkpoint,stage):
    from .depth import enabled, measure, review_errors
    manifest=article_manifest(a)
    p=prompt(root,'final_integrity'); ai.stage='integrity_'+stage
    payload={'topic':t.model_dump(),'research_brief':brief.model_dump(),'editorial_plan':plan.model_dump(exclude={'knowledge_map'}),**manifest,**({'depth_measurement':measure(a,t,s)} if enabled(s) else {})}
    adaptive=s.prompt_format_policy=='adaptive'
    if adaptive:
        from .evidence_release import inventory
        payload['independent_risk_inventory']=inventory(a,ev)
        from .audit_completion import coverage_contract, coverage_targets, review_with_recovery
        from .precision_repair import article_anchors
        from .ai import AIError
        payload['coverage_contract']=coverage_contract(manifest,brief,enabled(s))
        p+='\nFor adaptive depth_checks and answer_checks, cite the complete reviewed manuscript block by setting excerpt to @block:<exact block_id> (example @block:section_2). Explain the specific reasoning or answer in a concise sentence of at least 5 words. Do not retype prose for these two arrays. This is a block reference, not a source quotation. The four argument anchors still require a real passage. Negative verdicts and issues must be reported.\nReturn exactly one record per ID in the four fact/block/depth/answer arrays of coverage_contract. argument_checks lists the four named top-level argument objects (NOT an additional array). All required arrays must be explicitly present; use the given IDs, not inferred numbering.'
        # Prefer passage IDs at the FIRST review, not only after a quotation
        # failure. Retain the full manuscript and fall back to the existing
        # exact-quote contract if the optional catalog exceeds the input cap.
        allowed={b['block_id'] for b in manifest['blocks'] if b['block_id'] in ('intro','conclusion') or b['block_id'].startswith(('section_','workflow_'))}
        anchored={**payload,'article_anchors':article_anchors(manifest['blocks'],allowed)}
        anchored_prompt=p+'\nWhen article_anchors are supplied, select a matching anchor_id in excerpt for each of the four argument records. For depth and answer records use the @block: ID above; an exact passage ID is also accepted. Use only matching block IDs and semantically relevant manuscript passages. If no valid passage supports the judgment, record the substantive negative verdict or issue. Python resolves IDs before validation.'
        try:
            data=bounded_data(ev,anchored,anchored_prompt,s,IntegrityReview); p=anchored_prompt
        except AIError:
            data=bounded_data(ev,payload,p,s,IntegrityReview)
    else:
        data=bounded_data(ev,payload,p,s,IntegrityReview)
    audit_stage=ai.stage
    if adaptive:
        audit,errors,incomplete=review_with_recovery(root,s,t,a,ev,brief,plan,ai,prompt,bounded_data,checkpoint,stage,manifest,p,data,enabled(s))
    else:
        audit=ai.ask(p,data,IntegrityReview,max_output=10000)
        errors=integrity_errors(audit,manifest)
        if enabled(s): errors.extend(review_errors(audit,manifest,brief))
        errors=sorted(set(errors)); incomplete=False
    ai.stage=audit_stage
    checkpoint(root,ai.run_id,t,ev,ai.stage,audit,ai.report,errors)
    result={**audit.model_dump(),'article_digest':manifest['article_digest'],'errors':errors,'passed':not errors,'audit_incomplete':incomplete,'claim_count':len(manifest['claims']),'block_count':len(manifest['blocks']), 'scope':'Model-assisted semantic review of supplied evidence, not independent human fact checking.'}
    if adaptive:
        required=coverage_contract(manifest,brief,enabled(s)); remaining=coverage_targets(audit,manifest,brief,enabled(s))
        result['review_reference_policy']='Adaptive depth/answer judgments may reference a complete reviewed block bound to its exact digest; factual source quotations and argument anchors remain exact.'
        result['coverage']={'required_ids':required,'remaining_ids':remaining,'remaining_count':sum(len(v) for v in remaining.values())}
    ai.report.setdefault('integrity_reviews',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'article_digest':manifest['article_digest'],'passed':not errors,'audit_incomplete':incomplete,'errors':errors,'claim_count':result['claim_count'],'block_count':result['block_count'],**({'coverage':result['coverage']} if adaptive else {})})
    return result,errors
