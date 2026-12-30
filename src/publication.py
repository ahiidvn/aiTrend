"""Reader-facing quality checks; no commands are ever executed here.

These checks deliberately cover observable defects, not all factuality or
plagiarism. Semantic judgment remains in the existing final reviews.
"""
import re
import unicodedata
from markdown_it import MarkdownIt
from .intelligence import words

_MD=MarkdownIt('commonmark', {'html':False}).enable('table')


def fold(text):
    return ''.join(c for c in unicodedata.normalize('NFD', text.casefold().replace('đ','d')) if not unicodedata.combining(c))


def simulation_misuse(step):
    """Reject generated execution evidence used to authorize real actions.

    A labelled educational mock, or analysis of actual user-provided logs,
    is not the same as making up runtime observations for a go/no-go test.
    """
    if step.kind!='ai_prompt': return False
    p=fold(step.prompt); intent=fold(step.title+' '+step.validation+' '+step.handoff+' '+step.prompt)
    # Match an affirmative generation request, not merely a warning against it.
    p=re.sub(r'(?:khong|dung|do not|never)\s+(?:tao(?: ra)?|sinh|bia|mo phong|gia lap|generate|fabricate|simulate|mock)\b[^.!?;\n]{0,120}', '', p)
    synthetic=bool(re.search(r'\b(?:tao(?: ra)?|sinh|viet|bia|mo phong|gia lap|generate|fabricate|simulate|mock|invent)\b[^.!?;\n]{0,100}\b(?:logs?|nhat ky|terminal output|cli output|ket qua chay|test results?|dau ra terminal)\b',p))
    operational=bool(re.search(r'\b(?:tien hanh|thuc hien|chay|ap dung|trien khai|proceed|perform|run|deploy|authorize|approve)\b[^.!?;\n]{0,80}\b(?:cai dat|install|deployment|deploy|production|lenh|thay doi|command)\b',intent))
    operational=operational or bool(re.search(r'\b(?:xac nhan|kiem chung|verify|confirm)\b[^.!?;\n]{0,100}\b(?:khong co tep|khong thay doi|no files|no changes|ghi de|overwritten|runtime state|quyen truy cap)\b',intent))
    if not synthetic or not operational: return False
    # Only an explicit separation from real operation makes a mock safe.
    handoff=fold(step.handoff)
    if re.search(r'\b(?:chi de hoc|chi minh hoa|for teaching only|educational only|khong dung.*(?:cai dat|trien khai)|never use.*(?:install|deploy))\b',handoff) and not re.search(r'\b(?:tien hanh|proceed|approve)\b',handoff): return False
    return True


# Narrowly target literal, product-specific package/agent invocations. We do
# not pretend to prove arbitrary code examples or generic shell commands.
_RUNNER=re.compile(r'^(?:npx(?:\s+-y)?|uvx|bunx|pnpm\s+dlx|yarn\s+dlx|/plugin\s+(?:install|marketplace\s+add))\s+\S+', re.I)


def literal(text):
    text=unicodedata.normalize('NFC',text).replace('`','')
    return ' '.join(re.sub(r'\\\s*\n\s*',' ',text).split())


def command_lines(text):
    text=re.sub(r'\\[ \t]*\n[ \t]*',' ',text)
    for line in text.splitlines():
        cmd=literal(line.strip().removeprefix('$ ').removeprefix('> '))
        if not _RUNNER.match(cmd): continue
        # Keep literal command sequence. Ignore shell comments; do not split
        # quoted arguments or fabricate a command from a prose paragraph.
        cmd=re.split(r'\s+#\s',cmd,maxsplit=1)[0].strip()
        if cmd: yield cmd


def article_commands(article):
    """Yield location + literal CLI (not commands embedded in authored prompts)."""
    texts=[('intro',article.introduction),*((f'section_{i}',s.markdown) for i,s in enumerate(article.sections,1)),('conclusion',article.conclusion)]
    for block,text in texts:
        for token in _MD.parse(text):
            if token.type in ('fence','code_block'):
                if token.type=='code_block' or token.info.strip().casefold() in ('','bash','sh','shell','zsh','powershell','ps1','cmd','console','text'):
                    for cmd in command_lines(token.content): yield block,cmd
            elif token.type=='inline':
                for child in token.children or []:
                    if child.type=='code_inline':
                        for cmd in command_lines(child.content): yield block,cmd
    for i,s in enumerate(article.workflow_steps,1):
        if s.kind=='command':
            for cmd in command_lines(s.prompt): yield f'workflow_{i}',cmd


def command_evidence(article,evidence):
    """Exact normalized command text, not guessed flags or substitutions."""
    source_text=[(e.id,literal(e.text)) for e in evidence]
    rows=[]
    for block,cmd in dict.fromkeys(article_commands(article)):
        # Boundary prevents matching, for example, --dry-run to --dry-run-all
        # or version 2.2.3 to 2.2.30. A match is documentary support, not proof
        # of successful execution or exact shell/environment compatibility.
        pattern=re.compile(r'(?<![\w./-])'+re.escape(cmd)+r'(?![\w./=-])')
        ids=[sid for sid,text in source_text if pattern.search(text)]
        rows.append({'block_id':block,'command':cmd,'source_ids':ids})
    return rows


def citation_artifacts(text):
    # Code and inline code are ignored. Ordinary prose attribution is allowed.
    for token in _MD.parse(text):
        if token.type!='inline': continue
        value=''.join(c.content if c.type=='text' else ' ' for c in token.children or [])
        if re.match(r'^\s*(?:nguồn đối chiếu|nguồn tham khảo|tài liệu tham khảo|references|sources)\s*[:\[]',value,re.I): return True
        if re.fullmatch(r'\s*(?:nguồn tham khảo|tài liệu tham khảo|references)\s*',value,re.I): return True
    return False


def strip_citation_lines(text):
    # Only strip standalone generated numeric citation lines; never delete
    # substantive prose, source claims, code or a model-authored bibliography.
    pattern=re.compile(r"^\s*[*_]*(?:Nguồn đối chiếu|Nguồn tham khảo|References)\s*:\s*(?:\[\d+\](?:\(<[^>\n]+>\)|\([^()\n]+\))?\s*[,;]?\s*)+\.?[*_]*\s*$",re.I)
    protected=set()
    for token in _MD.parse(text):
        if token.type in ('fence','code_block') and token.map:
            protected.update(range(*token.map))
    return '\n'.join(line for i,line in enumerate(text.split('\n')) if i in protected or not pattern.fullmatch(line))


def publication_checks(article,evidence,*,strict_commands=True):
    errors=[]
    for i,step in enumerate(article.workflow_steps,1):
        if simulation_misuse(step):
            errors.append(f'workflow_{i}: Synthetic execution evidence cannot authorize real installation or changes')
    for block,text in [('intro',article.introduction),*((f'section_{i}',s.markdown) for i,s in enumerate(article.sections,1)),('conclusion',article.conclusion)]:
        if citation_artifacts(text): errors.append(f'{block}: References belong only in the generated footer')
    if any(citation_artifacts(s.heading) for s in article.sections): errors.append('References belong only in the generated footer')
    commands=command_evidence(article,evidence) if strict_commands else []
    for item in commands:
        if not item['source_ids']:
            errors.append(item['block_id']+': Product CLI command not found in collected documentation: '+item['command'][:180])
    return {'errors':list(dict.fromkeys(errors)), 'command_evidence':commands,
            'scope':'Documentary literal matching and observable workflow defects; no command execution or Internet-wide originality claim.'}


def style_diagnostics(article):
    """Advisory cues to the existing reviewer, not a style-by-numbers gate."""
    from .depth import paragraphs
    blocks=[(f'section_{i}',p) for i,s in enumerate(article.sections,1) for p in paragraphs(s.markdown)]
    stop=set('va la cua co mot cac nay do voi de trong duoc cho khi tren tu nhung ve thi ma khong tai hay theo vao nhu se cung hon bi cac viec'.split())
    def grams(p):
        seq=[w for w in words(fold(p)) if w not in stop and len(w)>1]
        return {tuple(seq[i:i+3]) for i in range(max(0,len(seq)-2))}
    repeated=[]
    sets=[grams(p) for _,p in blocks]
    for i,(block,p) in enumerate(blocks):
        if len(words(p))<35: continue
        for j,(other,q) in enumerate(blocks[:i]):
            if len(words(q))<35: continue
            overlap=len(sets[i]&sets[j])/max(1,min(len(sets[i]),len(sets[j])))
            if overlap>=.32:
                repeated.append({'blocks':[other,block],'containment':round(overlap,2),'note':'Check whether these passages repeat the same idea rather than develop it.'})
    absolutist=[]
    for block,p in blocks:
        if re.search(r'\b(?:tuyet doi|bat buoc|nghiem ngat|dam bao|chac chan|tot nhat|khong the bo qua)\b',fold(p)):
            absolutist.append(block)
    return {'possible_repeated_ideas':repeated[:12],'absolute_language_blocks':list(dict.fromkeys(absolutist)),
            'scope':'Advisory lexical cues only; reviewer must assess context, not penalize terms or impose a formula.'}


def scan_overlap(article,evidence):
    """Compare substantial prose with every document fetched this run.

    This is a bounded, same-language copy check, not a plagiarism database.
    Unselected matches do NOT become factual evidence or references.
    """
    from collections import defaultdict
    from .depth import paragraphs
    n=12; blocks=[]
    for key,text in [('intro',article.introduction),*((f'section_{i}',s.markdown) for i,s in enumerate(article.sections,1)),('conclusion',article.conclusion)]:
        for p in paragraphs(text): blocks.append((key,words(p)))
    locations=defaultdict(list)
    for j,(_,tokens) in enumerate(blocks):
        for i in range(max(0,len(tokens)-n+1)): locations[tuple(tokens[i:i+n])].append((j,i))
    covered=set(); matches=[]
    for e in evidence:
        hits=set(); tokens=words(e.text)
        for i in range(max(0,len(tokens)-n+1)):
            for j,k in locations.get(tuple(tokens[i:i+n]),()):
                hits.update((j,pos) for pos in range(k,k+n))
        if hits:
            covered.update(hits)
            matches.append({'source_id':e.id,'matched_words':len(hits),'block_ids':sorted({blocks[j][0] for j,_ in hits})})
    total=sum(len(tokens) for _,tokens in blocks); ratio=len(covered)/max(1,total)
    errors=['Material prose overlap against current scan corpus'] if len(covered)>=40 and ratio>=.20 else []
    return {'documents_compared':len(evidence),'narrative_tokens':total,'matched_words':len(covered),'matched_ratio':round(ratio,4),
            'matches':matches,'blocking_blocks':sorted({blocks[j][0] for j,_ in covered}) if errors else [],'errors':errors,
            'limitations':'Only documents collected this run; exact same-language overlap, not all paraphrases/translations or unseen websites.'}
