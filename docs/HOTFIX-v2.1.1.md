# v2.1.1 — GitHub Actions CI isolation hotfix

## Installation

Extract `AI-Trend-Blog-Intelligence-v2.1.1-hotfix.zip` into the **root of an existing v2.1 repository**, replacing files at the same paths. Include the hidden `.github` directory and the entire `tests/fixtures/config` directory. Commit to the branch you intend to validate. Run a new `Validate project (no Gemini quota)` workflow from that branch; an old workflow run or re-run of an old commit does not verify this patch.

This patch intentionally excludes production `state/state.json`, `output/`, `rejected/`, `reports/`, `config/`, and the generation workflow. Do not reset production state or quota. No changes to the seven-model pool, editorial pipeline or quality gate. Do not set confirmation to true merely to make CI pass. `FREE_TIER_CONFIRMED=true` remains a requirement for actual Gemini calls after the owner verifies the project's Free Tier/no billing. Validation and pytest require neither the key nor confirmation.

## Root cause and corrections

- The original test fixture copied repository `state/` into every test sandbox. Once production quota or history was populated, tests expecting a clean state could fail with assertion, `RequestBudget` or `QuotaExhausted` errors. Each test now creates an independent, empty temporary state; production state is never copied or written.
- A negative preflight test intentionally triggered the missing Free Tier confirmation error, but inherited the runner's `GITHUB_STEP_SUMMARY` path and wrote its expected error into the real CI summary. Each test now isolates runtime environment variables, including GitHub workflow output paths and credentials. The negative test can still test summary output using its own temporary file.
- Tests use a snapshot of v2.1 default configuration from `tests/fixtures/config/`, so custom production model order, quotas, or source settings do not invalidate deterministic assertions. Only within the copied test fixture, model review dates are simulated as current; this is NOT a verification of current pricing or model eligibility. Actual repository configuration and state remain independently checked by the offline CLI. Current repository prompts continue to be tested.
- The CI workflow identifies offline configuration validation and isolated tests as separate named steps. A success-only step writes an unambiguous summary. Live preflight/reservation checks are unchanged.

## Executed QA (29 December 2026)

| Check | Result |
|---|---|
| v2.1 reproduction using synthetic production quota 19 requests | 72 passed, 7 failed; same expected-negative confirmation error appeared in simulated real Job Summary |
| v2.1.1 suite with synthetic production quota 19 and inherited false confirmation, invalid model override and one-request budget override | 85 passed |
| Offline validate with false confirmation and no key, production quota 19 | PASS |
| Regression: temporary fixture ignores existing history, cache, pending items, blocked quota and custom production settings | PASS |
| Regression: offline validation with missing, blank and false confirmation, no credentials, blocked quota | PASS |
| Regression: negative preflight writes only into explicitly designated temporary test summary | PASS |
| Production state SHA-256 before/after tests | identical |
| Simulated real Job Summary before/after pytest | unchanged |
| Python syntax compilation | PASS |

The supplied screenshot shows a failed job and summary, not the failing pytest traceback. The original failure was reproduced using simulated quota based on the user's earlier run reports, not a copy of the user's actual production state. The tests ran locally in the build environment on Python 3.13.5 with preinstalled dependencies (Bleach 4.1.0, below the declared >=6.2; google-genai not installed). No live Gemini API call, GitHub-hosted run, or Blogger publication was performed. Actual dependency installation and CI results must still be verified on GitHub. If validation fails again, open the failed job step and inspect its actual error/pytest traceback rather than relying only on the summary.
