# QA v2.7 — Editorial Depth

- Baseline: v2.6, 171 regression tests. Legacy test config only for old expectations; production defaults to deep.
- 14 new tests: default profile, real prose counting, representative shallow sample, four worked prompt specifications, short commands, source URL scope, extraction and context, targeted patch, invalid patch, traceable depth/answer assessment, deep pipeline export, high-score rejection, repaired article export, compact revision feedback.
- Full run: `185 passed in 10.47s` (local isolated Python; mocked Gemini). No live network or real provider quality asserted.
- Actual sample supplied by user: 679 prose units, 0/6 developed sections, AI prompt lengths 43/42/40, five blocking depth categories. This is a structural assessment, not verification of MoneyPrinterTurbo facts.
- Separate sample prompt workflow: four manually authored prompts, 353/388/405/404 units of field content; all pass deterministic six-field contract. Not executed or certified by Gemini; not part of an auto-generated article.
- Existing source, fact verification, quality floor, state, quota, model selection, manual approval and safe rendering rules are retained. This upgrade adds conservative editorial requirements, and can increase output token consumption and the number of editing rounds. A model can still misjudge semantics; independent human review remains necessary.
