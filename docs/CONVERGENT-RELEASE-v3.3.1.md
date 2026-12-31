# v3.3.1 — Evidence-first Convergent Release Engine

**Baseline:** v3.3.0, run `52902605943-1`. SHA-256 of the provided baseline ZIP was verified against `v330-sha256.txt` before changes. This is a complete code overlay, not a replacement of deployment configuration or state.

## Purpose

The production result was DEFERRED, 0 ready articles, 4 manuscripts, 2 same-run recovery attempts, 152 requests (150 transport successes, 61 contract failures), 5 strict audits (0 pass). Completion-first worked but the repairs did not converge. We preserve all existing release gates and independent final validation. The goal is to make each repair address the actual cause, not to increase scores or declare unsupported work ready.

## Implementation

| QA requirement | Implementation and scope | Main files |
|---|---|---|
| DEV-01 Action taxonomy | Separate clone/install/build/volume/network/directory/launch from product data writes. Accept a source-grounded named command explanation even if the reviewer calls it factual. Vietnamese setup expressions supported. Explicitly reject unrelated automatic actions. | `claim_evidence.py` |
| DEV-02 Typed claim recovery | Evidence-only repair remains limited to an exact existing positive claim; it cannot change its proposition. Unit retry can repair classification and atomic mappings, and receives exact defect spans. Equivalent evidence-only retries are skipped; persistent material issues enter semantic correction. | `strict_release.py`, `semantic_completion.py` |
| DEV-03/04 Identity and gate anchors | Trim whitespace; scope references to current request. Derive empty block from a current `@g:` reference or empty source from a current gate-specific `@gs:` reference only. A nonempty contradictory locator is still rejected. Provide relevant privacy/workflow choices, single-gate retries for article/source/privacy defects. | `audit_anchors.py`, `strict_release.py` |
| DEV-05 Atomic claims | Exact factual core in supported Vietnamese first-person frames; split selected coordinated material clauses. Require a substantive mapping rather than a decorative opinion prefix. Duplicate factual/editorial assertions still block; no automatic reclassification or approval. | `strict_release.py`, `prompts/strict_release.md` |
| DEV-06 Privacy and effect entailment | Strong no-collection/local-only/privacy guarantees require specific source language; an uncertainty statement cannot establish a guarantee. Also check unsupported persistent-storage or static-source-artifact outcomes. These are necessary checks, not universal semantic proof. | `claim_evidence.py`, `strict_release.py` |
| DEV-07/08 Convergence and escalation | Track exact claim repair signatures; detect two consecutive stable material defects on the same identity/record, skip an equivalent retry, retain unresolved evidence, route precisely located material issues to semantic correction. Pure missing record IDs/anchors alone are not reasons to rewrite content. Negative decisions remain blocking. | `strict_release.py`, `main.py`, `semantic_completion.py` |
| DEV-09 Transaction | On a provisional single-block patch, repair only citations in that block; if only depth errors remain, allow one focused depth follow-up. Revalidate all local gates, unchanged other blocks, depth and contradicted guarantees. Commit only valid patch; then run all independent final checks. Roll back if invalid. | `semantic_completion.py`, `precision_repair.py` |
| DEV-10 Block cost | Admit near-complete candidates by affected blocks (up to two, with bounded finding/error counts), not two messages only. Minimum score and exclusions unchanged. Niels incident is now eligible; Caveman 75 is still ineligible. | `current_completion.py` |
| DEV-11 Script safety | Reject common same-block download/run chains, shell pipe/substitution, output-file flags and redirection, including cosmetic `cat` before execution. No shell/product execution. This is static detection, not a complete shell security parser; separate blocks/dynamic scripts still require semantic review. | `technical_qa.py`, prompts |
| DEV-12 Reserve | Keep initial reserve for possible completion; when queue has drained after a recovery or the fresh allocation is exhausted, release unused reserve. Re-establish reserve when eligible work is queued. Do not reset counters. | `ai.py`, `main.py` |
| DEV-13 Admission | Reject no-wait-capacity admission even if the immediate window is open; report separately mandatory rate-window and provider-recovery waits, rough pacing estimate and local remaining response upper bound. Retain original combined 480-second run/240-second candidate hard cap. Pacing estimate is advisory, not a new quota or guarantee. | `ai.py`, `main.py` |
| DEV-14 Evidence-first generation | Strengthen blueprint/section/writer prompts to bind claims to actual exact passages and scope before drafting, distinguish original analysis, conditions, setup and outcomes. Existing verified research findings and writer claims retained. No new standalone research architecture. | `prompts/draft_blueprint.md`, `draft_sections.md`, `article_writer.md` |
| DEV-15 Compact recovery | Reuse exact valid records and initial evaluation when the digest matches; suppress repeated claim requests, narrow gate repairs, use exact core clauses. Retain existing compatible wire schemas and full holistic context; no complete provider-schema redesign. | `strict_release.py`, `main.py`, `audit_anchors.py` |
| DEV-16 Replay | Save exact current-run article/brief/evidence text once per identity as `release_replay_<key>.json`. Raw/normalized responses, request registries, anchor failures and provisional patch diagnostics remain in run checkpoints. No prior-run replay data is loaded in fresh-only. | `strict_release.py`, `semantic_completion.py` |
| DEV-17 Regression | Exact selected report records and telemetry in `tests/fixtures/incidents/v330-run-52902605943-1.json`; real validator and queue tests with reconstructed minimal evidence plus integrated scripted provider. | `tests/test_convergent_release_v331.py` |
| DEV-18 Production acceptance | Not established here. Requires actual GitHub Actions + Gemini run, ready artifacts, `qa_acceptance`, and human editorial review. | `src/qa_acceptance.py` (unchanged) |

## Failure routing

- Record defects with a valid manuscript: repair scoped identifiers, source anchors, mappings or classifications. Preserve exact evidence and all negative judgments.
- Repeated material mapping/action/quantity/classification defect: retain the invalid record and locator, stop equivalent retries, inspect the reader-facing clause with evidence. Clarify supported scope or correct actual unsupported content. This is a repair opportunity, not an approval.
- Content defect: repair one explicit block, fix citation on provisional copy, preserve depth, re-evaluate all gates; if no valid progress, retain/reject the original.
- Provider/quota/runtime interruption: defer without bypassing rate limits; maintain current-run diagnosis; never treat a checkpoint as ready.

## Production incident details

- DeepSeek `section_3:3`: action recognition now accepts the documented `pnpm run build` as a build action. The reported static-source-archive claim still needs supporting evidence or scope correction. `section_4:4` needs factual core mapping; an opinion wrapper does not remove factual obligations. The privacy rationale in report exceeds the cited safety notice, which cannot justify no-collection/local-only guarantees.
- n8n `section_2:2`: the source quote with Docker volume creation/launch now satisfies the narrow action check. The first claim about guaranteed retention across restart is independently flagged by the effect guard until narrowed or supported. `practical_validation` leading whitespace is normalized; wrong/foreign references remain invalid.
- Niels: substantive findings are concentrated in one block; queue rank admits it for a bounded repair (provided all other requirements are satisfied). Citation-invalid provisional patch can recover before commit.
- Caveman: original download-then-run command is still rejected, including `&& bash`. A 75 score remains below the required floor.
- Budget: the recorded 367.11-second wait with an empty completion queue previously gave zero fresh capacity. Releasing the unused 120-second reserve restores 112.89 seconds under the same 480-second cap; mocked exact waits of 1.91 and 60.15 seconds fit. This is not a live quota measurement.

## Runtime reports

New fields: `material_recovery_progress`, `claim_repair_signatures`, `audit_to_content_escalations`, `recovery_reserve_events`, `release_replay_keys`, `semantic_patch_attempts[].transaction`. `generation_metrics` includes escalation count, equivalent-retry skips, committed semantic transactions, local rate-window wait and reserve rebalance count. `work_capacity_checks` includes rough pacing estimates, which are not measured provider quota. Archive replay files with existing Actions report artifacts when reviewing an incident; they contain public collected source text and unreviewed manuscripts, not publishable content.

## Deployment and acceptance

1. Overlay only the supplied README, `src/`, `prompts/`, `tests/`, `docs/` into the existing repository. Keep `.github/`, `config/`, real `state/`, secrets, existing reports and outputs.
2. If the existing workflow sets `AI_TREND_EXPECTED_VERSION`, change its value to `3.3.1` (no workflow included here). Run the existing Validate project job.
3. Run `full` with `max_articles=1`, empty category/product/topic filters, when the verified Free Tier models have sufficient quota. Do not reset or fabricate quota entries.
4. Confirm report `application_version=3.3.1`, `editorial_version=3.3.1`, `strict-release-3.3.1`, git SHA, `fresh_only`, no resumed checkpoints, ready path/count and all gates. Run `python -m src.qa_acceptance reports/<run-id>.json` in the repo. Review the actual Markdown and HTML, source evidence, Vietnamese prose, and commands before publishing on Blogger.

## Boundaries

No Gemini key, live Actions runner, original rejected manuscripts, original evidence snapshots or request registries were available for an independent v3.3.0 end-to-end replay. The report gives exact selected records and failure shapes. Tests reconstruct minimal evidence from those recorded quotes, and all provider decisions in the integrated path are synthetic. Neither source quotation matching nor static shell parsing proves a product capability, safety, real execution, privacy policy, or Internet-wide originality. No guarantee that each future run will produce a ready article. Do not weaken quality thresholds to reach a generation target.
