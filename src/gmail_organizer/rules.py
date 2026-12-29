"""YAML rules engine: map senders, domains, subject words and Gmail tabs to a fixed set of labels.

Rules are checked from top to bottom and the first one that matches wins, like Gmail's own filters.
A rule matches when every condition it lists holds: the sender (an exact address or a domain), a
subject word, and a Gmail tab. Rules are fast, free and predictable, so they run before the
optional AI. Labels that need a trusted or verified sender pass through the trust gate in
``trust.py``; a failure sends the message to Review instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from functools import lru_cache
from importlib import resources
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from gmail_organizer import paths
from gmail_organizer.gmail import Message
from gmail_organizer.trust import is_authenticated, is_free_mail

PARENT_LABEL = "Organizer"


class Label(StrEnum):
    BANKING = "Banking"
    INVESTMENTS = "Investments"
    GOVERNMENT = "Government and Tax"
    PAYMENTS = "Payments and Bills"
    INSURANCE = "Insurance"
    SECURITY = "Accounts and Security"
    ORDERS_AND_FOOD = "Orders and Food"
    SHOPPING = "Shopping"
    TRAVEL = "Travel"
    JOBS = "Jobs"
    HEALTH = "Health"
    EDUCATION = "Education"
    EVENTS = "Events"
    WORK_TOOLS = "Work Tools"
    SUBSCRIPTIONS = "Subscriptions"
    NEWSLETTERS = "Newsletters"
    SOCIAL = "Social"
    PROMOTIONS = "Promotions"
    REVIEW = "Review"

    @property
    def gmail_name(self) -> str:
        return f"{PARENT_LABEL}/{self.value}"


# Gmail's inbox tabs, as rules name them, and the system label Gmail puts on mail in each tab.
GMAIL_TABS = {
    "primary": "CATEGORY_PERSONAL",
    "promotions": "CATEGORY_PROMOTIONS",
    "social": "CATEGORY_SOCIAL",
    "updates": "CATEGORY_UPDATES",
    "forums": "CATEGORY_FORUMS",
}


def _lower_list(values: list[str]) -> list[str]:
    return [v.strip().lower() for v in values if v and v.strip()]


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: Label
    senders: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)
    subject_any: list[str] = Field(default_factory=list)
    gmail_tab: list[str] = Field(default_factory=list)

    @field_validator("senders")
    @classmethod
    def _lower(cls, v: list[str]) -> list[str]:
        return _lower_list(v)

    @field_validator("subject_any")
    @classmethod
    def _keywords(cls, v: list[str]) -> list[str]:
        words = _lower_list(v)
        for w in words:
            if not w.replace("*", "").strip():
                raise ValueError(f"subject word {w!r} needs some text besides *")
        return words

    @field_validator("domains")
    @classmethod
    def _domains(cls, v: list[str]) -> list[str]:
        return [d.lstrip("@.") for d in _lower_list(v)]

    @field_validator("gmail_tab", mode="before")
    @classmethod
    def _tabs(cls, v: str | list[str]) -> list[str]:
        tabs = _lower_list([v] if isinstance(v, str) else list(v))
        for t in tabs:
            if t not in GMAIL_TABS:
                raise ValueError(f"gmail_tab {t!r} must be one of {', '.join(GMAIL_TABS)}")
        return tabs

    @model_validator(mode="after")
    def _not_empty(self) -> Rule:
        if not (self.senders or self.domains or self.subject_any or self.gmail_tab):
            raise ValueError(
                f"rule for {self.label} needs senders, domains, subject_any or gmail_tab"
            )
        return self

    @property
    def by_sender(self) -> bool:
        """True if the rule names who the mail is from, not just what it says."""
        return bool(self.senders or self.domains)

    def match(self, message: Message, subject: str) -> str | None:
        """Why the rule matches ``message`` (``subject`` already lowercased), or None."""
        why = []
        if self.by_sender:
            sender, domain = message.sender_email, message.sender_domain
            if sender and sender in self.senders:
                why.append(f"sender {sender}")
            else:
                hit = next((d for d in self.domains if domain and _domain_matches(domain, d)), None)
                if hit is None:
                    return None
                why.append(f"domain {hit}")
        if self.subject_any:
            word = next((w for w in self.subject_any if _keyword_in(subject, w)), None)
            if word is None:
                return None
            why.append(f'subject has "{word}"')
        if self.gmail_tab:
            tab = next((t for t in self.gmail_tab if GMAIL_TABS[t] in message.label_ids), None)
            if tab is None:
                return None
            why.append(f"Gmail's {tab.title()} tab")
        return ", ".join(why)


class AISettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider: str = "ollama"  # "ollama" (local, free) or "claude" (cloud, needs an API account)
    # None: qwen2.5:7b for ollama (llama3.2:3b is lighter), claude-haiku-5-5 for claude
    model: str | None = None
    redact_words: list[str] = Field(default_factory=list)  # e.g. your first name

    @field_validator("provider")
    @classmethod
    def _provider(cls, v: str) -> str:
        if v not in ("ollama", "claude"):
            raise ValueError("ai.provider must be ollama or claude")
        return v


class RuleSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    # Only from a sender or domain rule, and only when Gmail verified the sender.
    trusted_labels: list[Label] = Field(
        default_factory=lambda: [Label.BANKING, Label.INVESTMENTS, Label.GOVERNMENT]
    )
    # Subject words may pick these, but only for a verified sender that is not a free mailbox.
    verified_labels: list[Label] = Field(
        default_factory=lambda: [Label.PAYMENTS, Label.INSURANCE, Label.SECURITY]
    )
    # Bulk mail (with List-Unsubscribe) from a domain Gmail already files some mail from under
    # Promotions counts as Promotions too, when no rule matched.
    promotions_by_sender: bool = True
    rules: list[Rule] = Field(default_factory=list)
    auto_trash: list[str] = Field(default_factory=list)  # used from step 7
    ai: AISettings = Field(default_factory=AISettings)

    @field_validator("version")
    @classmethod
    def _version(cls, v: int) -> int:
        if v != 1:
            raise ValueError(f"unsupported rules version {v}")
        return v

    @model_validator(mode="after")
    def _levels(self) -> RuleSet:
        both = set(self.trusted_labels) & set(self.verified_labels)
        if both:
            names = ", ".join(sorted(both))
            raise ValueError(f"{names} cannot be in both trusted_labels and verified_labels")
        if Label.REVIEW in self.trusted_labels or Label.REVIEW in self.verified_labels:
            raise ValueError("Review cannot be a trusted or verified label")
        return self


@dataclass(frozen=True)
class Decision:
    label: Label | None  # None: rules could not place it
    reason: str
    proposed: Label | None = None  # set when the trust gate overrode a trusted label


def default_rules_text() -> str:
    return resources.files("gmail_organizer").joinpath("default_rules.yaml").read_text("utf-8")


def user_rules_path() -> Path:
    return paths.config_dir() / "rules.yaml"


def parse_rules(text: str) -> RuleSet:
    return RuleSet.model_validate(yaml.safe_load(text) or {})


def load_rules(path: Path | None = None) -> tuple[RuleSet, str]:
    """Load ``path``, else the user's rules.yaml, else the defaults. Returns (rules, source)."""
    path = path or user_rules_path()
    if path.exists():
        return parse_rules(path.read_text(encoding="utf-8")), str(path)
    return parse_rules(default_rules_text()), "built-in defaults"


def _domain_matches(sender_domain: str, rule_domain: str) -> bool:
    return sender_domain == rule_domain or sender_domain.endswith("." + rule_domain)


# In a subject word, "*" stands for up to three words: "order * confirmed" matches
# "Order CS91272629 confirmed" and "order confirmed".
_GAP = r"(?:\s+\S+){0,3}\s+"


@lru_cache(maxsize=4096)
def _keyword_pattern(keyword: str) -> re.Pattern[str]:
    pieces = []
    for part in (p.strip() for p in keyword.split("*")):
        if part:
            # Whole words, except on a side that ends in a symbol ("order #", "invitation:").
            before = r"(?<!\w)" if part[:1].isalnum() else ""
            after = r"(?!\w)" if part[-1:].isalnum() else ""
            pieces.append(before + re.escape(part) + after)
    return re.compile(_GAP.join(pieces))


def _keyword_in(subject: str, keyword: str) -> bool:
    """Whole-word match; "order #" matches "order #IN227504", and * stands for up to 3 words."""
    return _keyword_pattern(keyword).search(subject) is not None


def promotion_domains(messages) -> set[str]:
    """Sender domains with at least one message in Gmail's Promotions tab."""
    return {m.sender_domain for m in messages if "CATEGORY_PROMOTIONS" in m.label_ids}


class Classifier:
    def __init__(
        self,
        ruleset: RuleSet,
        promo_domains: set[str] | None = None,
        suggestions: dict[str, tuple[str, str, str]] | None = None,
    ) -> None:
        self.ruleset = ruleset
        self.trusted = set(ruleset.trusted_labels)
        self.verified = set(ruleset.verified_labels)
        self.promo_domains = promo_domains or set()
        self.suggestions = suggestions or {}

    def _verify(self, label: Label, message: Message, why: str) -> Decision:
        auth = message.headers.get("authentication-results", "")
        if is_authenticated(auth, message.sender_domain):
            return Decision(label, why + ", sender verified")
        return Decision(Label.REVIEW, why + ", but Gmail could not verify the sender", label)

    def _decide(self, label: Label, message: Message, why: str, by_sender: bool) -> Decision:
        if label in self.trusted:
            if not by_sender:
                # Anyone can write any subject: never trust on words alone.
                return Decision(Label.REVIEW, why + ", sender not on a trusted list", label)
            return self._verify(label, message, why)
        if label in self.verified:
            if not by_sender and is_free_mail(message.sender_domain):
                return Decision(Label.REVIEW, why + ", but sent from a personal mailbox", label)
            return self._verify(label, message, why)
        return Decision(label, why)

    def classify(self, message: Message) -> Decision:
        subject = message.subject.lower()
        for rule in self.ruleset.rules:
            why = rule.match(message, subject)
            if why is not None:
                return self._decide(rule.label, message, why, rule.by_sender)

        sender, domain = message.sender_email, message.sender_domain
        if (
            self.ruleset.promotions_by_sender
            and domain in self.promo_domains
            and "list-unsubscribe" in message.headers
        ):
            return Decision(Label.PROMOTIONS, "bulk mail from a sender Gmail files as Promotions")
        if sender in self.suggestions:
            label_name, confidence, source = self.suggestions[sender]
            try:
                label = Label(label_name)
            except ValueError:
                label = Label.REVIEW
            if label in self.trusted or label is Label.REVIEW or confidence != "high":
                return Decision(Label.REVIEW, f"AI was unsure ({source})")
            return self._decide(label, message, f"AI suggestion ({source})", by_sender=False)
        return Decision(None, "no rule matched")
