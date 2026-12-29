"""Run gmail-organizer against a made-up mailbox, for the README's demo GIF.

Nothing here talks to Google. The real CLI runs unchanged; only the Gmail client is swapped for a
small fake whose messages are invented. The fake mailbox's state is kept in a JSON file in the
demo folder, so `apply` and a later `undo` see each other's changes.

    GMAIL_ORGANIZER_HOME=/tmp/go-demo python docs/demo/demo.py scan
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from gmail_organizer import cli
from gmail_organizer.gmail import Message

SPF_DKIM_OK = "mx.google.com; dkim=pass header.d={d}; spf=pass smtp.mailfrom=x@{d}"
PROMO = "CATEGORY_PROMOTIONS"

# (sender, subject, extra Gmail labels, authenticated)
INBOX = [
    ("alerts@hdfcbank.net", "Your account statement for December is ready", (), True),
    ("noreply@incometax.gov.in", "Your income tax return has been processed", (), True),
    ("ebill@airtel.com", "Your Airtel bill for December", (), True),
    ("no-reply@razorpay.com", "Payment successful for Blue Pottery Co", (), True),
    ("policy@licindia.in", "Premium due reminder", (), True),
    ("no-reply@accounts.google.com", "Security alert: new sign-in on Windows", (), True),
    ("noreply@swiggy.in", "Your order from Biryani House was delivered", (), True),
    ("store@t.shopifyemail.com", "A shipment from order #4821 is out for delivery", (), True),
    ("ticketadmin@irctc.co.in", "Booking confirmed: Chennai to Bengaluru", (), True),
    ("jobalerts-noreply@linkedin.com", "12 new Python jobs in Bengaluru", (), True),
    ("no-reply@coursera.org", "Your course starts on Monday", (), True),
    ("no-reply@zoom.us", "Webinar confirmation: Intro to AI agents", (), True),
    ("notifications@github.com", "[acme/app] New issue: login button", (), True),
    ("billing@streamly.example", "Your free trial ends in 3 days", (), True),
    ("weekly@mail.beehiiv.com", "This week in AI: five things to know", (PROMO,), True),
    ("offers@myntra.com", "Flat 60% off winter wear", (PROMO,), True),
    ("alerts@kyc-update-desk.example", "Your KYC is pending, update now", (), False),
    ("priya@gmail.com", "Dinner on Saturday?", (), True),
]

STATE = Path(os.environ.get("GMAIL_ORGANIZER_HOME", ".")) / "demo-mailbox.json"


def _load() -> dict:
    if STATE.exists():
        return json.loads(STATE.read_text())
    labels = {str(i): ["INBOX", *extra] for i, (_, _, extra, _) in enumerate(INBOX, 1)}
    return {"history": 1, "labels": labels, "changed": {}, "names": {"INBOX": "INBOX"}}


class DemoClient:
    def __init__(self) -> None:
        self.state = _load()

    def _save(self) -> None:
        STATE.write_text(json.dumps(self.state))

    def _message(self, mid: str) -> Message:
        sender, subject, _, ok = INBOX[int(mid) - 1]
        domain = sender.rpartition("@")[2]
        headers = {"authentication-results": SPF_DKIM_OK.format(d=domain) if ok else ""}
        return Message(
            mid,
            mid,
            "",
            sender,
            subject,
            None,
            tuple(self.state["labels"][mid]),
            headers=headers,
            internal_ms=10_000 - int(mid),
        )

    # Reading
    def get_profile(self):
        return {"emailAddress": "demo@example.com", "historyId": str(self.state["history"])}

    def history_changes(self, start):
        since = int(start)
        changed = [m for m, h in self.state["changed"].items() if h > since]
        return [("added", m, ()) for m in changed], str(self.state["history"])

    def list_ids(self, limit=None):
        return list(self.state["labels"])[:limit]

    def get_messages(self, ids, progress=None, missing_ok=False):
        return [self._message(i) for i in ids]

    # Changing
    def list_labels(self):
        return dict(self.state["names"])

    def ensure_labels(self, names):
        for n in ["Organizer", *names]:
            self.state["names"].setdefault(n, f"Label_{len(self.state['names'])}")
        self._save()
        return {n: self.state["names"][n] for n in names}

    def batch_modify(self, ids, add=(), remove=()):
        self.state["history"] += 1
        for mid in ids:
            cur = [x for x in self.state["labels"][mid] if x not in remove]
            self.state["labels"][mid] = cur + [a for a in add if a not in cur]
            self.state["changed"][mid] = self.state["history"]
        self._save()


if __name__ == "__main__":
    client = DemoClient()
    cli._client = lambda scopes=None: client
    sys.argv[0] = "gmail-organizer"
    cli.app()
