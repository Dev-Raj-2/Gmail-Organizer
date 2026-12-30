"""Helpers that make first-time setup easier: finding the Google key file and picking an AI model.

Nothing here talks to Gmail. The key file is validated, copied into the private config folder
with owner-only permissions, and removed from Downloads so a copy of it doesn't linger there.
"""

from __future__ import annotations

import ctypes
import json
import os
import subprocess  # noqa: S404 - only a fixed sysctl call on macOS
import sys
from pathlib import Path

from gmail_organizer import paths

CLIENT_GLOB = "client_secret*.json"

# The Google Cloud pages the guided setup opens, in order.
CONSOLE = {
    "project": "https://console.cloud.google.com/projectcreate",
    "api": "https://console.cloud.google.com/apis/library/gmail.googleapis.com",
    "consent": "https://console.cloud.google.com/auth/overview",
    "audience": "https://console.cloud.google.com/auth/audience",
    "client": "https://console.cloud.google.com/auth/clients/create",
}

# Ollama models, best first. The 7B model needs about 6 GB of free memory while it runs.
BIG_MODEL = "qwen2.5:7b"
SMALL_MODEL = "llama3.2:3b"
BIG_MODEL_MIN_GB = 12
GIB = 1024**3


class KeyFileError(ValueError):
    """The chosen file is not a usable Desktop app OAuth client."""


def download_dirs() -> list[Path]:
    """Folders where a browser usually saves the key file, that exist on this computer."""
    home = Path.home()
    candidates = [home / "Downloads", home / "Desktop", home / "OneDrive" / "Downloads"]
    return [d for d in candidates if d.is_dir()]


def find_client_files(dirs: list[Path] | None = None) -> list[Path]:
    """Downloaded Google client files, newest first."""
    folders = dirs if dirs is not None else download_dirs()
    found = [p for d in folders for p in d.glob(CLIENT_GLOB)]
    return sorted((p for p in found if p.is_file()), key=lambda p: p.stat().st_mtime, reverse=True)


def check_client_file(path: Path) -> None:
    """Raise ``KeyFileError``, with a plain reason, unless ``path`` is a Desktop app client."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise KeyFileError(f"{path.name} is not a Google key file (it isn't valid JSON).") from exc
    if not isinstance(data, dict):
        raise KeyFileError(f"{path.name} is not a Google key file.")
    if "web" in data:
        raise KeyFileError(
            f"{path.name} is for a 'Web application'. Create a new client with Application type "
            "'Desktop app' instead, and download that one."
        )
    client = data.get("installed")
    ok = isinstance(client, dict) and client.get("client_id") and client.get("client_secret")
    if not ok:
        raise KeyFileError(
            f"{path.name} doesn't look like a Google 'Desktop app' key file. In Google Auth "
            "Platform, open Clients, create a Desktop app client and click Download JSON."
        )


def import_client_file(src: Path, remove_source: bool = True) -> Path:
    """Check ``src``, save it privately as credentials.json, and (by default) delete ``src``."""
    src = Path(src).expanduser()
    if not src.is_file():
        raise KeyFileError(f"No file at {src}.")
    check_client_file(src)
    dest = paths.credentials_path()
    if src.resolve() == dest.resolve():
        dest.chmod(0o600)
        return dest
    paths.ensure_config_dir()
    paths.write_private(dest, src.read_text(encoding="utf-8"))
    if remove_source:
        src.unlink(missing_ok=True)
    return dest


def clean_path(text: str) -> Path:
    """Turn what the user typed or dragged into the terminal into a path."""
    text = text.strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in "'\"":
        text = text[1:-1]
    if os.name != "nt":
        text = text.replace("\\ ", " ")  # macOS Terminal escapes spaces when you drag a file in
    return Path(text).expanduser()


def total_memory_gb() -> float | None:
    """Installed memory in GB, or None if it can't be read."""
    try:
        if sys.platform == "darwin":
            out = subprocess.run(  # noqa: S603 - fixed arguments, no user input
                ["/usr/sbin/sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5
            )
            return int(out.stdout.strip()) / GIB
        if os.name == "nt":

            class MemoryStatus(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(MemoryStatus)
            if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return None
            return status.ullTotalPhys / GIB
        return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / GIB
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        return None


def recommended_model(memory_gb: float | None) -> str:
    """The Ollama model that suits this much memory. Unknown memory gets the big model."""
    if memory_gb is not None and memory_gb < BIG_MODEL_MIN_GB:
        return SMALL_MODEL
    return BIG_MODEL


def pick_ollama_model(installed: list[str] | None, memory_gb: float | None) -> tuple[str, str]:
    """Choose a model when the user hasn't named one. Returns (model, reason to show)."""
    best = recommended_model(memory_gb)
    mem = f"{memory_gb:.0f} GB of memory" if memory_gb else "unknown memory"
    if installed is None:
        return best, f"recommended for {mem}"
    if best in installed:
        return best, f"recommended for {mem}"
    for other in (BIG_MODEL, SMALL_MODEL):
        if other in installed:
            return other, "the model you already have"
    return best, f"recommended for {mem}"
