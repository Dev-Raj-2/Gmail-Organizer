"""Keep the local cache in step with the Gmail inbox.

First run (or after the history expires, or another account signs in): a full read of the inbox.
Later runs: ``history.list`` from the stored historyId. New messages are fetched; label changes
(including this tool's own apply and undo) are applied to the cache without refetching; deleted or
archived messages leave the cache. Gmail keeps roughly a week of history, so a cache older than
that falls back to a full read automatically.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from gmail_organizer.cache import Cache
from gmail_organizer.gmail import GmailClient, HistoryExpired


@dataclass(frozen=True)
class SyncResult:
    mode: str  # "full", "incremental" or "up to date"
    fetched: int
    removed: int
    inbox: int
    why: str = ""


def _full(client, cache: Cache, account: str, history_id: str, progress, why: str) -> SyncResult:
    # historyId is read before listing, so anything arriving mid-sync shows up next time.
    ids = client.list_ids(None)
    messages = client.get_messages(ids, progress, missing_ok=True)
    cache.reset(keep_suggestions=cache.get_state("account") in (None, account))
    cache.upsert(messages)
    cache.set_state("account", account)
    cache.set_state("history_id", history_id)
    return SyncResult("full", len(messages), 0, len(messages), why)


def sync(
    client: GmailClient,
    cache: Cache,
    full: bool = False,
    progress: Callable[[int, int], None] | None = None,
) -> SyncResult:
    profile = client.get_profile()
    account, current = profile["emailAddress"], str(profile["historyId"])
    start = cache.get_state("history_id")

    if full:
        return _full(client, cache, account, current, progress, "asked for a full sync")
    if cache.get_state("account") != account or not start:
        return _full(client, cache, account, current, progress, "first run for this account")
    try:
        changes, newest = client.history_changes(start)
    except HistoryExpired:
        return _full(client, cache, account, current, progress, "cache older than Gmail history")

    to_fetch: set[str] = set()
    gone: set[str] = set()
    for kind, mid, delta in changes:
        if kind == "added":
            to_fetch.add(mid)
            gone.discard(mid)
        elif kind == "deleted":
            to_fetch.discard(mid)
            gone.add(mid)
        elif mid not in to_fetch:
            added, removed = delta
            labels = cache.labels(mid)
            if labels is None:
                if "INBOX" in added:
                    to_fetch.add(mid)  # moved into the inbox: fetch it
                continue
            labels = [x for x in labels if x not in removed] + [x for x in added if x not in labels]
            if "INBOX" in labels:
                cache.set_labels(mid, labels)
            else:
                gone.add(mid)  # archived: no longer in the inbox
    cache.commit()

    fetched = client.get_messages(sorted(to_fetch), progress, missing_ok=True) if to_fetch else []
    found = {m.id for m in fetched}
    cache.upsert(m for m in fetched if "INBOX" in m.label_ids)
    gone |= {m.id for m in fetched if "INBOX" not in m.label_ids} | (to_fetch - found)
    cache.remove(gone)
    cache.set_state("history_id", newest or current)

    mode = "incremental" if changes else "up to date"
    return SyncResult(mode, len(fetched), len(gone), len(cache.inbox()))
