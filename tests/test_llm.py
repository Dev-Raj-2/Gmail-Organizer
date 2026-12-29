import io
import json
import urllib.error

import pytest

from gmail_organizer import llm
from gmail_organizer.rules import Label


def test_schema_never_offers_trusted_labels():
    allowed = set(llm.SCHEMA["properties"]["label"]["enum"])
    assert "Banking" not in allowed and "Investments" not in allowed
    assert "Government and Tax" not in allowed
    assert "Payments and Bills" in allowed  # allowed, but still gated on a verified sender
    assert "Review" in allowed and "Promotions" in allowed


@pytest.mark.parametrize(
    "text, label, confidence",
    [
        ('{"label": "Shopping", "confidence": "high"}', Label.SHOPPING, "high"),
        ('{"label": "Banking", "confidence": "high"}', Label.REVIEW, "low"),  # trusted: refused
        ('{"label": "Delete everything", "confidence": "high"}', Label.REVIEW, "low"),
        ("not json", Label.REVIEW, "low"),
        ('{"label": "Travel"}', Label.TRAVEL, "low"),  # low = treated as Review
        ('{"label": "Travel", "confidence": "certain"}', Label.TRAVEL, "low"),
    ],
)
def test_parse_answer_is_strict(text, label, confidence):
    assert llm.parse_answer(text) == llm.Suggestion(label, confidence)


def test_prompt_carries_only_sender_and_five_subjects():
    prompt = llm.build_prompt("noreply@x.com", [f"s{i}" for i in range(9)])
    payload = json.loads(prompt.split("\n", 1)[1])
    assert set(payload) == {"sender", "recent_subjects"}
    assert len(payload["recent_subjects"]) == 5


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_ollama_sends_schema_and_parses():
    sent = {}

    def opener(req, timeout):
        sent.update(json.loads(req.data))
        body = {"message": {"content": '{"label": "Promotions", "confidence": "high"}'}}
        return _Resp(json.dumps(body).encode())

    p = llm.OllamaProvider("m", opener=opener)
    assert p.suggest("x", ["y"]) == llm.Suggestion(Label.PROMOTIONS, "high")
    assert sent["format"] == llm.SCHEMA and sent["stream"] is False
    assert sent["messages"][0]["role"] == "system"


def test_ollama_not_running_explains():
    def opener(req, timeout):
        raise urllib.error.URLError("refused")

    with pytest.raises(llm.LLMError, match="ollama serve"):
        llm.OllamaProvider(opener=opener).suggest("x", [])


def test_ollama_missing_model_explains():
    def opener(req, timeout):
        raise urllib.error.HTTPError("u", 404, "nf", {}, None)

    with pytest.raises(llm.LLMError, match="ollama pull"):
        llm.OllamaProvider("tiny", opener=opener).suggest("x", [])


class FakeClaude:
    def __init__(self, text='{"label": "Travel", "confidence": "high"}', stop="end_turn"):
        self.calls, self.text, self.stop = [], text, stop
        self.messages = self

    def create(self, **kw):
        self.calls.append(kw)
        block = type("B", (), {"type": "text", "text": self.text})()
        usage = type("U", (), {"input_tokens": 1000, "output_tokens": 20})()
        return type("R", (), {"content": [block], "usage": usage, "stop_reason": self.stop})()


def test_claude_uses_haiku_structured_output_and_tracks_cost():
    fake = FakeClaude()
    p = llm.ClaudeProvider(client=fake)
    assert p.suggest("x", ["y"]) == llm.Suggestion(Label.TRAVEL, "high")
    call = fake.calls[0]
    assert call["model"] == "claude-haiku-5-5"
    assert call["output_config"]["format"]["schema"] == llm.SCHEMA
    assert call["output_config"]["effort"] == "low"
    assert "tools" not in call
    assert p.cost_usd() == pytest.approx(1000 * 0.10 / 1e6 + 20 * 0.50 / 1e6)


def test_claude_refusal_becomes_review():
    p = llm.ClaudeProvider(client=FakeClaude(text="", stop="refusal"))
    assert p.suggest("x", ["y"]) == llm.Suggestion(Label.REVIEW, "low")
