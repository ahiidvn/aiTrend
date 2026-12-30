# QA v3.2.3 — Developer regression report

## Results

- Full pytest suite in one process: **357 passed in 55.38s** (339 inherited + 18 new). No live Gemini key, external product execution or production state was used. Test-only configuration and provider replies were isolated from runtime settings. The mock provider clock advances by at least one microsecond to avoid a sub-resolution wait loop.
- New regression tests: **18 passed in 2.87s**. These exercise independent risk inventory, fabricated metrics, exact source anchor binding, retained negative decisions, duplicate/unknown review IDs, restricted access and scope repair, output-token benchmark extrapolation, source-tail preservation, related products, RSS inline code and code block fidelity, RSS coverage, official document scope, history lifecycle, flexible blueprint, local formatting diagnostics, duplicate prose, and full mock section-first-to-Markdown/HTML export with evidence snapshots.
- The successful mock end-to-end test verifies the new risk decision, digest, final integrity and artifact creation. It does not certify factual quality of a live Gemini response or actual product behavior.

## Read-only incident replay

Original user data: `article(4).md`, `published-posts(1).json` (37 records), report `52694167907-1.json`, state(10). The original Gemini evidence snapshot was not available. A synthetic source passage was used to model the explicit Titanium restricted-access condition and the Helium output-token benchmark from the QA issue; this is not a live Google source verification.

- 18 candidate risk passages detected independently from the old manuscript with this synthetic scope fixture.
- Access-conflict cues in section_2, section_4, section_5 and conclusion.
- Real published index: two directly related products identified, Gemini Titanium (sections 2, 4, 5) and Nano Banana 3 (section 3). The unrelated Google Core Update is not selected by the entity-aware related-post detector.
- Four possible repeated-idea pairs, two within section 3. These are lexical cues for semantic review, not proof of plagiarism or a definitive count of repeated ideas.
- The original article is not repaired, published or queued for a new run. No production state is modified by this replay.

## Release limitations

Original DeepSeek rejected draft and historical source snapshots were unavailable. The exact malformed URL/HTML causing that rejection was not reproduced; diagnostic improvements and targeted repairs are tested instead. Source access/benchmark detection is conservative and incomplete; exact excerpts and matching numeric values alone do not prove entailment. Related entities are lexical candidates for semantic novelty assessment, not a universal embedding index. The existing Gemini reviewer remains model-assisted (same model may be used if no other configured free model is available). The new gates can reject a manuscript when evidence is missing; they never force an unsafe ready output. Live discovery, model rate limits, quality, time and token usage require a real GitHub Actions run on the user's confirmed free-tier configuration. Do not use a successful mock as proof that a new live article is ready for publication.
