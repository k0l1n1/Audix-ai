"""Speaker diarization interface and speaker-to-segment assignment."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Protocol, Sequence


@dataclass(slots=True)
class DiarizationTurn:
    start: float
    end: float
    speaker: str


class DiarizationError(RuntimeError):
    pass


class SpeakerDiarizationProvider(ABC):
    name: str = "base"

    @abstractmethod
    def diarize(self, audio_path: str, *, num_speakers: int | None = None) -> list[DiarizationTurn]:
        """Return speaker turns with anonymous labels (e.g. SPEAKER_00)."""


class _SegmentLike(Protocol):
    start: float
    end: float


class SingleSpeakerDiarizer(SpeakerDiarizationProvider):
    """Fallback used when diarization is disabled or unavailable: one speaker for the whole file."""

    name = "single"

    def diarize(self, audio_path: str, *, num_speakers: int | None = None) -> list[DiarizationTurn]:
        return []


def assign_speakers(segments: Sequence[_SegmentLike], turns: Sequence[DiarizationTurn]) -> list[str]:
    """Assign each transcript segment to the speaker with the largest time overlap.

    Segments with no overlap go to the nearest turn. With no turns, all segments get 'Speaker 1'.
    """
    if not segments:
        return []
    if not turns:
        return ["Speaker 1"] * len(segments)

    labels: list[str] = []
    for seg in segments:
        best_label: str | None = None
        best_overlap = 0.0
        for turn in turns:
            overlap = min(seg.end, turn.end) - max(seg.start, turn.start)
            if overlap > best_overlap:
                best_overlap = overlap
                best_label = turn.speaker
        if best_label is None:
            seg_mid = (seg.start + seg.end) / 2
            nearest = min(turns, key=lambda t: abs((t.start + t.end) / 2 - seg_mid))
            best_label = nearest.speaker
        labels.append(best_label)
    return labels
