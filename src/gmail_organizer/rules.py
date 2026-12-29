"""YAML rules engine: map senders, domains and subject keywords to a fixed set of labels.

Rules are fast, free and predictable, so they always run first. A message they cannot place is left
unclassified (step 6 hands those to the optional LLM). Trusted labels pass through the sender trust
gate in ``trust.py``; a failure sends the message to Review instead.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from importlib import resources
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from gmail_organizer import paths
from gmail_organizer.gmail import Message
from gmail_organizer.trust import is_authenticated

PARENT_LABEL = "Organizer"


class Label(StrEnum):
    BANKING = "Banking"
    INVESTMENTS = "Investments"
    ORDERS_AND_FOOD = "Orders and Food"
    SHOPPING = "Shopping"
    TRAVEL = "Travel"
    JOBS = "Jobs"
    HEALTH = "Health"
    SUBSCRIPTIONS = "Subscriptions"
    PAYMENTS = "Payments and Bills"
    PROMOTIONS = "Promotions"
    REVIEW = "Review"

    @property
    def gmail_name(self) -> str:
        return f"{PARENT_LABEL}/{self.value}"


def _lower_list(values: list[str]) -> list[str]:
    return [v.strip().lower() for v in values if v and v.strip()]


class Rule(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: Label
    senders: list[str] = Field(default_factory=list)
    domains: list[str] = Field(default_factory=list)
    subject_any: list[str] = Field(default_factory=list)

    @field_validator("senders", "subject_any")
    @classmethod
    def _lower(cls, v: list[str]) -> list[str]:
        return _lower_list(v)

    @field_validator("domains")
    @classmethod
    def _domains(cls, v: list[str]) -> list[str]:
        return [d.lstrip("@.") for d in _lower_list(v)]

    @model_validator(mode="after")
    def _not_empty(self) -> Rule:
        if not (self.senders or self.domains or self.subject_any):
            raise ValueError(f"rule for {self.label} needs senders, domains or subject_any")
        return self


class RuleSet(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = 1
    trusted_labels: list[Label] = Field(
        default_factory=lambda: [Label.BANKING, Label.INVESTMENTS, Label.PAYMENTS]
    )
    # Bulk mail (with List-Unsubscribe) from a domain Gmail already files some mail from under
    # Promotions counts as Promotions too, when no other rule matched.
    promotions_by_sender: bool = True
    rules: list[Rule] = Field(default_factory=list)
    auto_trash: list[str] = Field(default_factory=list)  # used from step 7

    @field_validator("version")
    @classmethod
    def _version(cls, v: int) -> int:
        if v != 1:
            raise ValueError(f"unsupported rules version {v}")
        return v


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


def _keyword_in(subject: str, keyword: str) -> bool:
    """Whole-word match; a keyword that starts or ends with a symbol ("order #") is not bounded
    on that side, so "order #" matches "order #IN227504"."""
    before = r"(?<!\w)" if keyword[:1].isalnum() else ""
    after = r"(?!\w)" if keyword[-1:].isalnum() else ""
    return re.search(before + re.escape(keyword) + after, subject) is not None


def promotion_domains(messages) -> set[str]:
    """Sender domains with at least one message in Gmail's Promotions tab."""
    return {m.sender_domain for m in messages if "CATEGORY_PROMOTIONS" in m.label_ids}


class Classifier:
    def __init__(self, ruleset: RuleSet, promo_domains: set[str] | None = None) -> None:
        self.ruleset = ruleset
        self.trusted = set(ruleset.trusted_labels)
        self.promo_domains = promo_domains or set()

    def _gate(self, label: Label, message: Message, why: str) -> Decision:
        if label not in self.trusted:
            return Decision(label, why)
        auth = message.headers.get("authentication-results", "")
        if is_authenticated(auth, message.sender_domain):
            return Decision(label, why + ", sender verified")
        return Decision(Label.REVIEW, why + ", but Gmail could not verify the sender", label)

    def classify(self, message: Message) -> Decision:
        sender, domain = message.sender_email, message.sender_domain
        subject = message.subject.lower()

        for rule in self.ruleset.rules:
            if sender and sender in rule.senders:
                return self._gate(rule.label, message, f"sender {sender}")

        best: tuple[int, Rule, str] | None = None
        for rule in self.ruleset.rules:
            for d in rule.domains:
                if domain and _domain_matches(domain, d) and (best is None or len(d) > best[0]):
                    best = (len(d), rule, d)
        if best:
            return self._gate(best[1].label, message, f"domain {best[2]}")

        for rule in self.ruleset.rules:
            for kw in rule.subject_any:
                if _keyword_in(subject, kw):
                    why = f'subject has "{kw}"'
                    if rule.label in self.trusted:
                        # Anyone can write any subject: never trust on keywords alone.
                        return Decision(
                            Label.REVIEW, why + ", sender not on a trusted list", rule.label
                        )
                    return Decision(rule.label, why)

        if "CATEGORY_PROMOTIONS" in message.label_ids:
            return Decision(Label.PROMOTIONS, "Gmail's Promotions tab")
        if (
            self.ruleset.promotions_by_sender
            and domain in self.promo_domains
            and "list-unsubscribe" in message.headers
        ):
            return Decision(Label.PROMOTIONS, "bulk mail from a sender Gmail files as Promotions")
        return Decision(None, "no rule matched")
