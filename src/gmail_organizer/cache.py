"""Local SQLite mirror of the inbox's metadata, so runs after the first only fetch what changed.

The file (``cache.db``) lives in the config directory with owner-only permissions. It holds the
same metadata the tool already reads (sender, subject, date, labels, a few headers) and never any
message body. Delete it at any time; the next run rebuilds it with a full sync.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path

from gmail_organizer import paths
from gmail_organizer.gmail import Message

SCHEMA_VERSION = "1"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id TEXT PRIMARY KEY,
    thread_id TEXT NOT NULL,
    sender_name TEXT NOT NULL,
    sender_email TEXT NOT NULL,
    subject TEXT NOT NULL,
    date TEXT,
    internal_ms INTEGER NOT NULL,
    label_ids TEXT NOT NULL,
    has_attachment INTEGER NOT NULL,
    headers TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS messages_newest ON messages (internal_ms DESC);
CREATE TABLE IF NOT EXISTS state (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sender_suggestions (
    sender_email TEXT PRIMARY KEY,
    label TEXT NOT NULL,
    confidence TEXT NOT NULL,
    source TEXT NOT NULL,
    decided_at TEXT NOT NULL
);
"""


class Cache:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or paths.cache_path()
        if not self.path.exists():
            paths.ensure_config_dir()
            paths.write_private(self.path, "")  # create it 0600 before SQLite opens it
        self.path.chmod(0o600)
        self.db = sqlite3.connect(self.path)
        self.db.executescript(_SCHEMA)
        if self.get_state("schema") not in (None, SCHEMA_VERSION):
            self.reset()
        self.set_state("schema", SCHEMA_VERSION)

    def __enter__(self) -> Cache:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    def close(self) -> None:
        self.db.commit()
        self.db.close()

    # --- state -------------------------------------------------------------------------------

    def get_state(self, key: str) -> str | None:
        row = self.db.execute("SELECT value FROM state WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def set_state(self, key: str, value: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO state (key, value) VALUES (?, ?)", (key, value))
        self.db.commit()

    def reset(self, keep_suggestions: bool = True) -> None:
        """Forget the mailbox mirror (full sync). AI suggestions survive unless asked."""
        consent = self.get_state("claude_consent")
        self.db.execute("DELETE FROM messages")
        self.db.execute("DELETE FROM state")
        if not keep_suggestions:
            self.db.execute("DELETE FROM sender_suggestions")
        elif consent:
            self.set_state("claude_consent", consent)
        self.db.commit()

    # --- AI suggestions, per sender ----------------------------------------------------------

    def suggestions(self) -> dict[str, tuple[str, str, str]]:
        """{sender_email: (label, confidence, source)}"""
        rows = self.db.execute(
            "SELECT sender_email, label, confidence, source FROM sender_suggestions"
        ).fetchall()
        return {r[0]: (r[1], r[2], r[3]) for r in rows}

    def save_suggestion(self, sender: str, label: str, confidence: str, source: str) -> None:
        from datetime import UTC
        from datetime import datetime as dt

        self.db.execute(
            "INSERT OR REPLACE INTO sender_suggestions VALUES (?, ?, ?, ?, ?)",
            (sender, label, confidence, source, dt.now(UTC).isoformat(timespec="seconds")),
        )
        self.db.commit()

    def clear_suggestions(self) -> int:
        n = self.db.execute("DELETE FROM sender_suggestions").rowcount
        self.db.commit()
        return n

    # --- messages ----------------------------------------------------------------------------

    def upsert(self, messages: Iterable[Message]) -> None:
        self.db.executemany(
            "INSERT OR REPLACE INTO messages VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    m.id,
                    m.thread_id,
                    m.sender_name,
                    m.sender_email,
                    m.subject,
                    m.date.isoformat() if m.date else None,
                    m.internal_ms,
                    json.dumps(list(m.label_ids)),
                    int(m.has_attachment),
                    json.dumps(m.headers),
                )
                for m in messages
            ],
        )
        self.db.commit()

    def remove(self, ids: Iterable[str]) -> None:
        self.db.executemany("DELETE FROM messages WHERE id = ?", [(i,) for i in ids])
        self.db.commit()

    def labels(self, message_id: str) -> list[str] | None:
        row = self.db.execute(
            "SELECT label_ids FROM messages WHERE id = ?", (message_id,)
        ).fetchone()
        return json.loads(row[0]) if row else None

    def set_labels(self, message_id: str, label_ids: Iterable[str]) -> None:
        self.db.execute(
            "UPDATE messages SET label_ids = ? WHERE id = ?",
            (json.dumps(list(label_ids)), message_id),
        )

    def commit(self) -> None:
        self.db.commit()

    def count(self) -> int:
        return self.db.execute("SELECT COUNT(*) FROM messages").fetchone()[0]

    def inbox(self, limit: int | None = None) -> list[Message]:
        """Cached inbox messages, newest first."""
        rows = self.db.execute(
            "SELECT * FROM messages ORDER BY internal_ms DESC, id DESC"
        ).fetchall()
        out: list[Message] = []
        for r in rows:
            labels = tuple(json.loads(r[7]))
            if "INBOX" not in labels:
                continue
            out.append(
                Message(
                    id=r[0],
                    thread_id=r[1],
                    sender_name=r[2],
                    sender_email=r[3],
                    subject=r[4],
                    date=datetime.fromisoformat(r[5]) if r[5] else None,
                    label_ids=labels,
                    has_attachment=bool(r[8]),
                    headers=json.loads(r[9]),
                    internal_ms=r[6],
                )
            )
            if limit is not None and len(out) >= limit:
                break
        return out
