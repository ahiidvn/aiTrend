# v2.8 — Surgical Completion & Recovery

## Incident

Run 52478242697-1 (v2.7) completed 5 of 11 Gemini requests and generated no ready article. The two accepted prose patches increased the narrative count 431 → 994 → 1450. The actual cache replay confirms 5 developed sections and workflow-only deficit 253. The third patch returned non-target section replacements; the program rejected it. A later whole-article repair (84,966 bytes) got HTTP 504 and four HTTP 503 errors. The report does not establish quota exhaustion or that payload length caused the provider errors.

## Changes

- `src/completion.py`: select section targets separately from workflow targets; reject out-of-scope prose patches; ask one WorkflowStep at a time; enforce required genuine AI prompt counts; keep an accepted improvement in `best_revision.json` immediately. For manual UI actions and commands, use explicit `kind`, concrete input, output, validation and handoff rather than artificially lengthening a prompt.
- `src/main.py`: independent section and workflow correction passes; do not run whole-article repair solely for remaining depth defects; checkpoint and resume best available grounded candidate; prevent regressions of measured depth in full revisions. Preserve incomplete structural work as pending, not a 24-hour evidence rejection. Report step-level attempts and progress; an interrupted review can still leave a labeled Markdown preview under reports/checkpoints.
- `prompts/depth_completion.md`, `prompts/workflow_step.md`: task-specific output schemas and boundaries. Single-step requests exclude the full draft and full quality review; they retain source passages, research claims, editorial plan, and neighboring step handoffs. Local retry counts are nonprogress safeguards, not aggregate API caps.
- `src/content_audit.py`: editorial version 2.8. No change to the scoring threshold, evidence rules, model order, quota configuration, or final integrity gate. Never mark an unreviewed preview as ready.

## Regression QA

189 tests passed, including 185 inherited regression cases and 4 new cases. New cases verify: workflow-only correction leaves prose untouched; mandatory AI prompts cannot be relabeled to pass; best checkpoint wins over a newer weaker rewrite; provider interruption after the first accepted workflow step, resume at step 2, fresh review and final integrity check, successful Markdown and HTML export with mocked provider responses. No production Gemini calls were made.

Actual incident replay: 431 / 994 / 1450 narrative tokens, deficits 3133 / 1028 / 253, matching the report. On the last candidate, new target selection returns no prose targets and workflow indices [1,2,3]. This is structural replay, not independent verification of every claim or a genuine Gemini generation. The user's state and cache are not distributed in the overlay.

## Deployment

1. Overlay files onto v2.7 repository root. Keep the existing settings, state and all checkpoint files, especially run `52478242697-1` and earlier runs. Do not paste any state from this release or delete article history.
2. Commit, run Validate project (no Gemini quota), then run full with max_articles=1. Use no category/product/topic filters for automatic resume priority, or set a specific topic if you want to restrict selection. Confirm Free Tier as usual.
3. Check `editorial_progress`, `workflow_completion_attempts`, `stage_progress`, `quality_gate_results` and `ready_output_paths` in the new report. Only ready paths are publishable candidates, subject to human review. `candidate-review.md` is explicitly not publication-ready.

## Limitations

No live GitHub Actions run or Gemini API call was made in this environment. We do not have actual credentials or independent validation of every Cursor claim in the cached article. HTTP 503/504 can occur even with short requests; the patch reduces payload and preserves progress, but cannot ensure provider availability. Source changes may invalidate a checkpoint; the application will not publish unsupported material. Semantic final review may still require a new factual or editorial repair. This release does not relax the required 90/100 score or any content-specific floors. It does not automatically rewrite old published articles.
