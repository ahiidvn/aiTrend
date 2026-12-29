# QA v3.0.2

- Reconstructed v3.0.1 by applying the published upgrade packages in sequence to the v2.1 base. Baseline: 214 passed.
- Final suite: 229 passed in 22.11 seconds (214 inherited tests, 15 new tests). One inherited test explicitly configures the single-candidate policy to isolate audit recovery.
- `python -m compileall -q src tests`: passed.
- `python -m src.main --mode validate`: passed with reconstructed production configuration. No live credentials or provider API used.
- Actual uploaded state: the final rejected Cursor Article was located by its exact canonical SHA-256 digest: 97e0eef00dfc9e123773526eddf981d8c1647180102ad951fe677bc5fab9a1fc. The recorded mixed integrity errors select workflow step 1 for targeted repair. No repaired live article is claimed.
- Mock end-to-end checks: a first candidate rejected at integrity does not prevent the next candidate from producing both Markdown and HTML; published duplicate detection prevents a Gemini request before writing and prevents ready export even if a simulated revision introduces a duplicate slug; targeted workflow repair retains the narrative and re-runs integrity.
- Live ahi.id.vn feed, sitemap and homepage were inaccessible from the available browsing environment. RSS/Atom HTTP behavior tested with fixtures, not verified on the live site. No live Gemini or GitHub runner tests.
- The original uploaded state and run report are read only; the upgrade archive deliberately excludes production data and configuration.
