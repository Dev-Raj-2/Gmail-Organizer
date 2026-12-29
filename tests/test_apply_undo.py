import json
import os
import stat

import pytest
from typer.testing import CliRunner

from gmail_organizer import audit, cli, paths
from gmail_organizer.cli import app
from gmail_organizer.gmail import Message

runner = CliRunner()
PASS = "mx.google.com; dkim=pass header.d={d}"


def m(mid, sender, subject="s", labels=("INBOX",)):
    d = sender.rpartition("@")[2]
    return Message(
        mid,
        "t",
        "",
        sender,
        subject,
        None,
        labels,
        headers={"authentication-results": PASS.format(d=d)},
    )


class FakeClient:
    """Mailbox in memory. Records every change so tests can check exactly what was sent."""

    def __init__(self, messages):
        self.messages = {x.id: x for x in messages}
        self.labels = {"INBOX": "INBOX"}
        self.modify_calls = []
        self.created = []

    def recent(self, limit, progress=None):
        return list(self.messages.values())[:limit]

    # Enough of the Gmail client for sync: always a full read, since history "expires".
    def get_profile(self):
        return {"emailAddress": "test@example.com", "historyId": "1"}

    def history_changes(self, start):
        from gmail_organizer.gmail import HistoryExpired

        raise HistoryExpired("expired", 404)

    def list_ids(self, limit=None):
        return [x.id for x in self.recent(limit)]

    def get_messages(self, ids, progress=None, missing_ok=False):
        by_id = {x.id: x for x in self.recent(None)}
        return [by_id[i] for i in ids if i in by_id]

    def list_labels(self):
        return dict(self.labels)

    def ensure_labels(self, names):
        for n in ["Organizer", *names]:
            if n not in self.labels:
                self.labels[n] = "Label_" + str(len(self.labels))
                self.created.append(n)
        return {n: self.labels[n] for n in names}

    def batch_modify(self, ids, add=(), remove=()):
        assert "INBOX" not in remove
        self.modify_calls.append((tuple(ids), tuple(add), tuple(remove)))
        for i in ids:
            cur = self.messages[i]
            new = [x for x in cur.label_ids if x not in remove] + [a for a in add]
            self.messages[i] = Message(
                cur.id,
                cur.thread_id,
                "",
                cur.sender_email,
                cur.subject,
                None,
                tuple(new),
                headers=cur.headers,
            )


@pytest.fixture
def mailbox(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_OVERRIDE, str(tmp_path))
    fake = FakeClient(
        [
            m("1", "noreply@swiggy.in", "Order delivered"),
            m("2", "ebill@airtel.com", "Bill"),
            m("3", "alerts@hdfcbank.net", "Statement"),
            m("4", "friend@gmail.com", "Hi"),
        ]
    )
    monkeypatch.setattr(cli, "_client", lambda scopes=None: fake)
    monkeypatch.setattr(cli, "_interactive", lambda: True)
    return fake


def test_apply_asks_and_cancel_changes_nothing(mailbox):
    result = runner.invoke(app, ["apply"], input="n\n")
    assert result.exit_code == 1
    assert "Cancelled" in result.output
    assert mailbox.modify_calls == [] and mailbox.created == []
    assert not paths.audit_log_path().exists()


def test_apply_labels_and_logs(mailbox):
    result = runner.invoke(app, ["apply"], input="y\n")
    assert result.exit_code == 0, result.output
    assert "Organizer/Orders and Food" in result.output
    assert mailbox.created[0] == "Organizer"
    labelled = {i for ids, _, _ in mailbox.modify_calls for i in ids}
    assert labelled == {"1", "2", "3"}  # the friend is untouched
    assert all(remove == () for _, _, remove in mailbox.modify_calls)  # nothing to move yet
    assert "INBOX" in mailbox.messages["1"].label_ids  # nothing archived

    log = paths.audit_log_path()
    assert os.name == "nt" or stat.S_IMODE(log.stat().st_mode) == 0o600
    rows = [json.loads(x) for x in log.read_text().splitlines()]
    label_rows = [r for r in rows if r["action"] == "label"]
    assert {r["message_id"] for r in label_rows} == {"1", "2", "3"}
    row = next(r for r in label_rows if r["message_id"] == "1")
    assert row["labels_before"] == ["INBOX"]
    assert set(row["labels_after"]) == {"INBOX", mailbox.labels["Organizer/Orders and Food"]}


def test_apply_twice_is_a_no_op(mailbox):
    runner.invoke(app, ["apply", "-y"])
    calls = len(mailbox.modify_calls)
    result = runner.invoke(app, ["apply", "-y"])
    assert "Nothing to do" in result.output
    assert len(mailbox.modify_calls) == calls


def test_apply_filters_by_sender_and_label(mailbox):
    runner.invoke(app, ["apply", "-y", "--sender", "airtel.com"])
    assert [ids for ids, _, _ in mailbox.modify_calls] == [("2",)]
    runner.invoke(app, ["apply", "-y", "--label", "Banking"])
    assert [ids for ids, _, _ in mailbox.modify_calls][-1] == ("3",)


OLD_RULES = "rules: [{label: Subscriptions, domains: [airtel.com]}]"


def test_apply_moves_a_message_to_its_new_label_and_undo_restores_it(mailbox, tmp_path):
    old = tmp_path / "old.yaml"
    old.write_text(OLD_RULES)
    runner.invoke(app, ["apply", "-y", "--rules", str(old)])
    subs = mailbox.labels["Organizer/Subscriptions"]
    assert subs in mailbox.messages["2"].label_ids

    result = runner.invoke(app, ["apply", "-y", "--sender", "airtel.com"])
    assert result.exit_code == 0, result.output
    assert "moving 1 from Subscriptions" in result.output
    pay = mailbox.labels["Organizer/Payments and Bills"]
    assert set(mailbox.messages["2"].label_ids) == {"INBOX", pay}  # exactly one Organizer label

    runner.invoke(app, ["undo", "-y"])  # the move
    assert set(mailbox.messages["2"].label_ids) == {"INBOX", subs}
    runner.invoke(app, ["apply", "-y", "--sender", "airtel.com"])
    runner.invoke(app, ["undo", "-y", "--all"])  # both runs, newest first
    assert set(mailbox.messages["2"].label_ids) == {"INBOX"}


def test_apply_leaves_labels_you_set_yourself(mailbox):
    mailbox.labels["Organizer/Shopping"] = "Label_mine"
    cur = mailbox.messages["2"]
    mailbox.messages["2"] = Message(
        cur.id,
        "t",
        "",
        cur.sender_email,
        cur.subject,
        None,
        ("INBOX", "Label_mine"),
        headers=cur.headers,
    )
    result = runner.invoke(app, ["apply", "-y"])
    assert "Skipped 1 messages whose Organizer label you changed" in result.output
    assert mailbox.messages["2"].label_ids == ("INBOX", "Label_mine")


def test_undo_reverses_latest_run_exactly_once(mailbox):
    runner.invoke(app, ["apply", "-y"])
    before_undo = {i: x.label_ids for i, x in mailbox.messages.items()}
    assert before_undo["1"] != ("INBOX",)

    result = runner.invoke(app, ["undo"], input="y\n")
    assert result.exit_code == 0, result.output
    assert all(x.label_ids == ("INBOX",) for x in mailbox.messages.values())

    again = runner.invoke(app, ["undo", "-y"])
    assert again.exit_code == 1
    assert "Nothing to undo" in again.output

    listing = runner.invoke(app, ["undo", "--list"]).output
    assert "undone" in listing


def test_undo_picks_a_specific_run(mailbox):
    runner.invoke(app, ["apply", "-y", "--sender", "swiggy.in"])
    first = audit.runs()[0].run_id
    runner.invoke(app, ["apply", "-y", "--sender", "airtel.com"])
    runner.invoke(app, ["undo", "-y", "--run", first])
    assert mailbox.messages["1"].label_ids == ("INBOX",)
    assert mailbox.messages["2"].label_ids != ("INBOX",)  # the other run stays


def test_undo_skips_labels_deleted_since(mailbox):
    runner.invoke(app, ["apply", "-y", "--sender", "swiggy.in"])
    del mailbox.labels["Organizer/Orders and Food"]
    assert runner.invoke(app, ["undo", "-y"]).exit_code == 0
    assert mailbox.modify_calls[-1][2] == ()  # did not try to remove a missing label


def test_undo_cancel(mailbox):
    runner.invoke(app, ["apply", "-y"])
    calls = len(mailbox.modify_calls)
    assert runner.invoke(app, ["undo"], input="n\n").exit_code == 1
    assert len(mailbox.modify_calls) == calls


def test_without_a_terminal_apply_refuses_unless_yes(mailbox, monkeypatch):
    monkeypatch.setattr(cli, "_interactive", lambda: False)
    result = runner.invoke(app, ["apply"], input="y\n")
    assert result.exit_code == 1
    assert "--yes" in result.output
    assert mailbox.modify_calls == [] and mailbox.created == []
    assert runner.invoke(app, ["apply", "--yes"]).exit_code == 0
    assert mailbox.modify_calls


def test_undo_all_reverses_every_run(mailbox):
    runner.invoke(app, ["apply", "-y", "--sender", "swiggy.in"])
    runner.invoke(app, ["apply", "-y", "--sender", "airtel.com"])
    result = runner.invoke(app, ["undo", "--all", "-y"])
    assert result.exit_code == 0, result.output
    assert "2 messages from 2 run(s)" in result.output
    assert all(x.label_ids == ("INBOX",) for x in mailbox.messages.values())
    assert all(r.undone for r in audit.runs())


def test_undo_by_sender_spans_runs_and_leaves_others(mailbox):
    mailbox.messages["5"] = m("5", "update@airtel.com", "Receipt")
    runner.invoke(app, ["apply", "-y", "--sender", "ebill@airtel.com"])  # run 1: message 2
    runner.invoke(app, ["apply", "-y"])  # run 2: messages 1, 3, 5
    result = runner.invoke(app, ["undo", "--sender", "airtel.com", "-y"])
    assert result.exit_code == 0, result.output
    assert mailbox.messages["2"].label_ids == ("INBOX",)
    assert mailbox.messages["5"].label_ids == ("INBOX",)
    assert mailbox.messages["1"].label_ids != ("INBOX",)  # swiggy keeps its label
    listing = runner.invoke(app, ["undo", "--list"]).output
    assert "partly undone (2 left)" in listing  # run 2 still has swiggy and hdfc
    # The rest of run 2 can still be undone; airtel is not reversed twice.
    calls = len(mailbox.modify_calls)
    runner.invoke(app, ["undo", "-y"])
    reversed_ids = {i for ids, _, _ in mailbox.modify_calls[calls:] for i in ids}
    assert reversed_ids == {"1", "3"}


def test_undo_run_and_all_conflict(mailbox):
    assert runner.invoke(app, ["undo", "--all", "--run", "x"]).exit_code == 1


def test_sender_matches():
    assert audit.sender_matches("ebill@airtel.com", "airtel.com")
    assert audit.sender_matches("x@mail.airtel.com", "@airtel.com")
    assert audit.sender_matches("ebill@airtel.com", "EBILL@airtel.com")
    assert not audit.sender_matches("x@notairtel.com", "airtel.com")
    assert not audit.sender_matches("x@airtel.com", "")
