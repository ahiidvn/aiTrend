"""Evidence-bound release checks. No extra model call; no product execution.

The inventory is independent of writer-declared claims. It is intentionally a
conservative risk detector, not an exhaustive fact checker. Semantic decisions
remain necessary, including for claims not recognized by these patterns.
"""
from collections import Counter
import re
from .storage import digest
from .publication import fold
from .evidence_ids import normalized

# Keep access restrictions, measurement conditions and exact version names in
# the review context, even when they appear far below a page's introduction.
RESTRICTION = re.compile(r'\b(?:only available|available only|available exclusively|access is limited|access is restricted|exclusive(?:ly)? to|restricted to|limited to|invitation[- ]only|invite[- ]only|approved (?:partners|organizations|customers)|select (?:partners|customers|organizations)|not (?:yet )?(?:generally |publicly )?available|not supported|available in english to users in the us|available to users 18 and above|available in the u\.s\.|available in the us|available in select countries)\b', re.I)
SOURCE_RISK = re.compile(r'\b(?:benchmark|compared (?:with|to)|up to|on (?:our|the) .*?benchmark|output tokens?|input tokens?|pricing|per million|free tier|preview|early access|roll(?:ed|ing)? out|waitlist|availability|retention|data residency|personal data|personal account|permission|consent|disconnect|personalization|countries|territories|languages|age limits|first model|layers?|stems?)\b|\d+(?:[.,]\d+)?\s*[%×]|\b\d+(?:[.,]\d+)?\s*(?:x|times)\b', re.I)
# Not every mention of AI or cost is a fact. Target concrete measurable or
# capability/availability assertions, and actions that depend on those claims.
METRIC = re.compile(r'\d+(?:[.,]\d+)?\s*(?:%|×|x\b|lan\b|usd\b|dollar\b|ms\b|token\b)')
CAPABILITY = re.compile(r'\b(?:mo hinh dau tien|lan dau tien|da (?:ra mat|phat hanh|mo truy cap)|ngang bang|vuot troi|vuot qua|khong (?:lam giam|anh huong|can (?:upscale|cai dat|tra phi|key|api)|mat|luu|gui)|mien phi|chi phi thap hon|tiet kiem chi phi|giam dang ke do tre|co lap|tach lop|phan tach stem|phan doan bai hat|ho tro.*(?:chinh sua|tach track)|cho phep.*(?:chinh sua|tach|co lap|truy cap)|bao dam|dam bao|tuyet doi)\b')
ACCESS = re.compile(r'\b(?:thu nghiem|kiem chung|kiem thu|chay|su dung|(?<!ung )dung|tich hop|trien khai|truy cap|bat dau|ket noi|tao lich|them lich|cap nhat lich)\b')
QUALIFIED = re.compile(r'\b(?:chi (?:danh cho|co|khi|voi|trong|duoc|ap dung)|duoc phe duyet|duoc moi|neu (?:co quyen|duoc|da co|tai khoan|mo hinh)|chua (?:mo|co|xac minh|kha dung|pho bien)|khong (?:the|nen|duoc)|doi tac duoc (?:phe duyet|chap thuan)|gioi han quyen truy cap|duoc cap quyen|co quyen truy cap)\b')
NAMED = re.compile(r'(?<![\w])(?:[A-Z][A-Za-z0-9.-]*)(?:[ \t]+(?:[A-Z][A-Za-z0-9.-]*|\d+(?:\.\d+)*)){1,3}\b')


def passages(text):
    # Do not split decimal versions, or discard sentences after a source prefix.
    for part in re.split(r'\n\s*\n|(?<=[.!?])\s+(?=[A-ZÀ-Ỹ0-9])', text):
        part=' '.join(part.split())
        if part: yield part


def source_passages(e, limit=8):
    ranked=[]
    for i,p in enumerate(passages(e.text)):
        match=RESTRICTION.search(p) or SOURCE_RISK.search(p)
        if not match: continue
        if len(p)>1000:
            start=max(0,match.start()-300); end=min(len(p),match.end()+650)
            p=p[start:end].strip()
        rank=(bool(RESTRICTION.search(p)), bool(re.search(r'\d+(?:[.,]\d+)?\s*(?:%|×|x\b)',p)),len(SOURCE_RISK.findall(p)))
        ranked.append((rank,i,p))
    return [{'source_id':e.id,'passage_id':digest([e.id,p])[:16],'passage':p} for _,_,p in sorted(ranked,key=lambda x:(x[0],-x[1]),reverse=True)[:limit]]


def restrictions(evidence):
    out=[]
    for e in evidence:
        for p in passages(e.text):
            m=RESTRICTION.search(p)
            if not m: continue
            # Only explicit named subjects in the same sentence; never infer
            # a restriction for every product listed in a multi-product page.
            names=list(NAMED.finditer(p[:m.start()]))
            if not names:
                # Single proper-name feature in an explicit availability sentence.
                single=re.search(r'\b([A-Z][A-Za-z0-9-]{3,})\s+(?:is\s+|are\s+)?$',p[:m.start()])
                if single and single.group(1) not in {'This','That','Users','Feature','Access','Currently','Available'}:
                    out.append({'entity':single.group(1),'source_id':e.id,'passage':p[:1400]})
                continue
            selected=[names[-1]]
            for prior in reversed(names[:-1]):
                bridge=p[prior.end():selected[0].start()]
                if not re.fullmatch(r'\s*(?:,|and|or|,\s*and)\s*',bridge,re.I): break
                selected.insert(0,prior)
            for match in selected:
                entity=match.group().strip()
                if len(entity)>70 or entity.casefold() in {'google ai studio','ai studio','api key','api keys','github actions'}: continue
                out.append({'entity':entity,'source_id':e.id,'passage':p[:1400]})
    return out


def availability_issues(blocks,evidence):
    out=[]; seen=set()
    for r in restrictions(evidence):
        name=fold(r['entity'])
        short=name.split()[-1]
        aliases=[name]+([short] if len(short)>=5 and short not in {'model','models','studio','access','partner','partners','customers','preview','cloud','project','system'} and not short.isdigit() else [])
        def mentions(text):
            return any(re.search(r'(?<!\w)'+re.escape(n)+r'(?!\w)',text) for n in aliases)
        for key,text in blocks:
            # A nearby scope statement can qualify a recommendation; do not
            # demand repeating the restriction in every adjacent sentence.
            seq=list(passages(text))
            for i,p in enumerate(seq):
                v=fold(p)
                previous=fold(seq[i-1]) if i else ''
                explicit=mentions(v)
                contextual=mentions(previous) and bool(re.search(r'\b(?:cac mo hinh nay|nhung mo hinh nay|mo hinh nay|cong cu nay|chung)\b',v))
                if not (explicit or contextual) or not ACCESS.search(v): continue
                nearby=[v]
                for j in (i-1,i+1):
                    if 0<=j<len(seq) and mentions(fold(seq[j])): nearby.append(fold(seq[j]))
                source=fold(r['passage']); context=' '.join(nearby)
                us=bool(re.search(r'\b(?:the us|the u\.s\.|united states)\b',source))
                english=bool(re.search(r'\b(?:in english|english only|english to users)\b',source))
                if us or english:
                    # Account consent is not a substitute for a geography or
                    # language restriction. Require the matching condition.
                    us_ok=not us or bool(re.search(r'\b(?:hoa ky|my|us|u\.s\.|united states)\b',context))
                    lang_ok=not english or bool(re.search(r'\b(?:tieng anh|english)\b',context))
                    if us_ok and lang_ok and QUALIFIED.search(context): continue
                elif any(QUALIFIED.search(x) for x in nearby): continue
                ident=(key,p,r['entity'])
                if ident in seen: continue
                seen.add(ident)
                out.append({'block_id':key,'entity':r['entity'],'passage':p,'source_id':r['source_id'],'source_passage':r['passage'],'reason':'Restricted-access product recommended without an explicit access condition'})
    return out


def article_blocks(article):
    from .integrity import article_manifest
    from .editorial import _prose_without_code
    return [(b['block_id'],_prose_without_code(b['text'])) for b in article_manifest(article)['blocks']]


def inventory(article,evidence):
    blocks=article_blocks(article); rows=[]
    access=availability_issues(blocks,evidence)
    for key,text in blocks:
        for p in passages(text):
            v=fold(p)
            kinds=[]
            if METRIC.search(v): kinds.append('metric')
            if CAPABILITY.search(v): kinds.append('capability_or_cost')
            if any(x['block_id']==key and x['passage']==p for x in access): kinds.append('access')
            if not kinds: continue
            rid=key+':'+digest(p)[:12]
            if any(r['risk_id']==rid for r in rows): continue
            rows.append({'risk_id':rid,'block_id':key,'passage':p,'kinds':kinds,'context_hint':risk_context(p)})
    return rows


def risk_context(text):
    """Conservative context hints, not an automatic factual adjudicator.

    In particular, a suggestion followed by a guarantee remains mixed. The
    existing independent reviewer and exact evidence checks are still required.
    """
    v=fold(text).strip()
    if METRIC.search(v) or re.search(r'\d+\s*/\s*\d+',v): return 'metric'
    factual=re.search(r'\b(?:mo hinh dau tien|lan dau tien|da (?:ra mat|phat hanh)|ngang bang|vuot troi|co kha nang|cho phep|mien phi|tu dong|tiet kiem chi phi|khong (?:mat|gui|luu)|bao mat tuyet doi|chi kha dung|chi danh cho|quyen truy cap)\b',v)
    # Explicitly separate a verification instruction from asserted outcomes.
    # Do not exempt a recommendation merely because it contains "nen"/"neu".
    verification=re.match(r'^(?:hay|ban nen|can|nen)\s+(?:(?:chu dong|tu)\s+)?(?:dam bao|bao dam|kiem tra|kiem chung|kiem thu|doi chieu|do|thu nghiem)\b',v)
    causal=re.search(r'\b(?:vi|boi vi|do do|chung minh|cho thay)\b',v)
    test_object=re.search(r'\b(?:test suite|kiem thu|kiem tra|doi chieu|thu nghiem|kiem chung|chi so|ket qua)\b',v)
    if verification and test_object and not factual and not causal: return 'verification_advice'
    # "Ensure" after a claim/recommendation can imply a promised outcome.
    if re.search(r'\b(?:dam bao|bao dam|tuyet doi)\b',v): return 'ambiguous_guarantee'
    if factual or causal: return 'fact_or_mixed'
    if re.match(r'^(?:theo (?:goi y|goc nhin|quan diem)|hay|ban nen|nen|can nhac|de xuat|gia dinh|tranh|khong nen)\b',v): return 'editorial_advice'
    return 'needs_semantic_assessment'


def editorial_recommendation(text):
    return risk_context(text) in ('verification_advice','editorial_advice')

def errors(review,article,evidence):
    rows=inventory(article,evidence); byid={r['risk_id']:r for r in rows}; checks=getattr(review,'risk_checks',[])
    counts=Counter(x.risk_id for x in checks); out=[]; index={e.id:e for e in evidence}
    for rid,row in byid.items():
        if counts[rid]!=1: out.append('Risk evidence assessment missing or duplicate: '+rid)
    for x in checks:
        row=byid.get(x.risk_id)
        if row is None: out.append('Risk evidence assessment unknown ID: '+x.risk_id); continue
        if x.verdict in ('contradicted','insufficient'):
            out.append('Risk evidence requires revision: '+x.risk_id); continue
        if len(x.rationale.split())<5: out.append('Risk evidence rationale missing: '+x.risk_id)
        if x.verdict=='editorial':
            # Not a loophole for a numerical benchmark or access assertion.
            if 'metric' in row['kinds'] or 'access' in row['kinds'] or x.source_id or x.excerpt or re.search(r'\b(?:mo hinh dau tien|da (?:ra mat|phat hanh)|ngang bang|co kha nang|cho phep|vuot troi)\b',fold(row['passage'])) or not editorial_recommendation(row['passage']):
                out.append('Risk evidence misclassified as editorial: '+x.risk_id)
            continue
        e=index.get(x.source_id); q=normalized(x.excerpt)
        if not e or len(q)<20 or len(q)>1800 or q not in normalized(e.text):
            out.append('Risk evidence quote invalid: '+x.risk_id); continue
        if 'metric' in row['kinds']:
            # Compare numerical values, not inferred improvement factors.
            nums={m.group(0).split()[0].replace(',','.') for m in METRIC.finditer(fold(row['passage']))}
            numbers={n.replace(',','.') for n in re.findall(r'\d+(?:[.,]\d+)?',q)}
            nums={re.match(r'\d+(?:\.\d+)?',n).group() for n in nums}
            if not nums<=numbers: out.append('Risk metric absent from cited context: '+x.risk_id)
            else:
                from .claim_evidence import missing_quantities
                if missing_quantities(row['passage'],q): out.append('Risk metric unit missing from cited context: '+x.risk_id)
            # A real token count is not, by itself, a measured price or latency
            # result. Keep this narrow to the observed benchmark failure class.
            passage=fold(row['passage']); quote=fold(q)
            if re.search(r'\b(?:token dau ra|output tokens?)\b',passage):
                if not re.search(r'\b(?:output tokens?|token dau ra|generated tokens?)\b',quote):
                    out.append('Risk metric unit missing from cited context: '+x.risk_id)
                cost=re.search(r'\b(?:tiet kiem chi phi|giam chi phi|chi phi thap hon|chi phi .*?giam)\b',passage)
                latency=re.search(r'\b(?:giam .*?do tre|do tre thap hon|giam .*?thoi gian phan hoi)\b',passage)
                qualified=re.search(r'\b(?:co the|tuy thuoc|chua du|chua (?:chung minh|xac minh)|khong (?:dong nghia|bao dam|dam bao)|can (?:do|kiem chung))\b',passage)
                # A supporting quote must address the claimed outcome, not
                # merely the output-token reduction. Negative statements never
                # establish a positive measurement.
                negative=re.search(r'\b(?:does not|do not|cannot|not necessarily|not establish|no guarantee|khong|chua)\b',quote)
                if not qualified and ((cost and (negative or not re.search(r'\b(?:cost|price|pricing|chi phi)\b',quote))) or (latency and (negative or not re.search(r'\b(?:latency|response time|do tre)\b',quote)))):
                    out.append('Risk token benchmark extrapolated beyond cited outcome: '+x.risk_id)
    for x in availability_issues(article_blocks(article),evidence):
        out.append('Restricted access requires explicit condition: '+x['block_id'])
    return sorted(set(out))


def plan_issues(plan,brief,evidence):
    blocks=[('plan:'+k,getattr(plan,k)) for k in ('thesis','reader_decision','original_contribution','verification_method')]
    blocks.extend((f'finding:{i}',f.statement) for i,f in enumerate(brief.findings))
    # Findings about the existence of a restricted tool are not necessarily
    # instructions; only the concrete proposed path is an admission blocker.
    blocks.extend((k,getattr(brief,k)) for k in ('reader_outcome','practical_scenario','verification_plan'))
    return availability_issues(blocks,evidence)


def bind_passages(review,evidence):
    catalog={(e.id,'@passage:'+r['passage_id']):r['passage'] for e in evidence for r in source_passages(e)}
    for x in review.risk_checks:
        if x.verdict=='supported' and (x.source_id,x.excerpt) in catalog:
            x.excerpt=catalog[(x.source_id,x.excerpt)]
    return review
