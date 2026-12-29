"""Regression tests for v2.1 CI failures on a repository with live state."""
import json
import os
from pathlib import Path
import shutil
import pytest
from conftest import build_test_root, RUNTIME_ENV
from src.main import main
from src.config import ROOT, load_config
from src.storage import State


def test_fixture_ignores_populated_production_state_and_custom_settings(tmp_path):
    project = tmp_path / 'project'
    shutil.copytree(ROOT / 'prompts', project / 'prompts')
    (project / 'state').mkdir()
    (project / 'config').mkdir()
    (project / 'config/settings.yaml').write_text('max_requests_per_day: 1\n')
    production = {'version': 1, 'history': [{'title': 'Existing article'}],
                  'pending': [{'id': 'existing'}], 'sources': {}, 'processed': {},
                  'quota': {}, 'cache': {'existing': {'data': {}}}}
    path = project / 'state/state.json'
    path.write_text(json.dumps(production), encoding='utf-8')
    live = State(project)
    live.quota().update(requests=19, tokens=67575, blocked=True)
    live.save()
    before = path.read_bytes()
    test_root = build_test_root(tmp_path / 'isolated', project)
    state = State(test_root)
    assert state.quota()['requests'] == 0 and state.quota()['blocked'] is False
    assert not state.data['history'] and not state.data['pending'] and not state.data['cache']
    assert not hasattr(load_config(test_root)[0], 'max_requests_per_day')
    assert path.read_bytes() == before


def test_ci_does_not_inherit_runtime_variables():
    assert all(name not in os.environ for name in RUNTIME_ENV)


@pytest.mark.parametrize('confirmation', [None, '', 'false'])
def test_validate_works_without_live_credentials(root, monkeypatch, capsys, confirmation):
    if confirmation is not None:
        monkeypatch.setenv('FREE_TIER_CONFIRMED', confirmation)
    state = State(root)
    state.quota().update(requests=19, tokens=67575, blocked=True)
    state.save()
    before = state.path.read_bytes()
    def forbidden(*args, **kwargs):
        pytest.fail('Offline validation must not require credentials or call network')
    monkeypatch.setattr('src.main.require_live_credentials', forbidden)
    monkeypatch.setattr('src.main.Gemini', forbidden)
    monkeypatch.setattr('socket.create_connection', forbidden)
    assert main(['--mode', 'validate'], root=root) == 0
    assert 'Configuration valid' in capsys.readouterr().out
    assert state.path.read_bytes() == before


def test_negative_preflight_uses_only_test_summary(root, monkeypatch, capsys, tmp_path):
    summary = tmp_path / 'simulated-ci-summary.md'
    monkeypatch.setenv('GITHUB_STEP_SUMMARY', str(summary))
    monkeypatch.setenv('GEMINI_API_KEY', 'dummy-test-only-key')
    monkeypatch.setenv('FREE_TIER_CONFIRMED', 'false')
    before = (root / 'state/state.json').read_bytes()
    assert main(['--mode', 'preflight'], root=root) == 1
    assert 'FREE_TIER_CONFIRMED' in capsys.readouterr().err
    assert 'FREE_TIER_CONFIRMED' in summary.read_text()
    assert 'dummy-test-only-key' not in summary.read_text()
    assert (root / 'state/state.json').read_bytes() == before
