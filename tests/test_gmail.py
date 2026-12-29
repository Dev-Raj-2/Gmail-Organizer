from gmail_organizer.gmail import METADATA_HEADERS, GmailClient, parse_message


def _raw(mid, sender="Swiggy <noreply@Swiggy.in>", subject="Your order", ctype="text/html"):
    return {
        "id": mid,
        "threadId": "t" + mid,
        "labelIds": ["INBOX"],
        "payload": {
            "headers": [
                {"name": "From", "value": sender},
                {"name": "Subject", "value": subject},
                {"name": "Date", "value": "Mon, 28 Dec 2026 10:00:00 +0530"},
                {"name": "Content-Type", "value": ctype},
                {"name": "Authentication-Results", "value": "mx.google.com; dkim=pass"},
                {"name": "Authentication-Results", "value": "spoofed; dkim=pass"},
            ]
        },
    }


class _Req:
    def __init__(self, result):
        self.result = result

    def execute(self):
        return self.result


class _Batch:
    def __init__(self, callback):
        self.cb, self.items = callback, []

    def add(self, req, request_id):
        self.items.append((request_id, req))

    def execute(self):
        for rid, req in self.items:
            self.cb(rid, req.execute(), None)


class FakeService:
    """Records every call so tests can assert exactly what was asked of Gmail."""

    def __init__(self, ids, pages=1):
        self.ids, self.pages, self.get_calls, self.list_calls = ids, pages, [], []

    def users(self):
        return self

    def messages(self):
        return self

    def list(self, **kw):
        self.list_calls.append(kw)
        page = len(self.list_calls) - 1
        chunk = len(self.ids) // self.pages
        resp = {"messages": [{"id": i} for i in self.ids[page * chunk : (page + 1) * chunk]]}
        if page + 1 < self.pages:
            resp["nextPageToken"] = f"p{page + 1}"
        return _Req(resp)

    def get(self, **kw):
        self.get_calls.append(kw)
        return _Req(_raw(kw["id"]))

    def new_batch_http_request(self, callback):
        return _Batch(callback)


def test_parse_message_fields():
    m = parse_message(_raw("1", ctype="multipart/mixed; boundary=x"))
    assert m.sender_email == "noreply@swiggy.in"
    assert m.sender_name == "Swiggy"
    assert m.sender_domain == "swiggy.in"
    assert m.subject == "Your order"
    assert m.date.year == 2026
    assert m.has_attachment
    # The first Authentication-Results (Google's own) wins over later, forgeable ones.
    assert m.headers["authentication-results"].startswith("mx.google.com")


def test_parse_message_tolerates_missing_headers():
    m = parse_message({"id": "x", "payload": {"headers": []}})
    assert (m.sender_email, m.subject, m.date, m.has_attachment) == ("", "", None, False)


def test_recent_requests_metadata_only_and_keeps_order():
    ids = [str(i) for i in range(120)]
    svc = FakeService(ids)
    msgs = GmailClient(svc).recent(limit=120)
    assert [m.id for m in msgs] == ids
    assert {c["format"] for c in svc.get_calls} == {"metadata"}
    assert all(c["metadataHeaders"] == list(METADATA_HEADERS) for c in svc.get_calls)


def test_list_ids_never_uses_q_and_follows_pages():
    svc = FakeService([str(i) for i in range(10)], pages=2)
    assert GmailClient(svc).list_ids(limit=10) == [str(i) for i in range(10)]
    assert len(svc.list_calls) == 2
    assert all("q" not in c for c in svc.list_calls)


def test_list_ids_respects_limit():
    svc = FakeService([str(i) for i in range(30)])
    assert len(GmailClient(svc).list_ids(limit=5)) == 5
    assert svc.list_calls[0]["maxResults"] == 5


class _HttpErr(Exception):
    def __init__(self, status):
        super().__init__(f"HTTP {status}")
        self.resp = type("R", (), {"status": status})()


class FlakyService(FakeService):
    """Rate-limits the first ``fail_rounds`` attempts for every id; other errors on demand."""

    def __init__(self, ids, fail_rounds=1, status=429):
        super().__init__(ids)
        self.fail_rounds, self.status, self.seen = fail_rounds, status, {}

    def new_batch_http_request(self, callback):
        svc = self

        class B(_Batch):
            def execute(self):
                for rid, req in self.items:
                    svc.seen[rid] = svc.seen.get(rid, 0) + 1
                    if svc.seen[rid] <= svc.fail_rounds:
                        self.cb(rid, None, _HttpErr(svc.status))
                    else:
                        self.cb(rid, req.execute(), None)

        return B(callback)


def test_rate_limited_messages_are_retried_with_backoff():
    from gmail_organizer.gmail import BATCH_PAUSE

    waits = []
    svc = FlakyService([str(i) for i in range(45)], fail_rounds=2)
    msgs = GmailClient(svc, sleep=waits.append).get_messages([str(i) for i in range(45)])
    assert [m.id for m in msgs] == [str(i) for i in range(45)]
    backoffs = [w for w in waits if w != BATCH_PAUSE]
    assert len(backoffs) == 2 and backoffs[0] < backoffs[1]
    assert BATCH_PAUSE in waits  # 45 ids = 3 batches, paced


def test_403_rate_limit_is_retried_but_other_403_is_not():
    from gmail_organizer.gmail import _retryable

    limited = _HttpErr(403)
    limited.args = ("403 ... 'reason': 'rateLimitExceeded'",)
    assert _retryable(limited)
    assert not _retryable(_HttpErr(403))
    assert _retryable(_HttpErr(429)) and _retryable(_HttpErr(503))


def test_gives_up_after_max_attempts():
    import pytest

    from gmail_organizer.gmail import MAX_ATTEMPTS, GmailError

    svc = FlakyService(["1"], fail_rounds=MAX_ATTEMPTS)
    with pytest.raises(GmailError, match="rate-limiting"):
        GmailClient(svc, sleep=lambda s: None).get_messages(["1"])


def test_non_retryable_error_fails_fast():
    import pytest

    from gmail_organizer.gmail import GmailError

    waits = []
    svc = FlakyService(["1"], fail_rounds=1, status=403)
    with pytest.raises(GmailError, match="could not be fetched"):
        GmailClient(svc, sleep=waits.append).get_messages(["1"])
    assert waits == []


class LabelService:
    def __init__(self, labels):
        self.labels, self.created, self.modified = labels, [], []

    def users(self):
        return self

    def messages(self):
        return self

    def list(self, userId):  # labels().list
        return _Req({"labels": [{"name": n, "id": i} for n, i in self.labels.items()]})

    def create(self, userId, body):
        self.created.append(body["name"])
        self.labels[body["name"]] = "L" + str(len(self.labels))
        return _Req({"id": self.labels[body["name"]]})

    def batchModify(self, userId, body):
        self.modified.append(body)
        return _Req({})


def _label_client(labels):
    svc = LabelService(labels)
    client = GmailClient(svc, sleep=lambda s: None)
    svc.users = lambda: type("U", (), {"labels": lambda _s: svc, "messages": lambda _s: svc})()
    return client, svc


def test_ensure_labels_creates_parent_first_and_reuses_existing():
    client, svc = _label_client({"INBOX": "INBOX", "Organizer": "L9"})
    ids = client.ensure_labels(["Organizer/Banking", "Organizer/Travel"])
    assert svc.created == ["Organizer/Banking", "Organizer/Travel"]
    assert set(ids) == {"Organizer/Banking", "Organizer/Travel"}
    client.ensure_labels(["Organizer/Banking"])
    assert len(svc.created) == 2


def test_batch_modify_chunks_and_refuses_archive():
    import pytest

    client, svc = _label_client({})
    client.batch_modify([str(i) for i in range(2500)], add=["L1"])
    assert [len(b["ids"]) for b in svc.modified] == [1000, 1000, 500]
    with pytest.raises(ValueError):
        client.batch_modify(["1"], remove=["INBOX"])


def test_list_ids_without_limit_reads_every_page():
    svc = FakeService([str(i) for i in range(30)], pages=3)
    assert GmailClient(svc).list_ids() == [str(i) for i in range(30)]
    assert len(svc.list_calls) == 3
    assert all(c["maxResults"] == 500 for c in svc.list_calls)


def test_progress_is_reported_per_batch():
    seen = []
    svc = FakeService([str(i) for i in range(45)])
    GmailClient(svc, sleep=lambda s: None).recent(None, progress=lambda d, t: seen.append((d, t)))
    assert seen == [(20, 45), (40, 45), (45, 45)]


class HistoryService:
    def __init__(self, pages, status=None):
        self.pages, self.status, self.calls = pages, status, []

    def users(self):
        return self

    def history(self):
        return self

    def list(self, **kw):
        self.calls.append(kw)
        if self.status:
            return type(
                "R", (), {"execute": lambda _s: (_ for _ in ()).throw(_HttpErr(self.status))}
            )()
        return _Req(self.pages[len(self.calls) - 1])


def test_history_changes_flattens_pages_in_order():
    pages = [
        {
            "history": [{"messagesAdded": [{"message": {"id": "a"}}]}],
            "nextPageToken": "p2",
            "historyId": "5",
        },
        {
            "history": [
                {"labelsAdded": [{"message": {"id": "a"}, "labelIds": ["L1"]}]},
                {"labelsRemoved": [{"message": {"id": "b"}, "labelIds": ["INBOX"]}]},
                {"messagesDeleted": [{"message": {"id": "c"}}]},
            ],
            "historyId": "9",
        },
    ]
    svc = HistoryService(pages)
    changes, newest = GmailClient(svc, sleep=lambda s: None).history_changes("1")
    assert changes == [
        ("added", "a", ()),
        ("labels", "a", (["L1"], [])),
        ("labels", "b", ([], ["INBOX"])),
        ("deleted", "c", ()),
    ]
    assert newest == "9"
    assert svc.calls[1]["pageToken"] == "p2"


def test_history_404_means_expired():
    import pytest

    from gmail_organizer.gmail import HistoryExpired

    with pytest.raises(HistoryExpired):
        GmailClient(HistoryService([], status=404), sleep=lambda s: None).history_changes("1")


def test_missing_ok_skips_deleted_messages():
    class Gone(FakeService):
        def new_batch_http_request(self, callback):
            class B(_Batch):
                def execute(self):
                    for rid, req in self.items:
                        if rid == "2":
                            self.cb(rid, None, _HttpErr(404))
                        else:
                            self.cb(rid, req.execute(), None)

            return B(callback)

    import pytest

    from gmail_organizer.gmail import GmailError

    client = GmailClient(Gone(["1", "2"]), sleep=lambda s: None)
    assert [m.id for m in client.get_messages(["1", "2"], missing_ok=True)] == ["1"]
    with pytest.raises(GmailError):
        client.get_messages(["1", "2"])


def test_internal_date_is_parsed():
    raw = _raw("1")
    raw["internalDate"] = "1767000000000"
    assert parse_message(raw).internal_ms == 1767000000000
