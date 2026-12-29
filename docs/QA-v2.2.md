# QA report — Editorial Value & SEO Quality v2.2

## Executed checks

| Verification | Result |
|---|---|
| Existing v2.1.1 tests retained/adapted to new response schemas | 85 passed |
| New v2.2 editorial regression cases | 22 passed |
| Total pytest suite | **107 passed** |
| Full suite with inherited false confirmation, invalid model override, one-request override and synthetic existing production quota of 19 | 107 passed |
| SHA-256 of simulated production state before/after suite | Identical |
| SHA-256 of simulated existing CI Job Summary before/after suite | Identical |
| Offline CLI configuration/state validation without credentials and false confirmation | PASS |
| Python syntax compilation | PASS |
| Workflow YAML parse and commit shell syntax | PASS |

## New regression coverage

- Concrete research outcome and distinct questions; reuse of the same evidence excerpt; required structured review/brief fields.
- Source quote outside the initial prefix remains present in context; relevant later source passages are contiguous; total context respects configured conservative budget.
- Material repeated sentences, near-identical paragraphs, artificial length from fenced code/prompt text, title duplicated as description; exact keyword mismatch only warns; normal synthetic article passes deterministic audit.
- Six reader-value checks, reason required for each score, high total score cannot bypass a blocking quality issue; separate SEO, Vietnamese, originality and formatting score floors.
- Mocked multi-stage pipeline tests exercise the bounded repair path for high-scoring articles without actionable value. A failed final check saves only rejected draft/report; a successful final check produces Markdown/HTML and improved quality/metadata files. No extra mandatory request for accepted five-stage path (existing pipeline tests).
- Internal links use final Vietnamese keyword and ASCII slugs, exclude same-slug existing permalink, ignore a redirect to homepage, and reject ready export with blocking errors.
- Existing incident tests still exercise 45/46 synthetic evidence items and three HTTP 503/504 failures before five mocked editorial calls; resume tests verify cache reuse for unchanged new-version inputs. These do not reproduce the real collected sources or actual AI responses.

## Environment and limitations

Tests were executed in the build environment, Python 3.13.5 with preinstalled pytest 9.0.2, pydantic 2.13.5, markdown-it-py 4.2.0, PyYAML 6.0.3, BeautifulSoup 4.14.3, Bleach 4.1.0 (older than the project's declared >=6.2), and no google-genai installed. No new dependencies. GitHub validation installs declared dependencies. No live Gemini API request, source fetching, GitHub runner execution or Blogger preview was performed; no API key or actual v2.1 repository state was supplied. The suite uses synthetic articles and mock reviewer judgments, so it verifies enforcement and workflow behavior, not actual article quality, independent fact-checking, ranking or publishing success. The SEO references were checked against Google Search Central, but the production model list and source registry were intentionally not changed or reverified. Existing quota and model safety policies remain unchanged.

The upgrade modifies the prompt and response schema, so previously cached v2.1 editorial stages may need to be generated again; history, pending topics and quota remain intact. Prompt length and review output can increase token usage. The stronger gate may legitimately reject more articles; it never bypasses quality checks to guarantee output. Actual editorial decisions remain subject to human review.
