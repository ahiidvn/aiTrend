"""Resolve document identifiers, never invent or silently substitute evidence.

Registry source IDs are not document IDs (one feed can contain many articles).
Only normalize a registry alias when the original contiguous excerpt identifies
exactly one document in the supplied dossier. Canonical IDs are authoritative:
if a quote conflicts with a canonical ID, do not move it to a different source.
"""
import unicodedata


def normalized(text):
    return ' '.join(unicodedata.normalize('NFC', text).split())


def grounded(excerpt, evidence):
    quote = normalized(excerpt)
    return len(quote) >= 12 and len(quote.split()) <= 20 and quote in normalized(evidence.text)


def resolve_excerpt(identifier, excerpt, evidence):
    index = {e.id: e for e in evidence}
    if identifier in index:
        return index[identifier] if grounded(excerpt, index[identifier]) else None
    matches = [e for e in evidence if identifier == e.source_id and grounded(excerpt, e)]
    return matches[0] if len(matches) == 1 else None


def normalize_brief(brief, evidence):
    """One exact quote can support one source, not all IDs in a model list."""
    result = brief.model_copy(deep=True)
    changes = []
    for n, f in enumerate(result.findings):
        e = resolve_excerpt(f.excerpt_source_id, f.excerpt, evidence)
        if e is None:
            continue
        # No unknown / unverified supplemental IDs are counted as corroboration.
        # Retain a conflicting explicit document ID for validation/repair.
        if e.id not in f.evidence_ids and e.source_id not in f.evidence_ids:
            continue
        if f.excerpt_source_id != e.id or f.evidence_ids != [e.id]:
            changes.append({'finding_index': n, 'resolved_id': e.id,
                            'removed_unverified_ids': len(set(f.evidence_ids)-{e.id,e.source_id}),
                            'registry_alias_resolved': f.excerpt_source_id != e.id})
            f.excerpt_source_id = e.id
            f.evidence_ids = [e.id]
    return result, changes


def normalize_article(article, evidence, canonicalize=True):
    result = article.model_copy(deep=True)
    changes = []
    claims = [*result.introduction_claims, *[c for section in result.sections for c in section.claims], *result.conclusion_claims]
    for n, c in enumerate(claims):
        e = resolve_excerpt(c.source_id, c.excerpt, evidence)
        if e is not None and c.source_id != e.id:
            changes.append({'claim_index': n, 'resolved_id': e.id})
            c.source_id = e.id
    # Formatting only: preserve words, variables and factual meaning. The final
    # reviewer sees the exact canonical article that will be rendered.
    from .workflow_format import canonical_prompt
    for i,step in enumerate(result.workflow_steps,1):
        if not canonicalize:
            from .workflow_format import normalize_literal_urls
            step,fields=normalize_literal_urls(step,evidence)
            result.workflow_steps[i-1]=step
            changes.extend({"block_id":f"workflow_{i}","field":field,"normalization":"approved_literal_url_delimiters"} for field in fields)
        if canonicalize and step.kind=='ai_prompt': step.prompt=canonical_prompt(step.prompt)
    return result, changes
