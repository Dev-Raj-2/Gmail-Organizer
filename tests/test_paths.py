import os
import stat

from gmail_organizer import paths


def test_override_env(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_OVERRIDE, str(tmp_path / "home"))
    assert paths.config_dir() == tmp_path / "home"
    assert paths.token_path() == tmp_path / "home" / "token.json"


def test_xdg_config_home(tmp_path, monkeypatch):
    monkeypatch.delenv(paths.ENV_OVERRIDE, raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    assert paths.config_dir() == tmp_path / "gmail-organizer"


def test_config_dir_is_owner_only(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_OVERRIDE, str(tmp_path / "cfg"))
    created = paths.ensure_config_dir()
    assert os.name == "nt" or stat.S_IMODE(created.stat().st_mode) == 0o700


def test_write_private_is_0600(tmp_path):
    target = tmp_path / "sub" / "token.json"
    paths.write_private(target, '{"x": 1}')
    assert target.read_text() == '{"x": 1}'
    assert os.name == "nt" or stat.S_IMODE(target.stat().st_mode) == 0o600
    assert not target.with_suffix(".json.tmp").exists()
