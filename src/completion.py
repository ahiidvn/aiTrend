"""Close measurable editorial gaps without weakening the publication gate."""
import json
import math
import re
from .schemas import Article, Expansion, ResearchBrief, Topic
from .intelligence import words, topic_key
from .storage import digest,slug
from .content_audit import audit_article
from .editorial import sections_text, validate_article, validate_claims
from .research import PROMPT_TYPES, is_prompt_topic, validate_brief, source_policy
from .evidence_ids import normalize_article, normalize_brief
from .integrity import overlap_report


def writing_contract(a,t,s):
    minimum=s.min_article_words
    # A buffer above the existing hard floor avoids borderline translations and
    # revisions. It is a writing target, not a new publication requirement.
    target=max(1050,math.ceil(minimum*1.30))
    d={'minimum_total_words':minimum,'target_total_words':target,
       'minimum_narrative_words':max(200,min(500,minimum//2)),
       'target_narrative_words':max(900,minimum),
       'minimum_sections':4,'target_sections':5,'target_words_per_section':math.ceil(max(900,minimum)/5),
       'workflow_required':is_prompt_topic(t),'require_three_ai_prompts':t.content_type in PROMPT_TYPES,
       'minimum_ai_prompt_words':35,'word_count_method':'Unicode word tokens; Vietnamese space-separated syllables; prose floor excludes code and prompt payloads'}
    from .depth import enabled, profile, measure
    if enabled(s):
        c=profile(t,s)
        d.update(c,depth_profile='deep',target_total_words=c['target_narrative_words'],
                 minimum_total_words=c['minimum_narrative_words'],target_sections=c.get('preferred_sections',c['minimum_sections'])+1,
                 require_three_ai_prompts=c['minimum_ai_steps']>=3)
        if a is not None: d['depth_measurement']=measure(a,t,s)
    if a is None: return d
    audit=audit_article(a,t,s)
    total=len(words(' '.join(sections_text(a))))
    steps=[{'index':i+1,'kind':x.kind,'words':len(words(x.prompt)),
            'context_words':sum(len(words(v)) for v in (x.input,x.expected_output,x.validation,x.handoff)),
            'validation_words':len(words(x.validation))} for i,x in enumerate(a.workflow_steps)]
    depth=d.get('depth_measurement')
    narrative=depth['narrative_words'] if depth else audit['narrative_words']
    d.update(actual_total_words=total,actual_narrative_words=narrative,
             missing_total_words=max(0,d['minimum_total_words']-total),missing_narrative_words=max(0,d['minimum_narrative_words']-narrative),
             section_words=[x['words'] for x in depth['sections']] if depth else audit['section_narrative_words'],workflow_steps=steps)
    return d


def deficit(d):
    if 'depth_measurement' in d: return d['depth_measurement']['deficit']
    steps=d['workflow_steps']
    gap=d['missing_total_words']+d['missing_narrative_words']+100*max(0,d['minimum_sections']-len(d['section_words']))
    if d['workflow_required']: gap+=100*max(0,3-len(steps))
    if d['require_three_ai_prompts']: gap+=100*max(0,3-sum(x['kind']=='ai_prompt' for x in steps))
    return gap+sum(max(0,35-x['words']) if x['kind']=='ai_prompt' else max(0,20-x['context_words'])+max(0,4-x['validation_words']) for x in steps)


def local_errors(a,t,ev,history,s,brief):
    return set(validate_article(a,t,ev,history,s=s)[0]+audit_article(a,t,s,brief)['errors']+overlap_report(a,ev)['errors'])


def error_family(error):
    # Numerical diagnostics change as an incomplete repair improves. Compare
    # the underlying blocking rule, not its previous measurement.
    return error.split(' (',1)[0] if error.startswith('Insufficient explanatory prose') else error


def expand_if_needed(root,s,t,a,ev,brief,ai,history,label,prompt,bounded_data,checkpoint,plan=None):
    from .depth import enabled
    if enabled(s): return deepen_if_needed(root,s,t,a,ev,brief,ai,history,label,prompt,bounded_data,checkpoint,plan)
    before=writing_contract(a,t,s)
    if not deficit(before): return a,0
    errors=local_errors(a,t,ev,history,s,brief)
    p=prompt(root,'completion')
    ai.stage='expand_'+label
    data=bounded_data(ev,{'topic':t.model_dump(),'research_brief':brief.model_dump(),
        'article_to_expand':a.model_dump(),'writing_contract':before,'deterministic_errors':sorted(errors),
        'source_policy':source_policy(t,ev,s),**({'editorial_plan':plan.model_dump()} if plan else {})},p,s,Expansion)
    patch=ai.ask(p,data,Expansion)
    # Append distinct new sections instead of regenerating the whole body.
    # Evaluate the two changes independently as well, so a malformed new
    # step does not destroy a useful expansion (or vice versa).
    options=[]
    for add_sections,replace_steps in ((True,True),(True,False),(False,True)):
        proposed=a.model_copy(deep=True)
        if add_sections: proposed.sections.extend(patch.sections)
        if replace_steps and patch.workflow_steps: proposed.workflow_steps=patch.workflow_steps
        proposed,changes=normalize_article(proposed,ev,canonicalize=s.prompt_format_policy!='adaptive')
        measured=writing_contract(proposed,t,s)
        invalid=local_errors(proposed,t,ev,history,s,brief)
        if deficit(measured)<deficit(before) and not ({error_family(v) for v in invalid}-{error_family(v) for v in errors}) and measured['actual_narrative_words']>=before['actual_narrative_words']:
            options.append((deficit(measured),-measured['actual_narrative_words'],proposed,changes,measured,invalid))
    accepted=bool(options)
    if accepted:
        _,_,candidate,fixes,after,new_errors=min(options,key=lambda option:option[:2])
    else:
        candidate=a.model_copy(deep=True); candidate.sections.extend(patch.sections)
        if patch.workflow_steps: candidate.workflow_steps=patch.workflow_steps
        candidate,fixes=normalize_article(candidate,ev,canonicalize=s.prompt_format_policy!='adaptive')
        after=writing_contract(candidate,t,s); new_errors=local_errors(candidate,t,ev,history,s,brief)
    ai.report.setdefault('completion_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,
        'accepted':accepted,'before':before,'after':after,'remaining_errors':sorted(new_errors),
        'new_errors':sorted(new_errors-errors)})
    checkpoint(root,ai.run_id,t,ev,ai.stage,candidate,ai.report,sorted(new_errors))
    if accepted:
        checkpoint(root,ai.run_id,t,ev,'completed_'+label,candidate,ai.report,sorted(new_errors))
        ai.report.setdefault('citation_normalizations',[]).extend({'topic_id':topic_key(t),'stage':ai.stage,**f} for f in fixes)
    return (candidate if accepted else a),1


def recover_revision(root,t,ev,s,current_run,report):
    """Choose the best grounded checkpoint, not the last stage filename.

    A later full rewrite can be shallower than an accepted local patch. Keep
    matching evidence and fresh verification mandatory; never restore a score.
    """
    from .config import fresh_only
    if fresh_only(s): return None
    base=root/'reports'/'checkpoints'; key=topic_key(t)
    def run_order(path):
        parts=re.findall(r'\d+',path.name)
        return tuple(int(v) for v in parts) if parts else (0,)
    runs=sorted((p for p in base.glob('*') if p.is_dir() and p.name!=slug(current_run)),key=run_order,reverse=True)[:60]
    dirs=[p/key for p in runs if (p/key).is_dir()]
    dirs.extend(folder for p in runs[:12] for folder in sorted(p.iterdir()) if folder.is_dir() and folder.name!=key)
    expected={(e.id,e.url) for e in ev}
    def read(path,schema):
        if not path.is_file() or path.stat().st_size>2_000_000: return None
        try:
            d=json.loads(path.read_text(encoding='utf-8'))
            saved=Topic.model_validate(d['topic'])
            same_event=(saved.category==t.category and bool(saved.evidence_ids) and bool(t.evidence_ids)
                        and saved.evidence_ids[0]==t.evidence_ids[0] and slug(saved.event)==slug(t.event)
                        and slug(saved.search_intent)==slug(t.search_intent))
            if (topic_key(saved)!=key and not same_event) or d.get('status')!='unreviewed_checkpoint' or not ({(e['id'],e['url']) for e in d['sources']}<=expected if getattr(s,'fresh_discovery',False) else {(e['id'],e['url']) for e in d['sources']}==expected): return None
            return schema.model_validate(d['data'])
        except (OSError,ValueError,KeyError,TypeError): return None
    options=[]
    for folder_order,folder in enumerate(dirs):
        brief=None
        for name in ('verified_brief','research_repair','research_brief'):
            value=read(folder/(name+'.json'),ResearchBrief)
            if value:
                value,_=normalize_brief(value,ev)
                if not validate_brief(value,t,ev,s): brief=value; break
        if not brief: continue
        # Only full Article checkpoints, never an unaccepted patch response.
        names=('best_revision','completed_repair_2','repair_2','completed_repair_1','repair_1','completed_resumed','completed_revision','revision')
        if getattr(s,'editorial_depth_profile','deep')=='deep': names+=('completed_draft','draft')
        for stage_order,name in enumerate(names):
            path=folder/(name+'.json'); article=read(path,Article)
            if not article: continue
            article,_=normalize_article(article,ev,canonicalize=s.prompt_format_policy!='adaptive')
            if article.category!=t.category: continue
            # Keep a candidate with a bad quote for repair, never for export.
            # Unknown source IDs cannot be trusted for recovery.
            from .editorial import all_claims
            if any(c.source_id not in {e.id for e in ev} for c in all_claims(article)): continue
            if not getattr(s,'editorial_depth_profile','deep')=='deep' and validate_claims(article,ev): continue
            contract=writing_contract(article,t,s)
            errors=local_errors(article,t,ev,[],s,brief)
            # Prefer exact topic, then minimize deterministic error families and
            # measurable deficit. Preserve already developed prose on ties.
            rank=(folder.name!=key,len(errors),deficit(contract),-contract['actual_narrative_words'],folder_order,stage_order)
            options.append((rank,brief,article,path.relative_to(root).as_posix()))
    if not options: return None
    _,brief,article,path=min(options,key=lambda x:x[0])
    if getattr(s,'editorial_depth_profile','deep')=='deep':
        # v2.8 saved every step response, even when a newline-only parser
        # rejected it. Reconsider exact-topic, exact-dossier patches using the
        # corrected parser. This is NOT a recovered quality approval.
        from .depth import measure
        from .schemas import WorkflowStep
        from .workflow_format import canonical_prompt
        for folder in dirs:
            if folder.name!=key: continue
            for step_path in sorted(folder.glob('deepen_step_*.json')):
                match=re.fullmatch(r'deepen_step_.*_(\d+)_\d+\.json',step_path.name)
                if not match: continue
                index=int(match.group(1))
                if not 1<=index<=len(article.workflow_steps): continue
                old=article.workflow_steps[index-1]
                step=read(step_path,WorkflowStep)
                # Never change the task or turn a genuine prompt into an action
                # solely to make the count pass. The fresh review is mandatory.
                if not step or step.kind!=old.kind or step.title.strip().casefold()!=old.title.strip().casefold(): continue
                if step.kind=='ai_prompt' and s.prompt_format_policy!='adaptive': step.prompt=canonical_prompt(step.prompt)
                current=measure(article,t,s)
                current_errors=local_errors(article,t,ev,[],s,brief)
                proposed=article.model_copy(deep=True); proposed.workflow_steps[index-1]=step
                updated=measure(proposed,t,s)
                errs=local_errors(proposed,t,ev,[],s,brief)
                if updated['deficit']<current['deficit'] and not ({error_family(v) for v in errs}-{error_family(v) for v in current_errors}):
                    article=proposed
                    report.setdefault('reused_workflow_patches',[]).append({'topic_id':key,'index':index,'path':step_path.relative_to(root).as_posix(),'before_deficit':current['deficit'],'after_deficit':updated['deficit'],'publishable':False})
    return brief,article,path


def narrative_targets(measurement):
    """Separate section deficits from workflow deficits; indices are 1-based."""
    from .editorial_convergence import growth_plan
    indices,additional,_=growth_plan(measurement)
    return indices,additional


def workflow_targets(a,measurement):
    c=measurement['contract']
    targets=[x['index'] for x in measurement['workflow_steps'] if x['context_deficit'] or (x['prompt'] and x['prompt']['deficit'])]
    # Add a real step only if the content type requires it. Never disguise an
    # installation action as a long AI prompt to satisfy a counter.
    ai_count=sum(x.kind=='ai_prompt' for x in a.workflow_steps)
    if (c['workflow_required'] and len(a.workflow_steps)<c['minimum_workflow_steps']) or ai_count<c['minimum_ai_steps']:
        targets.append(len(a.workflow_steps)+1)
    if 'Repository installation title lacks a concrete executable command' in measurement['errors']:
        # A real command may be added when its source supports it; the full
        # installation section still needs semantic review.
        if c.get('prompt_format_policy')=='adaptive':
            existing=next((i for i,x in enumerate(a.workflow_steps,1) if x.kind=='command'),None)
            target=existing or len(a.workflow_steps)+1
            if target not in targets: targets.append(target)
        elif len(a.workflow_steps)+1 not in targets: targets.append(len(a.workflow_steps)+1)
    return targets


def _compact_context(t,brief,plan):
    b=brief.model_dump()
    # Keep claims/quotes and critical research boundaries, omit duplicate topic
    # scores, SEO lists, and lengthy previous drafts from surgical requests.
    short={k:b[k] for k in ('reader_problem','distinct_angle','findings','uncertainties','must_answer','practical_scenario','verification_plan','excluded_claims','workflow_goal')}
    out={'topic':t.model_dump(),'research_brief':short}
    if plan:
        pd=plan.model_dump(); out['editorial_plan']={k:pd[k] for k in ('thesis','counterargument','tradeoff','original_contribution','verification_method','excluded_claims')}
    return out


def _record_progress(root,s,t,a,ev,brief,ai,history,checkpoint):
    from .depth import measure
    m=measure(a,t,s)
    errs=sorted(local_errors(a,t,ev,history,s,brief))
    protect=getattr(ai,'protect_completion',None)
    if protect: protect(m['deficit'],len(errs))
    checkpoint(root,ai.run_id,t,ev,'best_revision',a,ai.report,errs)
    from .storage import safe_path, atomic_text
    from .editorial import assemble, markdown_escape
    directory=safe_path(root/'reports','checkpoints',slug(ai.run_id),topic_key(t))
    progress={'stage':ai.stage,'article_digest':digest(a.model_dump()),'narrative_words':m['narrative_words'],'developed_sections':m['developed_sections'],'remaining_deficit':m['deficit'],'remaining_errors':errs,'checkpoint':(directory/'best_revision.json').relative_to(root).as_posix(),'publishable':False}
    # Inspectable Markdown is deliberately outside output/. Never export HTML
    # here or label the candidate ready. Skip previews with unsafe markup/links.
    unsafe=any('Unapproved' in x or 'placeholder' in x.lower() or 'unsafe URL' in x or 'Unknown claim evidence ID' in x or 'Claim excerpt not present' in x for x in errs)
    # A provisional article can still contain unbound citations. Do not let
    # preview generation abort the candidate or publish an unverified link.
    from .citation_rendering import article_marker_errors
    unsafe=unsafe or bool(article_marker_errors(a,ev,final=True))
    if unsafe:
        preview=directory/'candidate-review.md'
        if preview.exists(): preview.unlink()
        previous=preview.relative_to(root).as_posix()
        ai.report['checkpoint_paths']=[x for x in ai.report['checkpoint_paths'] if x!=previous]
    if not unsafe:
        preview=directory/'candidate-review.md'
        body=assemble(a,t,ev,[])
        atomic_text(preview,'# CHUA KIEM DUYET - KHONG DANG BLOG\n\n'+
                    'Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.\n\n'+
                    '## '+markdown_escape(a.title)+'\n\n'+body)
        progress['preview_path']=preview.relative_to(root).as_posix()
        if progress['preview_path'] not in ai.report['checkpoint_paths']: ai.report['checkpoint_paths'].append(progress['preview_path'])
    ai.report.setdefault('editorial_progress',{})[topic_key(t)]=progress


def heading_duplicates(a):
    from collections import Counter
    return sum(n-1 for n in Counter(' '.join(x.heading.casefold().split()) for x in a.sections).values())


def deepen_if_needed(root,s,t,a,ev,brief,ai,history,label,prompt,bounded_data,checkpoint,plan=None,focus=False,attempt=1):
    """Surgical prose patch: no workflow regeneration, no whole article."""
    from .depth import measure
    from .schemas import DepthPatch
    before=measure(a,t,s)
    if not before['errors']: return a,0
    if s.prompt_format_policy=='adaptive' and not focus and len(a.sections)>=before['contract']['minimum_sections']:
        from .precision_repair import append_prose
        appended=append_prose(root,s,t,a,ev,brief,ai,history,label,prompt,bounded_data,checkpoint,plan,attempt)
        if appended is not None: return appended
        # When an append stalls, try a different targeted section replacement.
    from .editorial_convergence import growth_plan
    indices,additional,allocation=growth_plan(before)
    if not indices and not additional: return a,0
    if focus:
        # A retry is a different, smaller task; prioritize new sections when
        # there are too few, otherwise repair one weak existing section.
        if additional: indices=[]; additional=1
        else:
            # Choose a different block after a stalled replacement; preserve
            # useful global growth instead of repeatedly hitting one thin slot.
            prior=[x for x in ai.report.get('depth_completion_attempts',[]) if x.get('topic_id')==topic_key(t) and not x.get('accepted')]
            failed=set(prior[-1].get('target_section_indices',[])) if prior else set()
            indices=sorted(indices,key=lambda i:i in failed)[:1]
    original_errors=local_errors(a,t,ev,history,s,brief)
    from .config import fresh_only
    stable_slots=fresh_only(s) and s.prompt_format_policy=='adaptive' and s.draft_generation_policy=='section_first'
    current_headings={' '.join(x.heading.casefold().split()) for x in a.sections}
    planned=ai.report.get('section_plans',{}).get(topic_key(t),[]) if stable_slots else []
    missing_plans=[x for x in planned if ' '.join(x['heading'].casefold().split()) not in current_headings]
    if additional and missing_plans: additional=min(additional,len(missing_plans))
    from .editorial_convergence import reserve_attempt, preserves_knowledge
    from .config import fresh_only
    if fresh_only(s) and s.prompt_format_policy=='adaptive' and not reserve_attempt(ai,t,a,'replace_prose',indices+([-additional] if additional else [])):
        return a,0
    ai.stage='deepen_'+label
    p=prompt(root,'depth_completion')
    data=bounded_data(ev,{**_compact_context(t,brief,plan),
        'article_title':a.title,'introduction':a.introduction,'section_headings':[x.heading for x in a.sections],
        'target_sections':[{'index':i,'section':a.sections[i-1].model_dump(),'measurement':before['sections'][i-1],'minimum_added_prose_words':allocation.get(i,0)} for i in indices],
        'depth_measurement':{'contract':before['contract'],'narrative_words':before['narrative_words']},'target_section_indices':indices,
        'allowed_additional_sections':additional,'missing_planned_sections':missing_plans[:additional],'replace_workflow':False,'repair_attempt':attempt,
        'minimum_growth_words':max(0,before['contract']['minimum_narrative_words']-before['narrative_words']),
        'deterministic_errors':sorted(original_errors),'source_policy':source_policy(t,ev,s)},p,s,DepthPatch)
    patch=ai.ask(p,data,DepthPatch,max_output=8000)
    replacement_ids=[x.index for x in patch.replacements]
    valid=(len(set(replacement_ids))==len(replacement_ids) and set(replacement_ids)<=set(indices)
           and len(patch.additional_sections)<=additional and not patch.workflow_steps)
    def valid_heading(section,index):
        key=' '.join(section.heading.casefold().split())
        if stable_slots and index is not None and key!=' '.join(a.sections[index-1].heading.casefold().split()): return False
        if stable_slots and index is None and missing_plans:
            return key in {' '.join(x['heading'].casefold().split()) for x in missing_plans[:additional]}
        return True
    candidate=a; after=before; new_errors=original_errors; accepted=False
    accepted_indices=[]; added_count=0
    if valid:
        # Evaluate each authorized edit in isolation, then retain the best
        # monotone combination. A short/invalid sibling cannot erase progress.
        edits=[(i,x) for i,x in ([(r.index,r.section) for r in patch.replacements]+[(None,x) for x in patch.additional_sections]) if valid_heading(x,i)]
        for index,section in edits:
            proposed=candidate.model_copy(deep=True)
            if index is None: proposed.sections.append(section)
            else: proposed.sections[index-1]=section
            proposed,changes=normalize_article(proposed,ev,canonicalize=s.prompt_format_policy!='adaptive')
            m=measure(proposed,t,s); errs=local_errors(proposed,t,ev,history,s,brief)
            if (m['deficit']<after['deficit'] and m['narrative_words']>=after['narrative_words']
                and m['developed_sections']>=after['developed_sections']
                and heading_duplicates(proposed)<=heading_duplicates(candidate)
                and preserves_knowledge(candidate,proposed,plan)
                and not ({error_family(v) for v in errs}-{error_family(v) for v in new_errors})):
                candidate,after,new_errors,accepted=proposed,m,errs,True
                if index is None: added_count+=1
                else: accepted_indices.append(index)
                checkpoint(root,ai.run_id,t,ev,'completed_'+label,candidate,ai.report,sorted(new_errors))
                _record_progress(root,s,t,candidate,ev,brief,ai,history,checkpoint)
                ai.report.setdefault('citation_normalizations',[]).extend({'topic_id':topic_key(t),'stage':ai.stage,**f} for f in changes)
        # A combined patch may preserve source coverage where single changes
        # cannot. Try the full authorized patch if individual edits stalled.
        if not accepted and edits:
            proposed=a.model_copy(deep=True)
            for index,section in edits:
                if index is None: proposed.sections.append(section)
                else: proposed.sections[index-1]=section
            proposed,changes=normalize_article(proposed,ev,canonicalize=s.prompt_format_policy!='adaptive')
            m=measure(proposed,t,s); errs=local_errors(proposed,t,ev,history,s,brief)
            if (m['deficit']<before['deficit'] and m['narrative_words']>=before['narrative_words']
                and m['developed_sections']>=before['developed_sections']
                and heading_duplicates(proposed)<=heading_duplicates(a)
                and preserves_knowledge(a,proposed,plan)
                and not ({error_family(v) for v in errs}-{error_family(v) for v in original_errors})):
                candidate,after,new_errors,accepted=proposed,m,errs,True
                accepted_indices=[i for i,_ in edits if i is not None]; added_count=sum(i is None for i,_ in edits)
                checkpoint(root,ai.run_id,t,ev,'completed_'+label,candidate,ai.report,sorted(new_errors))
                _record_progress(root,s,t,candidate,ev,brief,ai,history,checkpoint)
                ai.report.setdefault('citation_normalizations',[]).extend({'topic_id':topic_key(t),'stage':ai.stage,**f} for f in changes)
    if not accepted or len(accepted_indices)!=len(replacement_ids) or added_count!=len(patch.additional_sections):
        discard=getattr(ai,'discard_last_cached_response',None)
        if discard: discard()
    ai.report.setdefault('depth_completion_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,
        'accepted':accepted,'target_section_indices':indices,'patch_valid':valid,'accepted_section_indices':accepted_indices,'added_section_count':added_count,
        'before':before,'after':after,'remaining_errors':sorted(new_errors),
        'unexpected_replacements':sorted(set(replacement_ids)-set(indices)),'unexpected_workflow':bool(patch.workflow_steps)})
    checkpoint(root,ai.run_id,t,ev,ai.stage,patch,ai.report,sorted(new_errors))
    return candidate,1


def repair_workflow_step(root,s,t,a,ev,brief,ai,history,label,index,prompt,bounded_data,checkpoint,plan=None,attempt=1,runtime_failure=None,integrity_feedback=None,local_feedback=None):
    """Generate just one complete step; a 503 never loses earlier sections/steps."""
    from .depth import measure, FIELDS, adaptive
    from .workflow_format import StructuredStep, MARKER
    from .schemas import WorkflowStep
    before=measure(a,t,s); c=before['contract']; original_errors=local_errors(a,t,ev,history,s,brief)
    if not 1<=index<=len(a.workflow_steps)+1: raise ValueError('Invalid target workflow index')
    adding=index>len(a.workflow_steps); old=None if adding else a.workflow_steps[index-1]
    # Explicit content-type constraints prevent satisfying AI guide requirements
    # by relabeling actual prompts as actions.
    required_ai=c['minimum_ai_steps']; ai_count=sum(x.kind=='ai_prompt' for x in a.workflow_steps)
    must_ai=bool(old and old.kind=='ai_prompt') if adaptive(s) and old else bool(required_ai and (adding and ai_count<required_ai or old and old.kind=='ai_prompt' and ai_count<=required_ai))
    from .publication import simulation_misuse
    from .technical_qa import can_reclassify
    if old and (simulation_misuse(old) or can_reclassify(old,ev,t.product)) and ai_count>required_ai:
        must_ai=False  # repair a false execution test, not a genuine required prompt
    ai.stage=f'deepen_step_{label}_{index}_{attempt}'
    p=prompt(root,'workflow_step' if adaptive(s) else 'legacy_workflow_step')
    response_schema=WorkflowStep if adaptive(s) else StructuredStep
    if local_feedback:
        p+='\nContext fields (title,input,expected_output,validation,handoff) must be plain text, no URLs or fences. In a command step put ONLY the complete documented invocation in prompt; in an action step use plain instructions, no URLs/fences. Fix the concrete local_errors for this step. Use command only for a complete executable invocation documented in current evidence. If the task is genuinely a manual check, use action with concrete instructions and verification; never hide a command or required AI prompt by relabelling it.'
    if integrity_feedback:
        p+='\nFix the concrete negative integrity assessment in integrity_feedback. Supply a changed, usable step with observable validation and a correct handoff. Do not invent UI access, runtime state or product capability.'
    context=_compact_context(t,brief,plan)
    from .storage import digest
    repair_key=(topic_key(t),digest(a.model_dump()),index)
    failed_steps=getattr(ai,'failed_workflow_steps',{})
    previous_failed=failed_steps.get(repair_key)
    data=bounded_data(ev,{**context,'article_title':a.title,'section_headings':[x.heading for x in a.sections],
        'target_step_index':index,'step_to_replace':old.model_dump() if old else None,
        'step_measurement':before['workflow_steps'][index-1] if old else None,
        'previous_step':({'title':a.workflow_steps[index-2].title,'expected_output':a.workflow_steps[index-2].expected_output,'handoff':a.workflow_steps[index-2].handoff} if index>1 else None),
        'next_step':({'title':a.workflow_steps[index].title,'input':a.workflow_steps[index].input} if index<len(a.workflow_steps) else None),
        'minimum_ai_steps':required_ai,'must_be_ai_prompt':must_ai,'minimum_ai_prompt_words':c['minimum_ai_prompt_words'],
        'target_ai_prompt_words':c['target_ai_prompt_words'],'prompt_fields':c['prompt_fields'],'minimum_context_words':{} if adaptive(s) else {'input':12,'expected_output':14,'validation':16,'handoff':8},
        'prompt_format_policy':c.get('prompt_format_policy','legacy_fixed'),
        **({'runtime_failure':runtime_failure} if runtime_failure else {}),
        **({'integrity_feedback':integrity_feedback} if integrity_feedback else {}),
        **({'local_feedback':local_feedback} if local_feedback else {}),
        'repository_command_missing':'Repository installation title lacks a concrete executable command' in before['errors'],
        'source_policy':source_policy(t,ev,s),'attempt':attempt,
        'previous_attempt':next((x for x in reversed(ai.report.get('workflow_completion_attempts',[])) if x['topic_id']==topic_key(t) and x['index']==index and not x['accepted']),None),'previous_rejected_step':previous_failed},p,s,response_schema)
    response=ai.ask(p,data,response_schema,max_output=4000)
    try:
        step=response if adaptive(s) else response.to_step()
    except ValueError as exc:
        ai.report.setdefault('workflow_completion_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'index':index,'accepted':False,'patch_valid':False,'reason':str(exc),'before_deficit':before['deficit'],'after_deficit':before['deficit']})
        checkpoint(root,ai.run_id,t,ev,ai.stage,response,ai.report,[str(exc)])
        discard=getattr(ai,'discard_last_cached_response',None)
        if discard: discard()
        return a,1
    valid=not (must_ai and step.kind!='ai_prompt') and not (step.kind!='ai_prompt' and MARKER.search(step.prompt))
    if local_feedback and old and old.kind=='command' and step.kind=='action':
        # Relabeling a vague command instruction does not make it executable.
        # A real manual check must instead describe a concrete manual action.
        if re.match(r'^\s*(?:hãy\s+)?(?:chạy\s+lệnh|thực\s+thi\s+lệnh|run\s+(?:the\s+)?command|execute\s+(?:the\s+)?command)\b',step.prompt,re.I):
            valid=False
    # Normalize only line endings. Never rewrite or invent a command.
    step=step.model_copy(update={k:getattr(step,k).replace('\r\n','\n').replace('\r','\n') for k in ('title','input','prompt','expected_output','validation','handoff')})
    candidate=a.model_copy(deep=True)
    if adding: candidate.workflow_steps.append(step)
    else: candidate.workflow_steps[index-1]=step
    candidate,changes=normalize_article(candidate,ev,canonicalize=s.prompt_format_policy!='adaptive')
    after=measure(candidate,t,s); new_errors=local_errors(candidate,t,ev,history,s,brief)
    local_fixed=bool(local_feedback and old and new_errors<original_errors and after['deficit']<=before['deficit'] and not any(e.startswith((f'workflow_{index}:',f'Workflow closure missing at workflow_{index}:')) for e in new_errors))
    accepted=bool(valid and (local_fixed or after['deficit']<before['deficit'] or (old and step.kind==old.kind and ((runtime_failure and step.prompt!=old.prompt) or (integrity_feedback and step!=old)) and after['deficit']<=before['deficit'])) and not ({error_family(v) for v in new_errors}-{error_family(v) for v in original_errors}))
    from .editorial import formatting_locations
    format_fields=[{'field':x.get('field'),'reason':x['reason']} for x in formatting_locations(candidate,ev,s) if x['block_id']==f'workflow_{index}']
    if not accepted:
        failed_steps[repair_key]={'step':step.model_dump(),'new_errors':sorted(new_errors-original_errors),'format_fields':format_fields}
    else: failed_steps.pop(repair_key,None)
    ai.failed_workflow_steps=failed_steps
    ai.report.setdefault('workflow_completion_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'index':index,'accepted':accepted,'before_errors':sorted(original_errors),'introduced_errors':sorted(new_errors-original_errors),'format_fields':format_fields,'old_kind':old.kind if old else None,'new_kind':step.kind,'before_deficit':before['deficit'],'after_deficit':after['deficit'],'remaining_errors':sorted(new_errors),'patch_valid':valid,'step_measurement':after['workflow_steps'][index-1]})
    checkpoint(root,ai.run_id,t,ev,ai.stage,step,ai.report,sorted(new_errors))
    if not accepted:
        discard=getattr(ai,'discard_last_cached_response',None)
        if discard: discard()
    if accepted:
        checkpoint(root,ai.run_id,t,ev,'completed_'+label,candidate,ai.report,sorted(new_errors))
        _record_progress(root,s,t,candidate,ev,brief,ai,history,checkpoint)
        return candidate,1
    return a,1
