"""Stage-aware bounded request construction. Full evidence stays in checkpoints.

Byte accounting intentionally remains conservative for quota admission. Compact
only redundant projections and optional context; never truncate a manuscript,
claim inventory, requested IDs, negative verdicts or access-conflict records.
"""
import json
from .ai import GUARD, estimate_tokens, PayloadTooLarge
from .response_json import wire_schema
from .source_context import build_evidence_context, extract_quotes
from .evidence_ids import normalized
from .research import citation_contract
from .schemas import Topic, ResearchBrief


def request_size(prompt, data, schema):
    text=GUARD+'\n'+prompt+'\nDATA_JSON:\n'+json.dumps(data,ensure_ascii=False,separators=(',',':'))
    return estimate_tokens(text+json.dumps(wire_schema(schema),ensure_ascii=False))


def compact_projection(other):
    data=dict(other)
    audit=data.get('content_audit')
    if isinstance(data.get('writing_contract'),dict) and isinstance(audit,dict) and isinstance(audit.get('depth'),dict):
        data['writing_contract']={k:v for k,v in data['writing_contract'].items() if k!='depth_measurement'}
    if isinstance(audit,dict):
        # Full measurements and warnings remain in the report. These are
        # duplicate aggregates of the depth table or exact original blocks.
        data['content_audit']={k:v for k,v in audit.items() if k not in ('section_narrative_words','narrative_words','policy_version','prompt_words')}
        # Full manuscript is already present. Replace only repeated advisory
        # prose copies with precise block references and short search locators.
        # Preserve every diagnostic, negative, metric, risk and claim record.
        if isinstance(data.get('article'),dict):
            style=audit.get('style_diagnostics',{})
            if style:
                data['content_audit']['style_diagnostics']={**style,'possible_repeated_ideas':[{**r,'passages':[q if len(q)<=180 else q[:180] for q in r.get('passages',[])],'passage_locator_policy':'Locate prefixes in full article blocks; assess complete passages.'} for r in style.get('possible_repeated_ideas',[])]}

    if 'other_sections' in data:
        # Slot drafting needs continuity, not another full copy of the draft.
        # All actual accepted sections remain local, with similarity checks.
        data['other_sections']=[{**row,'markdown':row.get('markdown','')[:420]} for row in data['other_sections']]
    # Do not prune risk, related, access, fact or argument records here.
    return data


def compact_sources(evidence,other,limit):
    from .evidence_release import restrictions
    quotes=extract_quotes(other)
    out=[]
    for e,ctx in zip(evidence,build_evidence_context(evidence,limit,other)):
        row={k:ctx[k] for k in ('id','url','title','publisher','official','published','updated','text','signal','signal_type','signal_details') if k in ctx}
        # Keep the explicit restriction set, and exact selected source spans.
        # Removing duplicative prefix/context strings never changes a quote.
        critical=ctx.get('critical_passages',[])
        row['critical_passages']=critical
        required=[x['passage'] for x in restrictions([e])]
        extras=[*ctx.get('additional_passages',[]),*required]
        full=normalized(e.text)
        for q in sorted(quotes.get(e.id,())):
            if q in full: extras.append(q)
        held=[normalized(row['text']),*[normalized(x['passage']) for x in critical]]
        unique=[]
        for passage in sorted(set(extras),key=lambda x:(-len(x),x)):
            p=normalized(passage)
            if p and not any(p in old for old in held):
                unique.append(passage); held.append(p)
        if unique: row['additional_passages']=unique
        if 'documented_cli_examples' in ctx: row['documented_cli_examples']=ctx['documented_cli_examples']
        if 'constraint_passages' in ctx: row['constraint_passages']=ctx['constraint_passages']
        if 'technical_passages' in ctx: row['technical_passages']=ctx['technical_passages']
        out.append(row)
    return out


def bounded_data(evidence,other,prompt_text,s,schema):
    cap=s.max_input_tokens
    base=dict(other)
    if 'topic' in base:
        base['citation_contract']=citation_contract(Topic.model_validate(base['topic']),evidence,s)
    if 'source_dossier' in base:
        dossier=base['source_dossier']
        base['source_dossier']={**dossier,'observed_signals':[{k:v for k,v in x.items() if k!='observed_at'} for x in dossier.get('observed_signals',[])]}
    smallest=None
    # Match the exact transport schema/encoding. Leave provider TPM and local
    # byte ceilings unchanged; shrinking the payload is not a quota bypass.
    lengths=(2500,1500,1000,500) if schema is ResearchBrief else (3500,2500,1500,1000,500)
    for length in lengths:
        data={**base,'evidence':build_evidence_context(evidence,length,base)}
        n=request_size(prompt_text,data,schema)
        smallest=n if smallest is None else min(smallest,n)
        if n+128<=cap: return data
    compact=compact_projection(base)
    for length in (1500,1000,500,250):
        data={**compact,'evidence':compact_sources(evidence,compact,length),'context_policy':'compact_quote_preserving'}
        n=request_size(prompt_text,data,schema); smallest=min(smallest,n)
        if n+128<=cap: return data
    raise PayloadTooLarge(f'Research payload too large for configured budget (minimum attempted {smallest} bytes; cap {cap} bytes)',smallest,cap)
