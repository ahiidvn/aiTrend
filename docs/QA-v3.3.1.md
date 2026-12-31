# DEV verification - v3.3.1

## Scope

Baseline v3.3.0 package checksum matched the supplied SHA-256. Incident run: `52902605943-1`. This is an engineering verification, not production acceptance or a human editorial approval. The selected exact report records are retained in `tests/fixtures/incidents/v330-run-52902605943-1.json`. Original manuscripts, original full evidence and all per-request registries were not available, so the incident tests use the recorded passages and minimal reconstructed fixtures; they are not a full replay of the live run.

## Targeted results

`python -m pytest -q tests/test_convergent_release_v331.py`: 24 passed. See `v331-incident-tests.log`.

| Production failure or regression | Observed offline result |
|---|---|
| DeepSeek and n8n exact action records | Narrow setup/build recognition no longer fails READ_TO_WRITE; unsupported effect assertions still fail |
| Privacy rationale backed only by safety notice | Rejected; uncertain source does not establish no-collection guarantee |
| Gate whitespace and contradictory locators | Whitespace normalized; wrong block remains rejected |
| Opinion wrapper around factual assertion | Exact material clause remains subject to coverage |
| Niels block-based recovery ranking | Admitted for bounded repair; Caveman 75 remains excluded |
| Remote script execution chain | Hazardous variants detected; safe independent commands not misclassified |
| 367.11s wait and drained completion queue | 112.89s available under original combined cap; recorded waits fit without quota reset |
| Provisional semantic patch citation defect | Scoped citation recovery, unchanged unrelated blocks, validated commit |
| Repeated material record defect | Equivalent retry stopped and located repair target retained; audit not passed automatically |
| Integrated same-run correction and export | Real pipeline/validators and qa_acceptance invoked with scripted provider responses; both ready files produced after correction |

The integrated test is not an actual Gemini or product execution. Test code must not be deployed as a replacement reviewer or used to manufacture production approval.

## Remaining acceptance requirements

- Run the existing GitHub Actions validation and then a genuine full run with the configured Free Tier models and fresh-only policy. Keep production quota/history/settings intact.
- Verify ready artifacts and all mandatory gates using `python -m src.qa_acceptance reports/<run-id>.json`; check article and sources independently before publication.
- Inspect convergence, material escalation, semantic transaction diagnostics, and wait reserve telemetry; compare contract failure and request counts to the baseline only with comparable workloads.
- DEV-13 retains the combined wait hard caps; pacing is an admission estimate, not a full quota-aware completion guarantee. DEV-14 is prompt/evidence-first reinforcement, not a new research architecture. DEV-15 narrows requests and reuses exact valid records, not a complete provider wire-schema redesign. DEV-18 remains open until a real run and human review.
- Static script/effect/privacy detection is intentionally bounded; no universal semantic entailment, shell safety, product execution, or originality guarantee is implied.

No quality floor or release criterion was lowered. No prior-run manuscript, audit, or pending topic is restored. No paid model fallback, secret change, production state mutation, live publication, or live Gemini validation was performed.

## Final combined regression

`python -m pytest -q` on the final v3.3.1 code: **510 passed in 95.22 seconds**, exit code 0. This includes 486 inherited tests and 24 new incident/regression tests. See `v331-final-tests.log`.
