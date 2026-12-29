# QA report — v2.1 / 29 December 2026

## Incident evidence and scope

The supplied execution reports (52439672487-1 and 52442512862-1) show 46 and 45 collected evidence items, 27 of 31 sources successful, 0 selected topics and 0 articles. 17 of 19 AI attempts failed (HTTP 503/504 and validation errors). Each run eventually completed one AI topic-batch request, then selected no topics. The original report does not record every rejection reason, so the exact causes for individual topics cannot be established. Raw source bodies and real Gemini responses were not provided. The four failed source configurations remain subject to their robots/access policies; no bypass or unverified URL substitution was introduced.

## Implemented corrections

- Python shortlist from evidence, explicit topic decisions and source-policy diagnostics; no AI topic-batch calls. Related-source screening, duplicate and syndicated-content checks. Score 75 is a ranking target, not an automatic exclusion; article quality threshold and four hard score floors unchanged.
- Prefer independent publishers; allow a narrowly scoped substantive official primary source for documentation-based analysis/how-to only, with explicit independent-verification limitation. Never invent corroboration or claim popularity based on unrelated sources.
- Ordered user-configured seven-model pool retained. Immediate switch on 503/504, persistent 45-minute transient cooldown, configurable 150-second timeout, default zero same-model retries. Preserve shared quota and authentication safety rules. Check cached responses across all configured models before network calls. No billing changes.
- Smaller research payloads (up to five sources, normally 5,000 characters each; further reduced to fit budget), five mandatory editorial stages, targeted research repair, quality gate 90/100. Default one article per run. Rejected unchanged evidence receives a 24-hour hold.
- Persist complete pending topic and refetch evidence. Reuse cached stages only when input/schema/model still match; no ready output before final quality review. `DEFERRED` on budget/provider interruption, `QUALITY_REJECTED` on failed editorial checks. Reports include model stage, latency, validation field paths, and each topic decision. Existing state version remains compatible.

## Executed in the build environment (no Gemini calls)

| Check | Result |
|---|---|
| Automated pytest suite | 79 passed |
| Python syntax compile and config/state validation | PASS |
| Prior v2 suite adapted to evidence-first selection | 70 passed |
| Synthetic incident regression, 45 and 46 evidence items | PASS: one ready article in each scenario after 3 HTTP failures and 5 valid mocked editorial calls |
| Cross-run recovery with budget 2 + 3 | PASS: first run no article; next run 2 cache hits, 3 requests, one ready article |
| Primary-only evidence scope, disclosure, no comparison fallback | PASS |
| Unrelated sources rejected, target filters respected | PASS |
| Persistent cooldown across two runs | PASS |
| Research brief targeted repair | PASS |
| Mocked quality floor, factual rejection and prompt workflow export | PASS |
| Markdown/HTML output, quality report, state history | PASS |
| Shell syntax | PASS |

The incident regression fixtures reproduce the reported counts and failure types, not the real source content or real model outputs. Simulated reviewer scores do not measure real article quality. No live source access, Gemini inference, quota availability, GitHub runner, or Blogger rendering was verified. The environment used Python 3.13.5, pydantic 2.13.5, PyYAML 6.0.3, bs4 4.14.3, defusedxml 0.7.1, markdown-it-py 4.2.0, pytest 9.0.2 and preinstalled Bleach 4.1.0 (older than declared dependency >=6.2). google-genai is not installed here; GitHub CI installs declared dependencies and runs the tests. No real API key supplied. The model list and 31 source registry entries were retained from v2.0; their live access and Free Tier eligibility must be verified on the account. See Gemini API support on 503 overload and bounded retry: https://discuss.ai.google.dev/t/handling-429-503-errors-from-the-gemini-api/124640 .

The upgrade ZIP contains changed files only and excludes the state, output, rejected and reports directories and model/source registries. Preserve existing state and configured quota; merge customized settings. First run Validate project, then discovery-only (zero AI calls) and inspect topic_decisions; only run full when quota is sufficient. No output is guaranteed if every candidate lacks evidence, all models fail, or the final editorial quality gate rejects the article.
