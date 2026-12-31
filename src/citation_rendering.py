"""Convert trusted document markers to reader-facing citations; preserve code."""
import re
from markdown_it import MarkdownIt
from .evidence_ids import grounded
MD=MarkdownIt('commonmark',{'html':False}).enable('table')
MARKER=re.compile(r'(?<!\\)(?:\\)?\[([A-Za-z0-9_:@.-]{3,80})(?:\\)?\]')
INTERNAL=re.compile(r'^(?:[a-f0-9]{16}|@(?:s|r|g|e|a|block):[A-Za-z0-9_:-]+)$',re.I)
CODE_SPAN=re.compile(r'(?<!`)(`+)(?!`)(.*?)\1(?!`)',re.S)

def outside_code(text,convert):
    lines=text.splitlines(keepends=True); excluded=set()
    for token in MD.parse(text):
        if token.type in ('fence','code_block') and token.map:excluded.update(range(*token.map))
    def inline(value):
        out=[];pos=0
        for m in CODE_SPAN.finditer(value):
            out.extend((convert(value[pos:m.start()]),m.group()));pos=m.end()
        return ''.join(out)+convert(value[pos:])
    out=[];buf=[]
    for i,line in enumerate(lines):
        if i in excluded:
            if buf:out.append(inline(''.join(buf)));buf=[]
            out.append(line)
        else:buf.append(line)
    if buf:out.append(inline(''.join(buf)))
    return ''.join(out)

def marker_ids(text,known=()):
    found=[];known=set(known)
    def inspect(value):
        for m in MARKER.finditer(value):
            key=m.group(1)
            if key in known or INTERNAL.fullmatch(key):found.append(key)
        return value
    outside_code(text,inspect)
    return found

def block_sources(a,evidence,strict=None,risks=()):
    index={x.id:x for x in evidence};out={}
    def add(block,sid):
        if sid in index:out.setdefault(block,set()).add(sid)
    for key,claims in [('intro',a.introduction_claims),('conclusion',a.conclusion_claims),*[(f'section_{i}',s.claims) for i,s in enumerate(a.sections,1)]]:
        for c in claims:
            if c.source_id in index and grounded(c.excerpt,index[c.source_id]):add(key,c.source_id)
    if strict and strict.get('passed') is True:
        for batch in strict.get('batches',[]):
            for u in batch.get('units',[]):
                block=u['unit_id'].split(':',1)[0]
                for c in u.get('claims',[]):
                    if c.get('verdict')=='supported':add(block,c.get('source_id'))
            for g in batch.get('gates',[]):
                if g.get('verdict')=='pass':add(g.get('block_id'),g.get('source_id'))
    for r in risks:
        if r.get('verdict')=='supported':add(r['risk_id'].split(':',1)[0],r.get('source_id'))
    return out

def article_marker_errors(a,evidence,strict=None,risks=(),*,final=False):
    known={x.id for x in evidence};sources=block_sources(a,evidence,strict,risks);errors=[]
    narrative={'intro':a.introduction,**{f'section_{i}':x.markdown for i,x in enumerate(a.sections,1)},'conclusion':a.conclusion}
    for block,text in narrative.items():
        for sid in set(marker_ids(text,known)):
            if sid not in known:errors.append(f'Citation marker unknown source at {block}: {sid}')
            elif final and sid not in sources.get(block,set()):errors.append(f'Citation marker has no verified local evidence at {block}: {sid}')
    metadata=[a.title,a.seo_title,a.description,a.summary,a.slug,*a.tags,*[x.heading for x in a.sections]]
    for block,fields in [('metadata',metadata),('limitations',a.limitations),*[(f'workflow_{i}',[x.title,x.input,x.expected_output,x.validation,x.handoff]+([x.prompt] if x.kind=='action' else [])) for i,x in enumerate(a.workflow_steps,1)]]:
        if any(marker_ids(v,known) for v in fields):errors.append('Citation marker is not allowed in non-narrative field at '+block)
    return sorted(set(errors))

def render_markers(text,numbered,index,allowed):
    known=set(index)
    def convert(value):
        def replacement(m):
            sid=m.group(1)
            if sid not in known and not INTERNAL.fullmatch(sid):return m.group()
            if sid not in allowed or sid not in numbered:raise ValueError('Citation marker lacks a verified source mapping: '+sid)
            return f'[{numbered[sid]}](<{index[sid].url}>)'
        return MARKER.sub(replacement,value)
    return outside_code(text,convert)

def visible_marker_errors(body,html,known):
    from bs4 import BeautifulSoup
    errors=[]
    if marker_ids(body,known):errors.append('Internal citation marker remains in Markdown prose')
    soup=BeautifulSoup(html,'html.parser')
    for tag in soup.find_all(['code','pre']):tag.decompose()
    if marker_ids(soup.get_text(' ',strip=True),known):errors.append('Internal citation marker remains in HTML prose')
    return errors
