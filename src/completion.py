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
    """Resume a persisted revision, never an old quality score or stale evidence.

    v2.4 already committed these files. Only the exact topic and evidence ID/URL
    set may be resumed; all citations and research findings are revalidated.
    """
    base=root/'reports'/'checkpoints'; key=topic_key(t)
    def run_order(path):
        parts=re.findall(r'\d+',path.name)
        return tuple(int(v) for v in parts) if parts else (0,)
    runs=sorted((p for p in base.glob('*') if p.is_dir() and p.name!=slug(current_run)),key=run_order,reverse=True)[:12]
    # v2.4 sometimes resumed the same source under a legacy topic identity.
    # Prefer an exact topic ID; fall back only to the same anchor and event.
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
    for folder in dirs:
        brief=None
        for name in ('verified_brief','research_repair','research_brief'):
            value=read(folder/(name+'.json'),ResearchBrief)
            if value:
                value,_=normalize_brief(value,ev)
                if not validate_brief(value,t,ev,s): brief=value; break
        if not brief: continue
        # Never reuse a rejected expansion (its acceptance was not checkpointed).
        for name in ('completed_repair_2','repair_2','completed_repair_1','repair_1','completed_resumed','completed_revision','revision'):
            article=read(folder/(name+'.json'),Article)
            if not article: continue
            article,_=normalize_article(article,ev)
            if article.category!=t.category or validate_claims(article,ev): continue
            return brief,article,(folder/(name+'.json')).relative_to(root).as_posix()
    return None


def deepen_if_needed(root,s,t,a,ev,brief,ai,history,label,prompt,bounded_data,checkpoint,plan=None):
    """Replace only deficient sections (not add a generic tail to every article).

    A patch cannot overwrite a good section or introduce a new local error.
    All successful changes still require fresh factual, depth and final reviews.
    """
    from .depth import measure
    from .schemas import DepthPatch
    before=measure(a,t,s)
    if not before['errors']: return a,0
    contract=before['contract']; original_errors=local_errors(a,t,ev,history,s,brief)
    # First deepen the shortest sections. If all sections meet their individual
    # minima but the whole article is short, deepen the shortest useful sections.
    ranked=sorted(before['sections'],key=lambda x:(not x['developed'],x['deficit'],-x['words']),reverse=True)
    indices=[x['index'] for x in ranked if not x['developed']][:3]
    if not indices and before['narrative_words']<contract['minimum_narrative_words']:
        indices=[x['index'] for x in sorted(before['sections'],key=lambda x:x['words'])[:3]]
    additional=min(2,max(0,contract['minimum_sections']-len(a.sections)))
    workflow_needed=any('Workflow' in e or 'prompt' in e.lower() or 'installation title' in e for e in before['errors'])
    ai.stage='deepen_'+label
    p=prompt(root,'depth_completion')
    data=bounded_data(ev,{'topic':t.model_dump(),'research_brief':brief.model_dump(),
        'article_to_expand':a.model_dump(),'depth_measurement':before,'target_section_indices':indices,
        'allowed_additional_sections':additional,'replace_workflow':workflow_needed,
        'deterministic_errors':sorted(original_errors),'source_policy':source_policy(t,ev,s),
        **({'editorial_plan':plan.model_dump()} if plan else {})},p,s,DepthPatch)
    patch=ai.ask(p,data,DepthPatch)
    replacement_ids=[x.index for x in patch.replacements]
    valid=(len(set(replacement_ids))==len(replacement_ids) and set(replacement_ids)<=set(indices)
           and len(patch.additional_sections)<=additional and (workflow_needed or not patch.workflow_steps))
    options=[]
    if valid:
        for narrative,workflow in ((True,True),(True,False),(False,True)):
            candidate=a.model_copy(deep=True)
            if narrative:
                for replacement in patch.replacements:
                    candidate.sections[replacement.index-1]=replacement.section
                candidate.sections.extend(patch.additional_sections)
            if workflow and patch.workflow_steps: candidate.workflow_steps=patch.workflow_steps
            candidate,changes=normalize_article(candidate,ev)
            after=measure(candidate,t,s); new_errors=local_errors(candidate,t,ev,history,s,brief)
            if (after['deficit']<before['deficit'] and after['narrative_words']>=before['narrative_words']
                and after['developed_sections']>=before['developed_sections']
                and not ({error_family(v) for v in new_errors}-{error_family(v) for v in original_errors})):
                options.append((after['deficit'],-after['narrative_words'],candidate,after,changes,new_errors))
    if options:
        _,_,candidate,after,changes,new_errors=min(options,key=lambda x:x[:2])
        checkpoint(root,ai.run_id,t,ev,'completed_'+label,candidate,ai.report,sorted(new_errors))
        ai.report.setdefault('citation_normalizations',[]).extend({'topic_id':topic_key(t),'stage':ai.stage,**f} for f in changes)
    else:
        candidate=a; after=before; new_errors=original_errors
    ai.report.setdefault('depth_completion_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,
        'accepted':bool(options),'target_section_indices':indices,'patch_valid':valid,
        'before':before,'after':after,'remaining_errors':sorted(new_errors)})
    checkpoint(root,ai.run_id,t,ev,ai.stage,patch,ai.report,sorted(new_errors))
    return candidate,1
