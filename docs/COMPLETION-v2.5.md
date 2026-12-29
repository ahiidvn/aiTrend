# v2.5 — Article completion and checkpoint recovery

## Incident: 52464288985-1 (v2.4)

The run used 50 requests (40 successful, 9 HTTP 503, 1 HTTP 504), created no ready articles, and saved five draft/revision series. The final four reviewed drafts were rejected by deterministic rules even though the model assigned 91–94/100. The fifth had no final review because the provider was unavailable. Neither the score alone nor the presence of a draft constitutes approval.

Measured from the supplied state with the original Unicode-token counter (`src.intelligence.words`, `sections_text`), including workflow fields:

| Topic | Draft | Revision | Last repair | Last review score | Blocking issue |
|---|---:|---:|---:|---:|---|
| prompts.chat | 947 | 973 | 799 | 93 | Short workflow instructions |
| Cursor Voice Chat | 663 | 657 | 657 | 93 | Total word floor |
| OpenAI API | 588 | 601 | 634 | 91 | Total floor and short workflow instructions |
| Humanizer | 730 | 646 | 684 | 94 | Total floor and short workflow instructions |
| MoneyPrinterTurbo | 715 | 675 | 675 | Not completed | Provider outage at final review |

The supplied state contains the cached drafts, not the original full source pages or live API credentials. These measurements are reproducible locally; the live provider was not invoked and no old score is promoted to ready.

## Changes

1. **Explicit writing contract**: every draft/revision/repair receives configured minimums and, for existing articles, total/narrative counts, per-section counts and per-step lengths. With the current configuration, the mandatory total floor is 750; the writing targets are 1,050 total and 900 narrative tokens. The additional targets are not new hard gates or SEO ranking guarantees.
2. **Targeted completion**: up to three bounded expansion calls per topic (at most one before each draft/revision/repair review). Only new sections are appended; workflow steps may be replaced independently. Python accepts an expansion only if the measured deficit decreases, prose is not shortened, and no new deterministic error family is introduced. Repetitive or ungrounded expansions are not accepted. Whole-article revision/review remains mandatory for fresh articles. Final review still checks semantics, originality, quality floors, reader value and claims.
3. **Typed workflow steps**: repository/API tutorials under the prompts category use `Practical Workflow`. A real `ai_prompt` still needs 35 words; exact terminal commands and specific actions are not padded to reach 35. They must have complete input/output/validation/handoff, at least 20 words across those four context fields and at least 4 words in validation. Real AI Prompt Guide/Prompt Workflow articles require three actual AI prompt steps. The reviewer checks the kind and actionability. Legacy steps default to `ai_prompt` until properly reclassified; no automatic pass by renaming.
4. **Checkpoint recovery**: recent prior revision/repair checkpoints are preferred over fresh research. Reuse requires the exact current evidence ID/URL set, matching topic (or same anchor/event/search intent for the legacy ID), and fresh verification of research and claim excerpts. New sources are fetched normally. The previous AI score is not reused. A recovered revision still gets a fresh final review. Checkpoints are not publishable artifacts. Accepted expansion checkpoints are separately recorded. An interrupted provider can resume on the next run; if source text changed and citations no longer match, the checkpoint is not reused.
5. **Reporting**: `completion_attempts`, `resumed_checkpoints`, detailed writing contract and final counts in `quality_gate_results`. Original version-aware holds permit reevaluation without deleting state. Quota limits, free-tier guard, score threshold, eight component floors, factual and reader-value gates, and publication paths remain unchanged.

## Install on the existing v2.4 repository

Extract the patch ZIP into the repository root and overwrite its listed files. Include the new prompt/module/tests. Do not replace config, state, reports, rejected or output directories. Commit all files to the default branch. Run `Validate project (no Gemini quota)`. Then run `AI Trend & Blog Intelligence` manually:

- mode: `full`
- max_articles: `1`
- category: `prompts`
- topic: `prompts.chat`
- confirm_free_tier: only if the API project is verified to be free-tier (same guard as before).

The filters are a suggested focused verification run, not required permanently. The application still fetches source evidence before attempting recovery. Clear category/topic filters for normal discovery after successful verification. If old checkpoints are not present in the repo or no longer match the fetched evidence, the pipeline starts a fresh research cycle. If a provider is down, it cannot manufacture a valid review.

Inspect the new execution JSON: `editorial_version` should be `2.5`; `completion_attempts[].before/after` show the deficit reduction; `resumed_checkpoints` identifies reused revisions. `ready_output_paths` should contain an actual directory with both article files for a successful run. A `DEFERRED` status or nonempty rejected paths is not a ready article. No ready article is guaranteed when the provider cannot return suitable evidence-grounded content.

## Testing

154 tests passed: 146 existing tests (version assertions updated) and 8 new regression tests. New tests cover: short commands vs real AI prompts, repository classification, completing short drafts, rejecting repetitive expansions, repairing a shortened revision, resuming a verified revision with one new review, rejecting stale citation evidence, and restoring the same event with a legacy topic identity. The successful end-to-end tests use mock Gemini responses and write actual Markdown/HTML files in temporary directories. They validate implementation behavior, not the live Gemini model's writing quality.

The separate prompts.chat article supplied alongside the upgrade was completed manually from the cached topic and current public project documentation. It is not a live v2.5 result and has no simulated Gemini quality score. Its HTML is a Blogger body fragment; use the supplied metadata for the post title, search description and permalink. Installation/MCP were not executed; review before publishing.
