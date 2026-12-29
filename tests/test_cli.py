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
    for cmd in ("apply", "undo", "review"):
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


def test_init_rules_writes_private_copy(tmp_path, monkeypatch):
    import stat

    monkeypatch.setenv("GMAIL_ORGANIZER_HOME", str(tmp_path))
    assert runner.invoke(app, ["init-rules"]).exit_code == 0
    target = tmp_path / "rules.yaml"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert runner.invoke(app, ["init-rules"]).exit_code == 1  # refuses to overwrite
    assert runner.invoke(app, ["init-rules", "--force"]).exit_code == 0


def test_scan_is_a_dry_run(tmp_path, monkeypatch):
    from gmail_organizer import cli
    from gmail_organizer.gmail import Message

    def m(i, sender, subject):
        return Message(i, "t", "", sender, subject, None, ("INBOX",), headers={})

    class FakeClient:
        def recent(self, limit):
            return [m("1", "noreply@swiggy.in", "Order"), m("2", "pal@gmail.com", "Hi")]

    monkeypatch.setenv("GMAIL_ORGANIZER_HOME", str(tmp_path))
    monkeypatch.setattr(cli, "_client", FakeClient)
    result = runner.invoke(app, ["scan"])
    assert result.exit_code == 0, result.output
    assert "Nothing is changed" in result.output
    assert "Organizer/Orders and Food" in result.output
    assert "pal@gmail.com" not in result.output
    assert "pal@gmail.com" in runner.invoke(app, ["scan", "--all"]).output


def test_scan_reports_bad_rules(tmp_path, monkeypatch):
    monkeypatch.setenv("GMAIL_ORGANIZER_HOME", str(tmp_path))
    (tmp_path / "rules.yaml").write_text("rules: [{label: Nope, domains: [x.com]}]")
    result = runner.invoke(app, ["scan"])
    assert result.exit_code == 1
    assert "Could not load rules" in result.output
