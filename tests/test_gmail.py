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
