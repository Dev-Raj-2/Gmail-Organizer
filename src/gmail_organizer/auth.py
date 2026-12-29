"""OAuth desktop flow and token storage.

Scopes are requested on a least-privilege ladder:

- ``READ`` (gmail.metadata) for ``list`` and ``scan``. Google itself refuses to return message
  bodies to this scope, so "metadata only" is enforced server-side, not just by our code.
- ``MODIFY`` (gmail.modify) only once ``apply`` needs to change labels. It is requested on its own,
  never together with gmail.metadata: when both are granted, Gmail applies the metadata
  restrictions to the whole token.

Neither scope allows permanent deletion. The full-access Gmail scope is never
requested (``tests/test_no_body_access.py`` enforces this).

The token is kept in the OS keychain when one is available, otherwise in a 0600 file in the config
directory.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Protocol

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

from gmail_organizer import paths

READ = ("https://www.googleapis.com/auth/gmail.metadata",)
MODIFY = ("https://www.googleapis.com/auth/gmail.modify",)

KEYRING_SERVICE = "gmail-organizer"
KEYRING_USER = "oauth-token"


class AuthError(RuntimeError):
    """Raised when the user needs to (re)run ``gmail-organizer setup``."""


class TokenStore(Protocol):
    name: str

    def load(self) -> str | None: ...

    def save(self, data: str) -> None: ...

    def clear(self) -> None: ...


class FileTokenStore:
    name = "file"

    def load(self) -> str | None:
        path = paths.token_path()
        return path.read_text(encoding="utf-8") if path.exists() else None

    def save(self, data: str) -> None:
        paths.ensure_config_dir()
        paths.write_private(paths.token_path(), data)

    def clear(self) -> None:
        paths.token_path().unlink(missing_ok=True)


class KeyringTokenStore:
    name = "keychain"

    def __init__(self, backend=None) -> None:
        if backend is None:
            import keyring

            backend = keyring
        self._kr = backend

    def load(self) -> str | None:
        return self._kr.get_password(KEYRING_SERVICE, KEYRING_USER)

    def save(self, data: str) -> None:
        self._kr.set_password(KEYRING_SERVICE, KEYRING_USER, data)

    def clear(self) -> None:
        if self.load() is not None:
            self._kr.delete_password(KEYRING_SERVICE, KEYRING_USER)


def default_store() -> TokenStore:
    """Prefer the OS keychain; fall back to a 0600 file if no usable keyring exists."""
    try:
        import keyring
        from keyring.backends import fail

        if isinstance(keyring.get_keyring(), fail.Keyring):
            return FileTokenStore()
        return KeyringTokenStore(keyring)
    except Exception:  # any keyring import/backend problem means "use the file"
        return FileTokenStore()


def _check_client_file() -> None:
    path = paths.credentials_path()
    if not path.exists():
        raise AuthError(
            f"OAuth client file not found at {path}. Download the Desktop app client JSON from "
            "Google Cloud Console and save it there (see docs/setup.md, step 3)."
        )
    path.chmod(0o600)


def setup(scopes: Sequence[str] = READ, store: TokenStore | None = None) -> TokenStore:
    """Open the browser consent screen and save the resulting token. Returns the store used."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    _check_client_file()
    store = store or default_store()
    flow = InstalledAppFlow.from_client_secrets_file(str(paths.credentials_path()), list(scopes))
    creds = flow.run_local_server(port=0, open_browser=True)
    store.save(creds.to_json())
    return store


def load_credentials(scopes: Sequence[str] = READ, store: TokenStore | None = None) -> Credentials:
    """Return valid credentials for ``scopes``, refreshing if needed, or raise ``AuthError``."""
    store = store or default_store()
    raw = store.load()
    if not raw:
        raise AuthError("Not signed in. Run: gmail-organizer setup")
    creds = Credentials.from_authorized_user_info(json.loads(raw))
    # A modify token can also read metadata, so READ is satisfied by either level.
    acceptable = [READ, MODIFY] if tuple(scopes) == READ else [tuple(scopes)]
    if not any(creds.has_scopes(list(s)) for s in acceptable):
        raise AuthError(
            "The saved sign-in does not grant the permission this command needs. "
            "Run: gmail-organizer setup" + (" --modify" if tuple(scopes) == MODIFY else "")
        )
    if not creds.valid:
        if creds.expired and creds.refresh_token:
            try:
                creds.refresh(Request())
            except Exception as exc:  # any refresh failure means "sign in again"
                raise AuthError(
                    f"Sign-in expired or was revoked ({exc}). Run setup again."
                ) from exc
            store.save(creds.to_json())
        else:
            raise AuthError("Saved sign-in is not usable. Run: gmail-organizer setup")
    return creds
