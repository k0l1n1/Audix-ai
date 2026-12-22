"""Transcription provider interface."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass(slots=True)
class TranscriptSegmentData:
    start: float
    end: float
    text: str


@dataclass(slots=True)
class TranscriptionResult:
    segments: list[TranscriptSegmentData] = field(default_factory=list)
    language: str | None = None
    duration: float = 0.0
    provider: str = "unknown"


class TranscriptionError(RuntimeError):
    pass


class TranscriptionProvider(ABC):
    name: str = "base"

    @abstractmethod
    def transcribe(
        self,
        audio_path: str,
        *,
        language: str | None = None,
        initial_prompt: str | None = None,
        translate_to_english: bool = False,
        beam_size: int | None = None,
        condition_on_previous_text: bool | None = None,
    ) -> TranscriptionResult:
        """Transcribe an audio file. `language=None` asks the model to detect the language.

        Providers that do not use decoding options can ignore `beam_size` and
        `condition_on_previous_text`.
        """
