"""Close measurable editorial gaps without weakening the publication gate."""
import json
import math
import re
from .schemas import Article, Expansion, ResearchBrief, Topic
from .intelligence import words, topic_key
from .storage import slug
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
                 minimum_total_words=c['minimum_narrative_words'],target_sections=c['minimum_sections']+1,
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
        proposed,changes=normalize_article(proposed,ev)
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
        candidate,fixes=normalize_article(candidate,ev)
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
    base=root/'reports'/'checkpoints'; key=topic_key(t)
    def run_order(path):
        parts=re.findall(r'\d+',path.name)
        return tuple(int(v) for v in parts) if parts else (0,)
    runs=sorted((p for p in base.glob('*') if p.is_dir() and p.name!=slug(current_run)),key=run_order,reverse=True)[:12]
    dirs=[p/key for p in runs if (p/key).is_dir()]
    dirs.extend(folder for p in runs for folder in sorted(p.iterdir()) if folder.is_dir() and folder.name!=key)
    expected={(e.id,e.url) for e in ev}
    def read(path,schema):
        if not path.is_file() or path.stat().st_size>2_000_000: return None
        try:
            d=json.loads(path.read_text(encoding='utf-8'))
            saved=Topic.model_validate(d['topic'])
            same_event=(saved.category==t.category and bool(saved.evidence_ids) and bool(t.evidence_ids)
                        and saved.evidence_ids[0]==t.evidence_ids[0] and slug(saved.event)==slug(t.event)
                        and slug(saved.search_intent)==slug(t.search_intent))
            if (topic_key(saved)!=key and not same_event) or d.get('status')!='unreviewed_checkpoint' or {(e['id'],e['url']) for e in d['sources']}!=expected: return None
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
        for stage_order,name in enumerate(names):
            path=folder/(name+'.json'); article=read(path,Article)
            if not article: continue
            article,_=normalize_article(article,ev)
            if article.category!=t.category or validate_claims(article,ev): continue
            contract=writing_contract(article,t,s)
            errors=local_errors(article,t,ev,[],s,brief)
            # Prefer exact topic, then minimize deterministic error families and
            # measurable deficit. Preserve already developed prose on ties.
            rank=(folder.name!=key,len(errors),deficit(contract),-contract['actual_narrative_words'],folder_order,stage_order)
            options.append((rank,brief,article,path.relative_to(root).as_posix()))
    if not options: return None
    _,brief,article,path=min(options,key=lambda x:x[0])
    return brief,article,path


def narrative_targets(measurement):
    """Separate section deficits from workflow deficits; indices are 1-based."""
    c=measurement['contract']
    ranked=sorted(measurement['sections'],key=lambda x:(not x['developed'],x['deficit'],-x['words']),reverse=True)
    indices=[x['index'] for x in ranked if not x['developed']][:3]
    if not indices and measurement['narrative_words']<c['minimum_narrative_words']:
        indices=[x['index'] for x in sorted(measurement['sections'],key=lambda x:x['words'])[:3]]
    additional=min(2,max(0,c['minimum_sections']-len(measurement['sections'])))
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
        if len(a.workflow_steps)+1 not in targets: targets.append(len(a.workflow_steps)+1)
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
    checkpoint(root,ai.run_id,t,ev,'best_revision',a,ai.report,errs)
    from .storage import safe_path, atomic_text
    from .editorial import assemble, markdown_escape
    directory=safe_path(root/'reports','checkpoints',slug(ai.run_id),topic_key(t))
    progress={'stage':ai.stage,'narrative_words':m['narrative_words'],'developed_sections':m['developed_sections'],'remaining_deficit':m['deficit'],'remaining_errors':errs,'checkpoint':(directory/'best_revision.json').relative_to(root).as_posix(),'publishable':False}
    # Inspectable Markdown is deliberately outside output/. Never export HTML
    # here or label the candidate ready. Skip previews with unsafe markup/links.
    unsafe=any('Unapproved' in x or 'placeholder' in x.lower() for x in errs)
    if not unsafe:
        preview=directory/'candidate-review.md'
        body=assemble(a,t,ev,[])
        atomic_text(preview,'# CHUA KIEM DUYET - KHONG DANG BLOG\n\n'+
                    'Bản nháp đang xử lý. Chưa xác nhận đủ Quality Gate hoặc Integrity Gate.\n\n'+
                    '## '+markdown_escape(a.title)+'\n\n'+body)
        progress['preview_path']=preview.relative_to(root).as_posix()
        if progress['preview_path'] not in ai.report['checkpoint_paths']: ai.report['checkpoint_paths'].append(progress['preview_path'])
    ai.report.setdefault('editorial_progress',{})[topic_key(t)]=progress


def deepen_if_needed(root,s,t,a,ev,brief,ai,history,label,prompt,bounded_data,checkpoint,plan=None):
    """Surgical prose patch: no workflow regeneration, no whole article."""
    from .depth import measure
    from .schemas import DepthPatch
    before=measure(a,t,s)
    if not before['errors']: return a,0
    indices,additional=narrative_targets(before)
    if not indices and not additional: return a,0
    original_errors=local_errors(a,t,ev,history,s,brief)
    ai.stage='deepen_'+label
    p=prompt(root,'depth_completion')
    data=bounded_data(ev,{**_compact_context(t,brief,plan),
        'article_title':a.title,'introduction':a.introduction,'section_headings':[x.heading for x in a.sections],
        'target_sections':[{'index':i,'section':a.sections[i-1].model_dump(),'measurement':before['sections'][i-1]} for i in indices],
        'depth_measurement':{'contract':before['contract'],'narrative_words':before['narrative_words']},'target_section_indices':indices,
        'allowed_additional_sections':additional,'replace_workflow':False,
        'deterministic_errors':sorted(original_errors),'source_policy':source_policy(t,ev,s)},p,s,DepthPatch)
    patch=ai.ask(p,data,DepthPatch,max_output=8000)
    replacement_ids=[x.index for x in patch.replacements]
    valid=(len(set(replacement_ids))==len(replacement_ids) and set(replacement_ids)<=set(indices)
           and len(patch.additional_sections)<=additional and not patch.workflow_steps)
    candidate=a; after=before; new_errors=original_errors; accepted=False
    if valid:
        proposed=a.model_copy(deep=True)
        for replacement in patch.replacements:
            proposed.sections[replacement.index-1]=replacement.section
        proposed.sections.extend(patch.additional_sections)
        proposed,changes=normalize_article(proposed,ev)
        m=measure(proposed,t,s); errs=local_errors(proposed,t,ev,history,s,brief)
        if (m['deficit']<before['deficit'] and m['narrative_words']>=before['narrative_words']
            and m['developed_sections']>=before['developed_sections']
            and not ({error_family(v) for v in errs}-{error_family(v) for v in original_errors})):
            candidate,after,new_errors,accepted=proposed,m,errs,True
            checkpoint(root,ai.run_id,t,ev,'completed_'+label,candidate,ai.report,sorted(new_errors))
            _record_progress(root,s,t,candidate,ev,brief,ai,history,checkpoint)
            ai.report.setdefault('citation_normalizations',[]).extend({'topic_id':topic_key(t),'stage':ai.stage,**f} for f in changes)
    ai.report.setdefault('depth_completion_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,
        'accepted':accepted,'target_section_indices':indices,'patch_valid':valid,
        'before':before,'after':after,'remaining_errors':sorted(new_errors),
        'unexpected_replacements':sorted(set(replacement_ids)-set(indices)),'unexpected_workflow':bool(patch.workflow_steps)})
    checkpoint(root,ai.run_id,t,ev,ai.stage,patch,ai.report,sorted(new_errors))
    return candidate,1


def repair_workflow_step(root,s,t,a,ev,brief,ai,history,label,index,prompt,bounded_data,checkpoint,plan=None,attempt=1):
    """Generate just one complete step; a 503 never loses earlier sections/steps."""
    from .depth import measure, FIELDS, FIELD_RE
    from .schemas import WorkflowStep
    before=measure(a,t,s); c=before['contract']; original_errors=local_errors(a,t,ev,history,s,brief)
    if not 1<=index<=len(a.workflow_steps)+1: raise ValueError('Invalid target workflow index')
    adding=index>len(a.workflow_steps); old=None if adding else a.workflow_steps[index-1]
    # Explicit content-type constraints prevent satisfying AI guide requirements
    # by relabeling actual prompts as actions.
    required_ai=c['minimum_ai_steps']; ai_count=sum(x.kind=='ai_prompt' for x in a.workflow_steps)
    must_ai=bool(required_ai and (adding and ai_count<required_ai or old and old.kind=='ai_prompt' and ai_count<=required_ai))
    ai.stage=f'deepen_step_{label}_{index}_{attempt}'
    p=prompt(root,'workflow_step')
    context=_compact_context(t,brief,plan)
    data=bounded_data(ev,{**context,'article_title':a.title,'section_headings':[x.heading for x in a.sections],
        'target_step_index':index,'step_to_replace':old.model_dump() if old else None,
        'step_measurement':before['workflow_steps'][index-1] if old else None,
        'previous_step':({'title':a.workflow_steps[index-2].title,'expected_output':a.workflow_steps[index-2].expected_output,'handoff':a.workflow_steps[index-2].handoff} if index>1 else None),
        'next_step':({'title':a.workflow_steps[index].title,'input':a.workflow_steps[index].input} if index<len(a.workflow_steps) else None),
        'minimum_ai_steps':required_ai,'must_be_ai_prompt':must_ai,'minimum_ai_prompt_words':c['minimum_ai_prompt_words'],
        'target_ai_prompt_words':c['target_ai_prompt_words'],'prompt_fields':FIELDS,'minimum_context_words':{'input':12,'expected_output':14,'validation':16,'handoff':8},
        'repository_command_missing':'Repository installation title lacks a concrete executable command' in before['errors'],
        'source_policy':source_policy(t,ev,s),'attempt':attempt},p,s,WorkflowStep)
    step=ai.ask(p,data,WorkflowStep,max_output=4000)
    valid=not (must_ai and step.kind!='ai_prompt') and not (step.kind!='ai_prompt' and FIELD_RE.search(step.prompt))
    candidate=a.model_copy(deep=True)
    if adding: candidate.workflow_steps.append(step)
    else: candidate.workflow_steps[index-1]=step
    candidate,changes=normalize_article(candidate,ev)
    after=measure(candidate,t,s); new_errors=local_errors(candidate,t,ev,history,s,brief)
    accepted=bool(valid and after['deficit']<before['deficit'] and not ({error_family(v) for v in new_errors}-{error_family(v) for v in original_errors}))
    ai.report.setdefault('workflow_completion_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'index':index,'accepted':accepted,'old_kind':old.kind if old else None,'new_kind':step.kind,'before_deficit':before['deficit'],'after_deficit':after['deficit'],'remaining_errors':sorted(new_errors),'patch_valid':valid})
    checkpoint(root,ai.run_id,t,ev,ai.stage,step,ai.report,sorted(new_errors))
    if accepted:
        checkpoint(root,ai.run_id,t,ev,'completed_'+label,candidate,ai.report,sorted(new_errors))
        _record_progress(root,s,t,candidate,ev,brief,ai,history,checkpoint)
        return candidate,1
    return a,1
