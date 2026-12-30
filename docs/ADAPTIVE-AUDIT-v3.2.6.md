# AI Trend & Blog Intelligence v3.2.6
## Adaptive Audit & Precision Recovery — DEV release

### 1. Pham vi / Scope

Baseline: AI-Trend-Blog-Intelligence-v3.2.5-strict-publication-complete-code-upgrade.zip. Incident: run 52763353913-1, commit 5a7e44ecf9eecc0419788043add663f79d054a4e; six rejected manuscripts, zero ready, 125 API requests, 1,360,185 tokens. The observed report and state inform regression cases; the actual six manuscripts and original evidence snapshots were not supplied. Do not treat synthetic test approvals as a live re-review of those manuscripts.

The objective is higher reliable acceptance of independently qualified articles, not forced output. A run can legitimately end with QUALITY_REJECTED. No threshold reduction, score compensation, quality bypass, auto-publication, stale-draft reuse, or paid-model fallback. The original strict release rules remain authoritative.

### 2. Architecture

```text
Current-run discovery -> research -> section-first draft
    -> local preflight -> quality + risk review
    -> independent strict release
        -> unit batches (4 units)
        -> full-manuscript mandatory gate review
        -> feature scope inventory
        -> independent SEO profile
        -> exact deterministic validation
           | missing / invalid positive records: selective audit repair
           | negative semantic findings: bounded content patch groups
           | conflicting negative records / unresolvable evidence: block
        -> revalidation of modified manuscript
    -> applicable prompt trials -> final integrity
    -> atomic export and digest validation -> ready for human review
```

The unit registry is deterministic. Each batch owns its requested IDs. Positive foreign records are quarantined, never counted as coverage. Duplicates and missing records cannot satisfy coverage. A negative verdict is retained, even when its anchors are malformed; negative conflicts remain blockers. Only missing or invalid positive decisions receive bounded repair requests (two recovery waves, final wave single IDs). On oversized/truncated payloads, eligible multi-record tasks split. Global gates and feature scope always receive the complete manuscript rather than treating partial units as global approval. A single SEO response is required. The final validator recomputes the original strict checks against the actual article, topic, brief, evidence and digests. Exhaustion or an unresolvable issue is not success.

`audit_anchors.py`: generates scoped `@a:` and `@s:` reference IDs from normalized exact contiguous text. Optional registries fit the existing payload budget; no source removed merely to fit optional anchors. ID resolution checks the unit/block/source and never fuzzily replaces a quote. Exact raw text remains a validated fallback. Anchor presence establishes provenance, not entailment; the independent reviewer must judge support and context.

`semantic_completion.py`: audit-contract issues are not automatically requests to rewrite the article. Genuine content findings are sent to bounded groups of at most three explicit blocks. A patch cannot introduce deterministic blockers or erode required depth. Any changed manuscript requires re-review; prior approvals are not reused as a certificate for new text. Negative decisions cannot disappear during merge of one audit. Across revisions a new independent review of the complete modified manuscript is still necessary; this is not a proof of semantic correctness.

`evidence_release.py` / `risk_completion.py`: keep factual, metric and access checks mandatory. Clearly framed verification advice may be editorial; ambiguous guarantees are not waived by an editorial label. If record repair does not resolve a misleading guarantee, route the affected block for revision. Do not blanket-whitelist common Vietnamese words.

`overlap_locator.py`: retains the original 20-token contiguous prose blocker (including cross-block matches and authored AI prompts); records source, block/paragraph IDs, normalized matched token passage and token offsets. Excludes code in the same way as the existing prose extraction. Partial improvement is measured by remaining matched tokens, not a generic error flag. The existing 12-token aggregate overlap report and all other originality checks remain separate and active. These checks do not prove Internet-wide originality or detect all paraphrases/translations.

`ai.py` / `precision_repair.py`: stage-specific reliability/latency/contract statistics from the current run only inform ordering of allowed Free Tier models. Output truncation in eligible audit/claim batches prompts splitting instead of blindly rotating all models. Bounded per-request timeout where supported by SDK, and deadline checks before dispatch/backoff. Full-mode internal deadline reserves about 3 minutes before the supplied 40-minute workflow timeout (37 minutes from pipeline start). This is a local runtime guard, not a guarantee that the external provider will respond. No billing, model allowlist, quotas, or provider rate-limit changes. Existing environment settings are retained.

### 3. Traceability to QA backlog

| QA DEV | Implementation | Verification |
|---|---|---|
| 01 | strict_release.run_audit selective unit recovery | missing-unit regression |
| 02 | audit_anchors exact registry + resolver | wrong-unit/source ID and exact quote tests |
| 03 | strict_release.AUDIT_CODES and content_issues | audit-only vs content repair routing |
| 04 | per-batch ownership + deterministic record checks | invalid/foreign/duplicate coverage |
| 05 | bounded record repair waves | bad anchor recovery without article change |
| 06 | semantic_completion.repair_groups + targeted_feedback | <=3 block grouping and filtered findings |
| 07 | preserve negative verdicts and conflicts | duplicate/foreign/malformed negatives |
| 08 | risk_context + risk repair | incident Vietnamese passages; no editorial exemption for guarantees |
| 09 | four distinct response schemas | cross-schema record rejection |
| 10 | overlap_locator | block/paragraph/source location, cross-block matching |
| 11 | local_completion.diagnostics / improves | partial overlap improvement and no regression |
| 12 | ai.routed_models / stage_family | real incident telemetry fixture; task-aware ordering |
| 13 | strict audit output cap and claim splitting | split response test |
| 14 | RequestBudget / output truncation | provider failure and deadline tests |
| 15 | current-run targeted recovery before fallback | existing pipeline tests; no live throughput claim |
| 16 | incident JSON fixture and new tests | recorded failure shapes; synthetic article/source data |
| 17 | strict_release_audits.coverage/recovery and generation_metrics | distinguish record, semantic and transport failures |
| 18 | generation_metrics efficiency fields | requests/tokens per ready article are null if zero ready |

### 4. Report fields

- `strict_release_audits[].coverage`: expected/reviewed units, gates, SEO profiles and feature records. Counts alone do not imply passing; inspect `passed` and `issues`.
- `strict_release_audits[].recovery`: per-stage requested/returned/retained IDs, invalid/missing IDs, recovery wave, conflicts and failures. `audit_contract_issue_count` and `content_issue_count` are counts of emitted diagnostics, not necessarily distinct root causes.
- `quality_gate_results[].content_audit.verbatim_overlap_locations`: affected passages and remaining matched tokens. Token passage is normalized, not a verbatim punctuation-preserving quote.
- `semantic_patch_attempts`: requested/changed blocks, acceptance and rejection reason. This is a patch acceptance, not publication approval.
- `model_attempts[].contract_valid`: where observed, separates a successful provider response from usable audit coverage. Model transport and semantic quality are distinct.
- `generation_metrics`: machine acceptance rate, audit record defects, substantive strict findings, recovery responses, source overlap rejections, API requests and tokens per ready article (null when none ready). Human approval remains unknown until performed separately.
- `strict_release_result_N.json` preserves each audit round; `strict_release_result.json` is the latest snapshot for compatibility. Raw and resolved review batch records remain inspectable in checkpoints. All checkpoint and rejected paths are nonpublishable.

### 5. Deploy and verify

Overlay ZIP contains `src/`, `prompts/`, `tests/`, `docs/`, `README.md`. Extract into the existing project root and overwrite supplied files. Do not delete or replace `config/`, `.github/`, `state/`, `output/`, `rejected/`, production sources, secrets or existing reports. Retain prior history and quota state. If the existing workflow explicitly pins `AI_TREND_EXPECTED_VERSION`, update its value to `3.2.6`; no other production settings need change. Run the existing Validate project (no Gemini quota), then a `full` run with `max_articles=1`, no topic/category/product filters. Preserve Free Tier confirmation and existing verified allowlist. Check that application and editorial versions match and the commit is the new one. Inspect full JSON even if the job exits 1 for QUALITY_REJECTED.

Acceptance for a new candidate: all original mandatory numerical floors, deterministic gates, exact digest-bound independent review, applicable prompt trials, final integrity and atomic output validation pass. Only `ready_output_paths` contains ready-for-human-review artifacts. Do not publish rejected drafts or intermediate checkpoints. Compare quality rejection causes and efficiency across several new runs; no live success-rate target is claimed from offline tests.
