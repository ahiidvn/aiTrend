"""Regression of concise reviewer rationales and full-block references."""
import pytest
from src.review_reference import reference, bind_reference, traceable
from src.schemas import DepthAssessment, AnswerAssessment
from src.integrity import article_manifest
from test_integrity_recovery_v301 import AuditAI, case, run, patch_reply
from test_depth_v27 import audit_reply, deep_article, analyzed_topic


def test_concise_realistic_rationale_not_a_prose_deficit():
    blocks={'section_2':'The SDK convenience property aggregates text across the returned output items for display.'}
    row=DepthAssessment(block_id='section_2',verdict='pass',excerpt=blocks['section_2'],rationale='Explains the functional advantage of the proposed solution.',missing=[])
    assert traceable(row,blocks,set(blocks),adaptive=True)
    assert not traceable(row,blocks,set(blocks))


@pytest.mark.parametrize('bad',['unknown','other_block','changed','short','raw_quote'])
def test_invalid_reference_never_accepted(bad):
    blocks={'intro':'The introduction establishes the central problem and the decision the reader must make.', 'conclusion':'The conclusion gives the conditions for applying the proposed method.'}
    row=DepthAssessment(block_id='intro',verdict='pass',excerpt='@block:intro',rationale='Explains the concrete decision facing the reader.',missing=[])
    if bad=='unknown': row.excerpt='@block:missing'
    if bad=='other_block': row.excerpt='@block:conclusion'
    if bad=='short': row.rationale='OK'
    if bad=='raw_quote': row.excerpt='An invented passage that is absent from the actual text.'
    bound=bind_reference(row,blocks,set(blocks))
    if bad=='changed': blocks['intro']+=' Changed after review.'
    assert not traceable(bound,blocks,set(blocks),adaptive=True)


def block_reply(data):
    result=patch_reply(data)
    for group in ('depth_checks','answer_checks'):
        for row in result[group]:
            row['excerpt']='@block:'+row['block_id']
            row['rationale']='Explains the stated procedure and its limitations.'
    return result


def test_block_reference_recovery_keeps_article_unchanged(case):
    article=case[3]; digest=article_manifest(article)['article_digest']
    def original(data):
        d=audit_reply(data)
        for row in d['depth_checks']:
            row['rationale']='Explains the specific reasoning and practical application.'
        d['answer_checks'][1]['excerpt']='Paraphrased text that is not a manuscript quote.'
        return d
    ai=AuditAI('305-replay',base=original,patch=block_reply)
    result,errors=run(case,ai)
    assert not errors and result['passed'] and result['coverage']['remaining_count']==0
    assert article_manifest(article)['article_digest']==digest
    assert len(ai.calls)==2
    row=next(x for x in result['answer_checks'] if x['question_index']==1)
    blocks={b['block_id']:b['text'] for b in article_manifest(article)['blocks']}
    assert row['excerpt']==reference(row['block_id'],blocks[row['block_id']])


def test_negative_reader_answer_still_blocks(case):
    def original(data):
        d=audit_reply(data);d['answer_checks'][1]['excerpt']='Missing quote, must be independently reviewed.';return d
    def patch(data):
        d=block_reply(data);d['answer_checks'][0]['verdict']='partial';return d
    result,errors=run(case,AuditAI('305-negative',base=original,patch=patch))
    assert not result['passed'] and any('not substantively answered' in e for e in errors)


def test_primary_block_references_are_bound(case):
    def original(data):
        d=audit_reply(data)
        for row in d['depth_checks']+d['answer_checks']:
            row['excerpt']='@block:'+row['block_id'];row['rationale']='Explains the specific reasoning and practical application.'
        return d
    ai=AuditAI('305-primary',base=original);result,errors=run(case,ai)
    assert not errors and result['passed'] and len(ai.calls)==1
