# v2.2.1 — API recovery and request-budget diagnostics

## Incident diagnosis

The reported full run selected eligible topics, but all five remaining requests failed at `research_brief`. No draft or final article was produced. The application daily ledger recorded 10 + 9 + 5 = 24 requests, exhausting the configured daily cap of 24. This is an application-level cap, not proof that the Gemini project's actual provider quota was exhausted.

The ledger uses America/Los_Angeles calendar dates. The next reset for the reported Pacific day (2026-12-28) was 2026-12-29 15:00 Asia/Ho_Chi_Minh (08:00 UTC). Do not delete or manually reset state to bypass this cap.

## What changed

- Handle valid SDK-parsed JSON and complete outer JSON code fences without another paid/quota-consuming call; use non-thought candidate text parts if the SDK text accessor fails or is empty. Strict Pydantic schema validation remains mandatory. Never invent missing fields or accept truncated/blocked output.
- Record safe finish/block reasons, response format, response byte size, schema field errors and request timing. No raw response or exception message is logged by the model adapter.
- Persist model cooldown across runs for 404, invalid/empty responses, schema rejection, transient quota errors, and overload/timeouts. HTTP 404 gets a 24-hour cooldown; most other transient problems use the configured model cooldown. The configured model order remains authoritative among available models.
- Remove annotation-only JSON Schema keywords for provider compatibility while retaining required fields and constraints; use the SDK/model's default temperature.
- Raise the research brief output ceiling from 4,500 to 8,000 tokens (still bounded by configured max output) and clarify that it must be a compact, complete JSON object. Do not weaken research or editorial validation.
- Smoke test must make a real request rather than return a previously cached success.
- Execution JSON and Job Summary include Pacific quota date, accounted requests, configured remaining requests, next reset in configured timezone, pending topic count, and model attempts. A blocked reservation also writes this report.

## Install (existing v2.1 / v2.1.1 / v2.2 repository)

Extract the cumulative upgrade ZIP into the repository root and commit the files. It includes v2.2 editorial improvements and the v2.1.1 CI isolation hotfix. Keep your existing production `config/`, `state/`, `output/`, `rejected/`, `reports/`, secrets and repository variables. Files under `tests/fixtures/config/` are isolated test fixtures, not production configuration.

In Settings > Secrets and variables > Actions > Variables, verify the actual Gemini project free-tier availability and limits. For a recovery trial, set `GEMINI_MODELS` to this example order:

```
gemini-3.5-flash-lite,gemini-3.1-flash-lite,gemini-3.6-flash,gemini-3.8-flash,gemini-helium,gemini-4-hydrogen
```

The two Flash-Lite models were not reached in the reported run. This order is a trial, not a verified assertion that they will succeed for your project. `gemini-3-flash-preview` is temporarily omitted from this override because the run reported HTTP 404; it remains in the configurable allowlist. Restore/reorder models after checking availability. No new secrets or paid model are added. Keep `MAX_RETRIES=0` unless you have a reason to change it. Do not increase `MAX_REQUESTS_PER_DAY` without checking provider quota and Free Tier eligibility.

Run Validate project (no Gemini quota) first. After the next Pacific day opens (or when a legitimately configured budget is available), start a new `full` workflow with `max_articles=1`; leave category, product and topic blank to allow the pending topic to resume. No need to spend an additional smoke-test request unless diagnosing access. A normal successful article still needs five valid AI stages; failed requests, research repair and article repair require additional budget. Only Quality Gate-approved content is exported to `output/`.

If no article is generated, inspect `budget`, `pending_topics`, `stage_progress`, `model_attempts`, `model_skip_details` and `quality_gate_results` in the execution JSON. `DEFERRED` is an incomplete run, not an article success. `QUOTA_EXHAUSTED` at reserve is a no-call run. `QUALITY_REJECTED` is a distinct content problem; see the review report.

## Validation

- 118/118 automated tests passed (107 existing + 11 new test cases).
- Python compile and offline production-default configuration validation passed.
- Tested the supplied state using an isolated temporary copy and a frozen clock: exhausted daily budget rejected a new reservation without mutating the copy; next-day reservation granted 18 while preserving the previous day's 24; original supplied state remained byte-identical.
- A synthetic integration scenario replays five API failures with a five-request remaining budget, then resumes on the next Pacific day using a manually reordered Flash-Lite list and five valid mock responses. It produced Markdown, HTML and a quality report after passing the unchanged editorial gate.
- No live Gemini call, live source refetch, GitHub-hosted run or actual generated article quality was verified here. A valid response from a permitted model and sufficient real project quota remain necessary. Schema or response fixes cannot repair upstream HTTP 503/504, account access, or an unavailable model ID.
