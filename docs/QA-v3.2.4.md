# QA v3.2.4

Incident regression: `tests/fixtures/incidents/v323-run-52702105041.json`, `tests/test_editorial_completion_v324.py`.

The incident fixture uses selected diagnostics and risk records from the supplied v3.2.3 report. Evidence passages and provider responses in tests are synthetic unless explicitly copied from the report. No live Gemini invocation or external product execution. Tests cover exact risk record repair, persistent negative decisions, wrong metric rejection, compact context preservation, true request-byte ceiling and risk batching, duplicate headings, tiny padding, command repair, end-to-end ready export after claim/risk repair, and fallback to an additional current-scan candidate. Existing test suite is retained. Model identifiers and quota settings are not reverified against the live provider in this release.

## Release verification

- Full suite from independently extracted release archive: `python -m pytest -q` — **370 passed in 85.31s**, exit 0 (357 retained, 13 new).
- New incident tests alone: 13 passed in 7.83s.
- `python -m compileall -q src tests` — passed.
- Offline CLI `validate` against isolated test configuration and `AI_TREND_EXPECTED_VERSION=3.2.4` — exit 0.
- ZIP CRC and byte-for-byte verification of packaged files — passed. Only documentation was updated after the extracted-package test.

An initial regression run caught two cases of over-broad workflow repair; routing was narrowed, both individual tests passed, and the complete final suite passed. A test fixture for payload recovery was also made to contain an explicit deterministic metadata defect so the negative test checks a real blocker rather than assuming all repeated synthetic phrases are detected.

Limitations: test environment Python 3.13.5, simulated provider; no production Gemini credentials, no live GitHub Actions run, no source snapshots/manuscripts for the original incident. Tests verify actual local rendering/validation and pipeline orchestration, not live article quality or provider availability. The installed test environment has bleach 4.1.0; production dependency installation is not exercised by these tests.
