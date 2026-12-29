from gmail_organizer.trust import aligned, is_authenticated, parse_authentication_results

GOOGLE = (
    "mx.google.com; dkim=pass header.i=@hdfcbank.net header.s=s1 header.b=abc; "
    "spf=pass (google.com: domain of alerts@hdfcbank.net designates 1.2.3.4 as permitted sender)"
    " smtp.mailfrom=alerts@hdfcbank.net; dmarc=pass (p=REJECT sp=REJECT dis=NONE) "
    "header.from=hdfcbank.net"
)


def test_parse_google_header():
    results = {(r.method, r.result, r.domain) for r in parse_authentication_results(GOOGLE)}
    assert results == {
        ("dkim", "pass", "hdfcbank.net"),
        ("spf", "pass", "hdfcbank.net"),
        ("dmarc", "pass", "hdfcbank.net"),
    }


def test_header_not_added_by_google_is_ignored():
    forged = GOOGLE.replace("mx.google.com", "evil.example")
    assert parse_authentication_results(forged) == []
    assert not is_authenticated(forged, "hdfcbank.net")


def test_pass_for_another_domain_does_not_count():
    lookalike = GOOGLE.replace("hdfcbank.net", "hdfcbank-alerts.com")
    assert not is_authenticated(lookalike, "hdfcbank.net")


def test_fail_does_not_count():
    failed = (
        "mx.google.com; dkim=fail header.d=hdfcbank.net; spf=softfail smtp.mailfrom=hdfcbank.net"
    )
    assert not is_authenticated(failed, "hdfcbank.net")


def test_subdomain_alignment():
    assert is_authenticated(GOOGLE, "alerts.hdfcbank.net")
    assert aligned("mail.sbi.co.in", "sbi.co.in")
    assert not aligned("notsbi.co.in", "sbi.co.in")
    assert not aligned("", "sbi.co.in")


def test_empty_header():
    assert parse_authentication_results("") == []
    assert not is_authenticated("", "x.com")
