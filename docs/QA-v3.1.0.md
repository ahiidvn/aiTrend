# QA — v3.1.0 Fresh Discovery

- `python -m compileall -q src tests`: passed.
- `python -m src.main --mode validate`: configuration/state validation passed, without live API calls.
- `python -m pytest -q`: 280 passed in 27.81s; 270 inherited tests and 10 new fresh-only regressions.
- All Gemini and HTTP integration test responses are synthetic. A test-only virtual provider clock in `tests/conftest.py` advances rate-limit waits without spending wall-clock minutes. It does not change application quota/health logic or production configuration. Historical recovery tests explicitly use the legacy policy via their isolated fixture configuration.

New regressions cover default fresh policy despite old refresh setting; source cache and pending URL exclusion; failed source not substituted by stale registry; new signal ranking; cumulative star count not mislabeled as current trend; stale anchor/related evidence rejection; old response cache isolation and same-run cache behavior; no restoration of matching previous audit; new draft/output in presence of old matching checkpoint; no pending backlog after interruption; and complete deep/adaptive mock article export with text trial and integrity audit. (Some cases exercise multiple assertions.)

The supplied ZIP does not contain production config, quota or state files, source indexes, previous articles, checkpoint contents, secrets or generated outputs. It is an incremental upgrade for v3.0.5. No real Gemini request, current Internet scan or GitHub Actions run was performed during this validation. Live source coverage, availability, topic quality and ready article generation still need confirmation from actual execution.
