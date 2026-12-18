import json
from pathlib import Path

from claude_portable import onboarding
from claude_portable.auth_flow import LoginSession


def test_defaults_added_when_missing(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    assert onboarding.ensure_first_run_defaults()
    data = json.loads((tmp_path / ".claude.json").read_text())
    assert data == {"theme": "dark", "hasCompletedOnboarding": True}


def test_existing_values_kept(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    cfg = tmp_path / ".claude.json"
    cfg.write_text(json.dumps({"theme": "light", "other": 1, "hasCompletedOnboarding": False}))
    onboarding.ensure_first_run_defaults()
    data = json.loads(cfg.read_text())
    assert data == {"theme": "light", "other": 1, "hasCompletedOnboarding": True}


def test_unparseable_file_not_touched(tmp_path, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path))
    cfg = tmp_path / ".claude.json"
    cfg.write_text("{not json")
    assert not onboarding.ensure_first_run_defaults()
    assert cfg.read_text() == "{not json"


def test_login_output_parsing():
    urls, lines = [], []
    s = LoginSession(Path("claude"), urls.append, lines.append, lambda code: None)
    s._feed("Opening browser to sign in\u2026\nIf the browser didn't open, visit:\n")
    s._feed("https://claude.ai/oauth/authorize?abc123\nPaste code here if prompted > ")
    s._feed("That doesn't look like the full code.\n")
    assert urls == ["https://claude.ai/oauth/authorize?abc123"]
    assert "Paste code here if prompted >" in lines
    assert lines[-1].startswith("That doesn't look like")
