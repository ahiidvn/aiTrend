# QA v3.1.1

- Python 3.13.5, offline environment, synthetic providers and virtual rate-limit clock inherited from the full test suite.
- All 280 inherited tests and 15 new tests: **295 passed in 32.06s**, verified in pytest output. The container command returned a timeout status while the completed pytest log was written; the log includes the full 100% progress and pass summary.
- New tests: modern CLI syntax (7 parameter cases), explicit install requirement vs workflow deployment, format-only normalization, same-family partial repair, invalid sibling rejection, redundant edit pruning, reject relabelling/depth regression, fresh integration export after two patches, rejection diagnostics.
- Live Gemini responses, actual GitHub runner, exact v3.1.0 rejected manuscripts and their full report are not available for this verification. No live success claim. No project dependency upgrade was performed.
