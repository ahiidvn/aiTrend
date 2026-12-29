# v2.2 — Editorial Value & SEO Quality

## Upgrade existing v2.1 / v2.1.1 repository

Extract `AI-Trend-Blog-Intelligence-v2.2-editorial-upgrade.zip` directly into the existing repository root and replace matching files. The archive includes complete `prompts/`, `src/`, `tests/` (including isolated test configuration), README, the v2.1.1 CI hotfix workflow and documentation. Review diffs if you customized source files. It does not contain or replace production `config/`, `state/`, `output/`, `reports/`, `rejected/`, `requirements*.txt`, generation workflow, model list or source registry. Preserve your API key and configured model order, quotas and article history. No new dependencies or secrets are required. Do not reset state or quota. Use a fresh Validate workflow on the new commit; then run `full` with `max_articles=1` when the quota allows. No live API key is required for validation. This upgrade assumes the v2.1 data/state schema and generation workflow already exist; if you have v1 or v2.0, upgrade to v2.1 first.

## Editorial design

- Eight prompt files: shared editorial standard, per-content-type contracts, research brief, draft, review, revision, repair and retained topic-analysis prompt (legacy; current Python shortlist does not call it). Shared instructions appear once per request, not once per concatenated prompt. Different contracts cover product analysis, tutorial, troubleshooting, comparison, explanation, news, AI prompt and multi-step workflows.
- ResearchBrief must identify audience, reader problem, distinct angle, concrete reader outcome, at least two distinct questions, four distinct outline sections, scenario, verification plan, SEO keyword/intent, risks, excluded claims, and at least three grounded, distinct findings. Avoid overclaiming source coverage. A prompt workflow requires an explicit product goal, stages, transferable outputs and acceptance checks.
- Source context uses a bounded head plus relevant contiguous excerpts selected from the remaining *collected* text. For review/repair, every known source quote found outside the head is kept with surrounding context. Quotes are never assembled across passages. The full collected evidence is still used to check verbatim excerpts. Collection length, HTTP safety rules and source registry are unchanged; this is not retrieval of an entire site or independent live verification.
- Five mandatory AI stages retained: research, draft, review, mandatory revision, final review. The existing research correction and final repair budget are retained. No extra mandatory AI request; more detailed prompts and responses can consume more tokens and time. Existing conservative budget accounting still limits requests/payloads; large responses may be deferred if the whole required context cannot fit. Source context cannot remove provider outages or guarantee an output on every run.
- `Review` requires score rationale for all eight categories and six explicit reader-value checks (answer completeness, specific analysis, actionable value, coherent structure, natural language, faithful metadata). A failed check, unresolved blocking issue, missing rationale, factual/originality failure or score floor causes rejection or a bounded repair. Reviewer checks are AI assessments, not objective proof of accuracy or utility.
- Deterministic `content_audit` measures prose separately from fenced code and standalone prompt payloads; rejects material repeated long sentences, near-identical long paragraphs, inadequate explanatory prose, and a meta description identical to title. Generic headings, potential boilerplate phrases, exact keyword repetition or absence and duplicate labels are warnings; exact keywords, density and character targets are not hard SEO ranking rules. Heuristics can have false positives/negatives; read the article and audit in context.
- Final keyword/intent and reader questions from the brief go into metadata. Internal-link candidates are based on the final article, Vietnamese-to-ASCII slug terms and verified same-host post URLs. Same existing slug in sitemap is surfaced as a review warning (not proof of cannibalization); do not fabricate links. Citations point to actual source URLs, and known published/updated/access dates are distinguished. HTML remains a Blogger body fragment from the same Markdown content, with no automatic publication.

## Quality floors

The default overall threshold stays 90/100. Existing four floor settings are unchanged. Four new settings have defaults in `src/config.py`, so no edit to your production YAML is required:

| Criterion | Maximum | Default minimum |
|---|---:|---:|
| Accuracy | 20 | 18 |
| Sources | 15 | 12 |
| Depth | 15 | 12 |
| Utility | 15 | 12 |
| Originality | 10 | 8 |
| SEO / search intent | 10 | 8 |
| Vietnamese | 10 | 8 |
| Formatting | 5 | 4 |

Optional keys to override the four new defaults in `config/settings.yaml` (merge, do not replace your settings file):

```yaml
min_originality_score: 8
min_seo_score: 8
min_vietnamese_score: 8
min_formatting_score: 4
```

These raw score floors apply even when configured quality weights make the total high. All six reader-value checks and existing safety, claim/evidence, duplication and output validation gates must also pass. Do not lower thresholds solely to force an article. A failed article is saved under `rejected/` as `draft.json` and quality/research reports; `output/` remains reserved for drafts awaiting human review. An unchanged topic rejected under an older editorial version can be reconsidered by v2.2; published/ready history remains protected.

## Output and review

- `article.md`, `article.html`, `metadata.json`, `sources.json`, `research.json`, `quality-report.json`, `quality-report.md` remain the same output set. New metadata includes `editorial_version`, actual SEO keyword, questions, and cited source URLs. Review Markdown adds score floors, score explanations, reader-value checks, audit metrics and brief summary. The execution JSON includes gate flags and individual blocking errors. Compare draft/final/repair scores in `review_rounds` and check `gate_errors`; `deterministic_errors` specifically lists checks by code.
- Model stage cache is keyed by prompt, schema, input, model and output limit. The new prompt/schema invalidates old stage cache entries naturally. Existing history/quota/pending are preserved, but an in-progress v2.1 article may restart its editorial stages. Subsequent v2.2 runs can resume cached stages if evidence, input and model match. No cache reset is required.
- Before publishing: read the whole article, manually verify important claims and prices/availability in primary sources, run proposed steps or mark them as untested, inspect the title and description in Blogger, preview desktop/mobile, verify all links, and update an existing article rather than creating a duplicate when relevant. `awaiting_human_review` does not mean verified by a person.

## SEO references

The rules prioritize people-first original value, transparent sourcing, accurate descriptive titles and snippets, not high-volume AI content or artificial keyword density. See:
- https://developers.google.com/search/docs/fundamentals/creating-helpful-content
- https://developers.google.com/search/docs/fundamentals/using-gen-ai-content
- https://developers.google.com/search/docs/essentials/spam-policies
- https://developers.google.com/search/docs/appearance/title-link
- https://developers.google.com/search/docs/appearance/snippet

50–65 and 140–155 characters remain editorial targets, not mandatory Google limits. Google may generate a different title link/snippet. The project cannot guarantee indexing or ranking.
