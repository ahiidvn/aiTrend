"""Separate creation, machine acceptance, human review and RSS observation.
Historical output remains a duplicate guard, not evidence of publication.
"""
from .storage import digest, stamp
from .intelligence import topic_key

INACTIVE={'qa_rejected','withdrawn'}


def active_history(rows):
    return [r for r in rows if r.get('review_state') not in INACTIVE]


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
