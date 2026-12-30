"""Guided setup: finding and saving the Google key file, and choosing an Ollama model."""

import json
import os
import stat

import pytest
from typer.testing import CliRunner

from gmail_organizer import auth, cli, llm, onboarding, paths
from gmail_organizer.cli import app

runner = CliRunner()

DESKTOP = {"installed": {"client_id": "id.example", "client_secret": "not-a-real-secret"}}


def key_file(folder, name="client_secret_123.json", data=DESKTOP):
    path = folder / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


@pytest.fixture
def home(tmp_path, monkeypatch):
    config, downloads = tmp_path / "config", tmp_path / "Downloads"
    downloads.mkdir()
    monkeypatch.setenv(paths.ENV_OVERRIDE, str(config))
    monkeypatch.setattr(onboarding, "download_dirs", lambda: [downloads])
    monkeypatch.setattr(cli, "_interactive", lambda: True)
    opened = []
    monkeypatch.setattr(cli.webbrowser, "open", opened.append)
    signed_in = []
    monkeypatch.setattr(
        auth, "setup", lambda scopes, store=None: signed_in.append(scopes) or auth.FileTokenStore()
    )
    return downloads, opened, signed_in


def test_import_saves_privately_and_removes_the_download(home):
    downloads, _, _ = home
    src = key_file(downloads)
    dest = onboarding.import_client_file(src)
    assert dest == paths.credentials_path()
    assert json.loads(dest.read_text()) == DESKTOP
    assert not src.exists()
    assert os.name == "nt" or stat.S_IMODE(dest.stat().st_mode) == 0o600


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        ({"web": {"client_id": "x", "client_secret": "y"}}, "Desktop app"),
        ({"installed": {"client_id": "x"}}, "Desktop app"),
        (["not", "a", "dict"], "not a Google key file"),
    ],
)
def test_wrong_key_files_are_refused_and_left_alone(home, data, reason):
    downloads, _, _ = home
    src = key_file(downloads, data=data)
    with pytest.raises(onboarding.KeyFileError, match=reason):
        onboarding.import_client_file(src)
    assert src.exists() and not paths.credentials_path().exists()


def test_not_json_is_refused(home):
    downloads, _, _ = home
    src = downloads / "client_secret_bad.json"
    src.write_text("<html>", encoding="utf-8")
    with pytest.raises(onboarding.KeyFileError, match="valid JSON"):
        onboarding.import_client_file(src)


def test_newest_download_comes_first(home):
    downloads, _, _ = home
    old = key_file(downloads, "client_secret_old.json")
    new = key_file(downloads, "client_secret_new.json")
    os.utime(old, (1_000_000, 1_000_000))
    assert onboarding.find_client_files() == [new, old]


@pytest.mark.parametrize(
    ("typed", "expected"),
    [
        ("'/data/My Files/key.json'", "/data/My Files/key.json"),
        ('"/data/key.json"  ', "/data/key.json"),
        ("/data/My\\ Files/key.json", "/data/My Files/key.json"),
    ],
)
def test_dragged_paths_are_cleaned(typed, expected):
    if os.name == "nt":
        pytest.skip("macOS and Linux terminal quoting")
    assert str(onboarding.clean_path(typed)) == expected


def test_setup_uses_a_key_file_found_in_downloads(home):
    downloads, opened, signed_in = home
    key_file(downloads)
    result = runner.invoke(app, ["setup"], input="y\n")
    assert result.exit_code == 0, result.output
    assert paths.credentials_path().exists()
    assert opened == []  # no walkthrough needed
    assert signed_in == [auth.READ]
    assert "hasn't verified this app" in result.output
    assert "Next: gmail-organizer scan" in result.output


def test_setup_walks_through_google_cloud_then_finds_the_file(home, monkeypatch):
    downloads, opened, signed_in = home
    steps_done = []

    def press_enter(text, **kwargs):
        steps_done.append(text)
        if len(steps_done) == len(cli.GUIDE_STEPS):
            key_file(downloads)  # on the last page the user clicks Download JSON
        return ""

    def confirm(text, default=False):
        return not text.startswith("Have you")  # no key file yet; then yes, use the one found

    monkeypatch.setattr(cli.typer, "prompt", press_enter)
    monkeypatch.setattr(cli.typer, "confirm", confirm)
    result = runner.invoke(app, ["setup", "--modify"])
    assert result.exit_code == 0, result.output
    assert opened == list(onboarding.CONSOLE.values())
    assert "Step 5 of 5: Create the key file" in result.output
    assert paths.credentials_path().exists()
    assert signed_in == [auth.MODIFY]
    assert "Next: gmail-organizer apply" in result.output


def test_setup_asks_for_a_path_when_nothing_is_in_downloads(home, tmp_path, monkeypatch):
    elsewhere = tmp_path / "Somewhere Else"
    elsewhere.mkdir()
    src = key_file(elsewhere, "my-key.json")
    result = runner.invoke(app, ["setup", "--no-browser"], input=f"y\n'{src}'\n")
    assert result.exit_code == 0, result.output
    assert paths.credentials_path().exists() and not src.exists()


def test_setup_key_file_option(home):
    downloads, _, signed_in = home
    src = key_file(downloads.parent, "anything.json")
    result = runner.invoke(app, ["setup", "--key-file", str(src)])
    assert result.exit_code == 0, result.output
    assert paths.credentials_path().exists() and signed_in == [auth.READ]


def test_setup_without_a_terminal_never_guesses(home, monkeypatch):
    downloads, opened, signed_in = home
    monkeypatch.setattr(cli, "_interactive", lambda: False)
    key_file(downloads)
    result = runner.invoke(app, ["setup"])
    assert result.exit_code == 1
    assert "--key-file" in result.output
    assert not paths.credentials_path().exists() and signed_in == [] and opened == []


@pytest.mark.parametrize(
    ("memory", "expected"),
    [(8.0, "llama3.2:3b"), (11.9, "llama3.2:3b"), (16.0, "qwen2.5:7b"), (None, "qwen2.5:7b")],
)
def test_model_suits_the_memory(memory, expected):
    assert onboarding.recommended_model(memory) == expected


def test_an_installed_model_is_preferred_to_a_download():
    assert onboarding.pick_ollama_model(["llama3.2:3b"], 32.0)[0] == "llama3.2:3b"
    assert onboarding.pick_ollama_model(["qwen2.5:7b", "llama3.2:3b"], 32.0)[0] == "qwen2.5:7b"
    assert onboarding.pick_ollama_model([], 8.0)[0] == "llama3.2:3b"
    assert onboarding.pick_ollama_model(None, 8.0)[0] == "llama3.2:3b"


def test_memory_is_readable_here():
    gb = onboarding.total_memory_gb()
    assert gb is None or 0.5 < gb < 10_000


def test_ollama_lists_installed_models():
    class Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return json.dumps({"models": [{"name": "llama3.2:3b"}]}).encode()

    ollama = llm.OllamaProvider(opener=lambda req, timeout: Resp())
    assert ollama.installed_models() == ["llama3.2:3b"]

    def down(req, timeout):
        raise ConnectionError

    assert llm.OllamaProvider(opener=down).installed_models() is None
