"""Append-only audit log of every change, with labels before and after, so undo is exact.

One JSON object per line in ``audit.jsonl`` (0600, in the config directory). Entries are written
only after Gmail confirms the change. Each ``apply`` gets a run id. By default ``undo`` reverses
the latest run; it can also pick changes across runs (everything, or one sender). Undo is
recorded per message, so nothing is undone twice.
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


def sender_matches(sender_email: str, wanted: str) -> bool:
    """Match an exact address, or a domain and its subdomains (airtel.com ~ x@mail.airtel.com)."""
    wanted = wanted.lower().strip().lstrip("@")
    email = sender_email.lower()
    domain = email.rpartition("@")[2]
    return bool(wanted) and (email == wanted or domain == wanted or domain.endswith("." + wanted))


def active_changes(entries: list[Entry] | None = None) -> list[Entry]:
    """Label changes not yet undone, oldest first. Undo is tracked per (run, message)."""
    entries = read_all() if entries is None else entries
    undone = {(e.undoes, e.message_id) for e in entries if e.action == "undo"}
    return [e for e in entries if e.action == "label" and (e.run_id, e.message_id) not in undone]


@dataclass(frozen=True)
class RunSummary:
    run_id: str
    started: str
    changes: int
    remaining: int  # changes not yet undone

    @property
    def undone(self) -> bool:
        return self.remaining == 0


def runs(entries: list[Entry] | None = None) -> list[RunSummary]:
    """Apply runs, oldest first."""
    entries = read_all() if entries is None else entries
    active = {(e.run_id, e.message_id) for e in active_changes(entries)}
    by_run: dict[str, list[Entry]] = defaultdict(list)
    for e in entries:
        if e.action == "label":
            by_run[e.run_id].append(e)
    return [
        RunSummary(rid, es[0].ts, len(es), sum((rid, e.message_id) in active for e in es))
        for rid, es in by_run.items()
    ]


def labels_set_by_us(changes: list[Entry]) -> dict[str, set[str]]:
    """Per message, the label ids our active changes leave on it (replayed oldest first)."""
    ours: dict[str, set[str]] = defaultdict(set)
    for e in changes:
        before, after = set(e.labels_before), set(e.labels_after)
        ours[e.message_id] -= before - after
        ours[e.message_id] |= after - before
    return dict(ours)


def reversal_plan(changes: list[Entry]) -> dict[tuple, list[Entry]]:
    """Group changes by the label change that reverses them: {(add, remove): [entries]}.

    A message changed by several runs (labelled, then moved to another label) is reversed newest
    first, so it ends up exactly as it was before the oldest of those changes.
    """
    by_message: dict[str, list[Entry]] = defaultdict(list)
    for e in changes:
        by_message[e.message_id].append(e)
    plan: dict[tuple, list[Entry]] = defaultdict(list)
    for entries in by_message.values():
        state: dict[str, bool] = {}  # label id -> present after undo
        for e in reversed(entries):  # the log is oldest first
            before, after = set(e.labels_before), set(e.labels_after)
            state.update({lab: True for lab in before - after})
            state.update({lab: False for lab in after - before})
        add = tuple(sorted(lab for lab, keep in state.items() if keep))
        remove = tuple(sorted(lab for lab, keep in state.items() if not keep))
        if add or remove:
            plan[(add, remove)].extend(entries)
    return dict(plan)
