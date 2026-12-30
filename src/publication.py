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


def command_evidence(article,evidence):
    from .technical_qa import technical_checks
    return technical_checks(article,evidence)['command_evidence']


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


def publication_checks(article,evidence,*,strict_commands=True,product=''):
    errors=[]
    for i,step in enumerate(article.workflow_steps,1):
        if simulation_misuse(step):
            errors.append(f'workflow_{i}: Synthetic execution evidence cannot authorize real installation or changes')
    for block,text in [('intro',article.introduction),*((f'section_{i}',s.markdown) for i,s in enumerate(article.sections,1)),('conclusion',article.conclusion)]:
        if citation_artifacts(text): errors.append(f'{block}: References belong only in the generated footer')
    if any(citation_artifacts(s.heading) for s in article.sections): errors.append('References belong only in the generated footer')
    technical={}
    if strict_commands:
        from .technical_qa import technical_checks
        technical=technical_checks(article,evidence,product)
        errors.extend(technical['errors'])
    return {**technical,'errors':list(dict.fromkeys(errors)), 'command_evidence':technical.get('command_evidence',[]),
            'scope':'Static technical QA and observable workflow defects; no product execution or Internet-wide originality claim.'}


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
            # A broader lexical signal surfaces paraphrased repetition for
            # semantic review without claiming it detects all paraphrases.
            wp=set(words(fold(p)))-stop; wq=set(words(fold(q)))-stop
            lexical=len(wp&wq)/max(1,min(len(wp),len(wq)))
            if overlap>=.32 or lexical>=.48:
                repeated.append({'blocks':[other,block],'containment':round(overlap,2),'lexical_containment':round(lexical,2),'passages':[q[:450],p[:450]],'note':'Check whether these passages repeat the same idea rather than develop it.'})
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


def redundant_addition(article,addition):
    from .depth import paragraphs
    from .intelligence import similarity
    old=[p for s in article.sections for p in paragraphs(s.markdown)]
    new=paragraphs(addition)
    # Only reject clear restatements; nuanced related arguments remain for QA.
    return bool(new and any(len(words(p))>=30 and any(similarity(p,q)>=.86 for q in old) for p in new))
