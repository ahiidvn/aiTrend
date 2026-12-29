# v3.1.0 packaging hotfix - complete code overlay

Fixes `ModuleNotFoundError: No module named 'src.review_reference'` caused by applying the incremental v3.1.0 ZIP to a repository missing some v3.0.5 files. Includes the complete v3.1.0 `src/`, `prompts/`, and `tests/` trees, including test configuration fixtures. Application version and editorial behavior remain 3.1.0; this is a packaging correction, not a change to scoring or validation.

Extract into the root of the existing aiTrend repository, allowing replacement of these three directories' files. Commit all changes (including new files). Keep production `config/`, `state/`, `output/`, `reports/`, `rejected/`, `.github/`, and existing dependency manifests. This overlay assumes a functioning v3.x project with the existing requirements installed; it is not a standalone installation. Test fixtures under `tests/fixtures/config/` are not production settings.

Validate with `python -m src.main --mode validate` and `python -m pytest -q`, or use the existing Validate project workflow. `editorial_run_policy: fresh_only` remains the default: every full run discovers new evidence and does not resume old drafts.
