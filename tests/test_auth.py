import json
import os
import stat

import pytest

from gmail_organizer import auth, paths


class MemoryKeyring:
    def __init__(self):
        self.data = {}

    def get_password(self, s, u):
        return self.data.get((s, u))

    def set_password(self, s, u, v):
        self.data[(s, u)] = v

    def delete_password(self, s, u):
        del self.data[(s, u)]


def _token(scopes, expiry="2999-01-01T00:00:00Z"):
    return json.dumps(
        {
            "token": "access",
            "refresh_token": "refresh",
            "client_id": "cid",
            "client_secret": "secret",
            "token_uri": "https://oauth2.googleapis.com/token",
            "scopes": list(scopes),
            "expiry": expiry,
        }
    )


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_OVERRIDE, str(tmp_path))
    return tmp_path


def test_scopes_are_least_privilege():
    assert auth.READ == ("https://www.googleapis.com/auth/gmail.metadata",)
    assert auth.MODIFY == ("https://www.googleapis.com/auth/gmail.modify",)


def test_keyring_store_roundtrip():
    store = auth.KeyringTokenStore(MemoryKeyring())
    assert store.load() is None
    store.save("x")
    assert store.load() == "x"
    store.clear()
    assert store.load() is None
    store.clear()  # idempotent


def test_file_store_is_0600():
    store = auth.FileTokenStore()
    store.save("x")
    assert os.name == "nt" or stat.S_IMODE(paths.token_path().stat().st_mode) == 0o600
    assert store.load() == "x"


def test_load_without_token_asks_for_setup():
    with pytest.raises(auth.AuthError, match="setup"):
        auth.load_credentials(store=auth.KeyringTokenStore(MemoryKeyring()))


def test_load_valid_token():
    store = auth.KeyringTokenStore(MemoryKeyring())
    store.save(_token(auth.READ))
    creds = auth.load_credentials(auth.READ, store=store)
    assert creds.token == "access"


def test_read_token_cannot_be_used_for_modify():
    store = auth.KeyringTokenStore(MemoryKeyring())
    store.save(_token(auth.READ))
    with pytest.raises(auth.AuthError, match="--modify"):
        auth.load_credentials(auth.MODIFY, store=store)


def test_expired_token_is_refreshed_and_saved(monkeypatch):
    store = auth.KeyringTokenStore(MemoryKeyring())
    store.save(_token(auth.READ, expiry="2000-01-01T00:00:00Z"))

    def fake_refresh(self, request):
        self.token = "new-access"
        self.expiry = None

    monkeypatch.setattr(auth.Credentials, "refresh", fake_refresh)
    creds = auth.load_credentials(auth.READ, store=store)
    assert creds.token == "new-access"
    assert json.loads(store.load())["token"] == "new-access"


def test_refresh_failure_asks_for_setup(monkeypatch):
    store = auth.KeyringTokenStore(MemoryKeyring())
    store.save(_token(auth.READ, expiry="2000-01-01T00:00:00Z"))

    def boom(self, request):
        raise RuntimeError("invalid_grant")

    monkeypatch.setattr(auth.Credentials, "refresh", boom)
    with pytest.raises(auth.AuthError, match="setup"):
        auth.load_credentials(auth.READ, store=store)


def test_setup_needs_client_file():
    with pytest.raises(auth.AuthError, match="credentials.json"):
        auth.setup(store=auth.KeyringTokenStore(MemoryKeyring()))


def test_modify_token_also_serves_reads():
    store = auth.KeyringTokenStore(MemoryKeyring())
    store.save(_token(auth.MODIFY))
    assert auth.load_credentials(auth.READ, store=store).token == "access"
    assert auth.load_credentials(auth.MODIFY, store=store).token == "access"
