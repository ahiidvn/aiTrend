# v3.0.1 — Integrity Audit Recovery

## Incident: 52499500335-1 (v3.0)

- 36/40 source feeds successful, 22 selected topics, 7 pending topics.
- 7 API requests, 6 successful responses, one HTTP 503 recovered by fallback; no provider daily quota block reported.
- Cursor Voice Chat: Quality Score 93/100, 1,450 narrative word tokens against 1,350 minimum, 5 developed sections, structural deficit zero.
- Initial integrity audit: 10 depth and 2 reader-answer records present, but 9 depth records and 2 answers fail rationale/excerpt checks. No explicit negative semantic verdicts or issues in the saved audit.
- Full article repair then received another high-scoring review, but the second integrity audit returned no depth or answer assessments and a too-short limitations rationale.
- The final cached article's SHA-256 canonical article digest exactly matches the rejected article digest in the report. The deterministic validators reproduce the three final audit errors; 13 specific records need reassessment (10 depth, 2 answers, 1 block).
- The run only attempted one completion candidate. No prompt runtime trial was reached. A score of 93/100 is not proof of factual accuracy or readiness.

## Change

For the adaptive policy only:

1. Explicit coverage IDs in the original integrity request.
2. Distinguish missing/invalid review records from actual negative judgments.
3. For coverage-only defects, request only the missing or untraceable assessments, at most four records per batch. Do not edit the manuscript. Keep accepted records and re-run the original complete gate.
4. Do not manufacture quotes or verdicts; any negative assessment remains a blocker. Malformed/out-of-scope responses never count as successful coverage.
5. Persist merged review progress in `reports/checkpoints/RUN/TOPIC/integrity_working.json`. Restore only the same article, brief, plan, prompts and evidence context (including hashes of full collected source text). Recheck all gates before export. Context changes require a new audit. GitHub runner must have saved/committed checkpoints for cross-run recovery.
6. If the audit remains incomplete after bounded per-record repair attempts, retain the article and return to the pending queue instead of rewriting it. Count actual review-record progress in the existing nonprogress guard; repeated nonprogress may trigger the existing temporary hold.
7. Report `audit_incomplete`, `integrity_coverage`, `integrity_coverage_repairs`, and `integrity_recovery_resumed` when applicable. Invalid cached partial replies are removed before retry.

No aggregate API request limit, model order, model quota, score floor, source check, or adaptive prompt trial gate is changed. Legacy policy remains compatible. The patch advances editorial version to 3.0.1, which permits reevaluation of old-version held topics under the new policy.

## Apply to existing v3.0 repository

Extract upgrade ZIP into the repository root, overwriting the included paths. Preserve all production config, state, reports/checkpoints, rejected, and output directories. Commit the new files, run the offline Validate project workflow, then run the full workflow with max_articles=1 (leave category/product/topic blank). Do not rerun an old workflow commit. No new secret, dependency, schedule, or paid model is required.

`ready_output_paths` must contain a real output directory with `article.md`, `article.html`, integrity checks passed, and the required prompt trial records. Do not treat a rejected preview or checkpoint as a ready article.

## Verification and scope

214 tests passed locally, including 205 previous tests and 9 new regression cases. New tests cover missing arrays, too-short rationale, malformed/unknown records, negative semantic verdicts, interruption/resumption, changed evidence, and full pipeline export with prompt trials using synthetic provider replies. Offline configuration validation passed. These tests exercise code mechanics, not the semantic quality of real Gemini output. The incident replay uses the original cached provider data and exact article digest; question count is taken from the logged/initial audit, not a new semantic evaluation. No production API key, live Gemini calls, GitHub runner, or independent verification of Cursor's product behavior was used. Fresh source and factual review may still identify real content defects; the patch does not guarantee publication-ready output or cross-model prompt performance.
