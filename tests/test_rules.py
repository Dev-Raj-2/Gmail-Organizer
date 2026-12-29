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
    assert set(rs.trusted_labels) == {Label.BANKING, Label.INVESTMENTS, Label.PAYMENTS}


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


def test_payment_gateway_is_trusted_payments(clf):
    ok = clf.classify(msg("no-reply@razorpay.com", "Payment successful for THE BLEU LABEL"))
    assert ok.label is Label.PAYMENTS
    fake = clf.classify(msg("no-reply@razorpay.com", "Payment successful", auth=""))
    assert fake.label is Label.REVIEW and fake.proposed is Label.PAYMENTS


def test_shipping_subjects_are_shopping(clf):
    for subject in (
        "A shipment from order #IN227504 is out for delivery",
        "Order #55503 confirmed",
        "Your Order Has Been Delivered",
        "A shipment from order KS-132050 is on the way",
    ):
        assert clf.classify(msg("store+1@t.shopifyemail.com", subject)).label is Label.SHOPPING
    assert clf.classify(msg("x@net.shiprocket.in", "Tracking update")).label is Label.SHOPPING


def test_symbol_keywords_match_without_word_boundary():
    from gmail_organizer.rules import _keyword_in

    assert _keyword_in("order #in227504", "order #")
    assert not _keyword_in("reorder #5", "order #")
    assert _keyword_in("your receipt", "receipt") and not _keyword_in("receipts", "receipt")


def test_promotions_by_sender_needs_bulk_header_and_can_be_disabled():
    rs = parse_rules("rules: [{label: Travel, domains: [irctc.co.in]}]")
    bulk = msg("no-reply@youversion.com", "Say hello")
    bulk.headers["list-unsubscribe"] = "<mailto:u@youversion.com>"
    personal = msg("pastor@youversion.com", "Lunch?")
    clf = Classifier(rs, promo_domains={"youversion.com"})
    assert clf.classify(bulk).label is Label.PROMOTIONS
    assert clf.classify(personal).label is None  # no unsubscribe header: not bulk
    assert Classifier(rs).classify(bulk).label is None  # domain never seen in Promotions
    off = parse_rules("promotions_by_sender: false\nrules: [{label: Travel, domains: [x.in]}]")
    assert Classifier(off, promo_domains={"youversion.com"}).classify(bulk).label is None


def test_promotion_domains():
    from gmail_organizer.rules import promotion_domains

    ms = [msg("a@x.com", labels=("INBOX", "CATEGORY_PROMOTIONS")), msg("b@y.com")]
    assert promotion_domains(ms) == {"x.com"}


def test_default_keywords_survive_yaml_parsing():
    rs = parse_rules(rules.default_rules_text())
    keywords = {k for r in rs.rules for k in r.subject_any}
    assert "order #" in keywords
    assert "order" not in keywords  # an unquoted "order #" would silently become "order"
