"""Repair only the current manuscript's local blockers before semantic review.

Formatting repairs are deterministic where they do not change content. Model
patches remain untrusted, and must improve actual validators. No scores, facts
or audit approvals are manufactured; export still uses every original gate.
"""
from collections import Counter
from typing import Literal
from .schemas import Strict, Claim, Section, SectionReplacement, WorkflowStep
from .editorial import validate_article, formatting_locations
from .content_audit import audit_article
from .integrity import overlap_report
from .depth import measure
from .storage import slug
from .intelligence import topic_key
from .evidence_ids import normalize_article
from .technical_qa import technical_checks


class TextEdit(Strict):
    field: Literal['title','seo_title','slug','description','summary']
    value: str


class ListEdit(Strict):
    field: Literal['tags','limitations','editorial_notes']
    values: list[str]


class ProseEdit(Strict):
    block: Literal['intro','conclusion']
    markdown: str
    claims: list[Claim]


class StepReplacement(Strict):
    index: int
    step: WorkflowStep


class LocalPatch(Strict):
    metadata: list[TextEdit]
    lists: list[ListEdit]
    prose: list[ProseEdit]
    sections: list[SectionReplacement]
    steps: list[StepReplacement]
    additional_sections: list[Section]
    additional_steps: list[WorkflowStep]


def diagnostics(a,t,ev,history,s,brief):
    """Retain occurrences as well as unique messages, for partial progress."""
    from .completion import error_family
    errors=validate_article(a,t,ev,history,s=s,raw_errors=True)[0]+audit_article(a,t,s,brief)['errors']+overlap_report(a,ev)['errors']
    counts=Counter(error_family(e) for e in errors)
    from .overlap_locator import locate
    locations=locate(a,ev)
    if locations['matched_token_count']:
        counts['Long verbatim source overlap']=locations['matched_token_count']
    from .completion import heading_duplicates
    if heading_duplicates(a): counts['Duplicate section heading occurrences']=heading_duplicates(a)
    return {'errors':sorted(set(errors)), 'counts':dict(counts),
            'source_overlap_locations':locations,'depth':measure(a,t,s)}


def improves(before,after):
    old,new=before['depth'],after['depth']; oc,nc=before['counts'],after['counts']
    # Do not fix one error by introducing another or by padding/cutting the
    # manuscript below its previously attained mandatory depth.
    if any(n>oc.get(k,0) for k,n in nc.items()): return False
    if new['deficit']>old['deficit']: return False
    if new['narrative_words']<min(old['narrative_words'],old['contract']['minimum_narrative_words']): return False
    if new['developed_sections']<min(old['developed_sections'],old['required_developed_sections']): return False
    if sum(nc.values())<sum(oc.values()): return True
    # A three-word gain with every blocking defect unchanged is not a useful
    # local repair. Dedicated prose completion handles meaningful growth.
    return old['deficit']-new['deficit']>=30 or (old['deficit']>0 and new['deficit']==0)


def format_only(a,t,ev=()):
    """No factual rewriting, truncation, quote replacement or deletion."""
    from .publication import strip_citation_lines
    b=a.model_copy(deep=True)
    b.category=t.category
    if not b.slug or slug(b.slug)!=b.slug:
        b.slug=slug(b.slug) or slug(b.title)
    for k in ('title','seo_title','description','summary'):
        setattr(b,k,' '.join(getattr(b,k).split()))
    for k in ('introduction','conclusion'):
        setattr(b,k,strip_citation_lines(getattr(b,k).replace('\r\n','\n').replace('\r','\n')))
    for x in b.sections:
        x.heading=' '.join(x.heading.split())
        x.markdown=strip_citation_lines(x.markdown.replace('\r\n','\n').replace('\r','\n'))
    for x in b.workflow_steps:
        x.title=' '.join(x.title.split())
        for k in ('input','prompt','expected_output','validation','handoff'):
            setattr(x,k,getattr(x,k).replace('\r\n','\n').replace('\r','\n'))
    from .technical_qa import normalize_kind
    b=normalize_kind(b,ev,t.product)
    return normalize_article(b,ev,canonicalize=False)[0]


def _edits(a,patch,before,ev=(),product=''):
    """Reject ambiguous/out-of-scope edits; do not accept full manuscript rewrites."""
    operations=[]; keys=set()
    def add(key,kind,value):
        if key in keys: raise ValueError('Duplicate repair target')
        keys.add(key); operations.append((key,kind,value))
    for x in patch.metadata: add(x.field,'text',x.value)
    for x in patch.lists: add(x.field,'list',x.values)
    for x in patch.prose: add(x.block,'prose',x)
    for x in patch.sections:
        if not 1<=x.index<=len(a.sections): raise ValueError('Section target out of range')
        add(f'section_{x.index}','section',x)
    for x in patch.steps:
        if not 1<=x.index<=len(a.workflow_steps): raise ValueError('Workflow target out of range')
        from .publication import simulation_misuse
        from .technical_qa import can_reclassify
        if a.workflow_steps[x.index-1].kind=='ai_prompt' and x.step.kind!='ai_prompt' and not simulation_misuse(a.workflow_steps[x.index-1]) and not can_reclassify(a.workflow_steps[x.index-1],ev,product):
            raise ValueError('A real AI prompt cannot be relabelled to bypass testing')
        add(f'workflow_{x.index}','step',x)
    depth=before['depth']; errs=set(depth['errors'])
    # Expansion is allowed only for a missing structural deliverable, never
    # as arbitrary new content in a metadata-only repair.
    if patch.additional_sections and ('Too few distinct editorial sections' not in errs or len(patch.additional_sections)>2):
        raise ValueError('Unexpected additional sections')
    if patch.additional_steps and (not errs.intersection({'Workflow missing concrete stages','Missing genuine AI prompt stages','Repository installation title lacks a concrete executable command'}) or len(patch.additional_steps)>2):
        raise ValueError('Unexpected additional workflow steps')
    for i,x in enumerate(patch.additional_sections,1): add(f'add_section_{i}','add_section',x)
    for i,x in enumerate(patch.additional_steps,1): add(f'add_step_{i}','add_step',x)
    return operations


def _apply(a,ops,ev):
    b=a.model_copy(deep=True)
    for key,kind,value in ops:
        if kind in ('text','list'): setattr(b,key,value)
        elif kind=='prose':
            name='introduction' if key=='intro' else 'conclusion'
            setattr(b,name,value.markdown); setattr(b,name+'_claims',value.claims)
        elif kind=='section': b.sections[value.index-1]=value.section
        elif kind=='step': b.workflow_steps[value.index-1]=value.step
        elif kind=='add_section': b.sections.append(value)
        elif kind=='add_step': b.workflow_steps.append(value)
    return normalize_article(b,ev,canonicalize=False)[0]


def apply_patch(a,patch,t,ev,history,s,brief):
    before=diagnostics(a,t,ev,history,s,brief)
    try: ops=_edits(a,patch,before,ev,t.product); invalid=[]
    except ValueError as original:
        # An explicit safety-bypass attempt is not a normal malformed slot.
        if 'relabelled' in str(original):return a,[],str(original)
        # Isolate malformed operations without accepting any out-of-scope
        # target. Duplicate targets are ambiguous and all copies are excluded.
        ops=[];invalid=[]
        for field in type(patch).model_fields:
            for value in getattr(patch,field):
                single=LocalPatch(**{k:[value] if k==field else [] for k in type(patch).model_fields})
                try: ops.extend(_edits(a,single,before,ev,t.product))
                except ValueError as exc:
                    if 'relabelled' in str(exc):return a,[],str(exc)
                    invalid.append(str(exc))
        counts=Counter(x[0] for x in ops)
        ops=[x for x in ops if counts[x[0]]==1]
        # Addition batches are coupled; never bypass the original cap.
        if len(patch.additional_sections)>2:ops=[x for x in ops if x[1]!='add_section']
        if len(patch.additional_steps)>2:ops=[x for x in ops if x[1]!='add_step']
        if not ops:return a,[], '; '.join(dict.fromkeys(invalid)) or 'Duplicate repair target'
    # Complementary edits can resolve a blocker only when applied together.
    # Also consider each edit independently, so a poor sibling does not undo
    # an otherwise successful correction. Every combination is revalidated.
    candidate=a; current=before; accepted=[]
    if ops:
        combined=_apply(a,ops,ev); result=diagnostics(combined,t,ev,history,s,brief)
        if improves(before,result): candidate,current,accepted=combined,result,[x[0] for x in ops]
    partial=a; pd=before; pa=[]
    for op in ops:
        b=_apply(partial,[op],ev); d=diagnostics(b,t,ev,history,s,brief)
        if improves(pd,d): partial,pd,pa=b,d,[*pa,op[0]]
    if improves(current,pd) or (pa and pd['counts']==current['counts'] and pd['depth']['deficit']==current['depth']['deficit'] and len(pa)<len(accepted)):
        candidate,current,accepted=partial,pd,pa
    # Drop gratuitous edits from a combined patch when the same progress can
    # be achieved without changing that block. Do not discard a necessary
    # complementary edit (e.g. a narrower title and matching description).
    kept=[op for op in ops if op[0] in accepted]
    for op in list(kept):
        shorter=[x for x in kept if x[0]!=op[0]]
        if not shorter: continue
        b=_apply(a,shorter,ev); d=diagnostics(b,t,ev,history,s,brief)
        if improves(before,d) and (improves(current,d) or (d['counts']==current['counts'] and d['depth']['deficit']==current['depth']['deficit'])):
            kept=shorter; candidate,current=b,d
    return candidate,[x[0] for x in kept],'; '.join(dict.fromkeys(invalid))


def complete_local(root,s,t,a,ev,brief,ai,history,prompt,bounded_data,checkpoint,plan=None):
    from .completion import _compact_context, _record_progress
    from .editorial import validate_claims
    from .precision_repair import repair_claims
    from .ai import AIError,QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget
    before=diagnostics(a,t,ev,history,s,brief)
    normalized=format_only(a,t,ev)
    from .research import source_policy, PRIMARY_POLICIES
    if source_policy(t,ev,s) in PRIMARY_POLICIES and 'Disclose lack of independent verification in limitations' in before['errors']:
        normalized.limitations.append('Bài viết dựa trên tài liệu của dự án hoặc nhà phát triển; chưa có kiểm chứng độc lập cho các nhận định về sản phẩm.')
    after=diagnostics(normalized,t,ev,history,s,brief)
    if improves(before,after):
        a=normalized
        ai.report.setdefault('local_completion_attempts',[]).append({'topic_id':topic_key(t),'stage':'format_normalization','accepted':True,'before_errors':before['errors'],'after_errors':after['errors']})
        _record_progress(root,s,t,a,ev,brief,ai,history,checkpoint)
    # A section-level expansion can introduce new citation errors even if the
    # initial draft's citations were repaired. Recheck immediately before review.
    if s.max_repairs and validate_claims(a,ev):
        try:
            a=repair_claims(root,s,t,a,ev,brief,ai,history,prompt,bounded_data,checkpoint)
        except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
        except AIError: ai.report['warnings'].append('Citation repair request failed; continuing local patches')
    if s.max_repairs and s.draft_generation_policy=='section_first':
        from .completion import repair_workflow_step
        import re
        initial=diagnostics(a,t,ev,history,s,brief)['errors']
        targets={int(m.group(1)) for e in initial if (m:=re.match(r'workflow_(\d+): (?:Command step lacks a recognizable executable invocation|Workflow kind mismatch|Remote script execution)',e))}
        targets.update(int(x['block_id'].split('_')[1]) for x in formatting_locations(a,ev,s) if x['block_id'].startswith('workflow_'))
        targets.update(int(m.group(1)) for e in initial if (m:=re.match(r'Workflow closure missing at workflow_(\d+):',e)))
        for index in sorted(targets):
            if not 1<=index<=len(a.workflow_steps): continue
            for attempt in (1,2,3):
                if attempt==3:
                    last=next((x for x in reversed(ai.report.get('workflow_completion_attempts',[])) if x['topic_id']==topic_key(t) and x['index']==index),{})
                    if last.get('accepted') or not last.get('introduced_errors') or set(last['introduced_errors'])!={'Invalid prompt formatting or unsafe URL'} or any(e.startswith(f'workflow_{index}:') for e in last.get('remaining_errors',[])): break
                remaining=[e for e in diagnostics(a,t,ev,history,s,brief)['errors'] if e.startswith((f'workflow_{index}:',f'Workflow closure missing at workflow_{index}:'))]
                fields=[{'field':x.get('field'),'reason':x['reason']} for x in formatting_locations(a,ev,s) if x['block_id']==f'workflow_{index}']
                if not remaining and not fields: break
                try:
                    a,_=repair_workflow_step(root,s,t,a,ev,brief,ai,history,'local',index,prompt,bounded_data,checkpoint,plan,attempt,local_feedback={'errors':remaining,'format_fields':fields})
                except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
                except AIError: break
    # More targeted passes only while actual blocker counts improve.
    stalled=0
    initial_locations=diagnostics(a,t,ev,history,s,brief)['source_overlap_locations']
    baseline=s.max_repairs+1 if s.max_repairs else 0
    # Extra rounds are earned by measurable progress, never an unconditional
    # retry allowance. Retain the existing maximum of six for local repair.
    max_local=max(baseline,min(6,len(initial_locations['blocking_blocks'])+2)) if baseline and initial_locations['locations'] else baseline
    previous_improved=False
    for attempt in range(1,7 if max_local else 1):
        if attempt>max_local and not previous_improved: break
        before=diagnostics(a,t,ev,history,s,brief)
        if not before['errors']: break
        depth_errors=set(before['depth']['errors'])
        narrative_errors={'Deep editorial prose insufficient','Too many underdeveloped sections','Too few distinct editorial sections','Section reduced to a summary or outline'}
        if depth_errors and set(before['errors'])<=narrative_errors:
            from .completion import deepen_if_needed
            old=a
            a,used=deepen_if_needed(root,s,t,a,ev,brief,ai,history,'local',prompt,bounded_data,checkpoint,plan,focus=stalled>0,attempt=attempt)
            previous_improved=a!=old
            stalled=0 if previous_improved else stalled+1
            if not used or stalled>=2:break
            continue
        ai.stage=f'local_blocker_patch_{attempt}'
        p=prompt(root,'local_completion')
        m=before['depth']
        payload={**_compact_context(t,brief,plan),'article':a.model_dump(),
            'local_errors':before['errors'],'error_occurrences':before['counts'],
            'depth':{'contract':m['contract'],'narrative_words':m['narrative_words'],'sections':m['sections'],'errors':m['errors']},
            'repair_attempt':attempt,'section_slot_contract':{'existing_indices':list(range(1,len(a.sections)+1)),'missing_planned_slots':ai.report.get('drafting_slots',{}).get(topic_key(t),{}).get('missing',[]),'rule':'sections is replacement only. For missing sections return additional_sections, never an out-of-range index. Avoid undocumented commands; explain grounded concepts instead.'},'overlap_locations':before['source_overlap_locations'], 'technical_qa':technical_checks(a,ev,t.product),'format_locations':formatting_locations(a,ev,s)}
        try:
            patch=ai.ask(p,bounded_data(ev,payload,p,s,LocalPatch),LocalPatch,max_output=8000)
        except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
        except AIError:
            # A malformed/unavailable patch must not erase an existing draft.
            ai.report.setdefault('local_completion_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'accepted':False,'before_errors':before['errors'],'after_errors':before['errors'],'reason':'Patch request failed'})
            previous_improved=False; stalled+=1
            if stalled>=2: break
            continue
        candidate,accepted,reason=apply_patch(a,patch,t,ev,history,s,brief)
        from .editorial_convergence import preserves_knowledge
        if not preserves_knowledge(a,candidate,plan):candidate,accepted,reason=a,[],'Would remove previously covered knowledge'
        after=diagnostics(candidate,t,ev,history,s,brief)
        ai.report.setdefault('local_completion_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'accepted':bool(accepted),'accepted_targets':accepted,'before_errors':before['errors'],'after_errors':after['errors'],'reason':reason or ('No measurable local improvement' if not accepted else ''),'before_deficit':m['deficit'],'after_deficit':after['depth']['deficit'],'before_overlap_tokens':before['source_overlap_locations']['matched_token_count'],'after_overlap_tokens':after['source_overlap_locations']['matched_token_count']})
        checkpoint(root,ai.run_id,t,ev,ai.stage,patch,ai.report,after['errors'])
        previous_improved=bool(accepted)
        if accepted:
            stalled=0
            a=candidate; _record_progress(root,s,t,a,ev,brief,ai,history,checkpoint)
        else:
            stalled+=1
            discard=getattr(ai,'discard_last_cached_response',None)
            if discard: discard()
            if stalled>=2: break
    return a
