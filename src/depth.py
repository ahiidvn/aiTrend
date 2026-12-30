"""Measure usable editorial depth, not SEO or truth. Count Vietnamese space tokens.

The production profile checks real prose and prompt structure independently of
LLM scores. Historical test fixtures may explicitly use legacy profile to test
unrelated pipeline invariants. All factual and originality gates remain active.
"""
import re
import unicodedata
from markdown_it import MarkdownIt
from .intelligence import words
from .workflow_format import split_prompt, VARIABLE

MD=MarkdownIt('commonmark',{'html':False}).enable('table')
TUTORIALS={'How-to Tutorial','Beginner Guide','Advanced Guide','Practical Workflow','Best Practices','Problem & Solution'}
PROMPTS={'AI Prompt Guide','Prompt Workflow'}
SHORT={'AI News Analysis','New Feature Analysis','Tips & Tricks'}
# Standardized prompt headings are an interface for copy/paste, not a literary template.
FIELDS={'context':24,'input':18,'task':35,'constraints':28,'output':25,'quality check':25}
FIELD_RE=re.compile(r'^\s*\[(CONTEXT|INPUT|TASK|CONSTRAINTS|OUTPUT|QUALITY CHECK)\]\s*$',re.I|re.M)


def enabled(s): return bool(s and getattr(s,'editorial_depth_profile','deep')=='deep')
def adaptive(s): return getattr(s,'prompt_format_policy','adaptive')=='adaptive'


def profile(t,s):
    c=t.content_type
    floor,sections,per,target=(1500,6,140,2000) if c in TUTORIALS|PROMPTS else (1000,5,110,1400) if c in SHORT else (1350,5,135,1800)
    floor=max(floor,s.min_article_words)
    contract={'minimum_narrative_words':floor,'target_narrative_words':max(target,floor+350),
            'minimum_sections':sections,'minimum_developed_sections':sections-1,
            'minimum_section_words':per,'minimum_paragraph_words':35,'minimum_developed_paragraphs':2,
            'target_words_per_section':max(220,(max(target,floor+350)-180)//sections),
            'minimum_ai_prompt_words':180,'target_ai_prompt_words':260,
            'prompt_fields':FIELDS.copy(),'minimum_ai_steps':4 if c=='Prompt Workflow' else 3 if c=='AI Prompt Guide' else 0,
            'workflow_required': c in PROMPTS|{'Practical Workflow'} or t.category=='prompts',
            'minimum_workflow_steps':4 if c in PROMPTS else 3,
            'minimum_workflow_context_words':50,'word_count_method':'Unicode word tokens; Vietnamese syllables, not linguistic word segmentation; paragraphs exclude headings, code, tables and lists'}
    if adaptive(s):
        # No prompt length, label, field word count or arbitrary stage count is a gate.
        contract.update(prompt_format_policy='adaptive',minimum_ai_prompt_words=0,target_ai_prompt_words=None,
                        prompt_fields={},minimum_ai_steps=1 if c in PROMPTS else 0,
                        workflow_required=c in PROMPTS|{'Practical Workflow','How-to Tutorial'} and (c in PROMPTS or t.category=='prompts'),
                        minimum_workflow_steps=1,minimum_workflow_context_words=0)
        from .config import fresh_only
        if fresh_only(s) and s.draft_generation_policy=='section_first':
            # Keep actual prose floor and per-section substance; permit a
            # compact coherent structure instead of forcing redundant headings.
            contract.update(preferred_sections=sections,maximum_sections=sections+2,minimum_sections=4,minimum_developed_sections=min(4,sections-1))
    return contract


def paragraphs(markdown):
    """Only paragraph prose, not headings, code, list items, or table cells."""
    out=[]; stack=[]
    for token in MD.parse(markdown):
        if token.nesting==1: stack.append(token.type)
        elif token.nesting==-1:
            if stack: stack.pop()
        elif token.type=='inline' and stack==['paragraph_open']:
            # Inline code is allowed as part of a real explanatory paragraph.
            out.append(''.join(c.content if c.type not in ('softbreak','hardbreak') else ' ' for c in token.children or []))
    return [v for v in out if v.strip()]


def section_metrics(text,contract):
    p=paragraphs(text); counts=[len(words(v)) for v in p]
    total=sum(counts); developed=sum(v>=contract['minimum_paragraph_words'] for v in counts)
    gap=max(0,contract['minimum_section_words']-total)+40*max(0,contract['minimum_developed_paragraphs']-developed)
    return {'words':total,'paragraph_words':counts,'developed_paragraphs':developed,'deficit':gap,'developed':gap==0}


def prompt_metrics(text,contract):
    if contract.get('prompt_format_policy')=='adaptive':
        # This is only a deterministic empty-content check. Actual utility is
        # checked by the reviewer and the Gemini trial, not a heading parser.
        count=len(words(text))
        return {'words':count,'field_words':{},'missing_fields':[],
                'has_input_variable':None,'deficit':0 if count else 1,'format':'adaptive'}
    fields,complete=split_prompt(text); counts={}
    for k in FIELDS: counts[k]=len(words(fields.get(k,[''])[0]))
    missing=[k for k,min_words in FIELDS.items() if len(fields.get(k,[]))!=1 or counts[k]<min_words]
    count=sum(len(words(v)) for vs in fields.values() for v in vs)
    gap=max(0,contract['minimum_ai_prompt_words']-count)+sum(max(0,FIELDS[k]-counts[k])+20*(len(fields.get(k,[]))!=1) for k in FIELDS)
    # A list of labels is not a prompt. A parameter with a semantic name must
    # exist in the input block (reusable even when a concrete example is given).
    has_variable=bool(VARIABLE.search(' '.join(fields.get('input',[]))))
    if not has_variable: gap+=25
    if not complete and not missing: gap+=25  # prefix / out-of-order labels remain invalid
    return {'words':count,'field_words':counts,'missing_fields':missing,'has_input_variable':has_variable,'deficit':gap}


def _repo_install(t,a,flexible=False):
    name=t.product+' '+t.event
    # Merely deploying a workflow does not necessarily mean installing its
    # repository. Explicit installation/self-host titles still need a command.
    intent=r'cài\s+đặt|cài\s+được|cách\s+cài|self[- ]host|install(?:ation|ing)?\b'
    if not flexible: intent+=r'|triển\s+khai'
    return ('github - ' in name.lower() or bool(re.search(r'\b[\w.-]+/[\w.-]+\b',t.product))) and bool(re.search(intent,a.title+' '+a.seo_title,re.I))


def _has_command(a):
    # Recognize common documented CLI forms (including package runners,
    # Windows and agent CLIs). This is a syntax hint, never source verification.
    # Semantic review still checks that the command is real and appropriate.
    command=re.compile(r'(?im)^\s*(?:(?:\$|PS(?:\s+[^>\n]+)?>|>)\s*)?(?:'
        r'(?:git|npx|npm|pnpm|yarn|bunx|bun|deno|pipx|pip3?|uv|uvx|conda|mamba|micromamba|docker|docker-compose|podman|kubectl|helm|curl|wget|brew|winget|choco|scoop|apt(?:-get)?|dnf|pacman|gh|claude|codex|gemini|opencode|aider|caveman|make|node|bash|sh|zsh|pwsh|powershell|python(?:3(?:\.\d+)?)?|py|Invoke-WebRequest|Invoke-Expression|irm|iwr|go|cargo|dotnet|sudo)\s+\S+|'
        r'\.\.?[/\\]\S+|/(?:plugin|skill|extensions?)\s+(?:install|add|enable|marketplace\s+add)\s+\S+)')
    if any(command.search(x.prompt) for x in a.workflow_steps if x.kind=='command'): return True
    for sec in a.sections:
        for token in MD.parse(sec.markdown):
            if token.type in ('fence','code_block') and command.search(token.content): return True
            if token.type=='inline' and any(c.type=='code_inline' and command.search(c.content) for c in token.children or []): return True
    return False


def measure(a,t,s):
    c=profile(t,s); sec=[{'index':i+1,'heading':x.heading,**section_metrics(x.markdown,c)} for i,x in enumerate(a.sections)]
    intro=sum(len(words(x)) for x in paragraphs(a.introduction)); conclusion=sum(len(words(x)) for x in paragraphs(a.conclusion)); prose=intro+conclusion+sum(x['words'] for x in sec)
    developed=sum(x['developed'] for x in sec); needed=max(c['minimum_developed_sections'],(len(sec)*2+2)//3)
    thin=[x['index'] for x in sec if not x['developed']]; errors=[]
    if prose<c['minimum_narrative_words']: errors.append('Deep editorial prose insufficient')
    if len(sec)<c['minimum_sections']: errors.append('Too few distinct editorial sections')
    if developed<needed: errors.append('Too many underdeveloped sections')
    # Every section must add an explanation; a minority may be shorter support sections.
    very_thin=[x['index'] for x in sec if x['words']<max(55,c['minimum_section_words']//2)]
    if very_thin: errors.append('Section reduced to a summary or outline')
    if adaptive(s):
        # Count only mandatory gaps. A permitted short supporting section is
        # not a failed gate and must not cause a subsequent valid edit to stall.
        missing_developed=max(0,needed-developed)
        weak_gaps=sorted(x['deficit'] for x in sec if not x['developed'])
        section_gap=(sum(weak_gaps) if missing_developed else 0)+60*missing_developed
        section_gap+=sum(max(0,max(55,c['minimum_section_words']//2)-x['words']) for x in sec)
    else:
        section_gap=sum(x['deficit'] for x in sec)+60*max(0,needed-developed)
    deficit=max(0,c['minimum_narrative_words']-prose)+120*max(0,c['minimum_sections']-len(sec))+section_gap
    step_metrics=[]
    if c['workflow_required'] and len(a.workflow_steps)<c['minimum_workflow_steps']:
        errors.append('Workflow missing concrete stages'); deficit+=120*(c['minimum_workflow_steps']-len(a.workflow_steps))
    ai_count=sum(x.kind=='ai_prompt' for x in a.workflow_steps)
    if ai_count<c['minimum_ai_steps']:
        errors.append('Missing genuine AI prompt stages'); deficit+=180*(c['minimum_ai_steps']-ai_count)
    for i,x in enumerate(a.workflow_steps,1):
        ctx={k:len(words(getattr(x,k))) for k in ('input','expected_output','validation','handoff')}
        mins={'input':12,'expected_output':14,'validation':16,'handoff':8}
        context_gap=sum(not getattr(x,k).strip() for k in mins) if adaptive(s) else sum(max(0,mins[k]-ctx[k]) for k in mins)
        p=prompt_metrics(x.prompt,c) if x.kind=='ai_prompt' else None
        if p and p['deficit']: errors.append('AI prompt lacks reusable specification and quality controls')
        if context_gap: errors.append('Workflow step lacks concrete input, output, validation or handoff')
        step_metrics.append({'index':i,'title':x.title,'kind':x.kind,'context_words':ctx,'context_deficit':context_gap,'prompt':p})
        deficit+=context_gap+(p['deficit'] if p else 0)
    if _repo_install(t,a,adaptive(s)) and not _has_command(a):
        errors.append('Repository installation title lacks a concrete executable command'); deficit+=160
    return {'contract':c,'narrative_words':prose,'introduction_words':intro,'conclusion_words':conclusion,'sections':sec,'developed_sections':developed,'required_developed_sections':needed,'thin_section_indices':thin,'very_thin_section_indices':very_thin,'workflow_steps':step_metrics,'deficit':deficit,'errors':sorted(set(errors))}


def review_errors(audit,manifest,brief,*,adaptive=False):
    """Require traceable judgments about each section, prompt and reader question.
    An excerpt proves location, not semantic truth; Gemini still assesses meaning.
    """
    from collections import Counter
    from .review_reference import traceable
    blocks={x['block_id']:x['text'] for x in manifest['blocks']}
    expected={k for k in blocks if k.startswith(('section_','workflow_')) or k in ('intro','conclusion')}
    errors=[]
    if Counter(x.block_id for x in audit.depth_checks)!=Counter(expected): errors.append('Depth review must cover every section and workflow step')
    for x in audit.depth_checks:
        if x.verdict!='pass' or x.missing: errors.append('Depth review found incomplete reasoning or utility: '+x.block_id)
        if not traceable(x,blocks,expected,adaptive=adaptive):
            errors.append('Depth review lacks a traceable substantive rationale: '+x.block_id)
    questions=brief.must_answer if brief else []
    if Counter(x.question_index for x in audit.answer_checks)!=Counter(range(len(questions))): errors.append('Depth review must verify every reader question')
    for x in audit.answer_checks:
        if x.verdict!='answered': errors.append('Reader question not substantively answered: '+str(x.question_index))
        if not traceable(x,blocks,expected,adaptive=adaptive):
            errors.append('Reader answer has no traceable evidence: '+str(x.question_index))
    return sorted(set(errors))
