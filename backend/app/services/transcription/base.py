"""Transcription provider interface."""
from __future__ import annotations

import os
import tempfile
import wave
from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass(slots=True)
class WordData:
    start: float
    end: float
    word: str


@dataclass(slots=True)
class TranscriptSegmentData:
    start: float
    end: float
    text: str
    words: list[WordData] = field(default_factory=list)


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

    def transcribe_pcm(
        self,
        pcm: bytes,
        *,
        sample_rate: int = 16000,
        language: str | None = None,
        initial_prompt: str | None = None,
        beam_size: int | None = None,
        condition_on_previous_text: bool | None = None,
        word_timestamps: bool = False,  # noqa: ARG002
    ) -> TranscriptionResult:
        """Transcribe raw PCM16 mono little-endian bytes.

        Subclasses (such as FasterWhisperProvider) can override this to decode directly
        from an in-memory NumPy buffer without touching disk. The default wraps PCM
        into a temporary WAV file so all providers and test fakes work identically.
        """
        handle = tempfile.NamedTemporaryFile(prefix="voxai_pcm_", suffix=".wav", delete=False)
        path = handle.name
        handle.close()
        try:
            with wave.open(path, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(sample_rate)
                wav.writeframes(pcm)
            return self.transcribe(
                path,
                language=language,
                initial_prompt=initial_prompt,
                beam_size=beam_size,
                condition_on_previous_text=condition_on_previous_text,
            )
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
