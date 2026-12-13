"""Exercise the hosted provider contract without making a live request."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from sop_pipeline.models import Query
from sop_pipeline.providers.groq import GroqProvider


def test_groq_submits_schema_and_validates_decision(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    provider = GroqProvider(tmp_path / ".env")
    message = SimpleNamespace(content='{"query":"discharge planning"}')
    response = SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=message)])
    with patch.object(provider.client.chat.completions, "create", return_value=response) as send:
        decision = provider.decide("evidence", {}, Query)

    assert send.call_args.kwargs["response_format"]["json_schema"]["schema"] == Query.model_json_schema()
    assert decision == {"query": "discharge planning"}


@pytest.mark.parametrize("choices", [
    [],
    [SimpleNamespace(finish_reason="length", message=SimpleNamespace(content='{"query":"test"}'))],
    [SimpleNamespace(finish_reason="stop", message=None)],
])
def test_groq_rejects_incomplete_decision(tmp_path, monkeypatch, choices):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    provider = GroqProvider(tmp_path / ".env")
    with patch.object(provider.client.chat.completions, "create", return_value=SimpleNamespace(choices=choices)):
        with pytest.raises(RuntimeError, match="Groq returned"):
            provider.decide("evidence", {}, Query)


@pytest.mark.parametrize(
    "content",
    ["not JSON", '{"query":null}', '{"query":"discharge planning","extra":"unexpected"}'],
    ids=["invalid-json", "invalid-field-type", "unexpected-field"],
)
def test_groq_rejects_malformed_structured_decisions(tmp_path, monkeypatch, content):
    monkeypatch.setenv("GROQ_API_KEY", "test-key")
    provider = GroqProvider(tmp_path / ".env")
    message = SimpleNamespace(content=content)
    response = SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=message)])

    with patch.object(provider.client.chat.completions, "create", return_value=response):
        with pytest.raises(ValidationError):
            provider.decide("evidence", {}, Query)
