import os
import stat

import pytest

from gmail_organizer.cache import Cache
from gmail_organizer.gmail import HistoryExpired, Message
from gmail_organizer.sync import sync


def msg(mid, labels=("INBOX",), ms=0, sender="a@x.com"):
    return Message(mid, "t" + mid, "A", sender, "subj " + mid, None, tuple(labels), internal_ms=ms)


class FakeGmail:
    def __init__(self, messages, account="me@example.com"):
        self.mail = {m.id: m for m in messages}
        self.account, self.history_id = account, 100
        self.changes: list[tuple] = []
        self.expired = False
        self.fetches: list[list[str]] = []
        self.list_calls = 0

    def get_profile(self):
        return {"emailAddress": self.account, "historyId": str(self.history_id)}

    def list_ids(self, limit=None):
        self.list_calls += 1
        return [i for i, m in self.mail.items() if "INBOX" in m.label_ids]

    def get_messages(self, ids, progress=None, missing_ok=False):
        self.fetches.append(list(ids))
        return [self.mail[i] for i in ids if i in self.mail]

    def history_changes(self, start):
        if self.expired:
            raise HistoryExpired("too old", 404)
        out, self.changes = self.changes, []
        return out, str(self.history_id)

    # helpers to simulate mailbox events
    def arrive(self, m):
        self.mail[m.id] = m
        self.history_id += 1
        self.changes.append(("added", m.id, ()))

    def relabel(self, mid, add=(), remove=()):
        cur = self.mail[mid]
        labels = [x for x in cur.label_ids if x not in remove] + list(add)
        self.mail[mid] = msg(mid, labels, cur.internal_ms)
        self.history_id += 1
        self.changes.append(("labels", mid, (list(add), list(remove))))

    def delete(self, mid):
        del self.mail[mid]
        self.history_id += 1
        self.changes.append(("deleted", mid, ()))


@pytest.fixture
def cache(tmp_path):
    with Cache(tmp_path / "cache.db") as c:
        yield c


def test_cache_file_is_private(tmp_path):
    with Cache(tmp_path / "c.db"):
        pass
    assert os.name == "nt" or stat.S_IMODE((tmp_path / "c.db").stat().st_mode) == 0o600


def test_cache_roundtrip_newest_first(cache):
    cache.upsert([msg("1", ms=10), msg("2", ms=30), msg("3", ("SENT",), ms=20)])
    assert [m.id for m in cache.inbox()] == ["2", "1"]  # not-in-inbox is skipped
    assert [m.id for m in cache.inbox(limit=1)] == ["2"]
    assert cache.inbox()[0].subject == "subj 2"


def test_first_run_is_full_then_up_to_date(cache):
    g = FakeGmail([msg("1"), msg("2")])
    r = sync(g, cache)
    assert (r.mode, r.inbox) == ("full", 2)
    r = sync(g, cache)
    assert r.mode == "up to date"
    assert g.list_calls == 1 and len(g.fetches) == 1  # nothing refetched


def test_new_mail_is_the_only_thing_fetched(cache):
    g = FakeGmail([msg("1"), msg("2")])
    sync(g, cache)
    g.arrive(msg("3", ms=99))
    r = sync(g, cache)
    assert r.mode == "incremental" and r.fetched == 1
    assert g.fetches[-1] == ["3"]
    assert cache.inbox()[0].id == "3"


def test_label_changes_update_cache_without_refetch(cache):
    g = FakeGmail([msg("1"), msg("2")])
    sync(g, cache)
    g.relabel("1", add=["Label_7"])
    r = sync(g, cache)
    assert r.fetched == 0 and len(g.fetches) == 1
    assert "Label_7" in cache.labels("1")


def test_archived_and_deleted_leave_the_cache(cache):
    g = FakeGmail([msg("1"), msg("2"), msg("3")])
    sync(g, cache)
    g.relabel("1", remove=["INBOX"])
    g.delete("2")
    r = sync(g, cache)
    assert r.removed == 2
    assert [m.id for m in cache.inbox()] == ["3"]


def test_unarchived_mail_is_fetched_back(cache):
    g = FakeGmail([msg("1"), msg("9", ("CATEGORY_UPDATES",))])
    sync(g, cache)
    assert cache.labels("9") is None
    g.relabel("9", add=["INBOX"])
    sync(g, cache)
    assert {m.id for m in cache.inbox()} == {"1", "9"}


def test_added_then_deleted_before_sync_is_not_fetched(cache):
    g = FakeGmail([msg("1")])
    sync(g, cache)
    g.arrive(msg("2"))
    g.delete("2")
    sync(g, cache)
    assert len(g.fetches) == 1
    assert [m.id for m in cache.inbox()] == ["1"]


def test_expired_history_falls_back_to_full(cache):
    g = FakeGmail([msg("1")])
    sync(g, cache)
    g.expired = True
    r = sync(g, cache)
    assert r.mode == "full" and "older" in r.why
    assert g.list_calls == 2


def test_another_account_resets_the_cache(cache):
    g = FakeGmail([msg("1"), msg("2")])
    sync(g, cache)
    other = FakeGmail([msg("7")], account="someone-else@example.com")
    r = sync(other, cache)
    assert r.mode == "full"
    assert [m.id for m in cache.inbox()] == ["7"]


def test_full_flag_forces_a_reread(cache):
    g = FakeGmail([msg("1")])
    sync(g, cache)
    assert sync(g, cache, full=True).mode == "full"
    assert g.list_calls == 2


def test_suggestions_survive_full_sync_but_not_account_switch(cache):
    g = FakeGmail([msg("1")])
    sync(g, cache)
    cache.save_suggestion("a@x.com", "Promotions", "high", "ollama m")
    sync(g, cache, full=True)
    assert "a@x.com" in cache.suggestions()
    sync(FakeGmail([msg("2")], account="other@example.com"), cache)
    assert cache.suggestions() == {}
