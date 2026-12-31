"""Separate creation, machine acceptance, human review and RSS observation.
Historical output remains a duplicate guard, not evidence of publication.
"""
from .storage import digest, stamp
from .intelligence import topic_key

INACTIVE={'qa_rejected','withdrawn'}


def active_history(rows):
    return [r for r in rows if r.get('review_state') not in INACTIVE or r.get('publication_state')=='rss_observed']


def sync_history(state,posts):
    from .published import normalized
    byslug={p.slug:p for p in posts}
    for row in state.data['history']:
        row.setdefault('review_state','legacy_generated')
        row.setdefault('publication_state','unconfirmed')
        p=byslug.get(row.get('slug'))
        if p and normalized(p.title)==normalized(row.get('title','')):
            row.update(publication_state='rss_observed',published_url=p.url,published_at=p.published)
        # A feed miss is not evidence of deletion or rejection.


def record_attempt(state,t,a,path,status,run):
    rows=state.data.setdefault('editorial_attempts',[])
    rows.append({'run_id':run,'topic_id':topic_key(t),'article_digest':digest(a.model_dump()),'path':path,'review_state':'machine_reviewed' if status=='ready' else 'machine_rejected','publication_state':'unconfirmed','at':stamp()})
    del rows[:-200]


def blogger_labels(category,tags):
    labels={'platforms':'AI và Prompt','prompts':'AI và Prompt','coding':'Ứng dụng và Lập trình','productivity':'Ứng dụng và Lập trình','emerging':'Góc nhìn của aHí','general':'Góc nhìn của aHí','blogger':'Website và Blogger','web':'Website và Blogger'}
    return list(dict.fromkeys([labels.get(category,'Góc nhìn của aHí'),*tags]))


def apply_human_review(state,decision):
    """Apply explicit human decision to one existing artifact digest, not publish."""
    if decision.get('verdict') not in ('approved','rejected','withdrawn') or not isinstance(decision.get('reason'),str) or not decision['reason'].strip():raise ValueError('Explicit editorial verdict and reason required')
    target=decision.get('article_digest')
    if not isinstance(target,str) or len(target)!=64:raise ValueError('Exact artifact digest required')
    attempts=[x for x in state.data.get('editorial_attempts',[]) if x.get('article_digest')==target and x.get('topic_id')==decision.get('topic_id') and x.get('review_state')=='machine_reviewed']
    paths={x.get('path') for x in attempts}
    matches=[x for x in state.data['history'] if x.get('path') in paths and x.get('topic_id')==decision.get('topic_id') and x.get('article_digest',target)==target]
    if len(matches)!=1:raise ValueError('Human decision must resolve one machine-reviewed artifact')
    row=matches[0];verdict=decision['verdict']
    row.update(review_state={'approved':'human_approved','rejected':'qa_rejected','withdrawn':'withdrawn'}[verdict],human_review={'verdict':verdict,'reason':decision['reason'],'article_digest':target,'at':stamp()})
    state.save()
    return row


def main():
    import argparse,json
    from pathlib import Path
    from .storage import State
    parser=argparse.ArgumentParser(description='Apply an explicit human verdict to an existing machine-reviewed artifact; never publish.')
    parser.add_argument('--root',type=Path,default=Path('.'))
    parser.add_argument('--decision-file',type=Path,required=True)
    parser.add_argument('--apply',action='store_true',help='Write the review decision to state. Without this flag validate only.')
    args=parser.parse_args()
    result=apply_human_review(State(args.root,write=args.apply),json.loads(args.decision_file.read_text(encoding='utf-8')))
    print(json.dumps({'applied':args.apply,'topic_id':result['topic_id'],'review_state':result['review_state'],'publication_state':result['publication_state']},ensure_ascii=False))

if __name__=='__main__':main()
