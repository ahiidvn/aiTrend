"""Exact anchors for the independent release auditor. No fuzzy repair.

IDs are scoped to a specific request, unit/block and source document. Resolution
only locates text; the independent reviewer must assess semantic entailment.
"""
from .storage import digest
from .evidence_ids import normalized
from .precision_repair import windows
from .evidence_release import passages


def prepare(data,evidence,rows,prompt,s,schema,size):
    # Preserve bounded_data as authoritative: never remove its evidence or
    # manuscript to make the optional anchor registry fit.
    data=dict(data); a={}; src={}; article_options=[]; source_options=[]
    for r in rows:
        candidates=[r['text'],*passages(r['text']),*windows(r['text'],34,24,3,55)]
        for text in dict.fromkeys(map(normalized,candidates)):
            if not 12<=len(text)<=1800 or text not in normalized(r['text']): continue
            aid='@a:'+digest([r['unit_id'],text])[:20]
            a[aid]=(r['unit_id'],r['block_id'],text)
            article_options.append({'anchor_id':aid,'unit_id':r['unit_id'],'block_id':r['block_id'],'text':text})
    index={e.id:normalized(e.text) for e in evidence}
    for e in data.get('evidence',[]):
        eid=e.get('id'); full=index.get(eid,'')
        known=[x.get('excerpt','') for x in data.get('mapped_claim_candidates',[]) if x.get('source_id')==eid]
        known += [x.get('excerpt','') for x in data.get('verified_research_findings',[]) if x.get('excerpt_source_id')==eid]
        fragments=[*known,e.get('text',''),*e.get('additional_passages',[]),*e.get('technical_passages',[]),*e.get('constraint_passages',[]),*[x['passage'] for x in e.get('critical_passages',[])]]
        # Short sentence-level anchors preserve qualifiers; contiguous windows
        # are useful for multi-line or run-on technical documentation.
        for frag in fragments:
            for text in dict.fromkeys(map(normalized,[*([frag] if len(frag)<=600 else []),*passages(frag),*windows(frag,45,35,3,65)])):
                if not 12<=len(text)<=1800 or text not in full: continue
                sid='@s:'+digest([eid,text])[:20]
                if sid in src: continue
                src[sid]=(eid,text); source_options.append({'anchor_id':sid,'source_id':eid,'text':text})
    # Budget-aware, deterministic optional indexing. Full original context is
    # retained; exact raw quotations remain an allowed, validated fallback.
    # Use round-robin order across documents/units to avoid one huge source
    # consuming the entire optional registry.
    def spread(options,key):
        groups={}
        for x in options: groups.setdefault(x[key],[]).append(x)
        for i in range(max(map(len,groups.values()),default=0)):
            for seq in groups.values():
                if i<len(seq): yield seq[i]
    for field,options,key in [('article_anchor_registry',article_options,'unit_id'),('source_anchor_registry',source_options,'source_id')]:
        candidates=list(spread(options,key)); selected=[]
        # Reserve about half of optional room for source anchors.
        available=max(0,s.max_input_tokens-128-size(prompt,data,schema))
        # Do not fill the whole context window merely to enumerate anchors.
        scoped=data.get('context_policy')=='unit_scoped_exact_passages'
        cap=min(3500 if scoped else 8000,available//2) if field.startswith('article') else min(6000 if scoped else 12000,available)
        import json
        used=0
        for x in candidates:
            n=len(json.dumps(x,ensure_ascii=False,separators=(',',':')).encode())+2
            if used+n+len(field)+10>cap: continue
            selected.append(x); used+=n
        if selected:
            candidate={**data,field:selected}
            if size(prompt,candidate,schema)+128<=s.max_input_tokens: data=candidate
    sent_a={x['anchor_id'] for x in data.get('article_anchor_registry',[])}
    sent_s={x['anchor_id'] for x in data.get('source_anchor_registry',[])}
    return data,({k:v for k,v in a.items() if k in sent_a},{k:v for k,v in src.items() if k in sent_s})


def sanitize_retry_record(record):
    # All resolved records contain literal excerpts. A remaining reference is
    # invalid/stale; do not teach the next response to echo it. Retain locator,
    # reason, verdict and correction for independent reassessment.
    if isinstance(record,dict): return {k:sanitize_retry_record(v) for k,v in record.items()}
    if isinstance(record,list): return [sanitize_retry_record(v) for v in record]
    if isinstance(record,str) and record.startswith(('@a:','@s:','@g:','@gs:','@e:','@subject:')): return ''
    return record


def resolve(response,anchors,*,diagnostics=False):
    a,src=anchors; result=response.model_copy(deep=True); failures=[]
    def fail(field,token,reason,locator):
        failures.append({'field':field,'anchor_id':token[:80],'reason':reason,'locator':locator})
    def bind(x,unit=None,block=None):
        x.article_excerpt=x.article_excerpt.strip(); x.source_excerpt=x.source_excerpt.strip(); x.source_id=x.source_id.strip()
        entry=a.get(x.article_excerpt)
        if entry and (unit is None or entry[0]==unit) and (block is None or entry[1]==block): x.article_excerpt=entry[2]
        elif x.article_excerpt.startswith(('@a:','@g:')): fail('article_excerpt',x.article_excerpt,'wrong_unit_or_block' if entry else 'not_in_request_registry',unit or block)
        entry=src.get(x.source_excerpt)
        if entry and not x.source_id and x.source_excerpt.startswith('@gs:') and len(entry)>2 and entry[2]==getattr(x,'gate_id',None):
            x.source_id=entry[0]
        if entry and entry[0]==x.source_id and (len(entry)==2 or entry[2]==getattr(x,'gate_id',None)): x.source_excerpt=entry[1]
        elif x.source_excerpt.startswith(('@s:','@gs:')): fail('source_excerpt',x.source_excerpt,('wrong_gate' if len(entry)>2 and entry[2]!=getattr(x,'gate_id',None) else 'source_id_mismatch') if entry else 'not_in_request_registry',unit or block)
    for u in getattr(result,'units',[]):
        u.unit_id=u.unit_id.strip()
        for c in u.claims: bind(c,unit=u.unit_id)
        for statement in getattr(u,'editorial_statements',[]):
            statement.article_excerpt=statement.article_excerpt.strip()
            entry=a.get(statement.article_excerpt)
            if entry and entry[0]==u.unit_id: statement.article_excerpt=entry[2]
            elif statement.article_excerpt.startswith('@a:'): fail('editorial_statement',statement.article_excerpt,'wrong_unit_or_block' if entry else 'not_in_request_registry',u.unit_id)
    for x in [*getattr(result,'gates',[]),*getattr(result,'features',[])]:
        x.block_id=x.block_id.strip()
        if hasattr(x,'gate_id'): x.gate_id=x.gate_id.strip()
        # A gate-specific anchor supplies the block when the redundant field
        # is omitted. A contradictory nonempty locator remains an error.
        entry=a.get(x.article_excerpt.strip())
        if hasattr(x,'gate_id') and not x.block_id and x.article_excerpt.strip().startswith('@g:') and entry:
            x.block_id=entry[1]
        bind(x,block=x.block_id)

    return (result,failures) if diagnostics else result


def prepare_gate_choices(data,anchors,blocks,ids,prompt,s,schema,size):
    """A small, deterministic set of real full-block excerpts per gate.

    The full manuscript remains in the request. Select a relevant ID or an
    exact raw quotation. Scope the chosen excerpt to its real block.
    """
    a,src=anchors; a=dict(a)
    from .evidence_release import passages
    choices=[]
    # Include a short contiguous candidate from each block. Prefer workflow
    # blocks for practical validation, not an unrelated intro by default.
    for b in blocks:
        full=normalized(b['text'])
        parts=b['text'].splitlines()
        parts_exact=[normalized(q) for q in passages(b['text']) if 12<=len(normalized(q))<=500 and normalized(q) in full]
        candidates=[next(iter(parts_exact),' '.join(full.split()[:35]))]
        if 'privacy' in ids:
            import re
            from .publication import fold
            candidates=[*([q for q in parts_exact if re.search(r'\b(?:privacy|data|safety|permission|local|du lieu|rieng tu|an toan|quyen|cuc bo)\b',fold(q))][:3]),*candidates]
        if b['block_id'].startswith('workflow_'):
            # Last fields include expected result, verification and handoff;
            # include actual observable criteria, not just the first title.
            candidates=[' '.join(parts[-3:]),*parts[-3:],*candidates]
        for text in dict.fromkeys(map(normalized,candidates)):
            if not 12<=len(text)<=1800 or text not in full: continue
            aid='@g:'+digest([b['block_id'],text])[:20]
            choices.append({'anchor_id':aid,'block_id':b['block_id'],'text':text})
    if 'practical_validation' in ids:
        choices.sort(key=lambda x:(not x['block_id'].startswith('workflow_'),x['block_id']))
    result=[]
    for x in choices:
        proposed={**data,'gate_anchor_registry':[*result,x]}
        if size(prompt,proposed,schema)+128<=s.max_input_tokens:
            result.append(x);a[x['anchor_id']]=(None,x['block_id'],x['text'])
    if result: data={**data,'gate_anchor_registry':result}
    return data,(a,src)


def prepare_gate_source_choices(data,anchors,feedback,evidence,prompt,s,schema,size):
    """Only exact current-dossier pairs, with fresh request-specific choices."""
    from .claim_evidence import evidence_options
    a,src=anchors; src=dict(src); selected=[]
    for row in feedback:
        if not any(x.startswith(('GATE_SOURCE_ANCHOR:','GATE_PRIVACY_ENTAILMENT:')) for x in row.get('issues',[])): continue
        old=row.get('previous_invalid_record') or {}
        query=' '.join([old.get('article_excerpt',''),old.get('reason',''),row['id'].replace('_',' ')])
        opts=evidence_options(query,evidence,[old.get('source_id','')],limit=8)
        for x in opts:
            aid='@gs:'+digest([row['id'],x['source_id'],x['excerpt']])[:20]
            item={'gate_id':row['id'],'anchor_id':aid,'source_id':x['source_id'],'text':x['excerpt']}
            proposed={**data,'gate_source_choices':[*selected,item]}
            if size(prompt,proposed,schema)+128>s.max_input_tokens: continue
            selected.append(item);src[aid]=(x['source_id'],x['excerpt'],row['id'])
    if selected: data={**data,'gate_source_choices':selected}
    return data,(a,src)
