import argparse, json, os, sys, re, time
from datetime import datetime
from pathlib import Path
from .config import ROOT,load_config,allowed_models,ConfigError,require_live_credentials,fresh_only
from .storage import State,StateError,atomic_json,atomic_text,stamp,digest,slug,now
from .network import Fetcher
from .collect import collect,sitemap_links
from .ai import Gemini,AIError,QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,PayloadTooLarge,OutputTruncated,estimate_tokens,GUARD,budget_snapshot,InvalidRequest,CandidateBudget
from .schemas import TopicBatch,Article,Review,ReleaseReview,ResearchBrief,Expansion
from .research import validate_brief, dossier_info, source_policy, citation_contract
from .evidence_ids import normalize_brief, normalize_article
from .selection import select_candidates
from .intelligence import score_topic,weighted,QUALITY_MAX,duplicate,rank_evidence,topic_key
from .editorial import validate_article,validate_claims,export,history_entry,find_internal,sitemap_overlap
from .content_audit import audit_article,review_value_errors,EDITORIAL_VERSION
from .source_context import build_evidence_context
from .completion import writing_contract, expand_if_needed, recover_revision, deficit, narrative_targets, workflow_targets, repair_workflow_step, _record_progress, local_errors, error_family, deepen_if_needed
from .integrity import prepare_plan, final_integrity, overlap_report
from .depth import enabled as deep_enabled, measure as measure_depth
from .published import sync as sync_published, check as check_published
from .release_qa import required as release_qa_required, contract as release_qa_contract, errors as release_qa_errors, risk_diagnostics

APPLICATION_VERSION='3.3.4'

STATUSES={'SUCCESS','PARTIAL_SUCCESS','NO_QUALIFIED_TOPICS','RATE_LIMITED','QUOTA_EXHAUSTED','CONFIG_ERROR','FAILED','DRY_RUN','DISCOVERY_ONLY','DEFERRED','QUALITY_REJECTED'}
def report_base(run,mode):
    return dict(application_version=APPLICATION_VERSION,run_id=run,mode=mode,started_at=stamp(),status='FAILED',sources_checked=0,sources_successful=0,sources_failed=0,discovered_topics=0,duplicate_topics=0,selected_topics=0,rejected_topics=0,generated_articles=0,quality_gate_results=[],research_reports=[],topic_decisions=[],stage_progress=[],models_used=[],model_attempts=[],model_skips=[],api_requests=0,token_usage=0,cache_hits=0,warnings=[],errors=[],output_paths=[],ready_output_paths=[],rejected_output_paths=[],checkpoint_paths=[],citation_normalizations=[],completion_attempts=[],depth_completion_attempts=[],workflow_completion_attempts=[],editorial_progress={},resumed_checkpoints=[],reused_workflow_patches=[],completion_queue=[],preflight_deferrals=[],prewrite_integrity=[],integrity_reviews=[],editorial_version=EDITORIAL_VERSION)
def stage_costs(attempts):
    from .ai import stage_family
    rows={}
    for x in attempts:
        r=rows.setdefault(stage_family(x.get('stage','unknown')),{'requests':0,'successes':0,'contract_failures':0,'seconds':0.,'input_bytes':0,'reported_tokens':0})
        r['requests']+=1;r['successes']+=x.get('outcome')=='success';r['contract_failures']+=x.get('contract_valid') is False
        r['seconds']=round(r['seconds']+x.get('duration_seconds',0),2);r['input_bytes']+=x.get('input_bytes',0);r['reported_tokens']+=x.get('reported_tokens',0)
    return rows

def generation_metrics(report,active):
    """Keep manuscript quality, audit reliability and provider efficiency separate."""
    audits=report.get('strict_release_audits',[])
    attempts=report.get('model_attempts',[])
    ready=report['generated_articles']; calls=report['api_requests']
    return {'attempted_manuscripts':active,'machine_accepted':ready,
            'acceptance_rate':round(ready/max(1,active),4),'quality_bypass_allowed':False,
            'human_approved':None,'publication_state':'unconfirmed',
            'strict_audits':len(audits),'strict_audits_passed':sum(x.get('passed') is True for x in audits),
            'audit_record_defects':sum(x.get('audit_contract_issue_count',0) for x in audits),
            'strict_content_findings':sum(x.get('content_issue_count',0) for x in audits),
            'audit_recovery_responses':sum(r.get('wave',0)>0 and 'returned' in r for x in audits for r in x.get('recovery',[])),
            'model_transport_successes':sum(x.get('outcome')=='success' for x in attempts),
            'model_contract_failures':sum(x.get('contract_valid') is False for x in attempts),
            'candidate_deferrals':len(report.get('candidate_deferrals',[])),
            'research_candidates_started':report.get('candidate_budget',{}).get('research_attempted',0),
            'same_run_completion_attempts':sum(x.get('action')=='admitted' for x in report.get('current_run_recovery',[])),
            'audit_to_content_escalations':len(report.get('audit_to_content_escalations',[])),
            'equivalent_retry_skips':sum(r.get('outcome') in ('same_claim_evidence_repair_already_attempted','stable_material_defect_escalate_without_equivalent_retry') for x in audits for r in x.get('recovery',[])),
            'semantic_transactions_committed':sum(x.get('accepted') is True for x in report.get('semantic_patch_attempts',[])),
            'rate_window_wait_seconds':report.get('recovery_budget',{}).get('by_reason',{}).get('local_rate_window',0),
            'reserve_rebalances':len(report.get('recovery_reserve_events',[])),
            'stage_continuations':len(report.get('stage_continuations',[])),
            'stage_interruptions':len(report.get('stage_interruptions',[])),
            'wait_reallocations':len(report.get('wait_allocation_events',[])),
            'transient_circuits_opened':sum(x.get('circuit_open') is True for x in report.get('provider_backoff_events',[])),
            'cumulative_wait_seconds':report.get('recovery_budget',{}).get('run_wait_seconds',0),
            'provider_failed_seconds':round(sum(x.get('duration_seconds',0) for x in attempts if x.get('outcome')!='success'),2),
            'recovery_wait_seconds':round(sum(x.get('wait_seconds',0) for x in report.get('recovery_retries',[])),2),
            'wait_seconds_by_reason':dict(report.get('recovery_budget',{}).get('by_reason',{})),
            'stage_costs':stage_costs(attempts),
            'knowledge_maps_passed':sum(not x.get('errors') for x in report.get('knowledge_maps',[])),
            'knowledge_maps_attempted':len(report.get('knowledge_maps',[])),
            'convergence_skips':len(report.get('convergence_skips',[])),
            'blueprint_contract_failures':len(report.get('drafting_failures',[])),
            'source_substance_audits':len(report.get('source_substance_audits',[])),
            'source_substance_passed':sum(x.get('passed') is True for x in report.get('source_substance_audits',[])),
            'source_substance_content_issues':sum(not z.get('contract') for x in report.get('source_substance_audits',[]) for z in x.get('issues',[])),
            'source_overlap_rejections':sum('Long verbatim source overlap' in x.get('errors',[]) for x in report.get('quality_gate_results',[])),
            'api_requests_per_ready_article':round(calls/ready,2) if ready else None,
            'tokens_per_ready_article':round(report['token_usage']/ready,2) if ready else None}

def prompt(root,*names):
    if names in (('draft_blueprint',),('draft_sections',),('semantic_patch',),('quality_review',),('final_integrity',)):
        return '\n\n'.join((root/'prompts'/f'{name}.md').read_text(encoding='utf-8') for name in ('ahi_editorial_voice',*names))
    # Use stage-specific policy to avoid spending context on full writer manuals
    # during verification. The full article and evidence remain available.
    if names in (('workflow_step',),('legacy_workflow_step',),('adaptive_workflow_step',),('prompt_test_plan',),('prompt_test_run',),('prompt_test_judge',),('integrity_coverage',),('argument_coverage',),('claim_anchor_repair',),('append_prose',),('local_completion',),('risk_record_repair',)): return (root/'prompts'/f'{names[0]}.md').read_text(encoding='utf-8')
    shared=('editorial_standard','ahi_editorial_voice')
    if any(n in names for n in ('article_writer','completion')):
        shared+=('content_contracts','editorial_depth')
    elif 'research_brief' in names:
        shared+=('content_contracts',)
    return '\n\n'.join((root/'prompts'/f'{name}.md').read_text(encoding='utf-8') for name in (*shared,*names))
from .payload import bounded_data

def checkpoint(root,run,t,evidence,stage,value,report,errors=None):
    # Inspectable intermediate data; never treated as a publishable article.
    # Run / stage values are controlled by the CLI and editorial pipeline.
    from .storage import safe_path
    dest=safe_path(root/'reports','checkpoints',slug(run),topic_key(t)) / (stage+'.json')
    atomic_json(dest,{'status':'unreviewed_checkpoint','stage':stage,'topic':t.model_dump(),
                      'editorial_version':EDITORIAL_VERSION,'sources':[e.public() for e in evidence],
                      'validation_errors':errors or [],'data':value.model_dump() if hasattr(value,'model_dump') else value})
    relative=dest.relative_to(root).as_posix()
    paths=report.setdefault('checkpoint_paths',[])
    if relative not in paths: paths.append(relative)


def pending_add(state,t,evidence,reason,s):
    if fresh_only(s): return
    key=topic_key(t); rows=state.data['pending']; rows[:]=[p for p in rows if p.get('id')!=key]
    rows.insert(0,{'id':key,'title':t.title,'product':t.product,'topic':t.model_dump(),'urls':[e.url for e in evidence],'refs':[e.public() for e in evidence],'reason':reason,'at':stamp()}); state.prune(s); state.save()
def rejected_hold(state,t,evidence):
    rows=state.data.setdefault('editorial_rejections',{})
    rows[topic_key(t)]={'at':stamp(),'fingerprint':digest([(e.id,digest(e.text)) for e in evidence]),'editorial_version':EDITORIAL_VERSION}
    for key in list(rows)[:max(0,len(rows)-200)]: del rows[key]

def pending_remove(state,t):
    state.data['pending']=[p for p in state.data['pending'] if p.get('id')!=topic_key(t)]

def evaluate(root,s,t,a,ev,brief,ai,history,scoring,stage,plan=None):
    getattr(ai,'report',{}).setdefault('current_review_digests',{})[topic_key(t)]=digest(a.model_dump())
    errs,warns,count=validate_article(a,t,ev,history,s=s)
    audit=audit_article(a,t,s,brief)
    overlap=overlap_report(a,ev)
    audit['source_overlap']=overlap
    from .overlap_locator import locate
    audit['verbatim_overlap_locations']=locate(a,ev)
    from .publication import publication_checks, style_diagnostics, scan_overlap
    audit['publication_checks']=publication_checks(a,ev,strict_commands=s.prompt_format_policy=='adaptive' and fresh_only(s),product=t.product)
    audit['style_diagnostics']=style_diagnostics(a)
    planned=getattr(ai,'report',{}).get('section_plans',{}).get(topic_key(t))
    if planned: audit['planned_section_contributions']=planned
    corpus=getattr(ai,'current_scan_evidence',None)
    if corpus is not None:
        audit['current_scan_overlap']=scan_overlap(a,corpus)
    errs=list(dict.fromkeys([*errs,*audit['errors'],*overlap['errors'],*audit.get('current_scan_overlap',{}).get('errors',[])]))
    warns=list(dict.fromkeys([*warns,*audit['warnings']]))
    p=prompt(root,'quality_review')
    strict_qa=release_qa_required(s)
    response_schema=ReleaseReview if strict_qa else Review
    if strict_qa:
        audit['release_qa_contract']=release_qa_contract(a)
        from .evidence_release import inventory, availability_issues, article_blocks
        from .published import related_sections
        audit['risk_passages']=inventory(a,ev)
        audit['access_conflicts']=availability_issues(article_blocks(a),ev)
        audit['related_posts']=related_sections(a,getattr(ai,'published_posts',[]))
    ai.stage=stage
    contract=writing_contract(a,t,s)
    if fresh_only(s) and s.prompt_format_policy=='adaptive' and s.draft_generation_policy=='section_first':
        # content_audit already contains the complete depth measurement. Do
        # not send the same table twice to the semantic reviewer.
        contract={k:v for k,v in contract.items() if k!='depth_measurement'}
    payload={'stage':stage,'preserve_compact_primary':True,'topic':t.model_dump(),'research_brief':brief.model_dump(),'article':a.model_dump(),'deterministic_errors':errs,'content_audit':audit,'writing_contract':contract,'source_policy':source_policy(t,ev,s),**({'editorial_plan':plan.model_dump()} if plan else {})}
    use_records=bool(strict_qa and plan is not None and fresh_only(s) and stage.startswith('final_review'))
    core_key=digest([t.model_dump(),a.model_dump(),brief.model_dump(),[(e.public(),digest(e.text)) for e in ev],plan.model_dump() if plan else None,audit.get('related_posts',[]),errs])
    if use_records and not hasattr(ai,'_current_quality_records'): ai._current_quality_records={}
    saved=getattr(ai,'_current_quality_records',{}).get(core_key) if use_records else None
    conflicts=[]
    reusable={};risk_contexts={}
    if use_records:
        from .risk_completion import record_contexts,reusable_records
        from .payload import compact_projection
        risk_contexts=record_contexts(t,a,ev,brief,plan)
        reusable=reusable_records(ai,risk_contexts)
        payload=compact_projection(payload)
        if reusable and not saved:
            payload['content_audit']={**payload['content_audit'],'risk_passages':[r for r in audit['risk_passages'] if r['risk_id'] not in reusable],
                'previously_reviewed_risk_records':[x.model_dump() for x in reusable.values()]}
            p+='\nRisk coverage is split by exact current-run context. Return risk_checks for every remaining risk_passages ID. Previously reviewed records are supplied for context, not approval. Independently assess the whole manuscript and report any newly found contradiction, including a negative for a previously reviewed ID. Never ignore negative findings.'
    if saved:
        review=response_schema.model_validate(saved['review']); split=False; conflicts=list(saved['conflicts'])
        ai.report.setdefault('quality_record_reuses',[]).append({'topic_id':topic_key(t),'article_digest':digest(a.model_dump()),'policy':'same_run_exact_dossier_and_article'})
    else:
        split=False
        try:
            data=bounded_data(ev,payload,p,s,response_schema)
            review=ai.ask(p,data,response_schema,max_output=6500 if strict_qa else 6000)
        except (PayloadTooLarge,OutputTruncated) as exc:
            if not strict_qa: raise
            # Keep the entire article, negative diagnostics and related records.
            # Risk assessments can be returned independently in smaller batches.
            from .payload import compact_projection
            split=True
            payload=compact_projection(payload)
            payload['content_audit']={**payload['content_audit'],'risk_passages':[],'risk_review_deferred':True}
            p=prompt(root,'quality_review')+'\nOversize transport fallback: assess the ENTIRE article and all publication criteria as usual. Risk records are requested in separate evidence batches; return risk_checks=[] in this call. No automatic release approval. Report unsupported facts and negative findings even though risk records are deferred.'
            ai.report.setdefault('payload_recovery',[]).append({'topic_id':topic_key(t),'stage':stage,'strategy':'split_risk_records','required_bytes':getattr(exc,'required_bytes',None),'cap_bytes':getattr(exc,'cap_bytes',None),'trigger':type(exc).__name__,'risk_count':len(audit['risk_passages'])})
            data=bounded_data(ev,payload,p,s,response_schema)
            ai.stage=stage+'_core'
            try:
                review=ai.ask(p,data,response_schema,max_output=6500)
            except OutputTruncated:
                # The remaining output can still be too large for a full reviewer.
                # Split only the response contract, not the manuscript or evidence.
                from .schemas import QualityScoreResponse,PublicationDecisionsResponse
                qprompt=p+'\nReturn ONLY scores, reader value and factual/editorial issues. Read the entire article. Do not return publication or risk records.'
                ai.stage=stage+'_scores'
                qresponse=ai.ask(qprompt,bounded_data(ev,payload,qprompt,s,QualityScoreResponse),QualityScoreResponse,max_output=4500)
                checkpoint(root,ai.run_id,t,ev,ai.stage,qresponse,ai.report)
                pprompt=p+'\nReturn ONLY six publication_qa and all related_checks. Read the entire article, including all deterministic and negative findings. No scores or risk records.'
                ai.stage=stage+'_publication'
                pub=ai.ask(pprompt,bounded_data(ev,payload,pprompt,s,PublicationDecisionsResponse),PublicationDecisionsResponse,max_output=4500)
                checkpoint(root,ai.run_id,t,ev,ai.stage,pub,ai.report)
                review=ReleaseReview.model_validate({**qresponse.model_dump(),**pub.model_dump(),'risk_checks':[]})
                ai.report.setdefault('payload_recovery',[]).append({'topic_id':topic_key(t),'stage':stage,'strategy':'split_scores_publication_risks','trigger':'OutputTruncated'})
    code_errors=list(errs)
    if strict_qa:
        from .evidence_release import bind_passages,errors as risk_errors
        review=bind_passages(review.model_copy(deep=True),ev)
        from .risk_completion import repair_risks,repairable_ids
        if split:
            # No unrequested positive record is accepted as batch coverage.
            review.risk_checks=[x for x in review.risk_checks if x.verdict in ('contradicted','insufficient')]
        if use_records and reusable:
            from .risk_completion import merge_reusable
            review,kept=merge_reusable(review,reusable)
            if kept: ai.report.setdefault('risk_record_reuses',[]).append({'topic_id':topic_key(t),'article_digest':digest(a.model_dump()),'retained_ids':kept,'context_digests':{rid:risk_contexts[rid] for rid in kept},'policy':'same_run_exact_risk_block_neighbors_metadata_limitations_topic_brief_plan_evidence'})
        if split or (plan is not None and s.max_repairs and repairable_ids(risk_errors(review,a,ev),review)):
            # The full original inventory remains authoritative in the report
            # and final export validator, even when transport was split.
            review=repair_risks(root,s,t,a,ev,review,ai,prompt,bounded_data,checkpoint)

        if use_records:
            from .risk_completion import remember_records
            remember_records(ai,review,a,ev,risk_contexts)
            from .release_qa import invalid_decisions
            if invalid_decisions(review,a):
                if not saved:
                    mark=getattr(ai,'mark_contract',None)
                    if mark: mark(False)
                    discard=getattr(ai,'discard_last_cached_response',None)
                    if discard: discard()
                from .release_recovery import repair_publication
                review,new_conflicts=repair_publication(root,s,t,a,ev,review,ai,bounded_data,checkpoint)
                conflicts=list(dict.fromkeys([*conflicts,*new_conflicts]))
            ai._current_quality_records[core_key]={'review':review.model_dump(),'conflicts':conflicts}
    errs.extend(conflicts)
    q=weighted(review.scores,scoring['quality'],QUALITY_MAX)
    if not review.supported: errs.append('AI reviewer found unsupported claims')
    if not review.original: errs.append('AI reviewer found insufficient originality')
    if review.fake_experience: errs.append('AI reviewer found fabricated experience')
    if review.factual_issues: errs.append('AI reviewer flagged factual issues')
    errs.extend(review_value_errors(review))
    if strict_qa: errs.extend(release_qa_errors(review,a,ev,audit['related_posts']))
    if q<s.min_article_quality_score: errs.append('Quality score below threshold')
    floors={'accuracy':s.min_accuracy_score,'sources':s.min_source_score,'depth':s.min_depth_score,'utility':s.min_utility_score,'originality':s.min_originality_score,'seo':s.min_seo_score,'vietnamese':s.min_vietnamese_score,'formatting':s.min_formatting_score}
    for dimension,minimum in floors.items():
        if getattr(review.scores,dimension)<minimum: errs.append(f'{dimension} score below mandatory floor {minimum}')
    result={**review.model_dump(),'quality_article_digest':digest(a.model_dump()),'quality_score':q,'stage':stage,'deterministic_errors':code_errors,'gate_errors':list(errs),'word_count':count,'content_audit':audit,'writing_contract':writing_contract(a,t,s),'editorial_version':EDITORIAL_VERSION,'score_floors':floors,'gate_passed':not errs,'audit_incomplete':any(e.startswith(('Publication QA record invalid:','Publication QA conflicting negative record:','Publication QA decisions missing')) for e in errs)}
    if plan is not None and stage.startswith('final_review'):
        ai.report.setdefault('latest_quality_reviews',{})[topic_key(t)]={'score':q,'article_digest':result['quality_article_digest'],'stage':stage,'gate_errors':list(errs),'score_floors':floors}
        checkpoint(root,ai.run_id,t,ev,'quality_core_result',result,ai.report,list(errs))
    if plan is not None and stage.startswith('final_review') and not errs:
        from .substance import required as substance_required,run_review as review_substance
        if substance_required(s,t,ev):
            substance,substance_errors=review_substance(root,s,t,a,ev,brief,plan,ai,checkpoint)
            errs.extend(substance_errors)
            result.update(source_substance=substance,gate_errors=list(errs),gate_passed=not errs,
                          audit_incomplete=bool(substance_errors) and all(x.get('contract') for x in substance.get('issues',[])))
            if errs: return result,errs,warns,count
        if strict_qa:
            from .strict_release import run_audit
            release,release_errors=run_audit(root,s,t,a,ev,brief,ai,bounded_data,checkpoint)
            errs.extend(release_errors)
            result.update(strict_release=release,gate_errors=list(errs),gate_passed=not errs,audit_incomplete=bool(release.get('audit_contract_issue_count')))
            if errs:
                return result,errs,warns,count
            from .citation_rendering import article_marker_errors
            errs.extend(article_marker_errors(a,ev,release,review.model_dump().get('risk_checks',[]),final=True))
            if errs:
                result.update(gate_errors=list(errs),gate_passed=False)
                return result,errs,warns,count
        checkpoint(root,ai.run_id,t,ev,stage,review,ai.report)
        # Stabilize the text-only runtime examples before the expensive final
        # integrity review. A failing prompt may change its workflow block;
        # reviewing the whole pre-repair manuscript first wastes the approval.
        # No tool execution is enabled by this order, and final export still
        # requires independent integrity checks for the exact final article.
        if s.prompt_runtime_tests and s.prompt_format_policy=='adaptive':
            from .prompt_trials import test_article_prompts
            trials,trial_errors=test_article_prompts(root,s,t,a,ev,ai,checkpoint)
            errs.extend(trial_errors)
            result.update(prompt_trials=trials,gate_errors=list(errs),gate_passed=not errs)
            if any(x['status']=='external_not_tested' for x in trials):
                warns.append('Some prompts require external tools/media; only documented/manual verification, no execution claim')
            if errs:
                result['integrity_deferred_until_runtime_ready']=True
                return result,errs,warns,count
        integrity,issues=final_integrity(root,s,t,a,ev,brief,plan,ai,prompt,bounded_data,checkpoint,stage)
        errs.extend(issues)
        result.update(integrity_audit=integrity,audit_incomplete=integrity.get('audit_incomplete',False),gate_errors=list(errs),gate_passed=not errs)
    return result,errs,warns,count

def revision_feedback(review):
    """Send actionable feedback rather than the report's repeated full metrics."""
    out={k:review[k] for k in ('scores','quality_score','criterion_notes','reader_value','issues','improvements','blocking_issues','factual_issues','publication_qa','risk_checks','related_checks','supported','original','fake_experience','gate_errors','deterministic_errors') if k in review}
    if review.get('risk_checks') or review.get('content_audit',{}).get('access_conflicts'):
        out['risk_passages']=review.get('content_audit',{}).get('risk_passages',[])
        out['access_conflicts']=review.get('content_audit',{}).get('access_conflicts',[])
    if review.get('related_checks'):
        out['related_posts']=review.get('content_audit',{}).get('related_posts',[])
    if review.get('prompt_trials'):
        out['prompt_trials']=[{k:x[k] for k in ('index','status','failures','criteria') if k in x} for x in review['prompt_trials'] if x['status']=='failed']
    if review.get('strict_release'):
        from .strict_release import repairable_content_issues
        out['strict_release_issues']=repairable_content_issues(review['strict_release'])
    if review.get('source_substance'):
        out['source_substance_issues']=[x for x in review['source_substance'].get('issues',[]) if not x.get('contract')]
    audit=review.get('integrity_audit')
    if audit:
        out['integrity_audit']={k:audit.get(k,[]) for k in ('errors','issues')}
        for key,passes in (('fact_checks','supported'),('block_checks','pass'),('depth_checks','pass'),('answer_checks','answered')):
            out['integrity_audit'][key]=[v for v in audit.get(key,[]) if v.get('verdict')!=passes or v.get('missing') or v.get('source_use') in ('derivative','uncertain')]
    return out


def _revision_preserves_depth(before,after,t,s):
    old=measure_depth(before,t,s); new=measure_depth(after,t,s)
    return (new['narrative_words']>=min(old['narrative_words'],old['contract']['minimum_narrative_words'])
            and new['developed_sections']>=min(old['developed_sections'],old['required_developed_sections'])
            and new['deficit']<=old['deficit'])


def workflow_integrity_targets(result,errors):
    """Only actual workflow-local judgments qualify; missing coverage alone does not."""
    from .audit_completion import coverage_only
    substantive=[e for e in errors if not coverage_only([e])]
    prefixes=('Depth review found incomplete reasoning or utility: workflow_', 'Integrity block needs revision: workflow_')
    if not substantive or any(not e.startswith(prefixes) for e in substantive): return {}
    indices={int(e.rsplit('_',1)[-1]) for e in substantive if e.rsplit('_',1)[-1].isdigit()}
    audit=result.get('integrity_audit',{})
    return {i:{'errors':[e for e in substantive if e.endswith('workflow_'+str(i))],
               'assessments':[r for g in ('block_checks','depth_checks') for r in audit.get(g,[]) if r.get('block_id')=='workflow_'+str(i)]}
            for i in sorted(indices) if i>0}


def repair_and_review(root,s,t,a,ev,brief,ai,history,scoring,resumed=False,plan=None,initial_evaluation=None):
    # Spend completion calls on missing prose/steps before asking the reviewer.
    # A restored revision has already passed the draft/revision stages in its
    # earlier run, but must pass a fresh final review against freshly fetched sources.
    remaining=3
    def complete(article,label):
        nonlocal remaining
        if deep_enabled(s):
            # Two independent correction paths. Never spend a full-article
            # rewrite on a deficient workflow step. Persist each accepted patch.
            _record_progress(root,s,t,article,ev,brief,ai,history,checkpoint)
            stalled=False
            # At most four prose-edit rounds per active candidate. This is a
            # convergence guard, not a Gemini request/rate limit.
            for attempt in range(1,5):
                before=measure_depth(article,t,s)
                indices,additional=narrative_targets(before)
                if not indices and not additional: break
                try:
                    article,used=deepen_if_needed(root,s,t,article,ev,brief,ai,history,label,prompt,bounded_data,checkpoint,plan=plan,focus=stalled,attempt=attempt)
                except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
                except AIError:
                    ai.report['warnings'].append('Prose repair response failed; retaining current-run manuscript')
                    used=1
                improved=measure_depth(article,t,s)['deficit']<before['deficit']
                if not used or (stalled and not improved): break
                stalled=not improved
            # Do not create expensive prompts for a severely underdeveloped
            # article before its narrative is usable. Save and resume it first.
            m=measure_depth(article,t,s)
            if any(e in m['errors'] for e in ('Deep editorial prose insufficient','Too few distinct editorial sections','Too many underdeveloped sections','Section reduced to a summary or outline')):
                return article
            # Per-step nonprogress protection, not an API quota. Continue
            # repairing other steps if a particular step cannot be improved.
            attempts={}
            while True:
                before=measure_depth(article,t,s)
                targets=[i for i in workflow_targets(article,before) if attempts.get(i,0)<2]
                if not targets: break
                index=targets[0]; attempts[index]=attempts.get(index,0)+1
                try:
                    article,_=repair_workflow_step(root,s,t,article,ev,brief,ai,history,label,index,prompt,bounded_data,checkpoint,plan,attempts[index])
                except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
                except AIError:
                    ai.report['warnings'].append('Workflow repair response failed; retaining current-run manuscript')
            return article
        if remaining<=0: return article
        article,used=expand_if_needed(root,s,t,article,ev,brief,ai,history,label,
                                      prompt,bounded_data,checkpoint,plan=plan)
        remaining-=used
        return article
    if deep_enabled(s):
        # Local validation is an admission gate to the expensive AI review.
        # No score is fabricated or carried over when it has not run.
        rounds=[]
        a,_=normalize_article(a,ev,canonicalize=s.prompt_format_policy!='adaptive')
        if s.prompt_format_policy=='adaptive' and s.max_repairs and validate_claims(a,ev):
            from .precision_repair import repair_claims
            try:
                a=repair_claims(root,s,t,a,ev,brief,ai,history,prompt,bounded_data,checkpoint)
            except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
            except AIError: ai.report['warnings'].append('Citation patch request failed; continuing current-run local repair')
        if fresh_only(s) and s.draft_generation_policy=='section_first' and s.prompt_format_policy=='adaptive':
            from .drafting import restore_missing_slots
            a=restore_missing_slots(root,s,t,a,ev,brief,plan,ai,history,bounded_data,checkpoint)
        a=complete(a,'resumed' if resumed else 'draft')
        def local_result(article):
            errors=sorted(local_errors(article,t,ev,history,s,brief))
            audit=audit_article(article,t,s,brief); audit['source_overlap']=overlap_report(article,ev)
            from .publication import publication_checks
            audit['publication_checks']=publication_checks(article,ev,strict_commands=s.prompt_format_policy=='adaptive' and fresh_only(s),product=t.product)
            from .editorial import formatting_locations
            audit['format_locations']=formatting_locations(article,ev,s)
            from .overlap_locator import locate
            audit['verbatim_overlap_locations']=locate(article,ev)
            _,warns,count=validate_article(article,t,ev,history,s=s)
            result={'stage':'local_preflight','quality_score':None,'gate_passed':False,'gate_errors':errors,'deterministic_errors':errors,'content_audit':audit,'writing_contract':writing_contract(article,t,s),'editorial_version':EDITORIAL_VERSION,'review_skipped':True}
            return result,errors,sorted(set(warns+audit['warnings'])),count
        def decorate(result):
            return {**result,'source_policy':source_policy(t,ev,s),'review_rounds':rounds,'score_change':None,'resumed_revision':resumed,'required_threshold':s.min_article_quality_score,'research_dossier':dossier_info(ev),'editorial_plan':plan.model_dump() if plan else None}
        final,errs,warns,count=local_result(a)
        # Structural deficits are recoverable. Never spend review tokens on a
        # candidate that cannot pass the code gate in its current revision.
        if errs and fresh_only(s) and s.prompt_format_policy=='adaptive':
            from .local_completion import complete_local
            a=complete_local(root,s,t,a,ev,brief,ai,history,prompt,bounded_data,checkpoint,plan)
            final,errs,warns,count=local_result(a)
        elif not measure_depth(a,t,s)['errors'] and errs and s.max_repairs:
            p=prompt(root,'article_writer','editorial_revision','repair')
            ai.stage='local_blocker_repair'
            data=bounded_data(ev,{'topic':t.model_dump(),'research_brief':brief.model_dump(),'article_to_repair':a.model_dump(),'review':{'gate_errors':errs,'deterministic_errors':errs},'writing_contract':writing_contract(a,t,s),'source_policy':source_policy(t,ev,s),**({'editorial_plan':plan.model_dump()} if plan else {})},p,s,Article)
            candidate,fixes=normalize_article(ai.ask(p,data,Article),ev,canonicalize=s.prompt_format_policy!='adaptive')
            candidate_errors=local_errors(candidate,t,ev,history,s,brief)
            if _revision_preserves_depth(a,candidate,t,s) and candidate_errors<set(errs):
                a=candidate; _record_progress(root,s,t,a,ev,brief,ai,history,checkpoint)
                ai.report.setdefault('citation_normalizations',[]).extend({'topic_id':topic_key(t),'stage':ai.stage,**f} for f in fixes)
            else:
                discard=getattr(ai,'discard_last_cached_response',None)
                if discard: discard()
            final,errs,warns,count=local_result(a)
        if errs:
            ai.report.setdefault('preflight_deferrals',[]).append({'topic_id':topic_key(t),'errors':errs,'remaining_deficit':measure_depth(a,t,s)['deficit'],'score':None})
            checkpoint(root,ai.run_id,t,ev,'local_preflight_result',final,ai.report,errs)
            ai.report.setdefault('editorial_progress',{}).setdefault(topic_key(t),{}).update(remaining_errors=errs,last_quality_score=None,last_review_stage='local_preflight')
            return a,decorate(final),errs,warns,count
        # Already complete drafts need only one full quality review followed by
        # integrity. Do not force a rewrite of a passing draft.
        final,errs,warns,count=initial_evaluation if initial_evaluation is not None and initial_evaluation[0].get('quality_article_digest')==digest(a.model_dump()) else evaluate(root,s,t,a,ev,brief,ai,history,scoring,'final_review',plan=plan)
        rounds.append(final)
        for attempt in range(s.max_repairs):
            if not errs: break
            # Incomplete reviewer records are not defects in the manuscript.
            # Retain the article and resume its audit rather than rewriting it.
            if final.get('audit_incomplete'):
                from .strict_release import repairable_content_issues,unresolved_content_targets
                strict=final.get('strict_release',{})
                if not repairable_content_issues(strict) and not any(e.startswith('Publication QA requires revision:') for e in errs): break
                if unresolved_content_targets(strict):
                    ai.report.setdefault('audit_to_content_escalations',[]).append({'topic_id':topic_key(t),'article_digest':digest(a.model_dump()),'targets':unresolved_content_targets(strict),'stage':final.get('stage')})

            from .risk_completion import REPAIRABLE
            if errs and all(e.startswith((*tuple(x for x in REPAIRABLE if not x.startswith('Risk evidence misclassified')),'Risk evidence assessment unknown ID: ')) for e in errs):
                # No content defect was established; a failed evidence record
                # retry is not a reason to rewrite good prose. Fail closed.
                break
            targets=workflow_integrity_targets(final,errs) if s.prompt_format_policy=='adaptive' else {}
            if targets and all(i<=len(a.workflow_steps) for i in targets):
                old=a
                for index,feedback in targets.items():
                    a,_=repair_workflow_step(root,s,t,a,ev,brief,ai,history,'integrity',index,prompt,bounded_data,checkpoint,plan,attempt+1,integrity_feedback=feedback)
                if a==old: break
                final,errs,warns,count=evaluate(root,s,t,a,ev,brief,ai,history,scoring,f'final_review_after_workflow_integrity_{attempt+1}',plan=plan)
                rounds.append(final)
                continue
            if s.prompt_format_policy=='adaptive' and final.get('prompt_trials') and all(x.startswith('Prompt trial failed:') for x in errs):
                old=a
                for item in final['prompt_trials']:
                    if item['status']!='failed': continue
                    feedback={k:item[k] for k in ('failures','criteria','plan') if k in item}
                    a,_=repair_workflow_step(root,s,t,a,ev,brief,ai,history,'runtime',item['index'],prompt,bounded_data,checkpoint,plan,attempt+1,runtime_failure=feedback)
                if a==old: break
                final,errs,warns,count=evaluate(root,s,t,a,ev,brief,ai,history,scoring,f'final_review_after_trial_repair_{attempt+1}',plan=plan)
                rounds.append(final)
                continue
            if fresh_only(s) and s.prompt_format_policy=='adaptive' and s.draft_generation_policy=='section_first':
                from .semantic_completion import semantic_patch
                from .semantic_completion import repair_groups
                groups=repair_groups(final,a)
                candidate=a
                for n,group in enumerate(groups,1):
                    candidate=semantic_patch(root,s,t,candidate,ev,brief,plan,ai,history,final,revision_feedback(final),prompt,bounded_data,checkpoint,f'{attempt+1}_{n}',targets=group)
                if candidate==a: continue
                a=candidate
                final,errs,warns,count=evaluate(root,s,t,a,ev,brief,ai,history,scoring,f'final_review_after_semantic_patch_{attempt+1}',plan=plan)
                rounds.append(final)
                continue
            p=prompt(root,'article_writer','editorial_revision','repair')
            ai.stage=f'repair_{attempt+1}'
            data=bounded_data(ev,{'topic':t.model_dump(),'research_brief':brief.model_dump(),'article_to_repair':a.model_dump(),'review':revision_feedback(final),'writing_contract':writing_contract(a,t,s),'source_policy':source_policy(t,ev,s),**({'editorial_plan':plan.model_dump()} if plan else {})},p,s,Article)
            candidate,fixes=normalize_article(ai.ask(p,data,Article),ev,canonicalize=s.prompt_format_policy!='adaptive')
            # Only replace a locally complete article with another complete one.
            if not _revision_preserves_depth(a,candidate,t,s) or local_errors(candidate,t,ev,history,s,brief):
                checkpoint(root,ai.run_id,t,ev,'discarded_'+ai.stage,candidate,ai.report)
                discard=getattr(ai,'discard_last_cached_response',None)
                if discard: discard()
                ai.report['warnings'].append('Repair would introduce structural/source blockers; retained complete article')
                break
            a=candidate; _record_progress(root,s,t,a,ev,brief,ai,history,checkpoint)
            ai.report.setdefault('citation_normalizations',[]).extend({'topic_id':topic_key(t),'stage':ai.stage,**f} for f in fixes)
            final,errs,warns,count=evaluate(root,s,t,a,ev,brief,ai,history,scoring,f'final_review_after_repair_{attempt+1}',plan=plan)
            rounds.append(final)
        ai.report.setdefault('editorial_progress',{}).setdefault(topic_key(t),{}).update(last_quality_score=final['quality_score'],remaining_errors=list(errs),last_review_stage=final['stage'])
        checkpoint(root,ai.run_id,t,ev,'final_review_result',final,ai.report,list(errs))
        return a,decorate(final),errs,warns,count
    rounds=[]
    if not resumed:
        a=complete(a,'draft')
        first,errs,warns,count=evaluate(root,s,t,a,ev,brief,ai,history,scoring,'draft_review',plan=plan)
        rounds.append(first)
        p=prompt(root,'article_writer','editorial_revision')
        data=bounded_data(ev,{'topic':t.model_dump(),'research_brief':brief.model_dump(),'article_to_repair':a.model_dump(),'review':revision_feedback(first),'writing_contract':writing_contract(a,t,s),'source_policy':source_policy(t,ev,s),**({'editorial_plan':plan.model_dump()} if plan else {})},p,s,Article)
        ai.stage='revision'
        revised,fixes=normalize_article(ai.ask(p,data,Article),ev,canonicalize=s.prompt_format_policy!='adaptive')
        if not deep_enabled(s) or _revision_preserves_depth(a,revised,t,s):
            a=revised
            ai.report.setdefault('citation_normalizations',[]).extend({'topic_id':topic_key(t),'stage':ai.stage,**f} for f in fixes)
        else:
            ai.report['warnings'].append('Full revision would reduce developed prose; retained stronger draft for targeted completion')
            checkpoint(root,ai.run_id,t,ev,'discarded_revision',revised,ai.report)
        checkpoint(root,ai.run_id,t,ev,'revision',a,ai.report)
    a=complete(a,'resumed' if resumed else 'revision')
    final,errs,warns,count=evaluate(root,s,t,a,ev,brief,ai,history,scoring,'final_review',plan=plan)
    rounds.append(final)
    if deep_enabled(s):
        progress=ai.report.setdefault('editorial_progress',{}).setdefault(topic_key(t),{})
        progress.update(last_quality_score=final['quality_score'],remaining_errors=list(errs),last_review_stage='final_review')
        checkpoint(root,ai.run_id,t,ev,'final_review_result',final,ai.report,list(errs))
    first=rounds[0]
    for attempt in range(s.max_repairs):
        if not errs: break
        if deep_enabled(s) and measure_depth(a,t,s)['errors']:
            # Preserve the best candidate rather than resending an enormous
            # rewrite when the missing work is already identified.
            break
        p=prompt(root,'article_writer','editorial_revision','repair')
        data=bounded_data(ev,{'topic':t.model_dump(),'research_brief':brief.model_dump(),'article_to_repair':a.model_dump(),'review':revision_feedback(final),'writing_contract':writing_contract(a,t,s),'source_policy':source_policy(t,ev,s),**({'editorial_plan':plan.model_dump()} if plan else {})},p,s,Article)
        ai.stage=f'repair_{attempt+1}'
        revised,fixes=normalize_article(ai.ask(p,data,Article),ev,canonicalize=s.prompt_format_policy!='adaptive')
        if deep_enabled(s) and not _revision_preserves_depth(a,revised,t,s):
            checkpoint(root,ai.run_id,t,ev,'discarded_'+ai.stage,revised,ai.report)
            ai.report['warnings'].append('Repair would regress developed content; retained prior candidate')
            break
        a=revised
        ai.report.setdefault('citation_normalizations',[]).extend({'topic_id':topic_key(t),'stage':ai.stage,**f} for f in fixes)
        checkpoint(root,ai.run_id,t,ev,ai.stage,a,ai.report)
        a=complete(a,f'repair_{attempt+1}')
        final,errs,warns,count=evaluate(root,s,t,a,ev,brief,ai,history,scoring,f'final_review_after_repair_{attempt+1}',plan=plan)
        rounds.append(final)
    result={**final,'source_policy':source_policy(t,ev,s),'review_rounds':rounds,'score_change':None if resumed else round(final['quality_score']-first['quality_score'],1),'resumed_revision':resumed,'required_threshold':s.min_article_quality_score,'research_dossier':dossier_info(ev),'editorial_plan':plan.model_dump() if plan else None}
    return a,result,errs,warns,count

def pipeline(root,args,run,report,ai_client=None,fetcher=None):
    pipeline_started=time.monotonic()
    s,sources,cats,scoring,models=load_config(root); state=State(root,write=args.mode!='dry-run')
    if args.category and args.category not in cats: raise ConfigError('Unknown category: '+args.category)
    if args.max_articles is not None and not 1<=args.max_articles<=10: raise ConfigError('Max articles must be 1–10')
    if args.mode=='full' and ai_client is None:
        from .strict_release import enforce_live_policy
        enforce_live_policy(s)
    if args.mode=='dry-run':
        allowed_models(models,s); report['status']='DRY_RUN'; report['warnings'].append('Configuration/state checked; no network, AI, or repository writes'); return
    ai=None
    clean_run=fresh_only(s)
    report['editorial_run_policy']=s.editorial_run_policy
    report['draft_generation_policy']=s.draft_generation_policy
    report['github_event_sha']=os.getenv('GITHUB_SHA','')
    report['git_ref']=os.getenv('GITHUB_REF','')
    # The event SHA can differ from a checkout of the current default branch.
    # Report only the actual checked-out commit when Git is available.
    import subprocess
    try:
        head=subprocess.run(['git','rev-parse','HEAD'],cwd=root,capture_output=True,text=True,timeout=5,check=True).stdout.strip()
        report['git_sha']=head if re.fullmatch(r'[0-9a-f]{40,64}',head) else ''
    except (OSError,subprocess.SubprocessError): report['git_sha']=''
    expected=os.getenv('AI_TREND_EXPECTED_VERSION','').strip()
    if expected and expected!=APPLICATION_VERSION: raise ConfigError('Application version mismatch: expected '+expected+'; running '+APPLICATION_VERSION)
    if clean_run and args.mode in ('full','discovery-only'):
        report['previous_work_ignored']={'pending_topics':len(state.data['pending']),'persistent_ai_cache_entries':len(state.data['cache']),'historical_stall_records':len(state.data.get('completion_stalls',{}))}
        # Preserve historical reports, cache, model ledger and published index.
        # Retire only the active backlog. It must not re-enter discovery.
        state.data['pending']=[]
        state.save()
        report['fresh_discovery_policy']='Current scan only. No previous editorial checkpoints, pending URLs or persistent AI responses. Rank current signals; preserve published/history dedup and quota.'
    try:
        if args.mode in ('full','smoke-test'):
            ai=Gemini(s,models,state,run,report,client=ai_client)
            if ai_client is None and args.mode=='full' and clean_run:
                # CI timeout is 40m. Preserve three minutes for report/state.
                ai.deadline=pipeline_started+37*60
                report['runtime_policy']={'safe_seconds':37*60,'runner_timeout_seconds':40*60,'reserve_seconds':180}
            if args.mode=='smoke-test':
                from pydantic import BaseModel
                class Smoke(BaseModel): ok:bool
                ai.stage='smoke_test'
                result=ai.ask('Trả về ok=true. Không dùng công cụ.',{},Smoke,max_output=1024)
                report['status']='SUCCESS' if result.ok else 'FAILED'; return
        fetcher=fetcher or Fetcher(s)
        state.published_posts=sync_published(root,s,fetcher,report)
        from .lifecycle import sync_history
        sync_history(state,state.published_posts)
        if s.published_require_complete_index and s.published_dedup_enabled and report['published_feed']['status']!='synced':
            report['status']='DEFERRED'; report['warnings'].append('Complete published index required; skipped editorial generation'); return
        ev=collect(s,sources,fetcher,state,report,args.category,args.product,args.topic,force=clean_run or s.fresh_discovery or args.mode=='discovery-only')
        report['discovered_topics']=len(ev); state.save()
        if not ev:
            if s.fresh_discovery:
                from .trends import refresh_signals
                refresh_signals([],state,fetcher,report,s)
            report['status']='FAILED' if report['sources_checked'] and not report['sources_successful'] else 'NO_QUALIFIED_TOPICS'; return
        candidates=rank_evidence(ev,s.max_candidate_topics); index={e.id:e for e in candidates}
        if s.fresh_discovery:
            from .trends import refresh_signals
            ev=refresh_signals(ev,state,fetcher,report,s)
            candidates=rank_evidence(ev,s.max_candidate_topics)
        if ai is not None: ai.current_scan_evidence=ev  # current-run comparison only, never a source-map extension
        scored=select_candidates(ev,state,s,cats,scoring,args,report)
        if args.mode=='discovery-only':
            report['discovery']=[e.public() for e in candidates]; report['selected_topics']=len(scored); report['status']='DISCOVERY_ONLY'; return
        report['selected_topics']=len(scored)
        limit=args.max_articles or s.max_articles_per_run
        # Add only topics actually attempted to the pending queue; preserve older checkpoints.
        if not scored: report['status']='NO_QUALIFIED_TOPICS'; return
        sitemap=sitemap_links(fetcher,s.target_website) if s.internal_links else []
        # A locally validated existing revision is closer to the goal than
        # another fresh research cycle. Among recoverable candidates, prefer
        # the one with the smallest measurable completion gap.
        recoverable={}
        if not clean_run:
            for _,candidate,candidate_ev in scored:
                restored=recover_revision(root,candidate,candidate_ev,s,run,report)
                if restored: recoverable[topic_key(candidate)]=restored
        def completion_priority(item):
            _,candidate,_=item; saved=recoverable.get(topic_key(candidate))
            if not saved: return (1,0,0)
            # Previous missing audit counts are scheduling hints, not approvals.
            # Prefer nearly completed audits over candidates with real content
            # issues when their measurable writing deficits are identical.
            remaining=state.data.get('completion_stalls',{}).get(topic_key(candidate),{}).get('audit_remaining')
            hint=remaining if isinstance(remaining,int) and not isinstance(remaining,bool) and remaining>=0 else 10000
            return (0,deficit(writing_contract(saved[1],candidate,s)),hint)
        if not clean_run: scored=sorted(scored,key=completion_priority)
        elif s.draft_generation_policy=='section_first' and s.prompt_format_policy=='adaptive':
            from .selection import diversify_attempts
            scored=diversify_attempts(scored,report['topic_decisions'])
            execution_rank={topic_key(item[1]):i for i,item in enumerate(scored,1)}
            for row in report['topic_decisions']:
                if row['topic_id'] in execution_rank: row['execution_rank']=execution_rank[row['topic_id']]
            report['candidate_attempt_policy']='Preserve current signal band and hot-trend priority; within band use bounded evidence feasibility, then early alternative evidence class.'
        if s.fresh_discovery and not clean_run:
            report['fresh_discovery_policy']='Refresh all configured sources and compare observed signals; finish recoverable work first unless held.'
        report['completion_candidates']=[{'topic_id':topic_key(t),'resumable':topic_key(t) in recoverable} for _,t,_ in scored]
        active=0; research_trials=0
        primary_limit=max(limit,s.completion_candidate_attempts) if s.prompt_format_policy=='adaptive' else limit
        fallback_count=s.completion_fallback_candidates if clean_run and s.prompt_format_policy=='adaptive' else 0
        candidate_limit=min(len(scored),primary_limit+fallback_count)
        research_limit=max(candidate_limit,3*limit)*(2 if clean_run else 1)
        report['candidate_budget']={'primary_manuscripts':primary_limit,'fallback_manuscripts':max(0,candidate_limit-primary_limit),'manuscripts':candidate_limit,'research_candidates':research_limit,'goal':limit}
        fallback_announced=False
        def skip_published(t,evidence,stage,article=None):
            hit=check_published(t,state.published_posts,report,stage,evidence[0].url,article)
            if hit:
                report['duplicate_topics']+=1
                report['published_duplicates_skipped']=report.get('published_duplicates_skipped',0)+1
                report.setdefault('publication_skips',[]).append({'topic_id':topic_key(t),'stage':stage,**hit})
                pending_remove(state,t); state.save()
                return True
            return False
        from .current_completion import CurrentCompletionQueue
        recovery_enabled=bool(clean_run and deep_enabled(s) and s.prompt_format_policy=='adaptive' and s.draft_generation_policy=='section_first' and s.max_repairs and getattr(ai,'deadline',None) is not None)
        current_queue=CurrentCompletionQueue(run,limit=3)
        fresh_admission_closed=False
        from .current_completion import priority_work_items
        if recovery_enabled: ai.rebalance_completion_reserve(current_queue.items,current_queue.attempted,current_queue.limit)
        def provider_admission(completion):
            if not recovery_enabled: return True,'legacy_or_unbounded'
            ai.end_candidate()
            ai.completion_mode=completion
            # Reserve is only held for actual admissible queued work. With no
            # queued candidate, unused wait capacity belongs to fresh work.
            ai.rebalance_completion_reserve(current_queue.items,current_queue.attempted,current_queue.limit)
            return ai.work_admission(completion)
        def fresh_allowed():
            nonlocal research_limit
            if fresh_admission_closed:return False
            if not deep_enabled(s):return True
            if active>=candidate_limit:return False
            if research_trials<research_limit:return True
            if not recovery_enabled or research_trials>=len(scored):return False
            costs=[x['elapsed_seconds'] for x in report.get('candidate_runtime',[]) if x.get('reached_review')]
            from .editorial_convergence import fresh_candidate_extension
            old=research_limit;research_limit,estimate=fresh_candidate_extension(old,research_trials,len(scored),active,candidate_limit,ai.remaining_seconds(),costs)
            if research_limit==old:return False
            report['candidate_budget']['research_candidates']=research_limit
            report.setdefault('candidate_budget_reallocations',[]).append({'previous_limit':old,'new_limit':research_limit,'unused_manuscript_slots':candidate_limit-active,'remaining_seconds':round(ai.remaining_seconds(),2),'estimated_completion_seconds':estimate})
            return research_trials<research_limit
        def work_items():
            yield from priority_work_items(scored,current_queue,recovery_enabled=recovery_enabled,
                remaining_seconds=ai.remaining_seconds,goal_met=lambda: report['generated_articles']>=limit,
                fresh_allowed=fresh_allowed,
                provider_admission=provider_admission,events=report.setdefault('completion_dispatch',[]))
        for score,t,evidence,recovery_item in work_items():
            if ai is not None: ai.end_candidate(); ai.ensure_time(30)
            ai.completion_mode=recovery_item is not None
            if report['generated_articles']>=limit: break
            if recovery_item is None and active>=primary_limit and not fallback_announced:
                report['candidate_budget']['fallback_started']=True; fallback_announced=True
            if duplicate(t,state.data['history']): report['duplicate_topics']+=1; pending_remove(state,t); continue
            if skip_published(t,evidence,'before_research'): continue
            # Do not start a full new editorial cycle with only a few calls' time.
            if clean_run and getattr(ai,'deadline',None) is not None:
                remaining=ai.remaining_seconds()
                completed_costs=[x['elapsed_seconds'] for x in report.get('candidate_runtime',[]) if x.get('reached_review')]
                from .editorial_convergence import recovery_seconds
                estimate=recovery_seconds(recovery_item.rank,recovery_item.deficit) if recovery_item is not None else max(300.,min(720.,min(completed_costs)*.65)) if completed_costs else 300.
                if remaining<estimate:
                    report.setdefault('candidate_admission',[]).append({'topic_id':topic_key(t),'decision':'not_started_insufficient_completion_time','remaining_seconds':round(remaining,2),'estimated_minimum_seconds':round(estimate,2)})
                    if recovery_item is None: fresh_admission_closed=True
                    continue
                # Reserve time for another candidate if possible, while giving
                # the current manuscript a substantial completion window.
                cap=min(max(480.,estimate) if recovery_item is not None else 1050.,remaining-60.)
                ai.begin_candidate(topic_key(t),cap)
                report.setdefault('candidate_admission',[]).append({'topic_id':topic_key(t),'decision':'admitted','remaining_seconds':round(remaining,2),'candidate_seconds':round(cap,2),'estimated_minimum_seconds':round(estimate,2),'current_run_recovery':recovery_item is not None})
                if recovery_item is not None: report.setdefault('current_run_recovery',[]).append({**current_queue.detail(recovery_item),'action':'admitted','budget_seconds':round(cap,2)})
            else: ai.begin_candidate(topic_key(t))
            candidate_started=time.monotonic(); candidate_requests=report['api_requests']
            pending_add(state,t,evidence,'qualified',s)
            state.save()
            research_trials+=int(recovery_item is None)
            ai.published_posts=state.published_posts
            if recovery_item is None and clean_run and s.prompt_format_policy=='adaptive':
                from .project_docs import supplement
                evidence=supplement(t,evidence,fetcher,s,report)
                ai.current_scan_evidence=list({x.id:x for x in [*ev,*getattr(ai,'current_scan_evidence',[]),*evidence]}.values())
            if clean_run:
                checkpoint(root,run,t,evidence,'evidence_snapshot',[{'source':e.public(),'text':e.text,'sha256':digest(e.text)} for e in evidence],report)
            p=prompt(root,'article_writer')
            try:
                if recovery_item is not None:
                    restored=None
                    brief,article,plan=recovery_item.brief,recovery_item.article,recovery_item.plan
                    checkpoint(root,run,t,evidence,'same_run_completion_entry',{'article_digest':digest(article.model_dump()),'previous_errors':list(recovery_item.errors),'previous_path':recovery_item.path},report)
                else:
                    restored=recoverable.get(topic_key(t))
                    if restored:
                        brief,article,checkpoint_path=restored
                        report['resumed_checkpoints'].append({'topic_id':topic_key(t),'path':checkpoint_path,'fresh_evidence_validated':not bool(validate_claims(article,evidence)),'local_claim_errors':validate_claims(article,evidence)})
                        checkpoint(root,run,t,evidence,'research_brief',brief,report)
                        checkpoint(root,run,t,evidence,'revision',article,report)
                        report['research_reports'].append({'topic':t.title,'status':'verified_structure_resumed','errors':[],**dossier_info(evidence)})
                    else:
                        rp=prompt(root,'research_brief')
                        policy=source_policy(t,evidence,s)
                        rd={'topic':t.model_dump(),'source_dossier':dossier_info(evidence),'source_policy':policy}
                        if clean_run:
                            from .trends import editorial_discovery_class
                            label,reason=editorial_discovery_class(evidence[0],s)
                            rd['discovery_classification']={'class':label,'reason':reason}
                        from .published import research_related
                        rd['published_related']=research_related(t,evidence,getattr(ai,'published_posts',[]))
                        ai.stage='research_brief'
                        research_data=bounded_data(evidence,rd,rp,s,ResearchBrief)
                        if clean_run:
                            from .research import prepare_research_request,resolve_research_anchors
                            rp+='\nIf research_anchor_registry is present, prefer exact anchor_id in excerpt with the matching source ID. Raw exact quotations remain allowed; do not invent IDs.'
                            research_data=prepare_research_request(evidence,bounded_data(evidence,rd,rp,s,ResearchBrief),rp,s,ResearchBrief)
                        raw_brief=ai.ask(rp,research_data,ResearchBrief,max_output=8000)
                        if clean_run: raw_brief=resolve_research_anchors(raw_brief,research_data,evidence)
                        brief,fixes=normalize_brief(raw_brief,evidence)
                        report.setdefault('citation_normalizations',[]).extend({'topic_id':topic_key(t),'stage':ai.stage,**f} for f in fixes)
                        brief_errors=validate_brief(brief,t,evidence,s)
                        checkpoint(root,run,t,evidence,ai.stage,brief,report,brief_errors)
                        report['research_reports'].append({'topic':t.title,'status':'rejected' if brief_errors else 'verified_structure','errors':brief_errors,**dossier_info(evidence)})
                        if brief_errors and clean_run:
                            from .research import repair_findings
                            brief=repair_findings(root,s,t,brief,evidence,ai,bounded_data,checkpoint)
                            brief_errors=validate_brief(brief,t,evidence,s)
                            checkpoint(root,run,t,evidence,'research_finding_result',brief,report,brief_errors)
                            report['research_reports'].append({'topic':t.title,'status':'rejected' if brief_errors else 'verified_structure_after_repair','errors':brief_errors,**dossier_info(evidence)})
                        # Legacy or structure-only fallback. Do not regenerate all
                        # already-good factual findings after a failed anchor repair.
                        if brief_errors and (not clean_run or all('structure' in x or 'concrete reader outcome' in x or 'search intent' in x or 'concrete goal' in x for x in brief_errors)):
                            # One targeted correction instead of abandoning the candidate for a fixable schema/evidence mistake.
                            ai.stage='research_repair'
                            correction={**rd,'previous_brief':brief.model_dump(),'validation_errors':brief_errors}
                            repair_prompt=rp+'\nSửa chính xác các lỗi kiểm tra; không thêm dữ kiện không có trong nguồn.'
                            fixed=ai.ask(repair_prompt,bounded_data(evidence,correction,repair_prompt,s,ResearchBrief),ResearchBrief,max_output=8000)
                            if clean_run: fixed=fixed.model_copy(update={'findings':brief.findings})
                            brief,fixes=normalize_brief(fixed,evidence)
                            report.setdefault('citation_normalizations',[]).extend({'topic_id':topic_key(t),'stage':ai.stage,**f} for f in fixes)
                            brief_errors=validate_brief(brief,t,evidence,s)
                            checkpoint(root,run,t,evidence,ai.stage,brief,report,brief_errors)
                            report['research_reports'].append({'topic':t.title,'status':'rejected' if brief_errors else 'verified_structure_after_repair','errors':brief_errors,**dossier_info(evidence)})
                        if brief_errors:
                            report['rejected_topics']+=1; rejected_hold(state,t,evidence); pending_remove(state,t); state.save(); continue
                    if restored and skip_published(t,evidence,'restored_draft',article): continue
                    brief,plan,plan_errors=prepare_plan(root,s,t,brief,evidence,ai,prompt,bounded_data,checkpoint)
                    if plan_errors:
                        report['research_reports'].append({'topic':t.title,'status':'prewrite_rejected','errors':plan_errors,**dossier_info(evidence)})
                        report['rejected_topics']+=1; rejected_hold(state,t,evidence); pending_remove(state,t); state.save(); continue
                    if not restored:
                        if clean_run and deep_enabled(s) and s.prompt_format_policy=='adaptive' and s.draft_generation_policy=='section_first':
                            from .drafting import draft_article
                            raw=draft_article(root,s,t,evidence,brief,plan,ai,prompt,bounded_data,checkpoint)
                        else:
                            data=bounded_data(evidence,{'topic':t.model_dump(),'research_brief':brief.model_dump(),'editorial_plan':plan.model_dump(),'website':s.target_website,'language':s.language,'writing_contract':writing_contract(None,t,s),'source_policy':source_policy(t,evidence,s)},p,s,Article)
                            ai.stage='draft'
                            raw=ai.ask(p,data,Article)
                        article,fixes=normalize_article(raw,evidence,canonicalize=s.prompt_format_policy!='adaptive')
                        report.setdefault('citation_normalizations',[]).extend({'topic_id':topic_key(t),'stage':ai.stage,**f} for f in fixes)
                        checkpoint(root,run,t,evidence,'draft',article,report)
                    active+=1
                if skip_published(t,evidence,'before_review',article): continue
                starting_deficit=measure_depth(article,t,s)['deficit'] if deep_enabled(s) else 0
                report['completion_queue'].append({'topic_id':topic_key(t),'title':t.title,'resumed':bool(restored),'current_run_recovery':recovery_item is not None,'starting_deficit':starting_deficit})
                if recovery_item is not None and recovery_item.rank[0]==0:
                    # Exact-digest audit recovery must not re-enter the writer.
                    # Recheck all deterministic and quality/export gates, retaining
                    # validated same-run records only. Newly discovered content
                    # defects are handled by the bounded semantic repair path.
                    review,errors,warnings,count=evaluate(root,s,t,article,evidence,brief,ai,state.data['history'],scoring,'final_review_completion_queue',plan=plan)
                    if errors:
                        from .current_completion import recovery_rank
                        rank=recovery_rank(review,errors,measure_depth(article,t,s)['deficit'],s.min_article_quality_score)
                        from .strict_release import unresolved_content_targets
                        if rank and (rank[0]==2 or unresolved_content_targets(review.get('strict_release',{})) or any(not x.get('contract') for x in review.get('source_substance',{}).get('issues',[]))):
                            article,review,errors,warnings,count=repair_and_review(root,s,t,article,evidence,brief,ai,state.data['history'],scoring,resumed=False,plan=plan,initial_evaluation=(review,errors,warnings,count))
                    review={**review,'source_policy':source_policy(t,evidence,s),'editorial_plan':plan.model_dump(),'research_dossier':dossier_info(evidence),'required_threshold':s.min_article_quality_score}
                else:
                    article,review,errors,warnings,count=repair_and_review(root,s,t,article,evidence,brief,ai,state.data['history'],scoring,resumed=bool(restored),plan=plan)
                if skip_published(t,evidence,'before_export',article):
                    report['completion_queue'][-1].update(status='duplicate',disposition='published_skip')
                    continue
                overlap=sitemap_overlap(article,sitemap)
                if overlap:
                    warnings.append('An existing Blogger permalink has the same slug; review whether to update the existing post instead of publishing a new one')
                    review['existing_permalink_candidates']=overlap
                internal=[]
                if not errors and s.internal_links:
                    from .editorial import verify_internal_links
                    related=[x['url'] for x in review.get('content_audit',{}).get('related_posts',[])]
                    internal=verify_internal_links(t,sitemap,related,fetcher,s,article,brief,report)
                status='rejected' if errors else 'ready'
                try: path=export(root,s,t,article,evidence,score,review,errors,warnings,count,internal,status,brief=brief)
                except (ValueError,FileExistsError) as e:
                    errors.append('Render/validation failed: '+str(e)); review['gate_passed']=False; review['gate_errors']=list(errors); status='rejected'; path=export(root,s,t,article,evidence,score,review,errors,warnings,count,[],status,brief=brief)
                report['output_paths'].append(path); report['quality_gate_results'].append({'topic_id':topic_key(t),'topic':t.title,'score':review.get('quality_score',0),'status':status,'errors':errors,'reader_value':review.get('reader_value',{}),'publication_qa':review.get('publication_qa'),'strict_release':{k:v for k,v in review.get('strict_release',{}).items() if k!='batches'},'source_substance':{k:v for k,v in review.get('source_substance',{}).items() if k!='responses'},'risk_checks':review.get('risk_checks',[]),'related_checks':review.get('related_checks',[]),'quality_article_digest':review.get('quality_article_digest'),'integrity_details':{k:v for k,v in review.get('integrity_audit',{}).items() if k in ('article_digest','passed','errors','fact_checks','block_checks','depth_checks','answer_checks','issues','coverage','thesis','counterargument','conditional_judgment','original_contribution')},'editorial_version':EDITORIAL_VERSION,'word_count':count,'content_audit':review.get('content_audit',{}),'writing_contract':writing_contract(article,t,s),'integrity_passed':review.get('integrity_audit',{}).get('passed',False),'audit_incomplete':review.get('audit_incomplete',False),'integrity_coverage':review.get('integrity_audit',{}).get('coverage',{}),'prompt_trial_status':[{'index':x['index'],'status':x['status']} for x in review.get('prompt_trials',[])]})
                report['completion_queue'][-1].update(status=status,ending_deficit=measure_depth(article,t,s)['deficit'] if deep_enabled(s) else 0)
                from .lifecycle import record_attempt
                record_attempt(state,t,article,path,status,run)
                if recovery_item is not None:
                    report.setdefault('current_run_recovery',[]).append({**current_queue.detail(recovery_item),'action':'finished','outcome':status,'path':path,'new_digest':digest(article.model_dump()),'remaining_errors':errors})
                    for prev in report['completion_queue'][:-1]:
                        if prev['topic_id']==topic_key(t) and prev.get('disposition')=='current_run_recovery_candidate': prev['disposition']='recovered_in_current_run' if status=='ready' else 'recovery_attempt_finished'
                if status=='ready':
                    report['ready_output_paths'].append(path)
                    if topic_key(t) in report['editorial_progress']: report['editorial_progress'][topic_key(t)].update(publishable=False,machine_accepted=True,human_approval_status='pending',ready_path=path,last_quality_score=review.get('quality_score',0),remaining_errors=[])
                    state.data['history'].append(history_entry(t,article,path,evidence,brief)); report['generated_articles']+=1
                    for e in evidence: state.data['processed'][e.url]={'updated':e.updated or e.published,'at':stamp()}
                    pending_remove(state,t)
                    state.data.get('completion_stalls',{}).pop(topic_key(t),None)
                else:
                    report['rejected_output_paths'].append(path)
                    report['rejected_topics']+=int(recovery_item is None)
                    if clean_run:
                        report['completion_queue'][-1]['disposition']='archived_not_queued'
                        if recovery_enabled and recovery_item is None:
                            review['completion_progress']={'starting_deficit':starting_deficit,'ending_deficit':measure_depth(article,t,s)['deficit']}
                            item=current_queue.offer(score,t,evidence,article,brief,plan,review,errors,measure_depth(article,t,s)['deficit'],path,s.min_article_quality_score)
                            if item is None:
                                report.setdefault('completion_admission_rejections',[]).append({'topic_id':topic_key(t),'reason':'not_bounded_recoverable_under_current_policy','errors':errors,'progress':review['completion_progress']})
                            if item is not None:
                                report['completion_queue'][-1]['disposition']='current_run_recovery_candidate'
                                report.setdefault('current_run_recovery',[]).append({**current_queue.detail(item),'action':'offered'})
                    elif deep_enabled(s):
                        key=topic_key(t); stalls=state.data.setdefault('completion_stalls',{})
                        ending=measure_depth(article,t,s)['deficit']; prior=stalls.get(key,{})
                        fingerprint=digest([(e.id,digest(e.text)) for e in evidence])
                        same=prior.get('fingerprint')==fingerprint and prior.get('version')==APPLICATION_VERSION
                        audit_remaining=review.get('integrity_audit',{}).get('coverage',{}).get('remaining_count') if review.get('audit_incomplete') else None
                        previous_remaining=prior.get('audit_remaining')
                        audit_progress=same and isinstance(previous_remaining,int) and isinstance(audit_remaining,int) and audit_remaining<previous_remaining
                        same_kind=(previous_remaining is None)==(audit_remaining is None)
                        count_stalls=(prior.get('count',0) if same and same_kind else 0)+1 if ending>=starting_deficit and not audit_progress else 0
                        stalls[key]={'count':count_stalls,'fingerprint':fingerprint,'version':APPLICATION_VERSION,'audit_remaining':audit_remaining}
                        if count_stalls>=2:
                            rejected_hold(state,t,evidence)
                            if s.prompt_format_policy=='adaptive': pending_add(state,t,evidence,'held temporarily; resume after evidence change or hold expiry',s)
                            else: pending_remove(state,t)
                            stalls.pop(key,None)
                            report['completion_queue'][-1]['disposition']='hold_24h_no_progress'
                        else:
                            pending_add(state,t,evidence,'resume incomplete integrity review' if review.get('audit_incomplete') else 'resume unfinished editorial candidate',s)
                            state.data.get('editorial_rejections',{}).pop(key,None)
                            report['completion_queue'][-1]['disposition']='resume'
                    else:
                        rejected_hold(state,t,evidence); pending_remove(state,t)
                state.prune(s); state.save()
            except CandidateBudget as exc:
                if not clean_run: raise
                record_deferral(report,t,exc,ai)
                state.save()
                continue
            except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,ConfigError) as exc:
                if clean_run:
                    record_deferral(report,t,exc,ai)
                    state.save()
                    # Completion queue is dispatched before fresh work, even
                    # when a fresh candidate exhausts its provider wait budget.
                    if recovery_enabled and isinstance(exc,(ProviderUnavailable,RateLimited,CandidateBudget)) and current_queue.items:
                        fresh_admission_closed=True
                        report.setdefault('candidate_recovery',[]).append({'topic_id':topic_key(t),'action':'dispatch_remaining_completion_queue','reason':type(exc).__name__})
                        continue
                    if recovery_enabled and isinstance(exc,(ProviderUnavailable,RateLimited)):
                        allowed,reason=ai.candidate_switch_decision()
                        report.setdefault('candidate_recovery',[]).append({'topic_id':topic_key(t),'stage':getattr(ai,'stage','unspecified'),'action':'switch_current_candidate' if allowed else 'stop_after_stage_recovery','reason':reason,'wait_seconds':0.})
                        if allowed and research_trials<research_limit and active<candidate_limit:
                            report['provider_candidate_switches']=report.get('provider_candidate_switches',0)+1
                            continue
                        fresh_admission_closed=True
                        # No candidate-switch sleep for the same unavailable
                        # model. In-place retry already retained local objects.
                pending_add(state,t,evidence,'resume interrupted editorial stages',s); state.save(); raise
            except AIError as exc:
                stage=getattr(ai,'stage','unspecified')
                failure={'topic_id':topic_key(t),'topic':t.title,'status':'processing_failed','stage':stage,'errors':[str(exc)],'failure_type':type(exc).__name__}
                if isinstance(exc,PayloadTooLarge): failure.update(required_bytes=exc.required_bytes,cap_bytes=exc.cap_bytes)
                if isinstance(exc,InvalidRequest):
                    failure.update(request_error_category=exc.category,request_signature=exc.signature)
                    if clean_run:
                        report.setdefault('quality_gate_results',[]).append({'topic_id':topic_key(t),'topic':t.title,'score':None,'status':'processing_failed','stage':stage,'errors':[str(exc)],'failure_type':'InvalidRequest','audit_incomplete':True,'editorial_version':EDITORIAL_VERSION})
                        report.setdefault('editorial_progress',{}).setdefault(topic_key(t),{}).update(publishable=False,status='processing_failed',stage=stage,remaining_errors=[str(exc)])
                report['warnings'].append(str(exc)); report['research_reports'].append(failure)
                for entry in reversed(report['completion_queue']):
                    if entry['topic_id']==topic_key(t):
                        entry.update(status='processing_failed',disposition='archived_not_queued' if clean_run else 'resume',failed_stage=stage,failure_type=type(exc).__name__); break
                pending_add(state,t,evidence,'AI generation/review failure',s)
            finally:
                if clean_run:
                    key=topic_key(t)
                    report.setdefault('candidate_runtime',[]).append({'topic_id':key,'elapsed_seconds':round(time.monotonic()-candidate_started,2),'api_requests':report['api_requests']-candidate_requests,'reached_review':key in report.get('latest_quality_reviews',{}),'current_run_recovery':recovery_item is not None,'remaining_seconds':round(ai.remaining_seconds(),2) if getattr(ai,'deadline',None) is not None else None})
                ai.end_candidate()
        report['candidate_budget'].update(manuscripts_attempted=active,research_attempted=research_trials,same_run_recovery_attempts=len(current_queue.attempted),goal_met=report['generated_articles']>=limit)
        report['generation_metrics']=generation_metrics(report,active)
        if not report['generated_articles'] and not report['quality_gate_results'] and report.get('published_duplicates_skipped',0) and not any(x.get('status') in ('processing_failed','prewrite_rejected','rejected') for x in report['research_reports']):
            report['status']='NO_QUALIFIED_TOPICS'; return
        report['status']='SUCCESS' if report['generated_articles'] and not report['sources_failed'] and not any(x['status']!='ready' for x in report['quality_gate_results']) and not any(x['status']=='processing_failed' for x in report['research_reports']) else 'PARTIAL_SUCCESS' if report['generated_articles'] else 'FAILED' if any(x['status']=='processing_failed' for x in report['research_reports']) else 'DEFERRED' if report.get('candidate_deferrals') or any(x.get('action')=='fresh_not_admitted' for x in report.get('completion_dispatch',[])) or (deep_enabled(s) and any(x.get('disposition')=='resume' for x in report['completion_queue'])) else 'QUALITY_REJECTED' if report['quality_gate_results'] or report['research_reports'] else 'FAILED'
    finally:
        if 'current_queue' in locals():
            for row in report.get('completion_queue',[]):
                if row.get('disposition')=='current_run_recovery_candidate':
                    row['disposition']='archived_not_queued'
                    report.setdefault('current_run_recovery',[]).append({'topic_id':row['topic_id'],'action':'closed','reason':'goal_met' if report['generated_articles']>=limit else next((x.get('reason') for x in reversed(report.get('completion_dispatch',[])) if x.get('action')=='completion_not_admitted'),'runtime_or_recovery_bound_or_interruption')})
        if 'active' in locals():
            report['generation_metrics']=generation_metrics(report,active)
            if 'candidate_budget' in report: report['candidate_budget'].update(manuscripts_attempted=active,research_attempted=research_trials,same_run_recovery_attempts=len(current_queue.attempted),goal_met=report['generated_articles']>=limit)
            if clean_run:
                q={x['topic_id']:x['status'] for x in report.get('quality_gate_results',[]) if 'topic_id' in x}
                r={x.get('topic'):x['status'] for x in report.get('research_reports',[])}
                for row in report.get('topic_decisions',[]):
                    if row.get('status')!='selected': continue
                    key=row['topic_id']; title=row['topic']
                    row['execution_status']=q.get(key) or r.get(title) or ('not_started_goal_met' if report['generated_articles']>=limit else 'not_started')
        state.prune(s); state.save()
        report['budget']=budget_snapshot(state,s,run,models)
        report['pending_topics']=len(state.data['pending'])

def record_deferral(report,t,exc,ai):
    key=topic_key(t); stage=getattr(ai,'stage','unspecified')
    audit=next((x for x in reversed(report.get('strict_release_audits',[])) if x.get('topic_id')==key),{})
    stage=audit.get('interrupted_stage') or stage
    core=report.get('latest_quality_reviews',{}).get(key,{})
    current=report.get('current_review_digests',{}).get(key)
    if current and core.get('article_digest')!=current: core={}
    if current and audit.get('article_digest')!=current: audit={};stage=getattr(ai,'stage','unspecified')
    status='deferred_candidate_budget' if isinstance(exc,CandidateBudget) else 'deferred_runtime' if isinstance(exc,RequestBudget) else 'deferred_quota' if isinstance(exc,QuotaExhausted) else 'deferred_config' if isinstance(exc,ConfigError) else 'deferred_provider'
    issues=[f"Strict release {x['code']} at {x['block_id']}: {x['reason']}" for x in audit.get('issues',[])]
    errors=list(dict.fromkeys([*core.get('gate_errors',[]),*issues,str(exc)]))
    row={'topic_id':key,'topic':t.title,'score':core.get('score'),'status':status,'stage':stage,'errors':errors,'failure_type':type(exc).__name__,'audit_incomplete':True,'quality_article_digest':core.get('article_digest'),'strict_release':{k:v for k,v in audit.items() if k!='batches'},'editorial_version':EDITORIAL_VERSION}
    report.setdefault('quality_gate_results',[]).append(row)
    report.setdefault('candidate_deferrals',[]).append({'topic_id':key,'stage':stage,'status':status,'failure_type':type(exc).__name__,'disposition':'archived_not_queued'})
    if getattr(ai,'state',None) is not None:
        rows=ai.state.data.setdefault('editorial_interruptions',[])
        rows.append({'run_id':getattr(ai,'run_id',''),'topic_id':key,'stage':stage,'status':status,'failure_type':type(exc).__name__,'at':stamp()})
        del rows[:-200]
    for entry in reversed(report.get('completion_queue',[])):
        if entry['topic_id']==key:
            entry.update(status=status,disposition='archived_not_queued',failed_stage=stage,failure_type=type(exc).__name__);break
    report.setdefault('editorial_progress',{}).setdefault(key,{}).update(publishable=False,stage=stage,last_review_stage=stage,last_quality_score=core.get('score'),remaining_errors=errors,status=status,audit_incomplete=True)


def summary(report):
    # No untrusted text in Markdown table / GitHub commands.
    lines=['# AI Trend & Blog Intelligence '+report.get('application_version',report.get('editorial_version',EDITORIAL_VERSION)),f"Status: **{report['status']}**",'', '| Metric | Value |','|---|---:|']
    for k in ('sources_checked','sources_successful','sources_failed','discovered_topics','duplicate_topics','selected_topics','rejected_topics','generated_articles','api_requests','token_usage','cache_hits'): lines.append(f'| {k.replace("_"," ")} | {report[k]} |')
    if report.get('git_sha'): lines.extend(['', 'Commit: '+re.sub(r'[^a-fA-F0-9]','',report['git_sha'])[:64]])
    if report.get('draft_generation_policy'): lines.append('Draft generation: '+report['draft_generation_policy'])
    lines.extend(['','Model(s): '+', '.join(report['models_used']),'','## Editorial quality','| Article | Score | Status |','|---|---:|---|'])
    for i,row in enumerate(report['quality_gate_results'],1):
        score='Not reviewed' if row['score'] is None else row['score']
        lines.append(f"| {i} | {score} | {row['status']} |")
    # Exact validator diagnostics are useful in Actions without downloading a
    # large JSON report. Escape control characters/Markdown/HTML in all text.
    from html import escape
    def safe_detail(value):
        return escape(re.sub(r'[\x00-\x1f\x7f`|]+',' ',str(value)).replace('::',': :')[:350],quote=True)
    rejected=[(i,row) for i,row in enumerate(report['quality_gate_results'],1) if row.get('status')=='rejected']
    if rejected:
        lines.extend(['','## Article rejection details'])
        for i,row in rejected:
            phase='Local preflight (AI review not called)' if row.get('score') is None else 'Quality / integrity / runtime / export gate'
            lines.append(f"- Article {i}: {safe_detail(row.get('topic',''))} — {phase}")
            for error in row.get('errors',[]): lines.append('  - '+safe_detail(error))
    for row in report.get('candidate_deferrals',[]): lines.append('- Deferred candidate '+safe_detail(row.get('topic_id',''))+': '+safe_detail(row.get('stage',''))+' / '+safe_detail(row.get('failure_type','')))
    research_rejected=[row for row in report.get('research_reports',[]) if row.get('status') in ('rejected','prewrite_rejected','processing_failed')]
    if research_rejected:
        lines.extend(['','## Research/prewrite diagnostics (including repaired attempts)'])
        for row in research_rejected:
            lines.append('- '+safe_detail(row.get('topic','')))
            for error in row.get('errors',[]): lines.append('  - '+safe_detail(error))
    lines.extend(['','## Topic selection',f"Eligible: {report.get('qualified_topics',0)}; rejected: {report['rejected_topics']}",'See topic_decisions for each score, source policy and rejection reason.','## Editorial checkpoints'])
    for stage in report.get('stage_progress',[]): lines.append(f"- {stage.get('stage','unknown')}: {stage.get('status','unknown')}")
    for item in report.get('editorial_progress',{}).values():
        lines.append(f"- Candidate checkpoint: {item.get('narrative_words',0)} narrative words; remaining deficit {item.get('remaining_deficit',0)}; unreviewed until final gate passes.")
    if report.get('editorial_run_policy')=='fresh_only':
        lines.extend(['','## Fresh discovery policy','Every execution selects topics from the current scan; prior unfinished work is not queued.',f"Retired pending topics: {report.get('previous_work_ignored',{}).get('pending_topics',0)}",'Persistent editorial cache and historical checkpoints are not read.'])
    pub=report.get('published_feed')
    if pub:
        lines.extend(['','## Published Blogger index',f"Status: {pub['status']}; posts: {pub['posts_indexed']}; full-content records: {pub['full_text_posts']}; RSS description records: {pub.get('feed_description_posts',0)}; summary-only: {pub['summary_posts']}; permalink-only: {pub['sitemap_only_posts']}",f"Published duplicates skipped: {report.get('published_duplicates_skipped',0)}",'See published_duplicate_checks and published_feed in the run JSON.'])
    budget=report.get('budget')
    if budget:
        lines.extend(['','## Gemini provider rate limits (per model)',f"Pacific day: {budget['pacific_day']}", 'No aggregate daily or per-run request cap.',f"Next Pacific midnight in configured timezone: {budget['next_reset_local']}",f"Pending topics: {report.get('pending_topics',0)}",'',budget['usage_note'],'','| Model | RPM | Input TPM | RPD | Local attempts | Local responses | Provider daily block |','|---|---:|---:|---:|---:|---:|---|'])
        for m in budget['models']:
            lines.append(f"| {m['model']} | {m['rpm']} | {m['tpm']} | {m['rpd']} | {m['local_attempts']} | {m['local_responses']} | {'yes' if m['provider_daily_blocked'] else 'no'} |")
    lines.extend(['','## Model attempts','| Stage | Model | Outcome | Seconds |','|---|---|---|---:|'])
    for attempt in report.get('model_attempts',[]):
        safe=lambda x: re.sub(r'[^a-zA-Z0-9_.-]','_',str(x))[:100]
        lines.append(f"| {safe(attempt.get('stage',''))} | {safe(attempt.get('model',''))} | {safe(attempt.get('response_error',attempt.get('outcome','')))} | {safe(attempt.get('duration_seconds',''))} |")
    if report['mode']=='full' and not report['generated_articles']:
        lines.append('No ready article generated. See the research reports and checkpoint paths; do not publish unreviewed checkpoints.')
    audits=report.get('strict_release_audits',[])
    if audits:
        lines.extend(['','## Independent audit recovery',f"- Audits: {len(audits)}; passed: {sum(x.get('passed') is True for x in audits)}",f"- Unresolved QA record defects: {sum(x.get('audit_contract_issue_count',0) for x in audits)}",f"- Substantive findings: {sum(x.get('content_issue_count',0) for x in audits)}"])
    lines.extend(['',f"Intermediate checkpoints saved: {len(report.get('checkpoint_paths',[]))} (not publishable)",f"Verified citation ID normalizations: {len(report.get('citation_normalizations',[]))}",f"Restored revisions: {len(report.get('resumed_checkpoints',[]))}",f"Targeted completion attempts: {len(report.get('completion_attempts',[]))}",f"Section-level depth completion attempts: {len(report.get('depth_completion_attempts',[]))}",f"Workflow-step completion attempts: {len(report.get('workflow_completion_attempts',[]))}",f"Prewrite assessments: {len(report.get('prewrite_integrity',[]))}",f"Final integrity audits: {len(report.get('integrity_reviews',[]))}",'Full research evidence, review rounds and output paths are stored in the execution JSON.'])
    return '\n'.join(lines)+'\n'

def main(argv=None,root=ROOT):
    parser=argparse.ArgumentParser(); parser.add_argument('--mode',choices=['full','discovery-only','dry-run','smoke-test','reserve','validate','preflight'],default='full'); parser.add_argument('--max-articles',type=int); parser.add_argument('--category',default=''); parser.add_argument('--product',default=''); parser.add_argument('--topic',default=''); args=parser.parse_args(argv)
    run=re.sub(r'[^a-zA-Z0-9_-]','-',os.getenv('GITHUB_RUN_ID','test')+'-'+os.getenv('GITHUB_RUN_ATTEMPT','1'))[:100]
    if args.mode in ('reserve','validate','preflight'):
        try:
            expected=os.getenv('AI_TREND_EXPECTED_VERSION','').strip()
            if expected and expected!=APPLICATION_VERSION: raise ConfigError('Application version mismatch: expected '+expected+'; running '+APPLICATION_VERSION)
            s,_,_,_,models=load_config(root); state=State(root)
            allowed_models(models,s)
            if args.mode in ('reserve','preflight'): require_live_credentials()
            print('Legacy reserve mode: no reservation required; using per-model provider limits' if args.mode=='reserve' else 'Configuration valid: '+', '.join(allowed_models(models,s))); return 0
        except Exception as e:
            detail=str(e) if isinstance(e,(ConfigError,StateError)) else 'Check config YAML, required fields and state ('+type(e).__name__+')'
            print('Configuration/state error: '+detail,file=sys.stderr)
            if os.getenv('GITHUB_STEP_SUMMARY'):
                with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as f: f.write('Configuration/state error: '+detail+'\n')
            return 1
    start=time.monotonic(); report=report_base(run,args.mode)
    try: pipeline(root,args,run,report)
    except QuotaExhausted as exc: report['status']='PARTIAL_SUCCESS' if report['generated_articles'] else 'QUOTA_EXHAUSTED'; report['warnings'].append(str(exc))
    except RateLimited as exc: report['status']='PARTIAL_SUCCESS' if report['generated_articles'] else 'RATE_LIMITED'; report['warnings'].append(str(exc))
    except (RequestBudget,ProviderUnavailable) as exc: report['status']='PARTIAL_SUCCESS' if report['generated_articles'] else 'DEFERRED'; report['warnings'].append(str(exc))
    except KeyboardInterrupt: report['status']='PARTIAL_SUCCESS' if report['generated_articles'] else 'DEFERRED'; report['warnings'].append('Runner time window ended; checkpoints retained for inspection. Next fresh-only run starts a new discovery scan.' if report.get('editorial_run_policy')=='fresh_only' else 'Runner time window ended; saved pending work for next run')
    except (ConfigError,StateError) as exc: report['status']='CONFIG_ERROR'; report['errors'].append(str(exc))
    except Exception as exc: report['status']='FAILED'; report['errors'].append('Pipeline failure: '+type(exc).__name__)
    report['finished_at']=stamp(); report['duration_seconds']=round(time.monotonic()-start,2)
    dest=root/'reports'/f'{run}.json'; atomic_json(dest,report)
    print(summary(report))
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as f: f.write(summary(report))
    return 1 if report['status'] in ('FAILED','CONFIG_ERROR','QUALITY_REJECTED') else 0
if __name__=='__main__': sys.exit(main())
