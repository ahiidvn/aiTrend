# v3.3.3 — Editorial Substance & Publication Quality

## Baseline and incident

v3.3.2 generated a real Markdown article about GitHub's DNS redesign. The supplied `article(6).md` is machine_accepted, human approval pending, publication unconfirmed. Independent QA rated it 63/100; the score is a human-style editorial assessment, not a production API score. The exact original Markdown is retained in `tests/fixtures/incidents/v332-excelsior-article.md` for regression. The original run report, HTML, structured manuscript, evidence snapshot and model decisions were not supplied. Thus the original internal failure path cannot be proven. Source evidence used by the regression is explicitly synthetic paraphrase, not recovered production evidence.

Reference: [GitHub Engineering, Re-architecting GitHub’s DNS](https://blog.github.com/engineering/architecture-optimization/re-architecting-githubs-dns-building-a-simpler-more-resilient-stack/), dated 2026-12-28 in the source. The article leaves out important replication and testing mechanisms and has a dangling single-step workflow, raw citation IDs and a source-headline primary keyword. The changes are general, not topic-specific exceptions.

## Design and trade-offs

1. Source-first: `src/substance.py` uses contiguous normalized chunks of the collected primary document (>= 2200 normalized characters, production fresh/deep/adaptive/section-first). Each chunk is classified as core/context/out_of_scope with rationale. Core requirements carry exact <=20-word source excerpts and traceable named concepts. No silent truncation of the sweep. Source may already have been limited by collection; this is not crawling the whole website or all secondary sources. Short primary documents use existing gates with compact primary context preserved. The minimum three distinct explanations over two chunks is a conservative heuristic and may reject a narrow long source; monitor production outcomes.
2. Blueprint: the knowledge map is constructed independently of the writer's chosen outline. Assign each requirement once to section plans; pass relevant requirements to drafting. Whole-manuscript fallback remains independently audited.
3. Reverse review: after core quality passes, inspect each source chunk again, including excluded chunks. Verify knowledge relationship, conditions, limitations, section-specific reader value and actual traceable prose. Explicit negative verdicts and missing named concepts block release. Headings, fenced code and metadata cannot count as prose. Retry only pure contract errors within the group; preserve substantive negative findings for the same identity. Audit identity binds exact article, topic, evidence and knowledge map. Model semantic judgment remains probabilistic, not a formal entailment proof or guarantee of all source concepts.
4. Bounded repair: target affected blocks with source context, preserve already present named concepts, require progress on missing terms. Existing local validations, score floors, independent release, prompt trials and final integrity remain mandatory. This adds bounded source map/review groups (at most six chunks per request; further split for configured input size). It may increase request/token/runtime use. No new quota or budget bypass.
5. Publication: a citation marker is rendered as a numbered link only if it maps to a known source and locally grounded claim/approved audit evidence. Preserve literal code; block unknown or unsupported markers and visible leaks in Markdown/HTML. Workflow closure recognizes explicit dangling transitions and nonexistent numbered steps; review still checks semantic completeness. Do not require a workflow for conceptual articles. Source metadata alignment removes visible-content mismatches and labels the editorial lane, without filtering discovery or inventing search volume. Voice, information gain and practical usefulness remain semantic model judgments supported by prompts and existing independent review.
6. Artifact acceptance: write exact structured manuscript, bind both reader files to SHA-256 hashes, replay source/strict/integrity records and re-render the approved manuscript offline. A report PASS alone is not sufficient. Hashes detect divergence, not cryptographic authorship or external truth. The checker targets the default production policy and requires human review. Keep fresh-only, no auto Blogger, no cross-run editorial reuse, no history/quota reset.

## QA backlog disposition

| Item | Implementation / limit |
|---|---|
| DEV-01 source-to-article | Implemented for long collected primary text; short source uses existing review |
| DEV-02 knowledge inventory | Implemented, grounded map and exact requirement IDs |
| DEV-03 semantic depth | Enhanced independent section-value assessment; not a proof |
| DEV-04 technical relationships | Source requirement and semantic reverse review, not a general ontology |
| DEV-05 workflow closure | Explicit transition/step checks and targeted repair; semantic cases rely on review |
| DEV-06 reader intent | Existing checks preserved and reverse review strengthened |
| DEV-07 citation rendering | Grounded local mapping, safe reader links, code preserved |
| DEV-08 false acceptance | Exact original Markdown negative fixture; reconstructed manuscript/evidence |
| DEV-09 information gain | Semantic section comparison; no universal quantitative measure |
| DEV-10 editorial contribution | Strengthened prompts and independent semantic assessment |
| DEV-11 natural Vietnamese | Strengthened editorial instructions; requires human QA |
| DEV-12 SEO intent | Visible-content primary keyword alignment; no search-volume research |
| DEV-13 semantic keywords | Remove absent named metadata values; long-tail lexical heuristic |
| DEV-14 editorial routing | Explicit lane label only; discovery scope unchanged |
| DEV-15 content-aware structure | Optional workflow, truthful single-step heading, reject dangling steps |
| DEV-16 publication QA | Structured manuscript, exact hashes, offline replay/render and negative tamper test |
| DEV-17 runtime | src/ai.py byte-for-byte unchanged, same free-tier and quality limits |
| DEV-18 human acceptance | Pending real run and independent review; no offline certification |

## Deployment / acceptance

Overlay ZIP to repository root. Do not overwrite config/state/workflows/secrets or reset quotas. Update AI_TREND_EXPECTED_VERSION to 3.3.3 if used. Run Validate project, then full/max_articles=1 with no topic filters and default fresh_only/deep/adaptive/section_first. Run `python -m src.qa_acceptance reports/<run-id>.json` on the same run's artifacts. Provide the complete output directory and report/state to QA; inspect knowledge_maps, source_substance_audits, quality gate, provider telemetry and full source coverage. A machine-accepted result must still be independently reviewed against source and reader value. Track readiness per run, human approval per ready item, time/requests/tokens per approved article and false acceptance/rejection. Do not use the old rejected article as editorial input in later runs. Freeze broad changes until the new production evidence is reviewed.
