import pytest

from gmail_organizer import rules
from gmail_organizer.gmail import Message
from gmail_organizer.rules import Classifier, Label, parse_rules

PASS = "mx.google.com; dkim=pass header.d={d}; spf=pass smtp.mailfrom=x@{d}"


def msg(sender, subject="hello", auth=None, labels=("INBOX",)):
    domain = sender.rpartition("@")[2]
    headers = {"authentication-results": auth if auth is not None else PASS.format(d=domain)}
    return Message(
        id="1",
        thread_id="t",
        sender_name="",
        sender_email=sender,
        subject=subject,
        date=None,
        label_ids=tuple(labels),
        headers=headers,
    )


@pytest.fixture(scope="module")
def clf():
    return Classifier(parse_rules(rules.default_rules_text()))


def test_defaults_load_and_cover_every_label_but_review_and_promotions():
    rs = parse_rules(rules.default_rules_text())
    used = {r.label for r in rs.rules}
    assert used == set(Label) - {Label.REVIEW, Label.PROMOTIONS}
    assert set(rs.trusted_labels) == {Label.BANKING, Label.INVESTMENTS}


def test_domain_rule(clf):
    d = clf.classify(msg("noreply@swiggy.in"))
    assert d.label is Label.ORDERS_AND_FOOD
    assert d.label.gmail_name == "Organizer/Orders and Food"


def test_subdomain_matches(clf):
    assert clf.classify(msg("auto-confirm@mails.amazon.in")).label is Label.SHOPPING


def test_lookalike_domain_does_not_match(clf):
    assert clf.classify(msg("deals@notswiggy.in")).label is None


def test_trusted_label_needs_verified_sender(clf):
    ok = clf.classify(msg("alerts@hdfcbank.net"))
    assert ok.label is Label.BANKING and "verified" in ok.reason

    spoofed = clf.classify(msg("alerts@hdfcbank.net", auth=""))
    assert spoofed.label is Label.REVIEW
    assert spoofed.proposed is Label.BANKING


def test_trusted_label_never_from_subject_keywords():
    rs = parse_rules("rules: [{label: Banking, subject_any: [statement]}]")
    d = Classifier(rs).classify(msg("x@scam.example", subject="Your account statement"))
    assert d.label is Label.REVIEW and d.proposed is Label.BANKING


def test_subject_keyword_whole_words(clf):
    assert clf.classify(msg("a@unknown.example", "Your Receipt #123")).label is Label.SUBSCRIPTIONS
    assert clf.classify(msg("a@unknown.example", "Receipts are coming")).label is None


def test_exact_sender_beats_domain():
    rs = parse_rules(
        """
rules:
  - {label: Shopping, domains: [linkedin.com]}
  - {label: Jobs, senders: [jobs-noreply@linkedin.com]}
"""
    )
    assert Classifier(rs).classify(msg("jobs-noreply@linkedin.com")).label is Label.JOBS


def test_longest_domain_wins():
    rs = parse_rules(
        """
rules:
  - {label: Shopping, domains: [google.com]}
  - {label: Subscriptions, domains: [payments.google.com]}
"""
    )
    assert Classifier(rs).classify(msg("x@payments.google.com")).label is Label.SUBSCRIPTIONS


def test_gmail_promotions_tab_is_respected(clf):
    d = clf.classify(msg("news@unknown.example", labels=("INBOX", "CATEGORY_PROMOTIONS")))
    assert d.label is Label.PROMOTIONS


def test_unmatched(clf):
    assert clf.classify(msg("friend@gmail.com")).label is None


@pytest.mark.parametrize(
    "bad",
    [
        "rules: [{label: Bankng, domains: [x.com]}]",  # typo in label
        "rules: [{label: Banking}]",  # empty rule
        "rules: [{label: Banking, domain: [x.com]}]",  # unknown key
        "version: 2",
    ],
)
def test_invalid_rules_are_rejected(bad):
    with pytest.raises(ValueError):
        parse_rules(bad)


def test_load_rules_prefers_user_file(tmp_path, monkeypatch):
    monkeypatch.setenv("GMAIL_ORGANIZER_HOME", str(tmp_path))
    _, source = rules.load_rules()
    assert source == "built-in defaults"
    (tmp_path / "rules.yaml").write_text("rules: [{label: Travel, domains: [x.com]}]")
    rs, source = rules.load_rules()
    assert source.endswith("rules.yaml") and rs.rules[0].label is Label.TRAVEL
