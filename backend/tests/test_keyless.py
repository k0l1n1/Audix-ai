import json
from types import SimpleNamespace

import httpx
import pytest

from app.core.config import settings
from app.services.pipeline import summarize


def segments(*texts):
    return [SimpleNamespace(original_text=text, speaker_id="s", start_time=i * 10)
            for i, text in enumerate(texts)]


def test_automatic_ollama_without_credentials(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "openai")

    def post(url, **kwargs):
        assert url == "http://127.0.0.1:11434/api/chat"
        assert not kwargs["trust_env"] and "headers" not in kwargs
        payload = kwargs["json"]
        assert payload["model"] == "qwen3:8b"
        assert payload["think"] is False and payload["stream"] is False
        assert "Engineering Standup" in payload["messages"][0]["content"]
        assert "Maya: Ship Tuesday." in payload["messages"][1]["content"]
        content = json.dumps({"short_summary": "Tuesday release.", "decisions": ["Ship Tuesday"]})
        return httpx.Response(200, request=httpx.Request("POST", url),
                              json={"done": True, "message": {"content": content}})

    monkeypatch.setattr(httpx, "post", post)
    result, excerpts, warning = summarize(None, segments("Ship Tuesday."), {"s": "Maya"}, template="standup")
    assert not warning and not excerpts
    assert result.decisions == ["Ship Tuesday"]


@pytest.mark.parametrize("failure", ["offline", "missing", "invalid", "empty", "truncated"])
def test_unavailable_or_malformed_ollama(monkeypatch, failure):
    monkeypatch.setattr(settings, "summary_mode", "ollama")

    def post(url, **kwargs):
        if failure == "offline":
            raise httpx.ConnectError("offline")
        return httpx.Response(404 if failure == "missing" else 200, request=httpx.Request("POST", url),
                              json={"done": True, "done_reason": "length" if failure == "truncated" else "stop",
                                    "message": {"content": {"invalid": "bad", "empty": "{}"}.get(
                                        failure, '{"short_summary":"partial"}')}})

    monkeypatch.setattr(httpx, "post", post)
    result, excerpts, warning = summarize(object(), segments("അടുത്ത യോഗം നാളെ.", "अगली बैठक कल है।"), {})
    assert warning and excerpts and not result.action_items
    assert "യോഗം" in result.short_summary and "बैठक" in result.short_summary


def test_extractive_is_offline_and_deduplicates(monkeypatch):
    monkeypatch.setattr(settings, "summary_mode", "extractive")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("network request"))
    result, excerpts, warning = summarize(object(), segments("Release Friday.", "Release Friday.",
                                                           "Release budget approved."), {"s": "Jo"})
    assert excerpts and not warning
    assert result.detailed_summary == "[00:00] Jo: Release Friday.\n\n[00:20] Jo: Release budget approved."


def test_long_local_input_is_bounded_and_labelled(monkeypatch):
    monkeypatch.setattr(settings, "summary_mode", "ollama")
    def complete(self, **kwargs):
        assert len(kwargs["user"].encode()) < 4700
        return '{"short_summary":"Sampled meeting"}'
    monkeypatch.setattr("app.services.keyless.OllamaSummary.complete", complete)
    result, excerpts, _ = summarize(None, segments(*(f"Meeting note number {i}" for i in range(800))), {})
    assert not excerpts and result.short_summary.startswith("From selected excerpts")


@pytest.mark.parametrize("text,claim", [
    ("We discussed the project budget and decided to launch next Friday.",
     "The decision reflects final approval of the budget and alignment on the timeline."),
    ("Budget approval is pending.", "The budget was approved."),
    ("We approved the logo but the budget was not approved.", "Funding was approved."),
    ("We budgeted $500.", "We budgeted $5000."),
    ("We budgeted $500.", "We budgeted €500."),
    ("The review starts now.", "There are 00:00 minutes left."),
])
def test_reject_unsupported_local_claims(text, claim, monkeypatch):
    monkeypatch.setattr(settings, "summary_mode", "ollama")
    monkeypatch.setattr("app.services.keyless.OllamaSummary.complete",
                        lambda self, **kw: json.dumps({"short_summary": "Meeting notes", "decisions": [claim]}))
    result, highlights, warning = summarize(None, segments(text), {})
    assert highlights and "unsupported" in warning
    assert text in result.short_summary and not result.decisions


def test_confirmed_budget_and_unknown_owner():
    from app.services.analysis import MeetingAnalysis
    from app.services.summary_checks import check_summary, UnsupportedClaim
    raw = "[00:04] Maya: We approved the budget of $500."
    report = MeetingAnalysis(short_summary="The $500 budget was approved.")
    check_summary(report, raw)
    report = MeetingAnalysis(action_items=[{"title": "Follow up", "assigned_to": "Ravi"}])
    with pytest.raises(UnsupportedClaim):
        check_summary(report, raw)
