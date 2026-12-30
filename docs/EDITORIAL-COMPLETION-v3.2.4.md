# v3.2.4 — Editorial Completion & Evidence Repair

## Incident basis

Run `52702105041-1` (v3.2.3): 36/40 successful sources, 24 selected topics, 44 API calls, 664823 reported tokens, 0 ready. DeepSeek: incomplete sections, duplicate heading, missing CLI invocation. Google AI: preflight passed but review request exceeded the configured payload budget. Caveman: score 93 and local depth passed; two risk evidence records invalid; content patch did not fix them. The complete source snapshots and manuscripts from this run were not supplied. The regression fixture contains a limited selection of the incident report, not a reconstructed source or article.

## Implementation

| Fix | Changes | Safety invariant |
|---|---|---|
| 01 | `payload.py`: exact wire-schema/JSON byte measurement, compact duplicate context, preserve exact quotes/restrictions; split risk inventory on oversized review | Keep complete manuscript, other required QA and negative findings; final admission still uses configured byte cap |
| 02 | `risk_completion.py`, `risk_record_repair.md`: dedicated evidence-record repair by risk ID and source anchor | Never automatically infer support; validate exact passage, numeric scope and inventory coverage; negative verdicts remain blocking |
| 03 | `evidence_release.py`: distinguish narrow proposed verification actions from factual guarantees | Reviewer must explicitly decide editorial; metrics, capability and access claims are not exempted |
| 04 | `drafting.py`, `precision_repair.py`, `completion.py`: preserve provisional section slots with claim mapping errors; repair mapping before accepting; fill missing sections, prevent duplicate headings | Do not accept an ungrounded section or duplicate just to satisfy length; no cross-run draft reuse |
| 05 | `local_completion.py`, `completion.py`, `technical_qa.py`: focused repair of missing invocation or kind mismatch | Do not parse descriptive prose as shell, do not silently relabel vague command instruction; retain genuine AI prompts and command evidence checks |
| 06 | `local_completion.py`: require meaningful progress; count duplicate headings; reject unchanged-error padding | No relaxed depth, factual, score or originality thresholds |
| 07 | `main.py`, `config.py`: bounded additional fresh candidates, default 3 primary + up to 3 fallback when goal=1, stop at goal | Fresh-only, existing dedup, Free Tier and provider limits unchanged |
| 08 | Incident fixture and regression suite | Mocked provider, actual local validators and Markdown/HTML exporter |

## Operations

Install complete code overlay into repository root, including new files. Keep production YAML, Secrets, state, quota, workflow, old reports and outputs. Optional workflow guard `AI_TREND_EXPECTED_VERSION: "3.2.4"`. Use full mode, max_articles=1, blank filters. Optional settings `completion_candidate_attempts: 3`, `completion_fallback_candidates: 3`. Research candidates are bounded separately. Additional candidates can increase request usage/time; no additional paid model or quota bypass.

Inspect `candidate_budget.goal_met`, `generated_articles`, `ready_output_paths`, `risk_record_repairs`, `payload_recovery`, `draft_slot_claim_repairs` and `research_reports`. `PARTIAL_SUCCESS` can still contain a valid ready article even if another candidate or source failed. An unresolved claim, unavailable provider, insufficient evidence or a payload still too large after compaction may legitimately end without a ready article. No guarantee of success on every run. Keep rejected/checkpoint artifacts for diagnosis; no automatic reuse or publication.
