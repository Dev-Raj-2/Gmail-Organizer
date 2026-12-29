from typer.testing import CliRunner

from gmail_organizer import __version__
from gmail_organizer.cli import app

runner = CliRunner()


def test_version():
    result = runner.invoke(app, ["version"])
    assert result.exit_code == 0
    assert __version__ in result.stdout


def test_where_uses_config_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("GMAIL_ORGANIZER_HOME", str(tmp_path))
    result = runner.invoke(app, ["where"])
    assert result.exit_code == 0
    assert str(tmp_path) in result.stdout


def test_unbuilt_commands_exit_nonzero():
    for cmd in ("scan", "apply", "undo", "review"):
        assert runner.invoke(app, [cmd]).exit_code == 1, cmd


def test_setup_without_client_file_explains(tmp_path, monkeypatch):
    monkeypatch.setenv("GMAIL_ORGANIZER_HOME", str(tmp_path))
    result = runner.invoke(app, ["setup"])
    assert result.exit_code == 1
    assert "credentials.json" in result.output


def test_list_requires_sign_in(tmp_path, monkeypatch):
    from gmail_organizer import auth

    monkeypatch.setenv("GMAIL_ORGANIZER_HOME", str(tmp_path))
    monkeypatch.setattr(auth, "default_store", auth.FileTokenStore)
    result = runner.invoke(app, ["list"])
    assert result.exit_code == 1
    assert "setup" in result.output
