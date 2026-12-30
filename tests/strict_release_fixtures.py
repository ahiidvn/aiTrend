"""Scripted test-provider decisions for the existing *synthetic* article fixtures.
Not a production reviewer, never used by application code. Unknown strong claims
are intentionally not given evidence by this fake.
"""
from src.strict_release import material_spans
from src.evidence_ids import normalized


def synthetic_release(data):
    rows=data['manuscript_units']; ev=data['evidence']; mode=data['mode']
    anchor=next((x for x in rows if x['block_id']=='intro'),rows[0])
    q=lambda row: ' '.join(row['text'].split()[:18])
    # Match the small, explicit known test claims to exact synthetic documents.
    pairs=[('Công cụ hỗ trợ tổ chức ghi chú theo dự án.','Users can organize notes in a project.','other'),
           ('Nguồn phân tích mô tả quy trình xuất thủ công.','Example AI research workspace supports a manual export workflow.','other'),
           ('Trong benchmark nội bộ nêu trên, Gemini Helium tiêu thụ ít hơn 40% token đầu ra so với baseline.','Gemini Helium consumed 40% fewer output tokens than the baseline on a specified internal benchmark.','other'),
           ('Dữ liệu benchmark nội bộ của dự án ghi nhận khả năng cắt giảm tới 42,9% chi phí trên các phiên Claude Code phức tạp, nhưng con số này sẽ thay đổi tùy theo đặc thù dự án của bạn.','In our own runs, November 2026, at list prices, Claude Code sessions were 42.9% cheaper on the specified coding tasks, with 32 of 32 tasks passed.','other')]
    def source(quote):
        for x in ev:
            text=' '.join([x.get('text',''),*[y['passage'] for y in x.get('critical_passages',[])],*x.get('additional_passages',[])])
            if normalized(quote) in normalized(text): return x['id']
        return ''
    units=[]
    if mode in ('combined','unit_batch'):
        for row in rows:
            claims=[]
            for excerpt,quote,kind in pairs:
                if excerpt in row['text'] and source(quote):
                    claims.append(dict(article_excerpt=excerpt,kind=kind,operation='none',verdict='supported',source_id=source(quote),source_excerpt=quote,reason='Scripted synthetic fixture matches the declared source statement.',correction=''))
            # Do not paper over a new capability in a regression fixture.
            if row['material_cue']:
                for excerpt in material_spans(row['text']):
                    if not any(normalized(c['article_excerpt']) in normalized(excerpt) for c in claims):
                        claims.append(dict(article_excerpt=excerpt,kind='capability',operation='none',verdict='uncertain',source_id='',source_excerpt='',reason='Unknown capability in this scripted synthetic fixture.',correction='Supply an explicit fixture and evidence.'))
            units.append(dict(unit_id=row['unit_id'],verdict='pass' if all(x['verdict']=='supported' for x in claims) else 'revise',classification='mixed' if claims else 'editorial',claims=claims,reason='Scripted synthetic assessment for pipeline contract testing only.',correction=''))
    gates=[]
    for k in data['mandatory_gates']:
        verdict='not_applicable' if k in ('privacy','feature_scope','practical_validation') else 'pass'
        if k=='practical_validation' and any(x['block_id'].startswith('workflow_') for x in rows): verdict='pass'
        gate_anchor=anchor; quote=''; sid=''
        if k=='feature_scope' and any(x['feature_cue'] for x in rows):
            gate_anchor=next(x for x in rows if x['feature_cue'])
            quote='The feature is currently in preview.'; sid=source(quote)
            verdict='pass' if sid else 'revise'
        gates.append(dict(gate_id=k,verdict=verdict,block_id=gate_anchor['block_id'],article_excerpt=q(gate_anchor),source_id=sid,source_excerpt=quote,reason='Scripted synthetic gate decision for workflow tests only.',correction=''))
    seo=None
    if gates or mode=='seo_only':
        seo=dict(product_name='Example AI',topic_kind='practical_guide',semantic_keywords=['ghi chú nghiên cứu'],long_tail_keywords=['cách tổ chức ghi chú nghiên cứu'],related_entities=['Example AI'],rationale='Synthetic example product metadata for workflow regression tests only.')
    return dict(units=units,gates=gates,seo=seo,features=[])
