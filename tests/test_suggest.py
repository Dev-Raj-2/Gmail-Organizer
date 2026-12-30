import pytest
from typer.testing import CliRunner

from gmail_organizer import cli, llm, paths
from gmail_organizer.cache import Cache
from gmail_organizer.cli import app
from gmail_organizer.gmail import Message
from gmail_organizer.rules import Classifier, Label, parse_rules

runner = CliRunner()


def m(mid, sender, subject):
    return Message(mid, "t", "", sender, subject, None, ("INBOX",))


class FakeAI:
    name = "fake"

    def __init__(self, answers):
        self.answers, self.seen = answers, []

    def suggest(self, sender, subjects):
        self.seen.append((sender, subjects))
        return self.answers.get(sender, llm.Suggestion(Label.REVIEW, "low"))


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv(paths.ENV_OVERRIDE, str(tmp_path))
    inbox = [
        m("1", "support@mockprep.example", "Ananya, new AWS practice tests"),
        m("2", "support@mockprep.example", "Christmas special: Rs 199 mock tests"),
        m("3", "noreply@swiggy.in", "Your order"),  # covered by a rule
        m("4", "pal@gmail.com", "Ananya, lunch?"),
        m("5", "hi@other.com", "Ananya, new arrivals"),
    ]
    monkeypatch.setattr(cli, "_inbox", lambda limit, full, client=None: inbox)
    monkeypatch.setattr(cli, "_interactive", lambda: True)
    ai = FakeAI(
        {
            "Mock Prep <support@mockprep.example>": llm.Suggestion(Label.PROMOTIONS, "high"),
            "support@mockprep.example": llm.Suggestion(Label.PROMOTIONS, "high"),
        }
    )
    monkeypatch.setattr(llm, "make_provider", lambda name, model=None: ai)
    monkeypatch.setattr(cli, "_ollama_default", lambda: ("m", "test"))
    return ai


def test_preview_sends_nothing_and_hides_personal_data(setup):
    result = runner.invoke(app, ["suggest", "--preview"])
    assert result.exit_code == 0, result.output
    assert setup.seen == []
    lines = result.output.splitlines()
    hidden = next(i for i, line in enumerate(lines) if line.startswith("Also hiding"))
    assert "Ananya" in lines[hidden]
    body = "\n".join(lines[hidden + 1 :])
    assert "Ananya" not in body and "199" not in body
    assert "gmail.com" not in body  # people are skipped entirely
    assert "real people" in result.output
    assert "swiggy" not in body  # rules already cover it


def test_suggest_saves_per_sender_and_scan_uses_it(setup):
    result = runner.invoke(app, ["suggest"])
    assert result.exit_code == 0, result.output
    assert len(setup.seen) == 2  # one call per unmatched company sender, not per email
    with Cache() as c:
        saved = c.suggestions()
    assert saved["support@mockprep.example"][:2] == ("Promotions", "high")
    assert "pal@gmail.com" not in saved  # a real person is never sent to the AI
    # A second run asks nobody new.
    assert "already covered" in runner.invoke(app, ["suggest"]).output
    assert len(setup.seen) == 2


def test_classifier_uses_suggestions_after_rules():
    rs = parse_rules("rules: [{label: Travel, domains: [x.com]}]")
    sugg = {
        "a@y.com": ("Promotions", "high", "ollama m"),
        "b@y.com": ("Jobs", "low", "ollama m"),
        "c@y.com": ("Banking", "high", "ollama m"),
        "d@x.com": ("Promotions", "high", "ollama m"),
    }
    clf = Classifier(rs, suggestions=sugg)
    assert clf.classify(m("1", "a@y.com", "s")).label is Label.PROMOTIONS
    assert clf.classify(m("1", "b@y.com", "s")).label is Label.REVIEW  # unsure
    assert clf.classify(m("1", "c@y.com", "s")).label is Label.REVIEW  # trusted: never from AI
    assert clf.classify(m("1", "d@x.com", "s")).label is Label.TRAVEL  # rules win


def test_ai_verified_label_still_needs_a_verified_sender():
    rs = parse_rules("rules: [{label: Travel, domains: [x.com]}]")
    sugg = {"billing@y.com": ("Payments and Bills", "high", "ollama m")}
    clf = Classifier(rs, suggestions=sugg)
    auth = {"authentication-results": "mx.google.com; dkim=pass header.d=y.com"}
    ok = Message("1", "t", "", "billing@y.com", "s", None, ("INBOX",), headers=auth)
    assert clf.classify(ok).label is Label.PAYMENTS
    spoofed = m("2", "billing@y.com", "s")  # no Authentication-Results from Gmail
    assert clf.classify(spoofed).label is Label.REVIEW


def test_claude_needs_one_time_opt_in(setup, monkeypatch):
    monkeypatch.setattr(cli, "_interactive", lambda: False)
    result = runner.invoke(app, ["suggest", "--provider", "claude"])
    assert result.exit_code == 1 and setup.seen == []
    assert "Anthropic" in result.output
    assert runner.invoke(app, ["suggest", "--provider", "claude", "--yes"]).exit_code == 0
    assert setup.seen
    with Cache() as c:
        assert c.get_state("claude_consent") == "yes"


def test_clear_forgets_suggestions(setup):
    runner.invoke(app, ["suggest"])
    result = runner.invoke(app, ["suggest", "--clear"])
    assert "Forgot 2" in result.output


def test_suggest_says_which_model_it_picked(setup):
    result = runner.invoke(app, ["suggest", "--preview"])
    assert "Using m (test). Choose another with --model." in result.output
    explicit = runner.invoke(app, ["suggest", "--preview", "--model", "llama3.2:3b"])
    assert "Using" not in explicit.output and "ollama llama3.2:3b" in explicit.output
