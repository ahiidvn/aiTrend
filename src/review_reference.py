"""Trace semantic review records to the exact manuscript block, not a copied quote.

Fact/source excerpts and editorial argument anchors keep their original gates.
The full-block reference is used only for depth and reader-answer judgments,
where the provider has received the exact text and explicitly selected its ID.
A reference is location evidence, never a semantic verdict.
"""
from .evidence_ids import normalized
from .storage import digest
from .intelligence import words


def reference(block_id, text):
    return '@block:' + block_id + ':' + digest(text)


def bind_reference(row, blocks, allowed):
    """Bind an explicit model-selected block ID; never infer a missing verdict.

    The input token is distinct from the bound reference. Store the digest of
    the complete original block so edited text cannot reuse the reference.
    """
    bid = row.block_id
    if bid in allowed and bid in blocks and row.excerpt == '@block:' + bid:
        return row.model_copy(update={'excerpt': reference(bid, blocks[bid])})
    return row


def traceable(row, blocks, allowed, *, adaptive=False):
    bid = row.block_id
    if bid not in allowed or bid not in blocks:
        return False
    text = blocks[bid]
    # A concise specific rationale is sufficient for adaptive metadata, just
    # as for fact/block checks. Article prose and quality floors are unchanged.
    if len(words(row.rationale)) < (5 if adaptive else 12):
        return False
    if adaptive and row.excerpt == reference(bid, text):
        return bool(words(text))
    excerpt = normalized(row.excerpt)
    return 10 <= len(words(excerpt)) <= 50 and excerpt in normalized(text)
