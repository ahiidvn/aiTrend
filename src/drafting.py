"""Contract-first drafting for fresh runs. Never reads prior-run manuscripts.

A blueprint fixes the reader promise and section jobs; small batches write the
actual prose. Partial responses can improve individual sections, but no draft
is declared ready here. All normal local, semantic and export gates still run.
"""
from collections import Counter
from math import ceil
from .schemas import Strict, Article, Section, Claim, WorkflowStep
from .depth import paragraphs, section_metrics, profile
from .evidence_ids import normalize_article, grounded
from .intelligence import words, similarity, topic_key
from .research import source_policy
from .ai import AIError, QuotaExhausted, RateLimited, RequestBudget, ProviderUnavailable


class SectionPlan(Strict):
    heading: str
    reader_question: str
    contribution: str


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


def blueprint_errors(blueprint, contract):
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
    return errors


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
    def fallback():
        # A malformed outline should not eliminate an otherwise viable topic.
        p=prompt(root,'article_writer'); ai.stage='draft'
        return ai.ask(p,bounded_data(ev,payload,p,s,Article),Article)
    p=prompt(root,'draft_blueprint'); blueprint=None; issues=[]
    for attempt in (1,2):
        ai.stage='draft_blueprint' if attempt==1 else 'draft_blueprint_retry'
        try:
            response=ai.ask(p,bounded_data(ev,{**payload,'validation_errors':issues,'attempt':attempt,**({'previous_blueprint':response.model_dump()} if attempt==2 and 'response' in locals() else {})},p,s,Blueprint),Blueprint,max_output=6000)
        except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable): raise
        except AIError:
            issues=['Blueprint response could not be obtained']; continue
        issues=blueprint_errors(response,contract)
        checkpoint(root,ai.run_id,t,ev,ai.stage,response,ai.report,issues)
        if not issues:
            blueprint=response; break
    if blueprint is None:
        ai.report.setdefault('drafting_fallbacks',[]).append({'topic_id':topic_key(t),'reason':issues,'expected_sections':contract['minimum_sections'],'actual_sections':len(response.section_plans) if 'response' in locals() else None})
        return fallback()
    article=blueprint.shell(); article.category=t.category
    section_plans=blueprint.section_plans; count=len(section_plans)
    intro_end=sum(len(words(x)) for text in (article.introduction,article.conclusion) for x in paragraphs(text))
    # Reserve a buffer, distributing the real narrative target across the
    # planned sections, not across code, headings or prompt text.
    target=max(contract['minimum_section_words']+40,ceil((contract['target_narrative_words']+100-intro_end)/count))
    minimum=max(contract['minimum_section_words'],ceil((contract['minimum_narrative_words']+100-intro_end)/count))
    target=max(target,minimum+30)
    accepted={}; index={e.id:e for e in ev}; notes={}
    def snapshot():
        b=article.model_copy(deep=True); b.sections=[accepted[i] for i in sorted(accepted)]
        return normalize_article(b,ev,canonicalize=False)[0]
    def complete(i):
        if i not in accepted: return False
        m=section_metrics(accepted[i].markdown,contract)
        return m['developed'] and m['words']>=minimum
    def request(ids,attempt):
        p=prompt(root,'draft_sections'); ai.stage='draft_sections_'+'_'.join(map(str,ids))+f'_a{attempt}'
        # Provide the full plan and earlier sections for continuity, but no
        # redundant serialized article/audit reports. Generate only requested slots.
        data={**payload,'article_title':article.title,'introduction':article.introduction,
              'section_plan':[{'index':i,**x.model_dump()} for i,x in enumerate(section_plans,1)],
              'targets':[{'index':i,'minimum_narrative_words':minimum,'target_narrative_words':target,
                          'minimum_developed_paragraphs':contract['minimum_developed_paragraphs'],
                          'minimum_paragraph_words':contract['minimum_paragraph_words'],
                          'previous_text':accepted[i].markdown if i in accepted else '',
                          'feedback':notes.get(i,[])} for i in ids],
              'other_sections':[{'index':i,'heading':x.heading,'markdown':x.markdown} for i,x in sorted(accepted.items()) if i not in ids],
              'attempt':attempt}
        try:
            response=ai.ask(p,bounded_data(ev,data,p,s,DraftBatch),DraftBatch,max_output=min(s.max_output_tokens,max(4500,len(ids)*target*5)))
        except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable): raise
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
            if any(c.source_id not in index or not grounded(c.excerpt,index[c.source_id]) or not c.claim.strip() for c in section.claims):
                reasons.append('One or more factual claims lack exact source evidence')
            if re.search(r'\[(?:TODO|PLACEHOLDER|INSERT|TBD)\]|\bLorem ipsum\b',section.markdown,re.I): reasons.append('Unresolved placeholder')
            from .technical_qa import technical_checks
            single=article.model_copy(deep=True); single.introduction=''; single.conclusion=''; single.sections=[section]; single.workflow_steps=[]; single.limitations=[]
            reasons.extend(technical_checks(single,ev,t.product)['errors'])
            if any(similarity(section.markdown,x.markdown)>.94 for j,x in accepted.items() if j!=i): reasons.append('Repeats another section')
            if reasons:
                notes[i]=reasons; continue
            if i in accepted and section_rank(section,contract,target)<=section_rank(accepted[i],contract,target):
                notes[i]=['No improvement to the existing section']; continue
            accepted[i]=section; kept.append(i)
            notes[i]=[] if complete(i) else [f"Actual prose {m['words']}, target minimum {minimum}; developed paragraphs {m['developed_paragraphs']}"]
            checkpoint(root,ai.run_id,t,ev,'draft_sections_current',snapshot(),ai.report)
        for i in ids:
            if seen[i]!=1: notes[i]=['Missing or duplicated requested section ID']
        ai.report.setdefault('draft_section_attempts',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'requested':ids,'accepted':kept,
                'measurements':{str(i):section_metrics(accepted[i].markdown,contract) for i in ids if i in accepted},'remaining':{str(i):notes.get(i,[]) for i in ids if not complete(i)}})
        checkpoint(root,ai.run_id,t,ev,ai.stage,response,ai.report)
    for start in range(1,count+1,2):
        request(list(range(start,min(count+1,start+2))),1)
    # Retry only unresolved slots. Keep completed sections and earlier progress.
    for i in range(1,count+1):
        if not complete(i): request([i],2)
    if not accepted:
        ai.report.setdefault('drafting_fallbacks',[]).append({'topic_id':topic_key(t),'reason':['No usable section batch']})
        return fallback()
    final=snapshot()
    ai.report.setdefault('section_plans',{})[topic_key(t)]=[{'index':i,**x.model_dump()} for i,x in enumerate(section_plans,1)]
    ai.report.setdefault('drafting_contracts',[]).append({'topic_id':topic_key(t),'strategy':'section_first','planned_sections':count,'written_sections':len(final.sections),'complete_sections':sum(complete(i) for i in accepted),'minimum_words_per_slot':minimum,'target_words_per_slot':target})
    ai.stage='draft_assembled'
    return final
