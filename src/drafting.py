"""Contract-first drafting for fresh runs. Never reads prior-run manuscripts.

A blueprint fixes the reader promise and section jobs; small batches write the
actual prose. Partial responses can improve individual sections, but no draft
is declared ready here. All normal local, semantic and export gates still run.
"""
from collections import Counter
from pydantic import Field
from math import ceil
from .schemas import Strict, Article, Section, Claim, WorkflowStep
from .depth import paragraphs, section_metrics, profile, measure
from .evidence_ids import normalize_article, grounded
from .intelligence import words, similarity, topic_key
from .research import source_policy
from .ai import AIError, QuotaExhausted, RateLimited, RequestBudget, ProviderUnavailable,InvalidRequest,CandidateBudget,PayloadTooLarge,OutputTruncated


class SectionPlan(Strict):
    heading: str
    reader_question: str
    contribution: str
    knowledge_ids: list[str] = Field(default_factory=list)


class Blueprint(Strict):
    title: str
    seo_title: str
    description: str
    slug: str
    category: str
    tags: list[str]
    summary: str
    introduction: str
    introduction_claims: list[Claim]
    section_plans: list[SectionPlan]
    conclusion: str
    conclusion_claims: list[Claim]
    limitations: list[str]
    editorial_notes: list[str]
    workflow_steps: list[WorkflowStep]

    def shell(self):
        return Article.model_validate({**self.model_dump(exclude={'section_plans'}), 'sections': []})


class DraftSection(Strict):
    index: int
    markdown: str
    claims: list[Claim]


class DraftBatch(Strict):
    sections: list[DraftSection]

class DraftSingle(Strict):
    markdown:str
    claims:list[Claim]


def blueprint_errors(blueprint, contract, knowledge_ids=()):
    plans=blueprint.section_plans
    headings=[' '.join(x.heading.casefold().split()) for x in plans]
    errors=[]
    if not contract['minimum_sections']<=len(plans)<=contract.get('maximum_sections',contract['minimum_sections']+2):
        errors.append('Plan must have the required number of distinct sections (up to two extra)')
    if len(set(headings))!=len(headings) or any(not h for h in headings):
        errors.append('Section headings must be nonempty and unique')
    if len({' '.join(x.reader_question.casefold().split()) for x in plans})!=len(plans) or len({' '.join(x.contribution.casefold().split()) for x in plans})!=len(plans):
        errors.append('Section questions and contributions must be distinct')
    if any(not p.reader_question.strip() or not p.contribution.strip() or len(p.heading)>160 or '\n' in p.heading for p in plans):
        errors.append('Every section needs a valid heading and a distinct reader question/contribution')
    if Counter(x for p in plans for x in p.knowledge_ids)!=Counter(knowledge_ids):
        errors.append('Assign every source knowledge requirement to exactly one primary explanatory section')
    return errors


class PlanReplacement(Strict):
    index: int
    plan: SectionPlan

class KnowledgeAssignment(Strict):
    requirement_id: str
    section_index: int

class BlueprintRepair(Strict):
    replacements: list[PlanReplacement]
    additions: list[SectionPlan]
    assignments: list[KnowledgeAssignment]


def repair_blueprint(root,s,t,ev,ai,blueprint,contract,knowledge,prompt,bounded_data,checkpoint):
    expected={x['requirement_id'] for x in knowledge}
    current=blueprint.model_copy(deep=True)
    # Unknown IDs cannot be evidence. A duplicate assignment is ambiguous;
    # remove it from all slots and ask the model to assign it once, not guess.
    for wave in (1,2):
        seen=Counter(x for row in current.section_plans for x in row.knowledge_ids)
        for row in current.section_plans:
            row.knowledge_ids=[x for x in row.knowledge_ids if x in expected and seen[x]==1]
        assigned={x for row in current.section_plans for x in row.knowledge_ids}
        missing=expected-assigned
        plans=current.section_plans; invalid=[]; keys=[set(),set(),set()]
        for i,row in enumerate(plans,1):
            vals=[' '.join(x.casefold().split()) for x in (row.heading,row.reader_question,row.contribution)]
            if any(not v or v in k for v,k in zip(vals,keys)) or len(row.heading)>160 or '\n' in row.heading:invalid.append(i)
            for v,k in zip(vals,keys):k.add(v)
        if len(plans)>contract.get('maximum_sections',contract['minimum_sections']+2):
            return current,blueprint_errors(current,contract,expected)
        # Only invalid slots may be replaced. Their requirements are still
        # locked to the same slot unless the model explicitly assigns a gap.
        add=max(0,contract['minimum_sections']-len(plans))
        errors=blueprint_errors(current,contract,expected)
        if not errors:return current,[]
        ai.stage=f'draft_blueprint_targeted_{wave}'
        p=prompt(root,'blueprint_repair')
        data={'topic':t.model_dump(),'section_plans':[{'index':i,**x.model_dump()} for i,x in enumerate(plans,1)],'replace_indices':invalid,'required_additions':add,'unassigned_requirements':[x for x in knowledge if x['requirement_id'] in missing],'errors':errors}
        patch=ai.ask(p,bounded_data(ev,data,p,s,BlueprintRepair),BlueprintRepair,max_output=min(4000,s.max_output_tokens))
        proposed=current.model_copy(deep=True);counts=Counter(x.index for x in patch.replacements)
        for row in patch.replacements:
            if row.index in invalid and counts[row.index]==1:
                old=proposed.section_plans[row.index-1]
                proposed.section_plans[row.index-1]=row.plan.model_copy(update={'knowledge_ids':list(old.knowledge_ids)})
        if len(patch.additions)==add:
            proposed.section_plans.extend(x.model_copy(update={'knowledge_ids':[]}) for x in patch.additions)
        counts=Counter(x.requirement_id for x in patch.assignments)
        for row in patch.assignments:
            if row.requirement_id in missing and counts[row.requirement_id]==1 and 1<=row.section_index<=len(proposed.section_plans):
                proposed.section_plans[row.section_index-1].knowledge_ids.append(row.requirement_id)
        remaining=blueprint_errors(proposed,contract,expected)
        checkpoint(root,ai.run_id,t,ev,ai.stage,{'patch':patch.model_dump(),'blueprint':proposed.model_dump()},ai.report,remaining)
        ai.report.setdefault('blueprint_repairs',[]).append({'topic_id':topic_key(t),'wave':wave,'before_errors':errors,'after_errors':remaining,'missing_requirements':sorted(missing),'additions_required':add})
        if proposed==current:break
        current=proposed
        if not remaining:return current,[]
    return current,blueprint_errors(current,contract,expected)


def section_rank(section, contract, target):
    m=section_metrics(section.markdown,contract)
    # Prefer a genuinely developed section before length alone.
    return (m['developed'], min(m['developed_paragraphs'],contract['minimum_developed_paragraphs']), min(m['words'],target), m['words'])


def draft_article(root,s,t,ev,brief,plan,ai,prompt,bounded_data,checkpoint):
    from .completion import writing_contract
    from .editorial import _allowed_markdown_content
    from .publication import strip_citation_lines, citation_artifacts
    import re
    contract=profile(t,s)
    from .published import research_related
    payload={'published_related':research_related(t,ev,getattr(ai,'published_posts',[])),'topic':t.model_dump(),'research_brief':brief.model_dump(),'editorial_plan':plan.model_dump(),
             'writing_contract':writing_contract(None,t,s),'blueprint_contract':{'minimum_sections':contract['minimum_sections'],'maximum_sections':contract.get('maximum_sections',contract['minimum_sections']+2),'target_sections':contract.get('preferred_sections',contract['minimum_sections'])},'source_policy':source_policy(t,ev,s),
             'website':s.target_website,'language':s.language}
    from .substance import requirements
    knowledge=requirements(plan.knowledge_map) if plan and plan.knowledge_map else []
    if knowledge: payload['knowledge_requirements']=knowledge
    p=prompt(root,'draft_blueprint'); blueprint=None; issues=[]; response=None
    ai.stage='draft_blueprint'
    # Retry only if no structured blueprint was obtained. Once obtained,
    # preserve the metadata, workflow and valid section jobs.
    for attempt in (1,2):
        try:
            response=ai.ask(p,bounded_data(ev,{**payload,'validation_errors':issues,'attempt':attempt},p,s,Blueprint),Blueprint,max_output=6000)
        except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
        except AIError:
            issues=['Blueprint response could not be obtained'];continue
        break
    if response is not None:
        issues=blueprint_errors(response,contract,[x['requirement_id'] for x in knowledge])
        checkpoint(root,ai.run_id,t,ev,ai.stage,response,ai.report,issues)
        if issues:
            response,issues=repair_blueprint(root,s,t,ev,ai,response,contract,knowledge,prompt,bounded_data,checkpoint)
        if not issues:blueprint=response
    if blueprint is None:
        ai.report.setdefault('drafting_failures',[]).append({'topic_id':topic_key(t),'reason':issues,'disposition':'no_valid_blueprint','monolithic_fallback':False})
        raise AIError('Editorial contract: no valid section blueprint after focused repair')
    article=blueprint.shell(); article.category=t.category
    section_plans=blueprint.section_plans; count=len(section_plans)
    intro_end=sum(len(words(x)) for text in (article.introduction,article.conclusion) for x in paragraphs(text))
    # Reserve a buffer, distributing the real narrative target across the
    # planned sections, not across code, headings or prompt text.
    target=max(contract['minimum_section_words']+40,ceil((contract['target_narrative_words']+100-intro_end)/count))
    minimum=max(contract['minimum_section_words'],ceil((contract['minimum_narrative_words']+100-intro_end)/count))
    target=max(target,minimum+30)
    accepted={}; provisional={}; index={e.id:e for e in ev}; notes={}
    def snapshot():
        b=article.model_copy(deep=True); b.sections=[accepted[i] for i in sorted(accepted)]
        return normalize_article(b,ev,canonicalize=False)[0]
    from .substance import has_term
    def absent(i,section):
        return {(r['requirement_id'],term) for r in knowledge if r['requirement_id'] in section_plans[i-1].knowledge_ids for term in r['terms'] if not has_term(' '.join(paragraphs(section.markdown)),term)}
    def rank(i,section):
        return (-len(absent(i,section)),*section_rank(section,contract,target))
    def complete(i):
        if i not in accepted: return False
        m=section_metrics(accepted[i].markdown,contract)
        return m['developed'] and m['words']>=minimum and not absent(i,accepted[i])
    compact_only=False
    def request(ids,attempt,compact=False):
        nonlocal compact_only
        if compact_only and not compact:
            for i in ids: request([i],attempt,compact=True)
            return
        p=prompt(root,'draft_sections'); ai.stage='draft_sections_'+'_'.join(map(str,ids))+f'_a{attempt}'+('_compact' if compact else '')
        # Provide the full plan and earlier sections for continuity, but no
        # redundant serialized article/audit reports. Generate only requested slots.
        data={**payload,'article_title':article.title,'introduction':article.introduction,
              'section_plan':[{'index':i,**x.model_dump()} for i,x in enumerate(section_plans,1)],
              'targets':[{'index':i,'minimum_narrative_words':minimum,'target_narrative_words':target,
                          'minimum_developed_paragraphs':contract['minimum_developed_paragraphs'],
                          'minimum_paragraph_words':contract['minimum_paragraph_words'],
                          'previous_text':accepted[i].markdown if i in accepted else provisional[i].markdown if i in provisional else '',
                          'feedback':notes.get(i,[]),'knowledge_requirements':[x for x in knowledge if x['requirement_id'] in section_plans[i-1].knowledge_ids],'repair_policy':'If a command is not documented, remove it and use a grounded conceptual explanation. Do not regenerate the same unverified invocation.' if attempt>1 else 'Use only documented commands.'} for i in ids],
              'other_sections':[{'index':i,'heading':x.heading,'contribution':section_plans[i-1].contribution,'markdown':x.markdown[:600]} for i,x in sorted(accepted.items()) if i not in ids],
              'attempt':attempt}
        try:
            if compact:
                # Different wire schema and reduced context, not an unchanged
                # retry of a rejected batch. Code binds the single slot.
                p+='\nReturn exactly one JSON object with markdown and claims for the sole target; no sections array or index.'
                data['other_sections']=[{k:v for k,v in x.items() if k!='markdown'} for x in data['other_sections']]
                response=ai.ask(p,bounded_data(ev,data,p,s,DraftSingle),DraftSingle,max_output=min(s.max_output_tokens,4500))
                response=DraftBatch(sections=[DraftSection(index=ids[0],**response.model_dump())])
            else:
                response=ai.ask(p,bounded_data(ev,data,p,s,DraftBatch),DraftBatch,max_output=min(s.max_output_tokens,max(4500,len(ids)*target*5)))
        except (InvalidRequest,PayloadTooLarge,OutputTruncated) as exc:
            if compact or (isinstance(exc,InvalidRequest) and exc.category not in ('output_schema','context_size','output_limit')): raise
            ai.report.setdefault('draft_request_recovery',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'requested':ids,'trigger':type(exc).__name__,'strategy':'single_slot_narrow_schema'})
            compact_only=True
            for i in ids: request([i],attempt,compact=True)
            return
        except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,CandidateBudget): raise
        except AIError:
            for i in ids: notes[i]=['Section request failed; retry only this slot']
            ai.report.setdefault('draft_section_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'requested':ids,'accepted':[],'reason':'AI request failed'})
            return
        seen=Counter(x.index for x in response.sections); kept=[]
        for item in response.sections:
            i=item.index
            if i not in ids or seen[i]!=1: continue
            section=Section(heading=section_plans[i-1].heading,markdown=strip_citation_lines(item.markdown.strip()),claims=item.claims)
            partial=article.model_copy(deep=True); partial.sections=[section]
            section=normalize_article(partial,ev,canonicalize=False)[0].sections[0]
            reasons=[]
            m=section_metrics(section.markdown,contract)
            if not m['words']: reasons.append('No narrative prose')
            if citation_artifacts(section.markdown): reasons.append('References belong only in the generated footer')
            if not _allowed_markdown_content(section.markdown,ev,adaptive=True): reasons.append('Unapproved URL or HTML in section')
            invalid_claims=[c for c in section.claims if c.source_id not in index or not grounded(c.excerpt,index[c.source_id]) or not c.claim.strip()]
            if re.search(r'\[(?:TODO|PLACEHOLDER|INSERT|TBD)\]|\bLorem ipsum\b',section.markdown,re.I): reasons.append('Unresolved placeholder')
            from .technical_qa import technical_checks
            single=article.model_copy(deep=True); single.introduction=''; single.conclusion=''; single.sections=[section]; single.workflow_steps=[]; single.limitations=[]
            reasons.extend(technical_checks(single,ev,t.product)['errors'])
            if any(similarity(section.markdown,x.markdown)>.94 for j,x in accepted.items() if j!=i): reasons.append('Repeats another section')
            if reasons:
                notes[i]=reasons; continue
            if invalid_claims:
                # Retain promising prose separately; never publish or count it
                # until all claim locations have been re-grounded by a reviewer.
                if i not in accepted or rank(i,section)>rank(i,accepted[i]):
                    if i not in provisional or rank(i,section)>=rank(i,provisional[i]):
                        provisional[i]=section
                notes[i]=['Claim mapping must use exact source ID and 12 characters / at most 20 space-delimited words; select a real supporting passage',*[f'{c.source_id}: {c.excerpt[:160]}' for c in invalid_claims[:3]]]
                continue
            if i in accepted and rank(i,section)<=rank(i,accepted[i]):
                notes[i]=['No improvement to the existing section']; continue
            accepted[i]=section; provisional.pop(i,None); kept.append(i)
            notes[i]=[] if complete(i) else [f"Actual prose {m['words']}, target minimum {minimum}; developed paragraphs {m['developed_paragraphs']}",*['Missing required concept: '+term for _,term in sorted(absent(i,section))]]
            checkpoint(root,ai.run_id,t,ev,'draft_sections_current',snapshot(),ai.report)
        for i in ids:
            if seen[i]!=1: notes[i]=['Missing or duplicated requested section ID']
        ai.report.setdefault('draft_section_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'requested':ids,'accepted':kept,
                'measurements':{str(i):section_metrics(accepted[i].markdown,contract) for i in ids if i in accepted},'remaining':{str(i):notes.get(i,[]) for i in ids if not complete(i)}})
        checkpoint(root,ai.run_id,t,ev,ai.stage,response,ai.report)
    def repair_provisional(wave):
        if not provisional: return
        from .precision_repair import repair_claims
        from .editorial import validate_claims
        ids=sorted(provisional)
        shell=article.model_copy(deep=True); shell.introduction_claims=[]; shell.conclusion_claims=[]
        shell.sections=[provisional[i] for i in ids]
        # Repair location records across failed slots instead of regenerating
        # their prose. A second bounded batch is used only if the first helped.
        for batch in (1,2):
            old=validate_claims(shell,ev)
            if not old: break
            try:
                fixed=repair_claims(root,s,t,shell,ev,brief,ai,[],prompt,bounded_data,checkpoint,record_progress=False,stage=f'draft_claim_records_{wave}_{batch}')
            except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
            except AIError: break
            if len(validate_claims(fixed,ev))>=len(old): break
            shell=fixed
        kept=[]
        for i,sec in zip(ids,shell.sections):
            if any(not c.claim.strip() or c.source_id not in index or not grounded(c.excerpt,index[c.source_id]) for c in sec.claims): continue
            if any(similarity(sec.markdown,x.markdown)>.94 for j,x in accepted.items() if j!=i): continue
            if i in accepted and rank(i,sec)<=rank(i,accepted[i]): continue
            accepted[i]=sec; kept.append(i); provisional.pop(i,None)
            m=section_metrics(sec.markdown,contract)
            notes[i]=[] if complete(i) else [f'Actual prose {m["words"]}; developed paragraphs {m["developed_paragraphs"]}']
        if kept: checkpoint(root,ai.run_id,t,ev,'draft_sections_current',snapshot(),ai.report)
        ai.report.setdefault('draft_slot_claim_repairs',[]).append({'topic_id':topic_key(t),'wave':wave,'requested_slots':ids,'accepted_slots':kept,'remaining_slots':sorted(provisional)})

    for start in range(1,count+1,2):
        request(list(range(start,min(count+1,start+2))),1)
    repair_provisional(1)
    # Missing slots first. Once the whole manuscript has met mandatory depth,
    # an optional per-slot target is not a reason to regenerate valid prose.
    for i in sorted(range(1,count+1),key=lambda i:(i in accepted,i)):
        if i not in accepted or (not complete(i) and (measure(snapshot(),t,s)['errors'] or absent(i,accepted[i]))): request([i],2)
    repair_provisional(2)
    # A last, focused missing-slot attempt uses the actual failed claim feedback.
    # Do not replace an accepted block merely to match an arbitrary length.
    for i in range(1,count+1):
        if i not in accepted and len(accepted)<contract['minimum_sections']: request([i],3)
    repair_provisional(3)
    final=snapshot()
    ai.report.setdefault('drafting_slots',{})[topic_key(t)]={'accepted':sorted(accepted),'missing':[i for i in range(1,count+1) if i not in accepted],'position_to_slot':{str(j):i for j,i in enumerate(sorted(accepted),1)}}
    plans=[{'index':i,**x.model_dump()} for i,x in enumerate(section_plans,1)]
    ai.report.setdefault('section_plans',{})[topic_key(t)]=plans
    ai.report.setdefault('drafting_contracts',[]).append({'topic_id':topic_key(t),'strategy':'section_first','planned_sections':count,'written_sections':len(final.sections),'written_slot_ids':sorted(accepted),'missing_slot_ids':[i for i in range(1,count+1) if i not in accepted],'complete_sections':sum(complete(i) for i in accepted),'developed_sections':sum(section_metrics(sec.markdown,contract)['developed'] for sec in accepted.values()),'slot_target_is_advisory_after_global_depth':True,'global_depth_deficit':measure(final,t,s)['deficit'],'global_depth_errors':measure(final,t,s)['errors'],'minimum_words_per_slot':minimum,'target_words_per_slot':target})
    if not accepted:
        ai.report.setdefault('drafting_failures',[]).append({'topic_id':topic_key(t),'reason':['No usable section batch after targeted claim/slot repair'],'monolithic_fallback':False})
        # Keep the current-run shell and planned slots for the same completion engine.
        # The empty shell cannot pass the local or final gate.
    ai.stage='draft_assembled'
    return final


def restore_missing_slots(root,s,t,a,ev,brief,plan,ai,history,bounded_data,checkpoint):
    """Recover absent blueprint slots, not positional replacement of old prose.

    The actual ordered heading-to-slot map is verified before insertion. This
    function is only for the current run; no historical slot/checkpoint reads.
    """
    from .local_completion import diagnostics, improves
    from .editorial import validate_claims
    from .completion import _record_progress
    from .storage import digest
    key=topic_key(t); slots=ai.report.get('drafting_slots',{}).get(key)
    plans=ai.report.get('section_plans',{}).get(key,[])
    if not slots or not slots.get('missing') or not plans or not s.max_repairs: return a
    planned={x['heading']:x['index'] for x in plans}
    if len(planned)!=len(plans) or any(x.heading not in planned for x in a.sections): return a
    current=[planned[x.heading] for x in a.sections]
    if sorted(set(current))!=current: return a
    p=(root/'prompts'/'missing_section_slot.md').read_text(encoding='utf-8')
    for target in [i for i in slots['missing'] if i not in current][:2]:
        slot=next((x for x in plans if x['index']==target),None)
        if not slot or (len(a.sections)>=measure(a,t,s)['contract']['minimum_sections'] and not slot.get('knowledge_ids')):continue
        before=diagnostics(a,t,ev,history,s,brief)
        previous=next((x['remaining'].get(str(target),[]) for x in reversed(ai.report.get('draft_section_attempts',[])) if x.get('topic_id')==key and str(target) in x.get('remaining',{})),[])
        ai.stage=f'restore_missing_slot_{target}'
        payload={'topic':t.model_dump(),'research_brief':brief.model_dump(),'editorial_plan':plan.model_dump() if plan else None,'article':a.model_dump(),'requested_slot':slot,'existing_slot_ids':current,'previous_rejection':previous,'writing_contract':before['depth']['contract']}
        try: response=ai.ask(p,bounded_data(ev,payload,p,s,DraftSingle),DraftSingle,max_output=min(s.max_output_tokens,4500))
        except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,InvalidRequest,CandidateBudget): raise
        except AIError: continue
        section=Section(heading=slot['heading'],markdown=response.markdown,claims=response.claims)
        candidate=a.model_copy(deep=True); position=sum(i<target for i in current)
        candidate.sections.insert(position,section);candidate=normalize_article(candidate,ev,canonicalize=False)[0]
        after=diagnostics(candidate,t,ev,history,s,brief)
        developed=section_metrics(section.markdown,before['depth']['contract'])['developed']
        from .editorial_convergence import preserves_knowledge
        knowledge_slot=bool(slot.get('knowledge_ids'))
        safe_extra=knowledge_slot and not before['errors'] and not after['errors'] and after['depth']['deficit']==0
        valid=developed and not validate_claims(candidate,ev) and preserves_knowledge(a,candidate,plan) and (improves(before,after) or safe_extra)
        row={'topic_id':key,'slot_id':target,'insert_position':position+1,'accepted':bool(valid),'before_digest':digest(a.model_dump()),'before_deficit':before['depth']['deficit'],'after_deficit':after['depth']['deficit'],'remaining_errors':after['errors']}
        checkpoint(root,ai.run_id,t,ev,ai.stage,{'response':response.model_dump(),**row},ai.report,after['errors'])
        ai.report.setdefault('missing_slot_recovery',[]).append(row)
        if valid:
            a=candidate;current.insert(position,target)
            slots.update(accepted=current.copy(),missing=[i for i in slots['missing'] if i!=target],position_to_slot={str(j):i for j,i in enumerate(current,1)})
            _record_progress(root,s,t,a,ev,brief,ai,history,checkpoint)
        else:
            discard=getattr(ai,'discard_last_cached_response',None)
            if discard: discard()
    return a
