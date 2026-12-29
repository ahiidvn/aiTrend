# QA report — v2.0 / 29 December 2026

## Executed locally in the build environment (no Gemini calls)

| Check | Result |
|---|---|
| Python syntax compile and YAML parsing | PASS |
| Config/state validation, default model list | PASS |
| Preflight with API key present and blank confirmation | Expected exit 1; explicit diagnostic, no quota reservation |
| Preflight with dummy key and confirmation true | Expected exit 0; no API calls |
| Automated pytest suite | 70 passed |
| V1 regression and V2 mocked end-to-end research → draft → critique → revision → final review | PASS |
| Ordered pool, 404/503/429, model-specific vs shared quota, persisted budget, cache | PASS |
| Independent sources, syndicated text, grounded brief, publisher coverage, quality floors | PASS |
| Multi-step prompt export, Markdown/HTML parity, readable report | PASS |
| Shell syntax, ZIP integrity | Checked at packaging |

Python 3.13.5; pydantic 2.13.5; PyYAML 6.0.3; bs4 4.14.3; defusedxml 0.7.1; markdown-it-py 4.2.0; pytest 9.0.2. Preinstalled bleach 4.1.0 is older than declared >=6.2. The tests above used that preinstalled version. CI installs the declared dependencies and runs the same suite, but this clean dependency set was not installed/tested here. google-genai is not installed in this environment. No actual API key was provided. No live inference, actual usage quota, GitHub-hosted runner, Blogger rendering, or source network reachability was tested. Mock tests verify structural/operational logic, not actual article editorial quality or fact accuracy.

## Document checks and engineering choices

- Gemini pricing and model documentation (29 Dec 2026): https://ai.google.dev/gemini-api/docs/pricing and https://ai.google.dev/gemini-api/docs/models. The seven requested models are listed with Standard Free Tier text input/output; actual API access and structured output must be verified per project with smoke-test. See https://ai.google.dev/gemini-api/docs/rate-limits.
- GitHub vars context returns empty strings for unset variables: https://docs.github.com/en/actions/reference/workflows-and-actions/contexts#vars-context. V1 reserve required FREE_TIER_CONFIRMED=true; the screenshot shows it empty. This is the likely root cause, not proof of an invalid key. V2 preserves explicit Free Tier confirmation, adds preflight and a manual confirmation checkbox.
- Source documents include public official prompt guides, GitHub Search API and HN Algolia search (https://docs.github.com/en/rest/search/search and https://hn.algolia.com/api). Several default registry endpoints were checked in public documentation; not all runtime feeds/robots policies could be probed here. 31 entries are configurations, not 31 guaranteed available domains.
- Evidence coverage, publisher grouping, excerpt matches, factual review, topic scores and repeat detection are heuristics. AI review is not equivalent to an independent human fact check. Stars and HN points are observed popularity proxies, not actual prompt usage. Multi-step prompt samples are not executed automatically.
- Defaults changed to 90/100 quality, 2 independent publishers (3 without official evidence), 18/24 internal request limits, five per-article stages and bounded repair. More requests than V1 may reduce output count; intentionally prefer quality.
- No billing-check API integrated; confirmation is user attestation. No paid fallback, no API-key rotation, no guarantee of zero GitHub costs. Quota safety favors conservative reservation on interrupted runs.
- Preserve prior state/output during migration. No user-specific prior state was provided for live migration verification, but state format remains compatible and the unit tests check persisted state.
