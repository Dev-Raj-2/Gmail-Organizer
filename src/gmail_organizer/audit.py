"""Append-only audit log of every change, with labels before and after, so undo is exact.

One JSON object per line in ``audit.jsonl`` (0600, in the config directory). Entries are written
only after Gmail confirms the change. Each ``apply`` gets a run id; ``undo`` reverses one run and
records that it did, so a run cannot be undone twice.
"""

from __future__ import annotations

import json
import secrets
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime

from gmail_organizer import paths


def new_run_id() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(2)


@dataclass
class Entry:
    run_id: str
    action: str  # "label" or "undo"
    message_id: str = ""
    sender: str = ""
    subject: str = ""
    reason: str = ""
    labels_before: list[str] = field(default_factory=list)
    labels_after: list[str] = field(default_factory=list)
    label_names: dict[str, str] = field(default_factory=dict)  # id -> name, for humans
    undoes: str = ""  # for action == "undo": the run it reversed
    ts: str = field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))


def write(entries: list[Entry]) -> None:
    path = paths.audit_log_path()
    for e in entries:
        paths.append_private(path, json.dumps(asdict(e), ensure_ascii=False))


def read_all() -> list[Entry]:
    path = paths.audit_log_path()
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            out.append(Entry(**json.loads(line)))
    return out


@dataclass(frozen=True)
class RunSummary:
    run_id: str
    started: str
    changes: int
    undone: bool


def runs(entries: list[Entry] | None = None) -> list[RunSummary]:
    """Apply runs, oldest first."""
    entries = read_all() if entries is None else entries
    undone = {e.undoes for e in entries if e.action == "undo"}
    by_run: dict[str, list[Entry]] = defaultdict(list)
    for e in entries:
        if e.action == "label":
            by_run[e.run_id].append(e)
    return [RunSummary(rid, es[0].ts, len(es), rid in undone) for rid, es in by_run.items()]


def reversal_plan(run_id: str, entries: list[Entry] | None = None) -> dict[tuple, list[str]]:
    """Group a run's messages by the change that reverses them: {(add, remove): [ids]}."""
    entries = read_all() if entries is None else entries
    plan: dict[tuple, list[str]] = defaultdict(list)
    for e in entries:
        if e.action != "label" or e.run_id != run_id:
            continue
        before, after = set(e.labels_before), set(e.labels_after)
        add = tuple(sorted(before - after))
        remove = tuple(sorted(after - before))
        if add or remove:
            plan[(add, remove)].append(e.message_id)
    return dict(plan)
