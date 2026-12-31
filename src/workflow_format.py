"""Lossless prompt format normalization and a structured repair response.

The original article schema stays backward compatible. Content is never invented
by the normalizer. A malformed/duplicate heading remains a real blocker.
"""
import re
from .schemas import Strict, WorkflowStep
from typing import Literal

LABELS=('context','input','task','constraints','output','quality check')
# Exact markers only; [INPUT: variable] is a parameter, never an explicit heading.
MARKER=re.compile(r'(?<!\S)\[(CONTEXT|INPUT|TASK|CONSTRAINTS|OUTPUT|QUALITY CHECK)\](?=\s|$)',re.I)
VARIABLE=re.compile(r'\[INPUT:\s*[^\]\n]{3,80}\]',re.I)


def split_prompt(text):
    """Accept inline/line-break serialization; retain missing/duplicate fields.

    No heuristic mapping of unrelated labels. An implicit input section is
    accepted only if the other five labels occur exactly once in canonical order
    and a named variable appears between CONTEXT and TASK. All text is retained.
    """
    markers=[(m.start(),m.end(),m.group(1).lower()) for m in MARKER.finditer(text)]
    names=[x[2] for x in markers]
    if names==[k for k in LABELS if k!='input']:
        context,task=markers[0],markers[1]
        m=VARIABLE.search(text,context[1],task[0])
        if m: markers.insert(1,(m.start(),m.start(),'input'))
    fields={}
    for i,(start,end,name) in enumerate(markers):
        stop=markers[i+1][0] if i+1<len(markers) else len(text)
        fields.setdefault(name,[]).append(text[end:stop].strip())
    prefix=text[:markers[0][0]].strip() if markers else text.strip()
    complete=not prefix and [m[2] for m in markers]==list(LABELS)
    return fields,complete


def canonical_prompt(text):
    fields,complete=split_prompt(text)
    if not complete: return text
    return '\n\n'.join(f'[{name.upper()}]\n{fields[name][0]}' for name in LABELS)


class PromptFields(Strict):
    context:str
    input_spec:str
    task:str
    constraints:str
    output_spec:str
    quality_check:str


class StructuredStep(Strict):
    """Provider supplies each field, Python owns the heading serialization."""
    kind:Literal['ai_prompt','command','action']
    title:str
    input:str
    instruction:str
    expected_output:str
    validation:str
    handoff:str
    prompt_fields:PromptFields

    def to_step(self):
        values=(self.prompt_fields.context,self.prompt_fields.input_spec,self.prompt_fields.task,
                self.prompt_fields.constraints,self.prompt_fields.output_spec,self.prompt_fields.quality_check)
        if self.kind=='ai_prompt':
            if self.instruction.strip(): raise ValueError('AI step must use only prompt_fields')
            if any(MARKER.search(v) for v in values): raise ValueError('Prompt field contains embedded heading')
            text='\n\n'.join(f'[{key.upper()}]\n{value.strip()}' for key,value in zip(LABELS,values))
        else:
            if any(v.strip() for v in values): raise ValueError('Action or command must not contain AI prompt fields')
            text=self.instruction.strip()
        return WorkflowStep(kind=self.kind,title=self.title,input=self.input,prompt=text,
                            expected_output=self.expected_output,validation=self.validation,handoff=self.handoff)


def normalize_literal_urls(step,evidence):
    """Only delimit previously approved, inert literal URLs in prose fields.

    Never change URL bytes, command/prompt text, links, markup or unsafe hosts.
    The existing format and technical validators still decide whether it passes.
    """
    from .editorial import workflow_format_reason, _code_urls_allowed
    fixed=step.model_copy(deep=True); changes=[]
    for field in ('input','expected_output','validation','handoff'):
        original=getattr(fixed,field)
        if workflow_format_reason(fixed,field,evidence)!='Workflow URL outside approved literal context': continue
        if re.search(r'\[[^\]]*\]\s*\(|<[^>]+>|```',original): continue
        def quote(part):
            def wrap(m):
                raw=m.group(0); url=raw.rstrip('.,;!?)')
                if not url or not _code_urls_allowed(url,evidence,allow_loopback=True): return raw
                # Avoid swallowing punctuation, parameters or escape sequences.
                if any(c in url for c in ('[',']','{','}','\\')) and '://[::1]' not in url: return raw
                return '`'+url+'`'+raw[len(url):]
            return re.sub(r'https?://[^\s\"\'<>`]+',wrap,part,flags=re.I)
        parts=re.split(r'(`[^`\n]+`)',original)
        value=''.join(part if i%2 else quote(part) for i,part in enumerate(parts))
        if value==original: continue
        trial=fixed.model_copy(update={field:value})
        if not workflow_format_reason(trial,field,evidence):
            fixed=trial; changes.append(field)
    return fixed,changes
