"""Redaction: what an AI model is allowed to see about an email.

Only the sender and the subject are ever sent, never the body (the tool cannot read bodies). Before
that, anything that identifies you or your money is masked:

- email addresses, links, phone numbers -> [email], [link], [phone]
- amounts (Rs 588.82, ₹1,200, $5, INR 99) -> [amount]
- one-time codes and any run of 3+ digits (order, account, card numbers) -> [number]
- words you list in ``ai.redact_words`` (your name, for example) -> [redacted]

The sender is reduced too: the domain is kept (it is what tells "swiggy.in" from "zomato.com"),
but the part before the @ is kept only for role addresses such as noreply@ or support@. A personal
address like jane.doe@gmail.com becomes [person]@gmail.com, and its display name is dropped.

`gmail-organizer suggest --preview` prints exactly this, without sending anything.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

ROLE_PREFIXES = (
    "noreply",
    "no-reply",
    "no_reply",
    "donotreply",
    "do-not-reply",
    "info",
    "hello",
    "hi",
    "support",
    "help",
    "care",
    "team",
    "news",
    "newsletter",
    "updates",
    "update",
    "alerts",
    "alert",
    "notifications",
    "notification",
    "notify",
    "mailer",
    "marketing",
    "offers",
    "deals",
    "orders",
    "order",
    "billing",
    "bills",
    "ebill",
    "invoice",
    "receipts",
    "accounts",
    "account",
    "service",
    "customer",
    "contact",
    "admin",
    "jobs",
    "careers",
    "store",
    "shop",
    "sales",
    "feedback",
    "community",
    "digest",
    "reminder",
    "reminders",
    "security",
    "login",
    "verify",
)

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_AMOUNT = re.compile(
    r"(?:₹|rs\.?|inr|\$|usd|€|eur|£)\s?\d[\d,]*(?:\.\d+)?|\d[\d,]*(?:\.\d+)?\s?(?:rs|inr|usd)\b",
    re.IGNORECASE,
)
_PHONE = re.compile(r"(?<!\w)\+?\d[\d\s-]{8,}\d(?!\w)")
_DIGITS = re.compile(r"\d{3,}")
_MIXED_ID = re.compile(r"\b(?=[A-Z0-9-]*\d)(?=[A-Z0-9-]*[A-Z])[A-Z0-9][A-Z0-9-]{4,}\b")


def redact_subject(subject: str, extra_words: Iterable[str] = ()) -> str:
    text = subject or ""
    text = _EMAIL.sub("[email]", text)
    text = _URL.sub("[link]", text)
    text = _AMOUNT.sub("[amount]", text)
    text = _PHONE.sub("[phone]", text)
    text = _MIXED_ID.sub("[number]", text)  # IN227504, KS-132050, 04030220678_wifi parts
    text = _DIGITS.sub("[number]", text)
    for word in extra_words:
        word = word.strip()
        if word:
            # Whole word, plus longer forms of it: "Ravi" also hides "Ravindra".
            text = re.sub(r"\b" + re.escape(word) + r"\w*", "[redacted]", text, flags=re.I)
    return re.sub(r"\s+", " ", text).strip()


def _is_role(local: str) -> bool:
    """noreply@, support@, googleplay-noreply@, store+123@ ...: a company, not a person."""
    local = local.lower()
    parts = [p for p in re.split(r"[+.\-_]", local) if p]
    if any(part in ROLE_PREFIXES for part in parts):
        return True
    return local.startswith(ROLE_PREFIXES) or "noreply" in local or "no-reply" in local


def is_person(sender_email: str) -> bool:
    """True when the sender looks like an individual rather than a company mailbox."""
    local = (sender_email or "").rpartition("@")[0]
    return not _is_role(local)


def redact_sender(sender_email: str, sender_name: str = "", extra_words: Iterable[str] = ()) -> str:
    local, _, domain = (sender_email or "").lower().rpartition("@")
    if not domain:
        return "[unknown sender]"
    if _is_role(local):
        name = redact_subject(sender_name, extra_words) if sender_name else ""
        shown = f"{local}@{domain}"
        return f"{name} <{shown}>" if name else shown
    return f"[person]@{domain}"


_GREETING = re.compile(r"^(?:(?:hi|hello|hey|dear)\s+)?([A-Z][a-z]{2,})(?:\s*,|\s*!|\s+[-–]\s)")
_NOT_NAMES = {
    "hello", "welcome", "reminder", "congratulations", "thanks", "thank", "sorry", "today",
    "tomorrow", "good", "great", "last", "final", "urgent", "important", "action", "update",
    "new", "your", "please", "attention", "notice", "alert", "breaking", "psst", "hurry", "wow",
    "surprise", "heads", "quick", "oops", "yes", "okay", "done", "ready",
}  # fmt: skip


def guess_names(messages) -> set[str]:
    """Words used as a greeting ("Ananya, ...", "Hi Ravi, ...") by 2+ different sender domains.

    Marketing mail puts your first name in the subject; Gmail does not tell the tool your name,
    so it is guessed from greetings and hidden like ``redact_words``.
    """
    seen: dict[str, set[str]] = {}
    for m in messages:
        subject = re.sub(r"^[^\w]+", "", m.subject or "")  # drop leading emoji and symbols
        match = _GREETING.match(subject)
        if match and match.group(1).lower() not in _NOT_NAMES:
            seen.setdefault(match.group(1), set()).add(m.sender_domain)
    return {name for name, domains in seen.items() if len(domains) >= 2}
