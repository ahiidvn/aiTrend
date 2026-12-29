"""Repair incomplete reviewer records without rewriting or approving the article.

Never manufacture a verdict, anchor, or rationale. Negative reviewer judgments
remain substantive blockers. Recheck only requested records on the same article
and evidence, then run the unchanged final integrity gate over the merged audit.
"""
from collections import Counter
import json
from .schemas import Strict, FactAssessment, BlockAssessment, DepthAssessment, AnswerAssessment, IntegrityIssue, IntegrityReview
from .evidence_ids import normalized
from .intelligence import words, topic_key
from .storage import digest
from .precision_repair import article_anchors, resolve_article_anchor


class CoveragePatch(Strict):
    fact_checks: list[FactAssessment]
    block_checks: list[BlockAssessment]
    depth_checks: list[DepthAssessment]
    answer_checks: list[AnswerAssessment]
    issues: list[IntegrityIssue]


GROUPS = {'fact_checks': 'claim_id', 'block_checks': 'block_id',
          'depth_checks': 'block_id', 'answer_checks': 'question_index'}


def coverage_contract(manifest, brief, deep):
    blocks = [x['block_id'] for x in manifest['blocks']]
    return {'fact_checks': [x['claim_id'] for x in manifest['claims']],
            'block_checks': blocks,
            'depth_checks': [x for x in blocks if x in ('intro', 'conclusion') or x.startswith(('section_', 'workflow_'))] if deep else [],
            'answer_checks': list(range(len(brief.must_answer))) if deep else []}


def _valid_record(group, row, blocks, contract):
    # Same thresholds as integrity_errors and depth.review_errors. This does
    # not check semantic truth, which must be assessed by the provider.
    if group in ('fact_checks', 'block_checks'):
        return len(words(row.rationale)) >= 5
    return (row.block_id in contract['depth_checks']
            and 10 <= len(words(row.excerpt)) <= 50
            and normalized(row.excerpt) in normalized(blocks.get(row.block_id, ''))
            and len(words(row.rationale)) >= 12)


def coverage_targets(audit, manifest, brief, deep=True):
    contract = coverage_contract(manifest, brief, deep)
    blocks = {x['block_id']: x['text'] for x in manifest['blocks']}
    targets = {}
    for group, key in GROUPS.items():
        if not deep and group in ('depth_checks', 'answer_checks'):
            continue
        rows = getattr(audit, group)
        counts = Counter(getattr(row, key) for row in rows)
        wanted = contract[group]
        # Unknown IDs require a fresh assessment of the entire affected group.
        unknown = set(counts) - set(wanted)
        invalid = {getattr(row, key) for row in rows if not _valid_record(group, row, blocks, contract)}
        targets[group] = [i for i in wanted if unknown or counts[i] != 1 or i in invalid]
    return targets


def audit_errors(audit, manifest, brief, deep):
    from .integrity import integrity_errors
    from .depth import review_errors
    return sorted(set(integrity_errors(audit, manifest) + (review_errors(audit, manifest, brief) if deep else [])))


def coverage_only(errors):
    """Distinguish report defects from actual negative semantic judgments.

    In particular never re-review a negative verdict just to obtain a pass.
    Missing anchors may reflect absent argument; leave them to content repair.
    """
    exact = {'Integrity audit missing or duplicating claim IDs',
             'Integrity audit missing or duplicating reader-facing block IDs',
             'Depth review must cover every section and workflow step',
             'Depth review must verify every reader question'}
    prefixes = ('Missing claim assessment rationale:', 'Missing block assessment rationale:',
                'Depth review lacks a traceable substantive rationale:', 'Reader answer has no traceable evidence:')
    return bool(errors) and all(e in exact or e.startswith(prefixes) for e in errors)


def _restore(root, t, context):
    paths = sorted((root/'reports'/'checkpoints').glob('*/'+topic_key(t)+'/integrity_working.json'), key=lambda x: x.stat().st_mtime, reverse=True)[:60]
    for path in paths:
        if path.stat().st_size > 2_000_000:
            continue
        try:
            saved = json.loads(path.read_text(encoding='utf-8'))
            if saved.get('status') != 'unreviewed_checkpoint' or saved['data']['context_digest'] != context:
                continue
            if not isinstance(saved['data']['audit'], dict):
                continue
            return IntegrityReview.model_validate(saved['data']['audit']), path.relative_to(root).as_posix()
        except (ValueError, KeyError, TypeError, OSError):
            continue
    return None, None


def review_with_recovery(root, s, t, a, ev, brief, plan, ai, prompt, bounded_data, checkpoint, stage, manifest, base_prompt, base_data, deep):
    """Complete audit reporting in small batches, not by editing the article.

    A snapshot is only reusable for the exact current audit context. Changed
    evidence, article, questions, plan or instructions invalidate it. Cached
    provider replies alone are never treated as a successful gate.
    """
    patch_prompt = prompt(root,'integrity_coverage')
    # Include complete collected text, not only bounded passages, to prevent
    # reuse after an unseen portion of a source changes.
    context = digest(['integrity-coverage-v3.0.1', base_prompt, patch_prompt, base_data, deep, [(e.id,e.url,digest(e.text)) for e in ev]])
    audit, restored = _restore(root, t, context)
    if audit is None:
        audit = ai.ask(base_prompt, base_data, IntegrityReview, max_output=10000)
    else:
        ai.report.setdefault('integrity_recovery_resumed', []).append({'topic_id':topic_key(t),'path':restored,'article_digest':manifest['article_digest']})
    def persist():
        checkpoint(root, ai.run_id, t, ev, 'integrity_working', {'context_digest':context,'audit':audit.model_dump()}, ai.report, audit_errors(audit,manifest,brief,deep))
    errors = audit_errors(audit,manifest,brief,deep)
    if not coverage_only(errors):
        return audit, errors, False
    contract = coverage_contract(manifest,brief,deep)
    # Foreign positive records are not assessments of this article. Only the
    # coverage-only branch can discard them; a negative verdict is never removed.
    for group,key in GROUPS.items():
        if not deep and group in ('depth_checks','answer_checks'): continue
        old=getattr(audit,group)
        foreign=[getattr(row,key) for row in old if getattr(row,key) not in contract[group]]
        if foreign:
            setattr(audit,group,[row for row in old if getattr(row,key) in contract[group]])
            ai.report.setdefault('integrity_foreign_ids',[]).append({'topic_id':topic_key(t),'group':group,'ids':foreign})
    persist()
    # No hard request budget; two attempts per small batch prevent an endless
    # malformed reviewer loop. An unfinished audit can be resumed next run.
    for group,key in GROUPS.items():
        attempts = Counter()
        while coverage_only(audit_errors(audit,manifest,brief,deep)):
            targets = coverage_targets(audit,manifest,brief,deep).get(group,[])
            batch = [i for i in targets if attempts[i]<2][:4]
            if not batch:
                break
            for i in batch:
                attempts[i] += 1
            ai.stage = f'integrity_coverage_{stage}_{group}_{batch[0]}'
            if group=='answer_checks':
                blocks=manifest['blocks']
            else:
                ids={c['block_id'] for c in manifest['claims'] if c['claim_id'] in batch} if group=='fact_checks' else set(batch)
                blocks=[b for b in manifest['blocks'] if b['block_id'] in ids]
            # Preserve the original evidence and all claim mappings, but avoid
            # repeating the full editorial plan and unrelated article sections.
            payload={'topic':t.model_dump(),'article_digest':manifest['article_digest'],
                     'requested_group':group,'requested_ids':batch,
                     'blocks':blocks,'claims':manifest['claims'],
                     'reader_questions':[{'question_index':i,'question':brief.must_answer[i]} for i in batch] if group=='answer_checks' else [],
                     'audit_requirements':{'claim_or_block_rationale_words':5,'depth_or_answer_rationale_words':12,'excerpt_words':[10,50]}}
            anchors=[]
            if group in ('depth_checks','answer_checks'):
                anchors=article_anchors(blocks,set(contract['depth_checks']))
                payload['article_anchors']=anchors
            p=patch_prompt
            data=bounded_data(ev,payload,p,s,CoveragePatch)
            patch=ai.ask(p,data,CoveragePatch,max_output=4500)
            other=any(getattr(patch,g) for g in GROUPS if g!=group)
            rows=getattr(patch,group)
            counts=Counter(getattr(row,key) for row in rows)
            allowed=set(batch)
            unexpected=bool(set(counts)-allowed) or other
            accepted=[]
            if not unexpected:
                # A legitimate negative verdict must survive even if the
                # model cannot supply a valid excerpt or long rationale.
                block_text={b['block_id']:b['text'] for b in manifest['blocks']}
                for row in rows:
                    if group in ('depth_checks','answer_checks'):
                        row=resolve_article_anchor(row,anchors)
                    i=getattr(row,key)
                    negative=(row.verdict!=('supported' if group=='fact_checks' else 'answered' if group=='answer_checks' else 'pass')
                              or (group=='block_checks' and row.source_use in ('derivative','uncertain'))
                              or (group=='depth_checks' and bool(row.missing)))
                    if negative or (counts[i]==1 and _valid_record(group,row,block_text,contract)):
                        accepted.append(row)
                if accepted:
                    accepted_ids={getattr(row,key) for row in accepted}
                    old=getattr(audit,group)
                    setattr(audit,group,[row for row in old if getattr(row,key) not in accepted_ids]+accepted)
                if patch.issues:
                    audit.issues.extend(patch.issues)
            remaining=coverage_targets(audit,manifest,brief,deep).get(group,[])
            ai.report.setdefault('integrity_coverage_repairs',[]).append({'topic_id':topic_key(t),'stage':ai.stage,'article_digest':manifest['article_digest'],
                'group':group,'requested_ids':batch,'accepted_ids':list(dict.fromkeys(getattr(row,key) for row in accepted)),
                'unexpected_response':unexpected,'remaining_ids':remaining,'anchor_options':len(anchors)})
            checkpoint(root,ai.run_id,t,ev,ai.stage,patch,ai.report)
            persist()
            if unexpected or any(i in remaining for i in batch):
                discard=getattr(ai,'discard_last_cached_response',None)
                if discard: discard()
    errors=audit_errors(audit,manifest,brief,deep)
    return audit,errors,coverage_only(errors)
