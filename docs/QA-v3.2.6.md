# QA & DEV handover — AI Trend & Blog Intelligence v3.2.6

## Ket qua kiem thu / Test result

- `python -m compileall -q src`: PASS.
- Final full suite `python -m pytest -q`: **404 passed in 119.78s**, exit code 0.
- 383 previous tests retained; 21 new regression cases (including parameterized cases). No existing assertions weakened. Test-provider fixtures adapted to the disjoint response schemas.
- Full log: `docs/v326-final-full-tests.log`.

## Incident replay

Run `52763353913-1` (v3.2.5), supplied execution JSON, log and state. `tests/fixtures/incidents/v325-run-52763353913-1.json` retains the actual incident failure shapes and selected diagnostics. The six original rejected manuscripts and full source snapshots are unavailable; the tests use synthetic manuscripts/evidence and mock providers to replay failure modes, not re-approve the six articles.

| Regression | Expected behavior |
|---|---|
| DeepSeek 3/16 unit decisions | Missing IDs recovered independently; no rewrite merely for missing records |
| Claim/gate noncontiguous or wrong anchor | Repair only affected record; exact source binding required |
| Caveman 14/19 unit decisions and duplicate SEO | Separate schemas, complete unit coverage, exactly one SEO profile |
| Duplicate/foreign/invalid-anchor negative judgments | Negative retained or unresolved conflict blocks approval |
| Foreign positive decision | Quarantined; never fills missing coverage |
| Feature inventory incomplete | Block even if no feature name was deterministically detected |
| Google/n8n risk phrases | Distinguish advice from unsupported guarantee; factual checks remain |
| Caveman multiple content findings | Group and scope edits by block; re-review entire revised article |
| Activepieces/Microsoft prose overlap | Locate source/block/paragraph, partial progress measurable; 20-token rule preserved |
| Cross-block overlap/code | Existing prose rule preserved; code excluded as before |
| API truncated output | Split eligible record groups instead of rotating unchanged request |
| Stage model routing | Current-run observed reliability influences ordering only |
| Deadline / exhausted provider | No approval when budget expires |
| Generation metrics | Separate API transport, audit-contract errors, semantic findings, ready efficiency |

## Release gates

Retained minimum overall quality 90/100, minimum dimension floors, strict release, reader-value, source and claim checks, privacy/availability, prompt trial policy, originality, final integrity, and digest-bound export. A deterministic or semantic blocker cannot be offset by score. No auto-publication. Fresh-only remains mandatory for production full mode; no previous rejected draft is resumed.

## Limitations and next verification

No live Gemini API key or actual GitHub repository deployment was used. Offline tests verify logic, fail-closed behavior and mock integration, not live model quality, current provider quota or production acceptance rate. SDK request-level timeout is conditional on SDK support and has not been exercised against the live provider. No actual product tests or Blogger publishing were performed. No claim is made that any of the six old candidates is now eligible for release. The code overlay deliberately preserves workflow, config, secrets, state and history. Internal 37-minute budget assumes the supplied 40-minute job timeout; review it if workflow duration changes.

After applying the overlay, update the optional version guard to 3.2.6 if set, run existing Validate project (no Gemini quota), then a fresh full run with max_articles=1. Verify actual commit and application_version, strict audit coverage and recovery, exact final integrity, ready_output_paths, and generation_metrics. If no article qualifies, QUALITY_REJECTED is still a valid protective outcome; inspect diagnostics rather than bypassing gates. Human review remains mandatory before publishing.
