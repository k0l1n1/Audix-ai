from __future__ import annotations

import pytest

from app.services.analysis import MeetingAnalysis, analyze_transcript, transcript_for_analysis
from app.services.formatting import format_srt_timestamp, format_timestamp, same_language
from app.services.llm.base import LLMError, extract_json
from tests.fakes import FakeLLM


def test_extract_json_variants():
    assert extract_json('{"a": 1}') == {"a": 1}
    assert extract_json('```json\n{"a": 2}\n```') == {"a": 2}
    assert extract_json('Here you go: {"a": 3} thanks') == {"a": 3}
    with pytest.raises(LLMError):
        extract_json("no json at all")
    with pytest.raises(LLMError):
        extract_json("[1, 2, 3]")


def test_action_item_never_invents_values():
    analysis = MeetingAnalysis.model_validate(
        {
            "short_summary": "x",
            "action_items": [
                {
                    "title": "Follow up with vendor",
                    "assigned_to": "not mentioned",
                    "deadline": "N/A",
                    "priority": "urgent",
                    "source_timestamp": "01:05",
                },
                {"title": "Book room", "assigned_to": "Ravi", "deadline": "", "priority": "weird"},
            ],
        }
    )
    first, second = analysis.action_items
    assert first.assigned_to is None
    assert first.deadline is None
    assert first.priority == "high"
    assert first.source_timestamp == 65.0
    assert second.assigned_to == "Ravi"
    assert second.deadline is None
    assert second.priority == "medium"


def test_analysis_coerces_list_items_and_defaults():
    analysis = MeetingAnalysis.model_validate(
        {"topics": "one topic", "decisions": [{"text": "ship it"}, None, "keep scope small"], "key_points": None}
    )
    assert analysis.topics == ["one topic"]
    assert analysis.decisions == ["ship it", "keep scope small"]
    assert analysis.key_points == []
    assert analysis.action_items == []


def test_analyze_transcript_with_fake_llm():
    class Seg:
        def __init__(self, start, end, text, speaker_id="s1"):
            self.start_time = start
            self.end_time = end
            self.original_text = text
            self.translated_text = None
            self.speaker_id = speaker_id

    segments = [Seg(0.0, 2.5, "Priya will prepare the checklist by Friday.")]
    text = transcript_for_analysis(segments, {"s1": "Asha"})
    assert text == "[00:00] Asha: Priya will prepare the checklist by Friday."
    analysis = analyze_transcript(FakeLLM(), text)
    assert analysis.decisions == ["Move the launch to next month"]
    assert analysis.action_items[0].assigned_to == "Priya"
    assert analysis.action_items[1].assigned_to is None


def test_analyze_transcript_requires_content():
    with pytest.raises(LLMError):
        analyze_transcript(FakeLLM(), "   ")


def test_transcript_is_truncated_for_long_audio():
    class Seg:
        start_time = 0.0
        end_time = 1.0
        translated_text = None
        speaker_id = None
        original_text = "word " * 200

    segments = [Seg() for _ in range(300)]
    text = transcript_for_analysis(segments, {})
    assert "middle of transcript omitted" in text
    assert len(text) < 60_000


def test_timestamp_and_language_helpers():
    assert format_timestamp(0) == "00:00"
    assert format_timestamp(65) == "01:05"
    assert format_timestamp(3725) == "01:02:05"
    assert format_srt_timestamp(3725.5) == "01:02:05,500"
    assert same_language("en", "English") is True
    assert same_language("en", "Hindi") is False
    assert same_language("ml", "Malayalam") is True
    assert same_language(None, "English") is False


def test_synthesis_batches_complete_json_without_losing_the_last_report(monkeypatch):
    import json
    from app.services import analysis

    monkeypatch.setattr(analysis, "MAX_TRANSCRIPT_CHARS", 1100)
    class CombiningModel:
        def complete(self, *, system, user, **kwargs):
            assert len(user) <= analysis.MAX_TRANSCRIPT_CHARS
            parts = json.loads(user.split("PART ANALYSES:\n")[1])
            return json.dumps({"short_summary": "Combined", "decisions": [
                decision for part in parts for decision in part["decisions"]
            ]})

    partials = [MeetingAnalysis(short_summary="Summary " * 25, decisions=[str(i)]) for i in range(11)]
    result = analysis._synthesize(CombiningModel(), partials, "general")
    assert result.decisions == [str(i) for i in range(11)]


def test_long_pasted_segment_stays_in_budget():
    from app.services.analysis import _split_lines_into_chunks
    chunks = _split_lines_into_chunks(["opening", "a" * 800, "last"], chunk_chars=130)
    assert all(len(c) <= 130 for c in chunks)
    assert chunks[0] == "opening" and chunks[-1].endswith("last")
