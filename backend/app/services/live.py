"""Incremental (chunked) live transcription with overlap and timestamp reconciliation."""
from __future__ import annotations

import math
import sys
import tempfile
import wave
from array import array
from dataclasses import dataclass

from app.services.transcription.base import TranscriptionError, TranscriptionProvider


def has_speech(pcm: bytes, threshold: float = 120.0) -> bool:
    """Energy-based voice activity gate for PCM16 mono chunks."""
    usable = len(pcm) - (len(pcm) % 2)
    if usable < 320:
        return False
    samples = array("h")
    samples.frombytes(pcm[:usable])
    if sys.byteorder == "big":
        samples.byteswap()
    step = max(1, len(samples) // 8000)
    subset = samples[::step]
    if not subset:
        return False
    rms = math.sqrt(sum(float(s) * float(s) for s in subset) / len(subset))
    return rms >= threshold


@dataclass
class LiveSegment:
    start: float
    end: float
    text: str


class LiveTranscriber:
    """Buffers PCM16 mono audio and transcribes it in overlapping windows.

    Whisper is not a streaming model, so the browser sends raw PCM frames and the
    server runs Whisper on a sliding window (window_seconds with overlap_seconds).
    Timestamps from each window are shifted by the window start, and segments that
    end inside already-committed audio are dropped to avoid duplicate text.
    """

    def __init__(
        self,
        transcriber: TranscriptionProvider,
        *,
        language: str | None = None,
        sample_rate: int = 16000,
        window_seconds: float = 4.0,
        overlap_seconds: float = 0.7,
        initial_prompt: str | None = None,
    ) -> None:
        self.transcriber = transcriber
        self.language = language
        self.sample_rate = sample_rate
        self.window_seconds = max(1.5, window_seconds)
        self.overlap_seconds = max(0.0, min(overlap_seconds, self.window_seconds / 2))
        self.initial_prompt = initial_prompt
        self.buffer = bytearray()
        self.buffer_start = 0.0  # stream time (seconds) of buffer[0]
        self.committed_until = 0.0  # segments ending before this are already sent
        self.detected_language: str | None = language
        self.total_seconds_received = 0.0

    @property
    def bytes_per_second(self) -> int:
        return self.sample_rate * 2  # PCM16 mono

    def feed(self, pcm: bytes) -> None:
        self.buffer.extend(pcm)
        self.total_seconds_received += len(pcm) / self.bytes_per_second

    def _window_bytes(self) -> int:
        return int(self.window_seconds * self.bytes_per_second)

    def has_chunk(self) -> bool:
        return len(self.buffer) >= self._window_bytes()

    def pop_chunk(self) -> tuple[bytes, float, float] | None:
        """Return (pcm, stream_start, stream_end) and advance the buffer."""
        if not self.has_chunk():
            return None
        window = self._window_bytes()
        chunk = bytes(self.buffer[:window])
        start = self.buffer_start
        end = start + self.window_seconds
        hop = self.window_seconds - self.overlap_seconds
        drop = int(hop * self.bytes_per_second)
        del self.buffer[:drop]
        self.buffer_start += hop
        return chunk, start, end

    def pop_flush_chunk(self) -> tuple[bytes, float, float] | None:
        """Return the remaining buffered audio (at least 0.6s) for a final pass."""
        if len(self.buffer) < int(0.6 * self.bytes_per_second):
            self.buffer.clear()
            return None
        pcm = bytes(self.buffer)
        start = self.buffer_start
        end = start + len(pcm) / self.bytes_per_second
        self.buffer.clear()
        self.buffer_start = end
        return pcm, start, end

    def _pcm_to_wav(self, pcm: bytes) -> str:
        handle = tempfile.NamedTemporaryFile(prefix="voxai_live_", suffix=".wav", delete=False)
        path = handle.name
        handle.close()
        with wave.open(path, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(self.sample_rate)
            wav.writeframes(pcm)
        return path

    def transcribe_chunk(self, pcm: bytes, stream_start: float, stream_end: float) -> list[LiveSegment]:
        """Transcribe one PCM window and return absolute-timestamp segments."""
        import os

        if not pcm:
            return []
        path = self._pcm_to_wav(pcm)
        try:
            result = self.transcriber.transcribe(
                path,
                language=self.detected_language,
                initial_prompt=self.initial_prompt,
            )
        except TranscriptionError:
            raise
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass

        if result.language and not self.detected_language:
            self.detected_language = result.language

        segments: list[LiveSegment] = []
        for seg in result.segments:
            abs_start = round(stream_start + seg.start, 3)
            abs_end = round(min(stream_start + seg.end, stream_end + 0.5), 3)
            if abs_end <= self.committed_until + 0.05:
                continue  # fully inside audio already shown
            # Trim text that belongs to committed audio: only keep segments that extend past it
            # or start in new audio.
            segments.append(LiveSegment(start=max(abs_start, 0.0), end=abs_end, text=seg.text.strip()))
            self.committed_until = max(self.committed_until, abs_end)
        return segments

    @staticmethod
    def to_pcm16(samples: bytes) -> bytes:
        return bytes(samples)
