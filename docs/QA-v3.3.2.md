# DEV verification — v3.3.2 Provider-resilient Execution

## Scope

Baseline: exact v3.3.1 overlay ZIP, verified against its delivered SHA-256. Report 52911191222-1 and state snapshot immediately preceding it (20261231-045538) supply the incident fixture. The fixture contains relevant quota/health/rate windows and report telemetry; no real key, production config, or full prior state in overlay. The original report does not contain raw Google responses or Retry-After headers. All successful provider responses in tests are synthetic; no live request was made.

## Results

- Full inherited suite (first regression): 510 passed in 151.02s, exit 0.
- New incident suite: 20 passed in 6.53s, exit 0.
- Final full suite (source freeze): **530 passed in 135.56s**, exit 0. Includes 510 unchanged inherited test cases plus 20 new cases. No test files from v3.3.1 modified or removed.
- New test module: `tests/test_provider_continuation_v332.py`.
- New incident fixture: `tests/fixtures/incidents/v331-run-52911191222-1.json`.

## Regression coverage

| Scenario | Verified result |
|---|---|
| DeepSeek production sequence: 503, success, success, success, 503 | Same-stage retry with synthetic successful responses; no new research or model switch; 2 recovered calls, 11.5s virtual wait with fixed jitter; ledger increments by 6 calls / 4 responses |
| Two exact previous budget events | Waits of 120.22s and 120.64s admitted in separate replay scenarios without shortening waits or exceeding 480s total; 240s candidate cap can borrow to <=360s when progressed; empty reserve released |
| Transient codes 503/504/500/502/408 with HTTP Retry-After 180s | No call to same model before 180s when configured and runtime allow |
| RPC RetryInfo 180s above configured wait 150s | Safe deferral, no early retry; explicit cooldown survives new invocation |
| Legacy adapter Retry-After | Explicit 180s honored, compatibility path intact |
| Persistent 503 | Five consecutive errors open model/run circuit; bounded, no candidate switch wait |
| Queue reserve, total wait, deadline | Negative tests prevent taking a genuine reserve, exceeding 480s or deadline |
| Zero available wait but eligible live model | Admission succeeds without unnecessary wait |
| Shared or ambiguous 429 | No rotation to bypass common limit; persisted window honored across invocation |
| Typed 400 / daily 429 | No repeated unchanged 400; shared daily quota blocks further calls |
| Retry rounds disabled | Explicit zero honored, no retry |
| Candidate switch | No switch on same-model cooldown; only distinct immediately eligible model can justify alternative after bounded retries |
| End-to-end, production-shaped deadline and single model, three intermittent 503s | Real pipeline (synthetic provider/evidence/article/review) recovers research, prewrite, first draft section; each exact call retried, research/blueprint not rebuilt, creates 1 ready with article.md and article.html; strict audit and final integrity pass; `qa_acceptance.assess` passes; history count 1, pending 0 |

## Quality invariants

No changes to editorial prompts, source validation, quality floors, section generation, semantic repair, dedup, prompt trials, export checks or approval requirements. Changes in `src/content_audit.py` and `src/strict_release.py` are version markers only. Existing negative regression cases remain. Application v3.3.2 does not assert external truth based on synthetic output.

## Remaining limitations

DEV-10 admission estimates are advisory, not exact stage completion cost. DEV-05 continuation is in-place within current `ask`; no cross-stack/cross-run resume. Aggregate wait cap still 480s including local pacing. If mandatory delays exceed safe budget, deferral is correct. Circuit breaker may stop a model that later recovers; bounded behavior is intentional. Exact original evidence and provider payloads for incident are unavailable. No actual GitHub Actions run or Gemini credentials/config available here. Quality of live output and v3.3.1 semantic changes are unverified. No claim that production now generates articles or that every future run must succeed.

## Release acceptance

**Code: offline regression PASS. Production: NOT VERIFIED.** Deploy overlay, validate actual production config and Free Tier access, run full (max_articles=1, no topic filter) in a healthy quota window. Check version, new report, ready directory and `python -m src.qa_acceptance reports/<run-id>.json`. Review article manually before posting. Do not bump version solely because a run returns 0; triage whether provider, research, local, review, audit or export prevented output, using the exact incident artifacts. See PROVIDER-RESILIENT-v3.3.2.md for milestones and metrics.
