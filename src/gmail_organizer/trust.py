"""Sender trust gate: did Gmail authenticate the sender's domain?

Gmail's receiving server prepends an ``Authentication-Results`` header whose authserv-id is
``mx.google.com``. Anything a sender writes themselves sits below it, so only the first header is
read, and only if Google added it. A message is trusted for a domain when DKIM, SPF or DMARC passed
for a domain aligned with that domain (equal, or one a subdomain of the other).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

GOOGLE_AUTHSERV = "mx.google.com"

_COMMENT = re.compile(r"\([^()]*\)")
_RESULT = re.compile(r"^\s*(dkim|spf|dmarc)\s*=\s*(\w+)(.*)$", re.IGNORECASE | re.DOTALL)
_PROP = re.compile(r"(header\.d|header\.i|header\.from|smtp\.mailfrom)\s*=\s*([^\s;]+)", re.I)


@dataclass(frozen=True)
class AuthResult:
    method: str  # dkim, spf or dmarc
    result: str  # pass, fail, softfail, neutral, none, ...
    domain: str  # the domain the result is about, lowercased


def _domain(value: str) -> str:
    return value.rpartition("@")[2].strip().strip(".").lower()


def parse_authentication_results(header: str) -> list[AuthResult]:
    """Parse one Authentication-Results header. Returns [] unless Google's server added it."""
    text = _COMMENT.sub("", header or "")
    parts = text.split(";")
    if not parts or parts[0].strip().lower() != GOOGLE_AUTHSERV:
        return []
    results = []
    for part in parts[1:]:
        m = _RESULT.match(part)
        if not m:
            continue
        method, result, rest = m.group(1).lower(), m.group(2).lower(), m.group(3)
        props = {k.lower(): v for k, v in _PROP.findall(rest)}
        if method == "dkim":
            domain = props.get("header.d") or props.get("header.i", "")
        elif method == "spf":
            domain = props.get("smtp.mailfrom", "")
        else:
            domain = props.get("header.from", "")
        results.append(AuthResult(method, result, _domain(domain)))
    return results


def aligned(a: str, b: str) -> bool:
    """True if the domains are equal or one is a subdomain of the other."""
    a, b = a.lower().strip("."), b.lower().strip(".")
    if not a or not b:
        return False
    return a == b or a.endswith("." + b) or b.endswith("." + a)


def is_authenticated(header: str, sender_domain: str) -> bool:
    """True if Gmail saw a DKIM, SPF or DMARC pass aligned with ``sender_domain``."""
    return any(
        r.result == "pass" and aligned(r.domain, sender_domain)
        for r in parse_authentication_results(header)
    )


# Free mailbox providers: anyone can open an address here, so a match on subject words alone says
# nothing about who sent it. Labels that need a verified sender ignore keyword matches from these.
FREE_MAIL_DOMAINS = frozenset(
    {
        "gmail.com",
        "googlemail.com",
        "yahoo.com",
        "yahoo.co.in",
        "ymail.com",
        "rediffmail.com",
        "outlook.com",
        "hotmail.com",
        "live.com",
        "msn.com",
        "icloud.com",
        "me.com",
        "mac.com",
        "aol.com",
        "proton.me",
        "protonmail.com",
        "pm.me",
        "zohomail.in",
        "zohomail.com",
        "gmx.com",
        "yandex.com",
        "mail.com",
    }
)


def is_free_mail(domain: str) -> bool:
    return domain.lower().strip(".") in FREE_MAIL_DOMAINS
