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


def test_defaults_load_and_cover_every_label_but_review():
    rs = parse_rules(rules.default_rules_text())
    used = {r.label for r in rs.rules}
    assert used == set(Label) - {Label.REVIEW}
    assert set(rs.trusted_labels) == {Label.BANKING, Label.INVESTMENTS, Label.GOVERNMENT}
    assert set(rs.verified_labels) == {Label.PAYMENTS, Label.INSURANCE, Label.SECURITY}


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
    assert clf.classify(msg("a@unknown.example", "Your Receipt #123")).label is Label.PAYMENTS
    assert clf.classify(msg("a@unknown.example", "Receipts are coming")).label is None


def test_first_matching_rule_wins():
    rs = parse_rules(
        """
rules:
  - {label: Jobs, senders: [jobs-noreply@linkedin.com]}
  - {label: Social, domains: [linkedin.com]}
"""
    )
    clf = Classifier(rs)
    assert clf.classify(msg("jobs-noreply@linkedin.com")).label is Label.JOBS
    assert clf.classify(msg("messages-noreply@linkedin.com")).label is Label.SOCIAL
    flipped = Classifier(
        parse_rules(
            """
rules:
  - {label: Social, domains: [linkedin.com]}
  - {label: Jobs, senders: [jobs-noreply@linkedin.com]}
"""
        )
    )
    assert flipped.classify(msg("jobs-noreply@linkedin.com")).label is Label.SOCIAL


def test_rule_kinds_combine_with_and():
    rs = parse_rules(
        "rules: [{label: Payments and Bills, domains: [amazon.in], subject_any: [refund]}]"
    )
    clf = Classifier(rs)
    assert clf.classify(msg("x@amazon.in", "Your refund is processed")).label is Label.PAYMENTS
    assert clf.classify(msg("x@amazon.in", "Your order shipped")).label is None
    assert clf.classify(msg("x@other.example", "Your refund is processed")).label is None


def test_gmail_tab_condition():
    rs = parse_rules("rules: [{label: Social, gmail_tab: social}]")
    social = msg("a@site.example", labels=("INBOX", "CATEGORY_SOCIAL"))
    assert Classifier(rs).classify(social).label is Label.SOCIAL
    assert Classifier(rs).classify(msg("a@site.example")).label is None
    with pytest.raises(ValueError):
        parse_rules("rules: [{label: Social, gmail_tab: spam}]")


def test_star_stands_for_up_to_three_words():
    from gmail_organizer.rules import _keyword_in

    assert _keyword_in("order cs91272629 confirmed", "order * confirmed")
    assert _keyword_in("order #str1/25-26/3 confirmed", "order * confirmed")
    assert _keyword_in("order confirmed", "order * confirmed")
    assert _keyword_in("252346 is your canva code", "is your * code")
    assert not _keyword_in("this is your last chance to use code", "is your * code")
    with pytest.raises(ValueError):
        parse_rules('rules: [{label: Shopping, subject_any: ["*"]}]')


def test_verified_label_from_words_needs_a_verified_company_sender():
    rs = parse_rules("rules: [{label: Payments and Bills, subject_any: [invoice]}]")
    clf = Classifier(rs)
    ok = clf.classify(msg("billing@vendor.example", "Invoice #42"))
    assert ok.label is Label.PAYMENTS and "verified" in ok.reason
    spoofed = clf.classify(msg("billing@vendor.example", "Invoice #42", auth=""))
    assert spoofed.label is Label.REVIEW and spoofed.proposed is Label.PAYMENTS
    personal = clf.classify(msg("someone@gmail.com", "Invoice #42"))
    assert personal.label is Label.REVIEW and "personal" in personal.reason


def test_a_label_cannot_be_trusted_and_verified():
    with pytest.raises(ValueError):
        parse_rules("trusted_labels: [Banking]\nverified_labels: [Banking]")


@pytest.mark.parametrize(
    "sender, subject, tabs, label",
    [
        # Gmail's Promotions tab beats the shop's domain; an order update does not.
        ("offers@myntra.com", "Flat 50% off", ("CATEGORY_PROMOTIONS",), Label.PROMOTIONS),
        ("orders@myntra.com", "Your order is packed", (), Label.SHOPPING),
        # Marketing from a bank is still marketing; its alerts are Banking.
        ("offers@hdfcbank.net", "Pre-approved loan", ("CATEGORY_PROMOTIONS",), Label.PROMOTIONS),
        ("alerts@hdfc.bank.in", "Transaction alert", (), Label.BANKING),
        # A newsletter is reading material, wherever Gmail filed it.
        ("ai@mail.beehiiv.com", "This week in AI", ("CATEGORY_PROMOTIONS",), Label.NEWSLETTERS),
        # Receipts, invoices and bills go to Payments and Bills, whoever sent them.
        ("auto@amazon.in", "Your receipt for order 404", (), Label.PAYMENTS),
        ("automated@airbnb.com", "Confirmed: here's your receipt", (), Label.PAYMENTS),
        ("ebill@airtel.com", "Bill for your Wi-Fi", (), Label.PAYMENTS),
        # Sign-in codes and terms notices go to Accounts and Security.
        ("noreply@tm.openai.com", "Your ChatGPT code is 452053", (), Label.SECURITY),
        ("automated@airbnb.com", "Account activity: New login", (), Label.SECURITY),
        ("no-reply@youtube.com", "Updates to YouTube's Terms of Service", (), Label.SECURITY),
        # Subscriptions are only about plans, trials and renewals.
        ("noreply@tm.openai.com", "Your Go access will end soon", (), Label.SUBSCRIPTIONS),
        ("info@netflix.com", "New on Netflix this week", (), None),
        # Sales language beats order words; "offer letter" is not a sale.
        ("shop@store.example", "Left something behind? 30% off your order", (), Label.PROMOTIONS),
        ("talent@company.example", "Your offer letter", (), Label.JOBS),
        ("support@coursera.org", "Your course starts Monday", (), Label.EDUCATION),
        ("no-reply@zoom.us", "Workshop confirmation", (), Label.EVENTS),
        ("noreply@github.com", "[repo] New issue", (), Label.WORK_TOOLS),
        ("alerts@licindia.in", "Premium due", (), Label.INSURANCE),
        ("x@forum.example", "New reply", ("CATEGORY_SOCIAL",), Label.SOCIAL),
    ],
)
def test_defaults_pick_the_nearest_label(clf, sender, subject, tabs, label):
    assert clf.classify(msg(sender, subject, labels=("INBOX", *tabs))).label is label


def test_government_and_bank_words_from_strangers_go_to_review(clf):
    gov = clf.classify(msg("noreply@incometax.gov.in", "Refund issued"))
    assert gov.label is Label.GOVERNMENT and "verified" in gov.reason
    for subject in ("Your KYC is pending, update now", "Income tax refund approved"):
        d = clf.classify(msg("alerts@refund-desk.example", subject))
        assert d.label is Label.REVIEW and d.proposed in (Label.BANKING, Label.GOVERNMENT)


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
