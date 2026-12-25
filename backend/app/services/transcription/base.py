"""Transcription provider interface."""
from __future__ import annotations

import os
import re
import tempfile
import wave
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

from app.core.config import settings

_GENERIC_TITLES = {
    "untitled",
    "untitled recording",
    "live recording",
    "new recording",
    "test meeting",
    "recording",
    "audio",
}
_GENERIC_WORDS = {
    "a", "an", "and", "at", "by", "call", "dec", "feb", "for", "from", "in", "jan", "jul", "jun",
    "live", "mar", "may", "meeting", "nov", "oct", "of", "on", "or", "pm", "am", "recording",
    "sep", "sept", "sync", "test", "the", "to", "untitled", "with",
}
_TIMESTAMP_NOISE_RE = re.compile(r"\b\d{1,2}:\d{2}(?:\s*[ap]m)?\b", re.IGNORECASE)


def build_transcription_prompt(
    *,
    explicit_prompt: str | None = None,
    title: str | None = None,
    folder_name: str | None = None,
    tags: list[str] | None = None,
    speaker_names: list[str] | None = None,
    max_chars: int = 240,
) -> str | None:
    """Build a concise, clean Whisper initial_prompt from explicit hints and recording metadata.

    Avoids passing boilerplate dates/generic titles so Whisper is primed strictly on
    domain terms, project names, and participant names without prompt hallucinations.
    """
    hints: list[str] = []
    seen_lower: set[str] = set()

    def _add(phrase: str) -> None:
        cleaned = re.sub(r"\s+", " ", phrase).strip(" ,.;:-·")
        if not cleaned or cleaned.isdigit():
            return
        key = cleaned.lower()
        if key in seen_lower:
            return
        seen_lower.add(key)
        hints.append(cleaned)

    if explicit_prompt and explicit_prompt.strip():
        for term in explicit_prompt.split(","):
            _add(term)

    for sp in speaker_names or []:
        if sp and sp.strip() and not sp.strip().lower().startswith("speaker "):
            _add(sp)

    for tag in tags or []:
        if tag and tag.strip():
            _add(tag)

    if folder_name and folder_name.strip():
        _add(folder_name)

    if title and title.strip():
        raw_title = _TIMESTAMP_NOISE_RE.sub("", title).strip()
        raw_lower = raw_title.lower()
        if raw_title and not any(raw_lower.startswith(g) for g in _GENERIC_TITLES):
            # Extract distinctive words/compounds (preserving original casing like pgvector, Q4, VoxAI).
            tokens = [
                tok.strip(".,!?;:\"'()[]{}")
                for tok in re.split(r"[\s/|·—–]+", raw_title)
            ]
            useful = [
                tok
                for tok in tokens
                if tok and not tok.isdigit() and tok.lower() not in _GENERIC_WORDS and len(tok) >= 2
            ]
            if useful:
                _add(", ".join(useful))

    for term in settings.whisper_vocabulary.split(","):
        _add(term)
    if not hints:
        return None
    joined = ", ".join(hints)
    if len(joined) > max_chars:
        joined = joined[:max_chars].rsplit(",", 1)[0].strip() or joined[:max_chars]
    return joined or None


@dataclass(slots=True)
class WordData:
    start: float
    end: float
    word: str
    probability: float | None = None


@dataclass(slots=True)
class TranscriptSegmentData:
    start: float
    end: float
    text: str
    words: list[WordData] = field(default_factory=list)
    first_pass: str | None = None
    speaker_label: str | None = None

    @property
    def confidence(self) -> float | None:
        probs = [w.probability for w in self.words if w.probability is not None]
        return sum(probs) / len(probs) if probs else None


@dataclass(slots=True)
class TranscriptionResult:
    segments: list[TranscriptSegmentData] = field(default_factory=list)
    language: str | None = None
    duration: float = 0.0
    provider: str = "unknown"
    language_probability: float | None = None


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
