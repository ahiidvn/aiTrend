"""Exact evidence selection and conservative, typed quantity/action checks.

These checks disprove some positive mappings; they never prove entailment.
The independent holistic source-coverage judge still sees every selected pair,
full manuscript and evidence. All checks are rerun at export.
"""
from collections import Counter
from decimal import Decimal, InvalidOperation
import re
from .publication import fold
from .evidence_ids import normalized
from .storage import digest
from .precision_repair import windows
from .evidence_release import passages, source_passages

# Explicit quantities, not arbitrary digits in versions, dates, headings or
# illustrative list numbering. Exact numeric equivalence is not a license to
# infer a comparator, scope, direction, guarantee, or commercial price.
NUM=r'(?<![\w.])\d+(?:[.,]\d+)?'
Q=re.compile(r'(?P<value>'+NUM+r')\s*(?P<unit>percent(?:age)?|phan tram|%|milliseconds?|ms\b|seconds?|secs?\b|giay\b|minutes?|mins?\b|phut\b|(?:engineer|engineering|person|staff|man)[ -]hours?|gio\s+lam\s+viec\s+cua\s+ky\s+su|hours?|hrs?\b|gio\b|days?|ngay\b|usd\b|dollars?\b|×|x\b|times\b|lan\b|(?:million|trieu)\s+(?:input |output |dau vao |dau ra )?tokens?\b|tokens?\b)')
DOLLAR=re.compile(r'\$\s*(\d+(?:[.,]\d+)?)')
PRICE=re.compile(r'(?:\$\s*(?P<prefix>\d+(?:[.,]\d+)?)|(?P<suffix>'+NUM+r')\s*(?:usd|dollars?))')


def price_roles(text):
    # Pair each currency amount with the input/output role in its own clause.
    # Use the first role after the amount, never a role from the next price.
    v=fold(text); out=set()
    for m in PRICE.finditer(v):
        context=re.split(r'\$|\d+(?:[.,]\d+)?\s*(?:usd|dollars?)|[;!?\n]',v[m.end():m.end()+100],maxsplit=1)[0]
        # Decimal punctuation in later prices is not part of the role.
        role=re.search(r'\b(?:input|output) tokens?\b|\btoken\s+(?:dau vao|dau ra)\b',context)
        if role:
            n=Decimal((m['prefix'] or m['suffix']).replace(',','.'))
            out.add(('price_input' if 'input' in role[0] or 'dau vao' in role[0] else 'price_output',n))
    return out



def quantity_signatures(text):
    value=fold(text); out=set()
    def number(s):
        try: return Decimal(s.replace(',','.'))
        except InvalidOperation: return None
    for m in Q.finditer(value):
        n=number(m['value']); u=m['unit']
        if n is None: continue
        if u in ('%','phan tram') or u.startswith('percent'): kind='percent'
        elif u in ('x','×','lan','times'): kind='multiple'
        elif u in ('usd','dollar','dollars'): kind='usd'
        elif re.search(r'(?:engineer|engineering|person|staff|man)[ -]hour|gio\s+lam\s+viec\s+cua\s+ky\s+su',u): kind='labor_seconds'; n*=3600
        elif 'token' in u:
            kind='tokens'; n*=1000000 if 'million' in u or 'trieu' in u else 1
        else:
            kind='duration_seconds'
            if u in ('ms','millisecond','milliseconds'): n/=1000
            elif u.startswith(('min','phut')): n*=60
            elif u.startswith(('hour','hr','gio')): n*=3600
            elif u.startswith(('day','ngay')): n*=86400
        out.add((kind,n))
    # Unit denominators can be implicit in official price tables.
    for m in re.finditer(r'\b(?:per|each|every|moi)\s+(?:(?:1\s*)?(million|trieu)|1\s*(m|k)|(?:1\s*)?(thousand|nghin|ngan))\s+(?:input |output |dau vao |dau ra )?tokens?\b',value):
        out.add(('tokens',Decimal(1000000 if m[1] or m[2]=='m' else 1000)))
    for m in DOLLAR.finditer(value):
        n=number(m[1]);
        if n is not None: out.add(('usd',n))
    return out


def missing_quantities(claim,quote):
    # The article side can include both values and units. A standalone USD
    # symbol is recognized above. No numeric-only cross-unit substitution.
    return sorted(f'{kind}:{n.normalize()}' for kind,n in (quantity_signatures(claim)|price_roles(claim))-(quantity_signatures(quote)|price_roles(quote)))


def material_quantity_spans(text):
    for part in passages(text):
        v=fold(part)
        if not quantity_signatures(part): continue
        if re.search(r'\b(?:gia dinh|vi du minh hoa|hay|nen do|can do|du kien|muc tieu|neu )\b',v) and not re.search(r'\b(?:benchmark|duoc cong bo|gia niem yet|thu nghiem noi bo)\b',v): continue
        if re.search(r'\b(?:benchmark|thu nghiem noi bo|trong (?:mot )?(?:bai )?thu nghiem|duoc cong bo|theo tai lieu|gia niem yet|muc gia|token dau ra|token dau vao|phat hien|giam|tang|gap)\b',v): yield part


# Output actions have distinct semantics. An editing claim may be supported by
# editing documentation, but editing alone cannot establish export of SVG.
ACTION_PAIRS={
 'edit':(r'\b(?:chinh sua|sua anh|bien tap|thay doi (?:tep|file|cau hinh|noi dung|hinh anh|anh|du lieu|doi tuong))\b',r'\b(?:edit\w*|modify\w*|adjust\w*|chinh sua|thay doi)\b'),
 'split':(r'\b(?:tach lop|tach doi tuong|tach thanh phan|co lap)\b',r'\b(?:split\w*|separat\w*|isolat\w*|detach\w*|tach lop|co lap)\b'),
 'export':(r'\b(?:xuat (?:tep|file|svg|pdf|png|jpeg|json|csv)|xuat ra|tai xuong)\b',r'\b(?:export\w*|download\w*|save as|output\w*|xuat|tai xuong)\b'),
 'generate':(r'\b(?:tao (?:anh|video|tep|hinh anh|noi dung|ma nguon)|sinh (?:anh|ma|noi dung))\b',r'\b(?:generat\w*|creat\w*|produc\w*|render\w*|tao|sinh)\b'),
 'send':(r'\b(?:gui (?:email|thu|tin nhan)|gui tu dong)\b',r'\b(?:send\w*|deliver\w*|gui)\b'),
 'calendar':(r'\b(?:them|cap nhat|xoa|dat|huy|dong bo) (?:lich|su kien|cuoc hen)\b',r'\b(?:add\w*|updat\w*|delet\w*|book\w*|schedul\w*|cancel\w*|sync\w*|them|cap nhat|xoa|dat|huy|dong bo)\b')}
FORMATS=re.compile(r'\b(?:svg|pdf|png|jpeg|jpg|json|csv|xlsx|mp4|webp)\b')


def action_defects(claim,quote):
    cv,sv=fold(claim),fold(quote); out=[]
    for family,(article,source) in ACTION_PAIRS.items():
        if not re.search(article,cv): continue
        if not re.search(source,sv): out.append(family)
        if family=='export':
            missing=set(FORMATS.findall(cv))-set(FORMATS.findall(sv))
            out.extend('format:'+x for x in sorted(missing))
    return out


# Command effects are about human-invoked setup, not arbitrary product actions.
# A family match is only a necessary check; exact source anchoring and the
# independent semantic judges still verify the object, flags and conditions.
SETUP_ACTIONS={
    'clone': (r'\bgit\s+clone\s+\S+',r'\b(?:clone|clon|sao chep kho)\b'),
    'install': (r'\b(?:(?:pnpm|npm|yarn|bun)\s+(?:install|add\s+\S+)|pip3?\s+install\s+\S+)',r'\b(?:cai dat|tai (?:cac )?phu thuoc|install|dependencies)\b'),
    'build': (r'\b(?:pnpm|npm|yarn|bun)\s+(?:run\s+build|build)\b',r'\b(?:build|bien dich|compil\w*)\b'),
    'volume': (r'\bdocker\s+volume\s+create\s+\S+',r'\b(?:tao|khoi tao|create)\s+(?:mot\s+)?(?:volume|khong gian luu tru)\b'),
    'network': (r'\bdocker\s+network\s+create\s+\S+',r'\b(?:tao|khoi tao|create)\s+(?:mot\s+)?(?:network|mang)\b'),
    'directory': (r'\bmkdir\s+\S+',r'\b(?:tao|create)\s+(?:mot\s+)?(?:thu muc|directory)\b'),
    'launch': (r'\b(?:docker\s+(?:run|compose\s+up)|(?:pnpm|npm)\s+(?:(?:run\s+)?(?:start|dev)|dsh\s+web))\b',r'\b(?:khoi chay|khoi dong|chay (?:truc tiep )?(?:dich vu|ung dung|container)|launch|start|run)\b'),
}


def setup_families(text, *, source=False):
    v=fold(text)
    return {name for name,(command,description) in SETUP_ACTIONS.items() if re.search(command,v) or (not source and re.search(description,v))}


def documented_setup_action(quote):
    return bool(setup_families(quote,source=True))


def write_action_present(quote):
    v=fold(quote)
    if documented_setup_action(quote): return True
    return any(re.search(source,v) for _,source in ACTION_PAIRS.values()) or bool(re.search(r'\b(?:add\w*|writ\w*|updat\w*|delet\w*|cancel\w*|book\w*|schedul\w*|sync\w*|them|cap nhat|xoa|huy|gui|dong bo)\b',v))


def write_supports_claim(claim,quote,statement_class='factual_claim'):
    """Reject installation-only evidence for unrelated product write claims.

    Explicit explanations of a named command remain eligible even when the
    reviewer calls them factual rather than instructions. Never auto-approve
    arbitrary product writes from a command, an editorial label or a keyword.
    """
    cv,sv=fold(claim),fold(quote)
    source=setup_families(quote,source=True)
    if source:
        requested=setup_families(claim)
        literal=any(re.search(pattern,cv) for pattern,_ in SETUP_ACTIONS.values())
        human=bool(re.search(r'\b(?:lenh|command|quy trinh|buoc|ban can|ban co the|thuc hien|sau do|tai lieu|checkout)\b',cv))
        auto=bool(re.search(r'\b(?:tu dong|automatic\w*|autonom\w*|without user|khong can nguoi dung)\b',cv))
        unrelated=bool(re.search(r'\b(?:gui (?:email|thu|tin nhan)|send\s+(?:email|messages?)|(?:edit|modify|update|delete)\s+(?:user|customer|arbitrary|calendar)|(?:cap nhat|xoa|chinh sua|sua|ghi de|thay doi)\s+(?:du lieu|lich|ho so|tep bat ky)|export|xuat (?:tep|svg|pdf|png|json|csv))\b',cv))
        # Match documented command effects, not a generic label. Generic
        # launch verb can be present inside `pnpm run build`; its literal
        # 'run' is not a separate launch effect.
        if 'launch' in requested and 'launch' not in source and not re.search(r'\b(?:khoi chay|khoi dong|chay (?:truc tiep )?(?:dich vu|ung dung|container)|launch|start)\b',cv):
            requested.discard('launch')
        if requested and requested<=source and not auto and not unrelated and (literal or (human and statement_class=='documented_instruction')):
            return True
        # Strip the actual command spans before checking any unrelated product
        # actions. A source must establish that action outside setup syntax.
        remainder=sv
        for pattern,_ in SETUP_ACTIONS.values(): remainder=re.sub(pattern,' ',remainder)
        return not action_defects(claim,remainder) and any(re.search(article,cv) and re.search(src,remainder) for article,src in ACTION_PAIRS.values())
    return write_action_present(quote)


# Conservative necessary checks for strong guarantees, not a privacy policy
# inference engine. An unrelated safety notice is never evidence of no collection.
PRIVACY_GUARANTEES={
    'no_collection': (r'\b(?:khong (?:he |bao gio )?(?:thu thap|luu tru|gui|chia se|truyen) (?:bat ky |cac )?(?:du lieu|thong tin)|(?:does not|never|no) (?:collect\w*|store\w*|share\w*|transmit\w*) (?:any )?(?:data|personal|sensitive|user)|no data collection)\b',),
    'local_only': (r'\b(?:hoan toan cuc bo|chi (?:chay|xu ly|van hanh) (?:o |tren )?(?:may cuc bo|may nguoi dung|thiet bi)|(?:entirely|exclusively|only) local(?:ly)?|local[- ]only|all (?:processing|data) (?:stays|remains) (?:on[- ]device|local))\b',),
    'privacy_guarantee': (r'\b(?:khong (?:vi pham|xam pham) quyen rieng tu|bao mat tuyet doi|dam bao (?:tuyet doi )?quyen rieng tu|guarantee\w* privacy|(?:complete|absolute|total) privacy)\b',),
}


def strong_privacy_guarantees(text):
    v=fold(text); out=set()
    # An explicit uncertainty statement is not a guarantee, and cannot serve
    # as evidence of one. Narrow preceding-clause checks; full semantic review
    # still handles conditional or cross-document contradictions.
    uncertainty=r'\b(?:cannot (?:confirm|guarantee|promise|verify|establish)|not (?:confirmed|guaranteed|established|clear)|no (?:proof|evidence)|chua (?:xac nhan|kiem chung|ro)|khong (?:the |du can cu )?(?:khang dinh|xac nhan|dam bao|chung minh))\b'
    for name,patterns in PRIVACY_GUARANTEES.items():
        for pattern in patterns:
            for m in re.finditer(pattern,v):
                preceding=re.split(r'[.;!?\n]',v[max(0,m.start()-110):m.start()])[-1]
                if not re.search(uncertainty,preceding): out.add(name)
    return out


def privacy_guarantee_defects(assertion,quote):
    return sorted(strong_privacy_guarantees(assertion)-strong_privacy_guarantees(quote))


def command_effect_defects(claim,quote):
    """Detect explicit effect guarantees absent from a command's source.

    Setup command recognition is not evidence of persistence, artifact type,
    performance or full product behaviour. These are narrow necessary checks.
    """
    cv,sv=fold(claim),fold(quote); defects=[]
    if re.search(r'\b(?:khong bi mat (?:di )?khi (?:container|ung dung|dich vu) (?:khoi dong|khoi chay) lai|(?:no data loss|data (?:is |will be )?preserved|data persists) (?:across|on|after) (?:container )?restart)\b',cv):
        if not re.search(r'\b(?:persist\w*|preserv\w*|retain\w*|survive\w*|luu tru ben vung|khong bi mat)\b',sv): defects.append('persistence_across_restart')
    if re.search(r'\b(?:kho luu tru ma nguon tinh|static source (?:archive|repository))\b',cv) and not re.search(r'\b(?:static source (?:archive|repository)|kho luu tru ma nguon tinh)\b',sv):
        defects.append('static_source_artifact')
    return defects


def evidence_options(text,evidence,preferred=(),limit=12):
    """Rank exact windows, including opposing conditions, not generated text."""
    terms=lambda x:{w for w in re.findall(r'\w+',fold(x)) if len(w)>2}
    query=terms(text); nums=quantity_signatures(text); preferred=set(preferred)
    ranked=[]
    for e in evidence:
        full=normalized(e.text); seen=set()
        # Whole nearby windows preserve caveats and benchmarks. Restriction
        # records are carried separately by the calling retrieval function.
        spans=[*passages(e.text),*windows(e.text,45,24,3,65)]
        for q in spans:
            q=normalized(q)
            if q in seen or not 12<=len(q)<=1800 or q not in full: continue
            seen.add(q)
            score=(len(nums & quantity_signatures(q)),len(query & terms(q)),int(e.id in preferred))
            if score[0] or score[1] or score[2]: ranked.append((score,e.id,q))
    ranked.sort(key=lambda x:(x[0],x[1],x[2]),reverse=True)
    result=[]; per=Counter()
    for _,eid,q in ranked:
        if per[eid]>=4: continue
        result.append({'source_id':eid,'anchor_id':'@claim:'+digest([eid,q])[:20],'excerpt':q});per[eid]+=1
        if len(result)>=limit: break
    return result


def targeted_context(data,evidence,rows):
    """For unit/claim review only: keep actual relevant source spans + caveats.

    Full evidence is never changed. All known access/critical context and exact
    mapped excerpts stay visible; holistic gates use the complete dossier.
    """
    from .evidence_release import restrictions
    text='\n'.join(r['text'] for r in rows)
    known=data.get('mapped_claim_candidates',[]); findings=data.get('verified_research_findings',[])
    preferred=[x.get('source_id') for x in known]
    options=evidence_options(text,evidence,preferred,limit=max(12,len(evidence)*3))
    out=[]
    for e in evidence:
        full=normalized(e.text)
        selected=[x['excerpt'] for x in options if x['source_id']==e.id]
        selected += [x.get('excerpt','') for x in known if x.get('source_id')==e.id]
        # Known research findings relevant to the current unit, plus the source
        # constraints. Do not carry unrelated full research records per unit.
        selected += [x.get('excerpt','') for x in findings if x.get('excerpt_source_id')==e.id]
        critical=[x['passage'] for x in restrictions([e])]
        critical += [x['passage'] for x in source_passages(e,12)]
        selected += critical
        kept=[]
        for q in sorted(set(map(normalized,selected)),key=lambda q:(-len(q),q)):
            if q and q in full and not any(q in x for x in kept): kept.append(q)
        # Keep an actual contiguous introduction; never join fragments as a
        # single source quote (additional_passages stay separate).
        head=normalized(e.text[:700]); kept=[x for x in kept if x not in head]
        row={'id':e.id,'title':e.title,'url':e.url,'publisher':e.publisher,'official':e.official,'text':head,'additional_passages':kept}
        out.append(row)
    return out
