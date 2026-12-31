"""Source context selection with contiguous, quote-preserving passages.

Never concatenate disjoint spans into a fabricated quote. Model receives the head
and additional passages separately; full evidence stays available to validators.
"""
import re
from .research import tokens, repository_key


def extract_quotes(value):
    result = {}
    def walk(x):
        if isinstance(x, dict):
            source = x.get('excerpt_source_id') or x.get('source_id')
            excerpt = x.get('excerpt')
            if isinstance(source, str) and isinstance(excerpt, str) and excerpt.strip():
                result.setdefault(source, set()).add(' '.join(excerpt.split()))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(value)
    return result


def evidence_context(e, limit, query, quotes, technical=False):
    data = e.ai(limit)
    # One namespace only in AI payload: `id` is the citation/document ID.
    data.pop('source_id', None)
    from .evidence_release import source_passages
    data['critical_passages']=source_passages(e, 6 if limit>=1500 else 3)
    original = ' '.join(e.text.split())
    prefix = ' '.join(data['text'].split())
    head_end = len(prefix)
    if technical:
        # Keep raw code whitespace from the collected evidence, separately from
        # normalized quote passages. Do not synthesize commands or config.
        blocks=e.text.split('\n\n'); ranked_tech=[]
        for i,block in enumerate(blocks):
            hit=re.search(r'(?im)^\s*(?:\$\s*)?(?:/plugin\s+(?:install|marketplace\s+add)|npx\s+|pipx\s+|winget\s+|uvx\s+|bunx\s+|git\s+clone|(?:python\d*\s+-m\s+)?pip\s+install|uv\s+|conda\s+|docker\s+|npm\s+|pnpm\s+|python\d*\s+|bash\s+|sh\s+|\./\S+|[a-zA-Z_][\w.-]*\s*=\s*[^=])',block)
            heading=re.search(r'(?i)install|setup|configur|requirements|quick start|deploy|cài đặt|cấu hình',block[:160])
            if (hit or heading) and 8<=len(block)<=1600:
                ranked_tech.append((int(bool(hit))*3+int(bool(heading))+len(tokens(block)&query),i))
        data['technical_passages']=[blocks[i] for _,i in sorted(sorted(ranked_tech,key=lambda x:(-x[0],x[1]))[:5],key=lambda x:x[1])]
        from .technical_qa import product_names, source_commands, constraint_passages
        # Preserve actual complete source examples (including native CLI names)
        # and the restrictions that may be far from the source prefix.
        data['documented_cli_examples']=[line for _,line,_ in source_commands([e],product_names([e]))[:10]]
        data['constraint_passages']=[x['passage'] for x in constraint_passages([e],4)]
    if head_end >= len(original):
        return data
    spans = []
    def window(start, end):
        # Keep the requested quote intact while extending to word boundaries.
        start = max(0, start)
        end = min(len(original), end)
        while start > 0 and original[start-1] != ' ':
            start -= 1
        while end < len(original) and original[end] != ' ':
            end += 1
        return start, end
    for quote in sorted(quotes):
        if quote in prefix:
            continue
        start = original.find(quote)
        if start >= 0:
            spans.append(window(start-160, start+len(quote)+160))
    # Cover relevant material beyond the first N characters. Pick up to two
    # contiguous excerpts, based on lexical relevance rather than AI inference.
    if query and limit >= 1000:
        width = min(850, limit//3)
        ranked = []
        for start in range(head_end, len(original), width):
            a, b = window(start, start+width)
            if any(a < y and b > x for x, y in spans):
                continue
            text = original[a:b]
            score = len(tokens(text) & query)
            if score:
                ranked.append((score, a, b))
        for _, a, b in sorted(ranked, key=lambda x: (-x[0], x[1]))[:2]:
            spans.append((a,b))
    merged = []
    for a,b in sorted(spans):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a,b))
    if merged:
        data['additional_passages'] = [original[a:b].strip() for a,b in merged]
    return data


def build_evidence_context(evidence, limit, other):
    topic = other.get('topic') or {}
    brief = other.get('research_brief') or {}
    query = tokens(' '.join(str(x) for x in (topic.get('title',''), topic.get('product',''),
                   topic.get('feature',''), topic.get('angle',''), brief.get('reader_problem',''),
                   brief.get('distinct_angle',''), brief.get('seo_primary_keyword',''))))
    quotes = extract_quotes(other)
    technical=topic.get('content_type') in ('How-to Tutorial','Beginner Guide','Advanced Guide','Practical Workflow','Problem & Solution','Best Practices')
    # A compact primary is cheap enough to preserve verbatim even in the
    # compact transport path. Long sources get a separate complete sweep.
    primary_id=(topic.get('evidence_ids') or [None])[0]
    return [evidence_context(e, max(limit,len(e.text)) if other.get('preserve_compact_primary') and e.id==primary_id and len(' '.join(e.text.split()))<2200 else limit, query, quotes.get(e.id, set()),technical=(technical or bool(repository_key(e))) and limit>=1000) for e in evidence]
