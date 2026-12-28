# QA report — 2026-12-28

## Actual executed checks

| Check | Result |
|---|---|
| Python syntax compilation (`src`, `tests`) | PASS |
| Configuration and initial state validation | PASS |
| Both workflow files parsed as YAML; required root keys checked | PASS |
| Git persistence shell script syntax | PASS |
| Automated pytest suite | **57 passed** |
| Mocked full pipeline: evidence → topic → writer → reviewer → Markdown/HTML/state | PASS |
| Mocked repeat run / rejected content / no qualified topics / discovery only / dry-run | PASS |
| URL, DNS, redirect, robots, XML entity, HTML safety checks | PASS (unit tests) |
| Mocked 401, 404 fallback, 429, JSON error, cache and budget tests | PASS |
| ZIP CRC verification and required file presence | PASS at packaging |

Execution environment: Python 3.13.5, Pydantic 2.13.5, markdown-it-py 4.2.0, BeautifulSoup 4.14.3, PyYAML 6.0.3, defusedxml 0.7.1, pytest 9.0.2. The environment had bleach 4.1.0 (outside the declared >=6.2 requirement); the sanitizer tests passed against that preinstalled version. The GitHub workflow installs the declared supported dependency versions and reruns tests. No claim is made that the exact clean dependency environment or a live Gemini SDK installation was tested here.

The tests use mock source responses and a mock Gemini client, so no API quota was consumed and no synthetic article is bundled as a real article. Source registry, model availability, usage, policy and markup must still be verified in the intended environment.

## Not verified live

- DNS and outgoing HTTP requests were unavailable in the build environment; direct RSS/API probes failed at DNS resolution. Feed URLs were selected from documented public locations or established official endpoint patterns, and live endpoint/robots/terms verification is required before use.
- `google-genai` was not installed in the build environment and could not be fetched from PyPI. The adapter is based on the documented SDK API; run GitHub CI and a manually requested `smoke-test` before full generation.
- No actual Gemini API key, project billing state, provider-specific quotas, source availability, generated article quality, GitHub permissions, branch protection, scheduled workflow or remote git push were exercised.
- GitHub workflow YAML was parsed locally, not submitted to GitHub's own workflow validator. The runner must confirm action/dependency compatibility.
- Blogger preview with the target template was not performed. The HTML fragment was checked structurally and for Markdown text consistency. Review desktop/mobile before publishing.
- AI-assisted evidence checking is not proof of factual accuracy, and similarity/SEO heuristics are not comprehensive semantic research, search volume analysis or ranking guarantees.

## Recommended first-run order

1. Validate project (CI, no API quota).
2. `dry-run` (config/state only).
3. `discovery-only` (verify source health, robots and permitted use).
4. Confirm project is on unbilled Free Tier and configure actual limits.
5. `smoke-test` with the configured key.
6. `full` with `max_articles=1`, human review and Blogger preview.
