"""Locate the existing 20-token verbatim prose blocker, without relaxation.
Same tokenizer and coverage as v3.2.5, including cross-block matches. Fenced
and indented code excluded, authored AI prompts checked.
"""
from functools import lru_cache
from .intelligence import words
import re
WINDOW=20

@lru_cache(maxsize=24)
def _source_index(text):
    toks=words(text)
    return frozenset(tuple(toks[i:i+WINDOW]) for i in range(len(toks)-WINDOW+1))


def locate(article,evidence):
    from .editorial import _prose_without_code
    blocks=[('intro',_prose_without_code(article.introduction)),
            *((f'section_{i}',_prose_without_code(x.markdown)) for i,x in enumerate(article.sections,1)),
            ('conclusion',_prose_without_code(article.conclusion)),
            *((f'workflow_{i}',x.prompt) for i,x in enumerate(article.workflow_steps,1) if x.kind=='ai_prompt')]
    toks=[]; owners=[]
    for bid,text in blocks:
        for i,para in enumerate(re.split(r'\n\s*\n',text),1):
            part=words(para); toks.extend(part); owners.extend([(bid,f'{bid}:p{i}')]*len(part))
    grams=[tuple(toks[i:i+WINDOW]) for i in range(len(toks)-WINDOW+1)]
    locations=[]; matched=set()
    for e in evidence:
        index=_source_index(e.text)
        hits=[i for i,g in enumerate(grams) if g in index]
        spans=[]
        for i in hits:
            if spans and i<=spans[-1][1]-WINDOW+1: spans[-1][1]=max(spans[-1][1],i+WINDOW)
            else: spans.append([i,i+WINDOW])
        for start,end in spans:
            matched.update(range(start,end))
            block_ids=list(dict.fromkeys(x[0] for x in owners[start:end])); paragraph_ids=list(dict.fromkeys(x[1] for x in owners[start:end]))
            locations.append({'block_id':block_ids[0],'block_ids':block_ids,'paragraph_ids':paragraph_ids,
                              'source_id':e.id,'matched_passage':' '.join(toks[start:end]),
                              'start_token':start,'end_token':end,'matched_token_count':end-start})
    return {'threshold_tokens':WINDOW,'matched_token_count':len(matched),'locations':locations,
            'blocking_blocks':list(dict.fromkeys(b for loc in locations for b in loc['block_ids'])),
            'errors':['Long verbatim source overlap'] if locations else []}
