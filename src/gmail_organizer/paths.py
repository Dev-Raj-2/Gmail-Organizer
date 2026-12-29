"""Where the tool keeps its state.

Everything sensitive (OAuth client file, token, audit log, cache) lives in a per-user config
directory outside the repository, so a clone of this repo can never commit it by accident.
The directory is created 0700 and files written through ``write_private`` are 0600.
"""

from __future__ import annotations

import os
from pathlib import Path

ENV_OVERRIDE = "GMAIL_ORGANIZER_HOME"


def config_dir() -> Path:
    """Return the config directory, honouring $GMAIL_ORGANIZER_HOME and $XDG_CONFIG_HOME."""
    override = os.environ.get(ENV_OVERRIDE)
    if override:
        return Path(override).expanduser()
    base = os.environ.get("XDG_CONFIG_HOME") or "~/.config"
    return Path(base).expanduser() / "gmail-organizer"


def ensure_config_dir() -> Path:
    """Create the config directory with owner-only permissions and return it."""
    path = config_dir()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.chmod(0o700)
    return path


def credentials_path() -> Path:
    return config_dir() / "credentials.json"


def token_path() -> Path:
    return config_dir() / "token.json"


def cache_path() -> Path:
    return config_dir() / "cache.db"


def audit_log_path() -> Path:
    return config_dir() / "audit.jsonl"


def write_private(path: Path, data: str) -> None:
    """Write ``data`` to ``path`` so that only the owner can read it (0600), atomically."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(data)
    os.replace(tmp, path)
    path.chmod(0o600)


def append_private(path: Path, line: str) -> None:
    """Append one line to ``path``, creating it 0600 if needed. Used for the audit log."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a", encoding="utf-8") as fh:
        fh.write(line.rstrip("\n") + "\n")
    path.chmod(0o600)
