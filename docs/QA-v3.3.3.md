# QA verification — v3.3.3

## Execution results

- Full offline regression: **539 passed in 99.69s**, exit 0 (510 prior to v3.3.2, 20 inherited provider tests, 9 new editorial tests).
- Targeted new suite: **9 passed in 2.83s**.
- The inherited synthetic acceptance checker case now expects rejection of flag-only placeholder artifacts because the new checker requires actual structured manuscript, evidence and reader-file consistency. All other inherited test files are unchanged. The v3.3.2 full pipeline test still produces both artifacts with the real checker; the new long-source integration exercises the new map/reverse audit and rejects tampered HTML. No live Gemini API calls or actual deployment were made.

## Incident regression

Exact original `article(6).md` is preserved in `tests/fixtures/incidents/v332-excelsior-article.md`. The original evidence snapshot and manuscript JSON are unavailable; the test reconstructs article blocks from the Markdown and uses paraphrased technical passages as synthetic evidence. No claim that a complete production response was replayed. The tests show deterministic missing concepts (Lightning Stream, LMDB, Azure Blob Storage, dnsdist, dnstap, DNSSEC) fail even with optimistic scripted reviewer responses. They check the actual final workflow transition and 22 raw source IDs, and reject map omissions, duplicate records, ungrounded excerpts/terms, heading/code keyword stuffing, negative scope/contribution decisions, stale audit identity, incorrect or incomplete audit records, unknown citation IDs and unsupported local mappings. Supported citations render as numbered links; code is preserved. A closed one-step workflow or absence of workflow is allowed. Metadata does not advertise absent concepts and classifies this topic as engineering/programming.

## Integrated positive control

The long-source test uses a synthetic research-workspace document, existing test article and scripted semantic responses. The real pipeline, Gemini adapter, quota ledger, schema validators, knowledge map, reverse coverage, strict release, integrity, export and offline acceptance run. Only one model is available; three injected HTTP 503 interruptions are recovered at their respective stages. The ready result contains both Markdown and HTML. The checker accepts the untampered artifacts, rejects an altered HTML file. These results demonstrate control flow and deterministic checks, not real editorial quality or actual free-tier availability.

## Release criteria

- Offline code and integration: PASS.
- Runtime provider implementation: unchanged from v3.3.2.
- Real Gemini provider/rate/quota, real source-map semantics, editorial quality and performance: NOT VERIFIED.
- Human approval of a real new ready article: PENDING.
- Deployment: overlay only; no config, state, workflows or secrets included. See design document for scope limits and next-run evidence requirements.
