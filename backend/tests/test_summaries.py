import json
from types import SimpleNamespace

import httpx
import pytest

from app.core.config import settings
from app.services.pipeline import summarize


def segments(*texts):
    return [SimpleNamespace(original_text=text, speaker_id="s", start_time=i * 10)
            for i, text in enumerate(texts)]


def test_preconfigured_provider_gets_the_whole_transcript(monkeypatch):
    from app.services.llm.openai_compat import OpenAICompatibleLLM

    def post(url, **kwargs):
        assert url == "https://api.openai.com/v1/chat/completions"
        payload = kwargs["json"]
        assert payload["model"] == "gpt-4o-mini"
        assert payload["response_format"] == {"type": "json_object"}
        system, user = [msg["content"] for msg in payload["messages"]]
        assert "Engineering Standup" in system
        assert "Maya: Ship Tuesday." in user and "Opening" in user
        content = json.dumps({"short_summary": "Tuesday release.", "decisions": ["Ship Tuesday"]})
        return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr("app.services.llm.openai_compat.get_http_client", lambda: SimpleNamespace(post=post))
    model = OpenAICompatibleLLM("fake", settings.effective_llm_base_url, "gpt-4o-mini")
    result, excerpts, warning = summarize(model, segments("Opening " * 900, "Ship Tuesday."),
                                          {"s": "Maya"}, template="standup")
    assert not warning and not excerpts
    assert result.decisions == ["Ship Tuesday"]


@pytest.mark.parametrize("failure", ["offline", "missing", "invalid", "empty", "truncated"])
def test_unavailable_or_malformed_provider(monkeypatch, failure):
    from app.services.llm.openai_compat import OpenAICompatibleLLM

    def post(url, **kwargs):
        if failure == "offline":
            raise httpx.ConnectError("offline")
        content = {"invalid": "bad", "empty": "{}"}.get(failure, '{"short_summary":"partial"}')
        choice = {"message": {"content": content}, "finish_reason": "length" if failure == "truncated" else "stop"}
        return httpx.Response(404 if failure == "missing" else 200, json={"choices": [choice]})

    monkeypatch.setattr("app.services.llm.openai_compat.get_http_client", lambda: SimpleNamespace(post=post))
    model = OpenAICompatibleLLM("fake", settings.effective_llm_base_url, "gpt-4o-mini")
    result, excerpts, warning = summarize(model, segments("അടുത്ത യോഗം നാളെ.", "अगली बैठक कल है।"), {})
    assert warning and excerpts and not result.action_items
    assert "യോഗം" in result.short_summary and "बैठक" in result.short_summary


def test_upgrade_keeps_local_settings_private(tmp_path, monkeypatch):
    from app.core.config import Settings

    env = tmp_path / ".env"
    env.write_text("SUMMARY_MODE=ollama\nOLLAMA_SUMMARY_MODEL=unused\n")
    monkeypatch.delenv("SUMMARY_MODE")
    config = Settings(_env_file=env, llm_provider="openai", llm_api_key="unrelated")
    assert config.summary_mode == "extractive"
    monkeypatch.setattr(settings, "summary_mode", config.summary_mode)
    result, excerpts, warning = summarize(object(), segments("Budget discussed."), {})
    assert excerpts and not warning and "Budget discussed" in result.short_summary
    legacy = Settings(llm_provider="openai", llm_base_url="http://localhost:11434/v1")
    assert not legacy.llm_is_configured


def test_auto_without_provider_works_without_http(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "openai")
    monkeypatch.setattr(httpx.Client, "send", lambda *a, **k: pytest.fail("network request"))
    result, excerpts, warning = summarize(None, segments("We discussed the budget. Launch is Friday."), {})
    assert excerpts and not warning and "Friday" in result.short_summary


def test_extractive_retains_outcomes_and_rejects_duplicate_sentences():
    rows = [f"General remarks from department {n}." for n in range(900)]
    rows[503] = "We rejected the proposal."
    rows[899] = "We decided to ship on Friday."
    result, excerpts, _ = summarize(None, segments(*rows), {})
    assert excerpts and "We rejected" in result.short_summary and "We decided" in result.short_summary


def test_extractive_is_offline_and_deduplicates(monkeypatch):
    monkeypatch.setattr(settings, "summary_mode", "extractive")
    monkeypatch.setattr(httpx, "post", lambda *a, **k: pytest.fail("network request"))
    result, excerpts, warning = summarize(object(), segments("Release Friday.", "Release Friday.",
                                                           "Release budget approved."), {"s": "Jo"})
    assert excerpts and not warning
    assert result.detailed_summary == "[00:00] Jo: Release Friday.\n\n[00:20] Jo: Release budget approved."


@pytest.mark.parametrize("text,claim", [
    ("We discussed the project budget and decided to launch next Friday.",
     "The decision reflects final approval of the budget and alignment on the timeline."),
    ("Budget approval is pending.", "The budget was approved."),
    ("We approved the logo but the budget was not approved.", "Funding was approved."),
    ("We budgeted $500.", "We budgeted $5000."),
    ("We budgeted $500.", "We budgeted €500."),
    ("The review starts now.", "There are 00:00 minutes left."),
])
def test_reject_unsupported_claims(text, claim):
    from tests.fakes import FakeLLM

    llm = FakeLLM(analysis={"short_summary": "Meeting notes", "decisions": [claim]})
    result, highlights, warning = summarize(llm, segments(text), {})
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


def test_template_focus_changes_quotes_without_creating_tasks():
    lines = segments("Thanks.", "The contract runs for a year.", "Feedback is welcome.",
                     "We discussed the next stages of this process.")
    sales, _, _ = summarize(None, lines, {}, template="client-call")
    coaching, _, _ = summarize(None, lines, {}, template="1on1")
    assert "contract" in sales.short_summary and "Feedback" in coaching.short_summary
    assert not sales.action_items and not coaching.action_items


def test_provider_settings_preserve_explicit_key_boundaries():
    from app.core.config import Settings
    base = dict(llm_provider="openai", openai_api_key="shared", llm_api_key=None)
    assert Settings(**base).llm_is_configured
    assert not Settings(**base, llm_base_url="https://another.example/v1").llm_is_configured
    assert not Settings(**base, llm_base_url="https://localhost.example/v1").llm_is_configured
    assert not Settings(llm_provider="openai", openai_api_key="shared", llm_api_key="").llm_is_configured
