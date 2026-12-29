"""Repair incomplete reviewer records without rewriting or approving the article.

Never manufacture a verdict, anchor, or rationale. Negative reviewer judgments
remain substantive blockers. Recheck only requested records on the same article
and evidence, then run the unchanged final integrity gate over the merged audit.
"""
from collections import Counter
import json
import re
from typing import Literal
from .schemas import Strict, FactAssessment, BlockAssessment, DepthAssessment, AnswerAssessment, IntegrityIssue, IntegrityReview, EditorialAnchor
from .evidence_ids import normalized
from .intelligence import words, topic_key
from .storage import digest
from .precision_repair import article_anchors, resolve_article_anchor
from .review_reference import bind_reference, traceable


class CoveragePatch(Strict):
    fact_checks: list[FactAssessment]
    block_checks: list[BlockAssessment]
    depth_checks: list[DepthAssessment]
    answer_checks: list[AnswerAssessment]
    issues: list[IntegrityIssue]


ARGUMENTS = ('thesis', 'counterargument', 'conditional_judgment', 'original_contribution')


class ArgumentAssessment(Strict):
    argument_id: Literal['thesis', 'counterargument', 'conditional_judgment', 'original_contribution']
    verdict: Literal['grounded', 'missing', 'insufficient']
    block_id: str
    anchor_id: str
    rationale: str
    correction: str


class ArgumentPatch(Strict):
    assessments: list[ArgumentAssessment]
    issues: list[IntegrityIssue]


def argument_targets(audit, manifest):
    """Find only untraceable/duplicated argument records, not missing prose.

    Whether the argument really exists is decided in a separate semantic review.
    No inferred or automatically selected positive anchor is permitted.
    """
    blocks = {b['block_id']: b['text'] for b in manifest['blocks']}
    assessed = {b.block_id: b for b in audit.block_checks}
    invalid = set(); seen = set()
    for key in ARGUMENTS:
        row = getattr(audit, key); excerpt = normalized(row.excerpt)
        pair = (row.block_id, excerpt)
        if (row.block_id not in blocks or not (row.block_id in ('intro','conclusion') or row.block_id.startswith('section_'))
            or not 8 <= len(words(excerpt)) <= 45 or excerpt not in normalized(blocks.get(row.block_id,''))
            or len(words(row.rationale)) < 5 or pair in seen):
            invalid.add(key)
        if key == 'original_contribution' and (row.block_id not in assessed or assessed[row.block_id].source_use != 'original_synthesis'):
            invalid.add(key)
        seen.add(pair)
    return [key for key in ARGUMENTS if key in invalid]


def _argument_patch(audit, patch, batch, anchors, manifest):
    """Accept only unique requested grounded selections. Preserve negative judgments.

    A negative assessment is persisted as an IntegrityIssue, even if a model
    omitted its passage/correction. The unchanged gate still rejects it.
    """
    counts = Counter(x.argument_id for x in patch.assessments)
    if set(counts)-set(batch):
        return [], True
    catalog = {x['anchor_id']:x for x in anchors}
    actual_blocks = {b['block_id'] for b in manifest['blocks']}
    accepted=[]
    for row in patch.assessments:
        key=row.argument_id; selected=catalog.get(row.anchor_id)
        if row.verdict!='grounded':
            block_id=row.block_id if row.block_id in actual_blocks else getattr(audit,key).block_id
            # Never turn a negative assessment into a pass, even with a malformed anchor.
            excerpt=selected['excerpt'] if selected and selected['block_id']==block_id else ''
            audit.issues.append(IntegrityIssue(block_id=block_id,excerpt=excerpt,
                reason=f'{key}: {row.verdict}. {row.rationale}', correction=row.correction))
            continue
        if counts[key]!=1 or not selected or selected['block_id']!=row.block_id or len(words(row.rationale))<5:
            continue
        if key=='original_contribution' and not any(b.block_id==row.block_id and b.source_use=='original_synthesis' and b.verdict=='pass' for b in audit.block_checks):
            continue
        old=getattr(audit,key)
        proposal=EditorialAnchor(block_id=row.block_id,excerpt=selected['excerpt'],rationale=row.rationale)
        setattr(audit,key,proposal)
        # Preserve previously valid anchors. Only accept a real improvement.
        if key in argument_targets(audit,manifest) or any(
            other!=key and (getattr(audit,other).block_id,normalized(getattr(audit,other).excerpt))==
            (proposal.block_id,normalized(proposal.excerpt)) for other in ARGUMENTS):
            setattr(audit,key,old)
            continue
        accepted.append(key)
    if patch.issues:
        audit.issues.extend(patch.issues)
    return accepted, False


GROUPS = {'fact_checks': 'claim_id', 'block_checks': 'block_id',
          'depth_checks': 'block_id', 'answer_checks': 'question_index'}


def coverage_contract(manifest, brief, deep):
    blocks = [x['block_id'] for x in manifest['blocks']]
    return {'fact_checks': [x['claim_id'] for x in manifest['claims']],
            'block_checks': blocks,
            'depth_checks': [x for x in blocks if x in ('intro', 'conclusion') or x.startswith(('section_', 'workflow_'))] if deep else [],
            'answer_checks': list(range(len(brief.must_answer))) if deep else [],
            'argument_checks': list(ARGUMENTS)}


def _valid_record(group, row, blocks, contract):
    # Same thresholds as integrity_errors and depth.review_errors. This does
    # not check semantic truth, which must be assessed by the provider.
    if group in ('fact_checks', 'block_checks'):
        return len(words(row.rationale)) >= 5
    return traceable(row,blocks,set(contract['depth_checks']),adaptive=True)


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
    targets['argument_checks'] = argument_targets(audit, manifest)
    return targets


def audit_errors(audit, manifest, brief, deep):
    from .integrity import integrity_errors
    from .depth import review_errors
    return sorted(set(integrity_errors(audit, manifest) + (review_errors(audit, manifest, brief, adaptive=True) if deep else [])))


def coverage_only(errors):
    """Distinguish report defects from actual negative semantic judgments.

    In particular never re-review a negative verdict just to obtain a pass.
    Untraceable argument anchors require a fresh semantic assessment before
    deciding whether prose repair is necessary. Explicit negative judgments
    or substantive issues must never be retried merely to obtain approval.
    """
    exact = {'Integrity audit missing or duplicating claim IDs',
             'Integrity audit missing or duplicating reader-facing block IDs',
             'Depth review must cover every section and workflow step',
             'Depth review must verify every reader question',
             'Editorial argument anchors must be distinct',
             'Original contribution must be in a synthesis block'}
    prefixes = ('Missing claim assessment rationale:', 'Missing block assessment rationale:',
                'Depth review lacks a traceable substantive rationale:', 'Reader answer has no traceable evidence:',
                'Missing grounded editorial argument:')
    return bool(errors) and all(e in exact or e.startswith(prefixes) for e in errors)


def _restore(root, t, context):
    # Git checkout gives old files new mtimes; use numeric workflow run IDs.
    name='integrity_working_'+context[:20]+'.json'
    base=root/'reports'/'checkpoints'
    paths=sorted(base.glob('*/'+topic_key(t)+'/'+name),key=lambda x:tuple(int(v) for v in re.findall(r'\d+',x.parent.parent.name)),reverse=True)[:60]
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
    argument_prompt = prompt(root,'argument_coverage')
    # Include complete collected text, not only bounded passages, to prevent
    # reuse after an unseen portion of a source changes.
    context = digest(['integrity-coverage-v3.0.5', base_prompt, patch_prompt, argument_prompt, base_data, deep, [(e.id,e.url,digest(e.text)) for e in ev]])
    from .config import fresh_only
    audit, restored = (None,None) if fresh_only(s) else _restore(root, t, context)
    if audit is None:
        audit = ai.ask(base_prompt, base_data, IntegrityReview, max_output=10000)
        # The primary audit may already use catalog IDs. Never choose an ID
        # on the reviewer's behalf; unresolved values still fail the gate.
        anchors=base_data.get('article_anchors',[])
        for key in ARGUMENTS:
            setattr(audit,key,resolve_article_anchor(getattr(audit,key),anchors))
        block_text={b['block_id']:b['text'] for b in manifest['blocks']}
        allowed=set(coverage_contract(manifest,brief,deep)['depth_checks'])
        for group in ('depth_checks','answer_checks'):
            setattr(audit,group,[bind_reference(resolve_article_anchor(row,anchors),block_text,allowed) for row in getattr(audit,group)])
    else:
        ai.report.setdefault('integrity_recovery_resumed', []).append({'topic_id':topic_key(t),'path':restored,'article_digest':manifest['article_digest']})
    def persist():
        checkpoint(root, ai.run_id, t, ev, 'integrity_working_'+context[:20], {'context_digest':context,'audit':audit.model_dump()}, ai.report, audit_errors(audit,manifest,brief,deep))
    errors = audit_errors(audit,manifest,brief,deep)
    if not coverage_only(errors):
        persist()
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
    for group,key in [*list(GROUPS.items())[:2], ('argument_checks','argument_id'), *list(GROUPS.items())[2:]]:
        if group == 'argument_checks':
            attempts=Counter()
            while coverage_only(audit_errors(audit,manifest,brief,deep)):
                targets=argument_targets(audit,manifest)
                batch=[i for i in targets if attempts[i]<2][:2]
                if not batch: break
                for i in batch: attempts[i]+=1
                ai.stage=f'integrity_arguments_{stage}_{batch[0]}'
                blocks=[b for b in manifest['blocks'] if b['block_id'] in ('intro','conclusion') or b['block_id'].startswith('section_')]
                anchors=article_anchors(blocks,{b['block_id'] for b in blocks})
                # A source quote cannot serve as a manuscript argument anchor.
                # Provide the full candidate prose and an enumerated exact-passage catalog.
                payload={'topic':t.model_dump(),'article_digest':manifest['article_digest'],
                         'requested_arguments':batch,'article_anchors':anchors,'blocks':blocks,
                         'claims':manifest['claims'],'block_assessments':[b.model_dump() for b in audit.block_checks],
                         'other_arguments':{k:getattr(audit,k).model_dump() for k in ARGUMENTS if k not in batch},
                         'previous_records':{k:getattr(audit,k).model_dump() for k in batch}}
                patch=ai.ask(argument_prompt,bounded_data(ev,payload,argument_prompt,s,ArgumentPatch),ArgumentPatch,max_output=2500)
                accepted,unexpected=_argument_patch(audit,patch,batch,anchors,manifest)
                remaining=argument_targets(audit,manifest)
                ai.report.setdefault('integrity_coverage_repairs',[]).append({'topic_id':topic_key(t),'stage':ai.stage,
                    'article_digest':manifest['article_digest'],'group':group,'requested_ids':batch,'accepted_ids':accepted,
                    'unexpected_response':unexpected,'remaining_ids':remaining,'anchor_options':len(anchors)})
                checkpoint(root,ai.run_id,t,ev,ai.stage,patch,ai.report)
                persist()
                if unexpected or any(i in remaining for i in batch):
                    discard=getattr(ai,'discard_last_cached_response',None)
                    if discard: discard()
            continue
        attempts = Counter()
        while coverage_only(audit_errors(audit,manifest,brief,deep)):
            targets = coverage_targets(audit,manifest,brief,deep).get(group,[])
            available=[i for i in targets if attempts[i]<2]
            first=[i for i in available if attempts[i]==0]
            batch=first[:4] if first else available[:1]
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
                     'audit_requirements':{'claim_or_block_rationale_words':5,'depth_or_answer_rationale_words':5,'excerpt_words':[10,50]}}
            anchors=[]
            if group in ('depth_checks','answer_checks'):
                anchors=article_anchors(blocks,set(contract['depth_checks']))
                payload['article_anchors']=anchors
                payload['block_reference_ids']=['@block:'+b['block_id'] for b in blocks if b['block_id'] in contract['depth_checks']]
                payload['previous_records']=[row.model_dump() for row in getattr(audit,group) if getattr(row,key) in batch]
            p=patch_prompt
            if any(attempts[i]>1 for i in batch):
                payload['repair_feedback']='Previous response failed structural validation. Use a listed block reference ID, exactly one requested ID, and a specific rationale. Negative judgments remain blocking.'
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
                        row=bind_reference(resolve_article_anchor(row,anchors),block_text,set(contract['depth_checks']))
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
