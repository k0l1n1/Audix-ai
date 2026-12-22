"""Deterministic fake AI providers for tests. No network, no model downloads."""
from __future__ import annotations

import hashlib
import json
import re

from app.services.diarization.base import DiarizationTurn, SpeakerDiarizationProvider
from app.services.embeddings.base import EmbeddingProvider
from app.services.llm.base import LLMProvider
from app.services.transcription.base import (
    TranscriptSegmentData,
    TranscriptionProvider,
    TranscriptionResult,
)


class FakeTranscriber(TranscriptionProvider):
    name = "fake_transcriber"

    def __init__(self, segments: list[TranscriptSegmentData] | None = None, language: str = "en") -> None:
        self.segments = (
            segments
            if segments is not None
            else [
                TranscriptSegmentData(0.0, 2.5, "Good morning everyone. Let us review the release plan."),
                TranscriptSegmentData(2.6, 5.5, "Priya will prepare the launch checklist by Friday."),
                TranscriptSegmentData(5.6, 8.0, "We decided to move the launch to next month. What about the budget?"),
            ]
        )
        self.language = language
        self.calls: list[dict] = []

    def transcribe(
        self,
        audio_path: str,
        *,
        language=None,
        initial_prompt=None,
        translate_to_english=False,
        beam_size=None,
        condition_on_previous_text=None,
    ):
        self.calls.append(
            {
                "language": language,
                "translate": translate_to_english,
                "beam_size": beam_size,
                "condition_on_previous_text": condition_on_previous_text,
            }
        )
        return TranscriptionResult(
            segments=[TranscriptSegmentData(s.start, s.end, s.text) for s in self.segments],
            language=self.language,
            duration=8.0,
            provider=self.name,
        )


class FakeDiarizer(SpeakerDiarizationProvider):
    name = "fake_diarizer"

    def __init__(self, turns: list[DiarizationTurn] | None = None, fail: bool = False) -> None:
        self.turns = turns or [
            DiarizationTurn(0.0, 2.5, "SPEAKER_00"),
            DiarizationTurn(2.6, 8.0, "SPEAKER_01"),
        ]
        self.fail = fail

    def diarize(self, audio_path: str, *, num_speakers=None):
        if self.fail:
            raise RuntimeError("diarization model unavailable")
        return list(self.turns)


ANALYSIS_PAYLOAD = {
    "short_summary": "The team reviewed the release plan and moved the launch to next month.",
    "detailed_summary": "The team met to review the release plan. Priya agreed to prepare the launch "
    "checklist by Friday. The team decided to move the launch to next month and raised a question about the budget.",
    "topics": ["Release planning", "Budget"],
    "key_points": ["Launch checklist is needed", "Launch moves to next month"],
    "decisions": ["Move the launch to next month"],
    "problems": ["Budget is unclear"],
    "open_questions": ["What is the budget for the launch?"],
    "announcements": [],
    "suggested_title": "Release Plan Review",
    "category": "planning",
    "action_items": [
        {
            "title": "Prepare the launch checklist",
            "description": "Priya will prepare the launch checklist by Friday.",
            "assigned_to": "Priya",
            "deadline": "Friday",
            "priority": "high",
            "source_timestamp": 2.6,
        },
        {
            "title": "Clarify the launch budget",
            "description": "The budget was raised as an open question.",
            "assigned_to": None,
            "deadline": None,
            "priority": "medium",
            "source_timestamp": 5.6,
        },
    ],
}


class FakeLLM(LLMProvider):
    name = "fake_llm"

    def __init__(self, fail: bool = False, analysis: dict | None = None) -> None:
        self.fail = fail
        self.analysis = analysis if analysis is not None else ANALYSIS_PAYLOAD
        self.prompts: list[str] = []

    def complete(self, *, system: str, user: str, json_mode: bool = False, max_tokens: int = 1500) -> str:
        self.prompts.append(system + "\n" + user)
        if self.fail:
            raise Exception("fake LLM failure")  # noqa: BLE001 - intentionally generic
        if "meeting analyst" in system.lower():
            return json.dumps(self.analysis)
        if "translator" in system.lower():
            lines = re.findall(r"^(\d+)\. (.*)$", user, flags=re.MULTILINE)
            return json.dumps(
                {"translations": [{"i": int(i), "text": f"[ml] {text}"} for i, text in lines]}
            )
        return "According to the transcript, the launch moves to next month [00:05]."


class FakeEmbedder(EmbeddingProvider):
    name = "fake_embedder"
    dims = 16

    def _vector(self, text: str) -> list[float]:
        digest = hashlib.sha256(text.lower().encode("utf-8")).digest()
        return [((digest[i % len(digest)] / 255.0) - 0.5) for i in range(self.dims)]

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(t) for t in texts]
