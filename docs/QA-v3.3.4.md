# QA verification — v3.3.4

## Execution results (offline; simulated provider)

| Execution | Result |
|---|---:|
| Full regression suite after architectural upgrade, before final section knowledge-preservation guard | 550 passed in 136.42s |
| Final delta regression after guard and distributed-growth prompt adjustment | 53 passed in 26.41s |
| Additional final safety controls: targeted replacement, unauthorized target, cooldown recovery | 3 passed in 0.95s |
| Compile check final `src/` | PASS |

These are separate, overlapping runs, not 606 unique tests. Final source adds one narrow knowledge-preservation test after the full run; the final targeted runs cover the late changes. The full suite was not rerun as a single execution after this last guard. All previous test files are retained. Three prior tests update expected behavior to typed access repair, safe independent append retention and bounded cost-aware waiting; the substantive release checks are retained. The existing long-source integration fixture uses the new KnowledgeSelection schema and adds a fault-injected variant.

## Production incident evidence and regression

- `tests/fixtures/incidents/v333-run-52931040130-1.json`: selected exact records from production v333. The fixture includes observed quality/depth measurements, knowledge maps and source excerpts as reported, Blueprint failures, provider attempts and scheduler decisions. It does not contain complete actual source text or manuscripts.
- `test_convergent_editorial_v334.py`: direct checks of both actual depth stalls, candidate budget runway, overlong observed excerpts on reconstructed evidence, disjoint schema, targeted record recovery, three-of-four-section Blueprint and missing assignment repair, retry digest protection, explicit human review and preservation of existing knowledge.
- `test_editorial_substance_v333.py` combined fault variant: actual pipeline with synthetic source/article/review and provider. Initial foreign evidence ID is repaired only for the affected chunk, valid siblings retained. Missing Blueprint assignment is repaired without monolithic fallback; simulated 503 at research, prewrite and first section batch is recovered within same run. Actual validators and artifact export execute; assert one ready article, substance and strict release audit pass, fresh-only, output validation, and tampered HTML rejected.
- Exact rejected Excelsior Markdown v332 retained as negative fixture; source passages reconstructed. Optimistic reviewer does not bypass missing concepts, workflow closure or citation errors. Historical positive and negative tests for safety, score floors, strict release, prompt trial, integrity, deduplication and quota remain in suite.

## Status of QA acceptance items

| AT | Evidence |
|---|---|
| 01–04 | Actual reported overlong excerpts tested against reconstructed source; strict scoped registry, invalid-ID control, disjoint classification and targeted recovery. Correct ID alone does not prove meaning. |
| 05–06 | Unit repair of 3/4 slots and missing assignment; combined fault variant repairs assignment and continues section-first. |
| 07–09 | Both production measurements replayed through actual planner and queue policy; focused growth/append/patch regression. Full production n8n/DeepSeek manuscript replay is not possible from supplied report. |
| 10 | Existing patch and updated append regression; authorized independent edits may survive invalid sibling; no safety bypass. |
| 11–12 | Existing quota, Retry-After, circuit, virtual-clock continuation and fallback tests; live request timeout and observed cost savings not established offline. |
| 13 | Actual candidate-budget inputs; extension with runway and negative no-runway/no-slots cases. |
| 14 | Typed access patch regression preserves existing findings and verifies correction. |
| 15–16 | Existing negative article, evidence and fabricated-claim regression. |
| 17–20 | Combined positive pipeline, independent gates, ready md/html, tamper detection, fresh-only and explicit review state. Synthetic provider; no real production acceptance. |

## Release verdict

Offline code regression: PASS for executions described above. Production readiness: candidate for deployment, NOT production accepted. No Gemini calls, live source retrieval, GitHub Actions execution, actual account quota verification or Blogger publication was performed for this upgrade. No claim of 100% run yield or human approval. Production acceptance requires an actual run generating a ready artifact and independent QA of the exact article/evidence. The full implementation boundaries are in CONVERGENT-EDITORIAL-v3.3.4.md.
