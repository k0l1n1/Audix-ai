"""Incremental (chunked) live transcription with word-timestamp reconciliation and rolling context."""
from __future__ import annotations

import math
import re
import sys
import tempfile
import wave
from array import array
from dataclasses import dataclass

from app.services.transcription.base import TranscriptionProvider

_NUMBER_EQUIV = {
    "zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
    "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
    "eleven": "11", "twelve": "12", "thirteen": "13", "fourteen": "14", "fifteen": "15",
    "twenty": "20", "thirty": "30", "forty": "40", "fifty": "50",
    "sixty": "60", "seventy": "70", "eighty": "80", "ninety": "90", "hundred": "100",
}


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


def _strip_dc_and_rumble(audio, sample_rate: int = 16000):  # noqa: ANN001
    """Remove DC offset and low-frequency (<70 Hz) mic/AC rumble in O(N) vectorized NumPy."""
    import numpy as np  # type: ignore

    centered = audio - float(np.mean(audio))
    win = max(16, int(sample_rate / 70))
    if len(centered) <= win:
        return centered
    cs = np.cumsum(np.insert(centered, 0, 0.0), dtype=np.float64)
    half = win // 2
    idx = np.arange(len(centered))
    lo = np.maximum(0, idx - half)
    hi = np.minimum(len(centered), idx + half + 1)
    low_freq = (cs[hi] - cs[lo]) / (hi - lo)
    return (centered - low_freq).astype(np.float32)


def has_voice_activity(
    pcm: bytes,
    *,
    sample_rate: int = 16000,
    rms_threshold: float = 2.0,
) -> bool:
    """Noise-resilient speech gate using DC/rumble filtering + bundled Silero VAD.

    Rejects steady fan/traffic broadband noise and 50/60 Hz mains hum even at high
    amplitude while still detecting quiet far-field speech. Falls back to `has_speech`
    if numpy or faster-whisper's Silero VAD model is unavailable.
    """
    usable = len(pcm) - (len(pcm) % 2)
    if usable < 320:
        return False
    # Skip near-digital silence only. Quiet speech can be below 40 PCM units.
    # Silero still decides whether a low-energy window contains speech.
    if not has_speech(pcm, threshold=rms_threshold):
        return False
    try:
        import numpy as np  # type: ignore
        from faster_whisper.vad import VadOptions, get_speech_timestamps  # type: ignore
    except ImportError:
        return has_speech(pcm, threshold=120.0)

    audio = np.frombuffer(pcm[:usable], dtype="<i2").astype(np.float32) / 32768.0
    if sample_rate != 16000 and len(audio) > 1:
        target_len = max(1, int(round(len(audio) * (16000 / sample_rate))))
        xp = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
        x = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
        audio = np.interp(x, xp, audio).astype(np.float32)

    cleaned = _strip_dc_and_rumble(audio, sample_rate=16000)
    opts = VadOptions(threshold=0.32, min_speech_duration_ms=120, min_silence_duration_ms=200)
    try:
        segments = get_speech_timestamps(cleaned, vad_options=opts, sampling_rate=16000)
        return bool(segments)
    except Exception:  # noqa: BLE001
        return has_speech(pcm, threshold=120.0)


def _norm_token(word: str) -> str:
    cleaned = re.sub(r"[^\w']", "", word.lower())
    return _NUMBER_EQUIV.get(cleaned, cleaned)


def _strip_repeated_prefix(previous: str, current: str) -> str:
    """Remove leading words of `current` that repeat the end of `previous`.

    Matches normalized tokens (case, edge punctuation, hyphens, and number-word
    equivalents like '80'/'eighty'), and tolerates a single misheard leading word
    when >= 3 consecutive words match right after it.
    """
    prev_words = previous.split()
    cur_words = current.split()
    if not prev_words or not cur_words:
        return current

    prev_norm = [_norm_token(w) for w in prev_words]
    cur_norm = [_norm_token(w) for w in cur_words]

    # 1. Exact suffix(previous) == prefix(current)
    max_overlap = min(len(prev_norm), len(cur_norm), 16)
    for count in range(max_overlap, 0, -1):
        if prev_norm[-count:] == cur_norm[:count]:
            return " ".join(cur_words[count:])

    # 2. Tolerate a 1-2 word split/shift if a >=3-word anchor from previous tail appears near start of current
    tail = prev_norm[-14:]
    max_offset = min(3, len(cur_norm))
    for offset in range(1, max_offset):
        rem = cur_norm[offset:]
        max_k = min(len(tail), len(rem), 10)
        for k in range(max_k, 2, -1):
            if tail[-k:] == rem[:k]:
                return " ".join(cur_words[offset + k :])

    return current


@dataclass
class LiveSegment:
    start: float
    end: float
    text: str


class LiveTranscriber:
    """Buffers PCM16 mono audio and transcribes it in overlapping windows.

    Whisper is not a streaming model, so the browser sends raw PCM frames and the
    server runs Whisper on a sliding window (window_seconds with overlap_seconds).
    When word-level timestamps are available, words inside the trailing overlap or
    already-committed audio are filtered per-word; otherwise segment-level overlap
    and rolling normalized prefix deduplication prevent duplicate phrases.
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
        beam_size: int = 1,
    ) -> None:
        self.transcriber = transcriber
        self.language = language
        self.sample_rate = sample_rate
        self.window_seconds = max(1.5, window_seconds)
        self.overlap_seconds = max(0.0, min(overlap_seconds, self.window_seconds / 2))
        self.initial_prompt = initial_prompt
        self.beam_size = max(1, beam_size)
        self.last_text = ""
        self._history_words: list[str] = []
        self._pending: list[LiveSegment] = []
        self.buffer = bytearray()
        self.buffer_start = 0.0  # stream time (seconds) of buffer[0]
        self.committed_until = 0.0  # audio ending before this is already committed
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
        if len(self.buffer) < int(0.12 * self.bytes_per_second):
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

    def _rolling_prompt(self) -> str | None:
        parts: list[str] = []
        if self.initial_prompt and self.initial_prompt.strip():
            parts.append(self.initial_prompt.strip())
        if self._history_words:
            # Keep a short (8-word) alphabetic context tail so Whisper maintains terminology
            # without triggering slow decoder loops or numbered-list hallucinations.
            alpha_words = [w for w in self._history_words if any(ch.isalpha() for ch in w)]
            if alpha_words:
                parts.append(" ".join(alpha_words[-8:]))
        joined = " ".join(parts).strip()
        return joined or None

    def _history_context(self) -> str:
        if not self._history_words:
            return self.last_text
        base = " ".join(self._history_words[-36:])
        if self.last_text and not base.endswith(self.last_text):
            return f"{base} {self.last_text}".strip()
        return base

    def _record_committed(self, text: str) -> None:
        self.last_text = text
        self._history_words.extend(text.split())
        if len(self._history_words) > 60:
            self._history_words = self._history_words[-60:]

    def drain_pending(self, before: float = math.inf) -> list[LiveSegment]:
        """Recover confident tail words missing from the next window, once only."""
        pending, self._pending = self._pending, []
        recovered = [s for s in pending if s.start >= self.committed_until and s.end <= before]
        if not recovered:
            return []
        text = "".join(s.text for s in recovered).strip()
        self.committed_until = recovered[-1].end
        self._record_committed(text)
        return [LiveSegment(recovered[0].start, recovered[-1].end, text)]

    def transcribe_chunk(
        self,
        pcm: bytes,
        stream_start: float,
        stream_end: float,
        *,
        final: bool = False,
    ) -> list[LiveSegment]:
        """Transcribe one PCM window and return absolute-timestamp segments."""
        if not pcm:
            return []
        result = self.transcriber.transcribe_pcm(
            pcm,
            sample_rate=self.sample_rate,
            language=self.detected_language,
            initial_prompt=self._rolling_prompt(),
            beam_size=self.beam_size,
            condition_on_previous_text=False,
            word_timestamps=True,
        )

        # A short or empty first window can give an unreliable language guess.
        probability = result.language_probability
        if result.language and result.segments and not self.detected_language and (
            probability is None or probability >= 0.70
        ):
            self.detected_language = result.language

        first = min((stream_start + (s.words[0].start if s.words else s.start)
                     for s in result.segments), default=math.inf)
        segments = self.drain_pending(first)
        tail_start = stream_end - self.overlap_seconds + 0.02

        for seg in result.segments:
            words = getattr(seg, "words", None) or []
            if words:
                # Word-level reconciliation: keep only new words before the trailing overlap.
                kept = []
                for w in words:
                    w_start = max(0.0, stream_start + w.start)
                    w_end = min(stream_start + w.end, stream_end)
                    if w_end <= self.committed_until:
                        continue
                    if not final and self.overlap_seconds > 0 and w_end > tail_start and w_start >= stream_end - self.overlap_seconds:
                        if (getattr(w, "probability", None) or 0) >= 0.75:
                            self._pending.append(LiveSegment(w_start, w_end, w.word))
                        continue
                    kept.append((w_start, w_end, w.word))
                if not kept:
                    continue
                # Compare only words whose timestamps overlap already committed audio.
                # Never strip an adjacent repetition on the strength of text alone.
                if kept[0][0] < self.committed_until and self.last_text:
                    if _norm_token(kept[0][2]) == _norm_token(self.last_text.split()[-1]):
                        kept.pop(0)
                if not kept:
                    continue
                text = "".join(item[2] for item in kept).strip()
                if not text:
                    continue
                abs_start = round(kept[0][0], 3)
                abs_end = round(kept[-1][1], 3)
                segments.append(LiveSegment(start=abs_start, end=abs_end, text=text))
                self.committed_until = max(self.committed_until, abs_end)
                self._record_committed(text)
                continue

            # Fallback segment-level reconciliation when provider returns segment bounds only.
            text = seg.text.strip()
            if not text:
                continue
            abs_start = round(max(0.0, stream_start + seg.start), 3)
            abs_end = round(min(stream_start + seg.end, stream_end), 3)
            if abs_end <= self.committed_until + 0.05:
                continue
            if not final and self.overlap_seconds > 0 and abs_end > tail_start:
                overlap_part = abs_end - max(abs_start, tail_start)
                duration = max(0.001, abs_end - abs_start)
                if overlap_part / duration > 0.6:
                    continue
            if abs_start < self.committed_until - 0.05:
                text = _strip_repeated_prefix(self._history_context(), text)
                if not text:
                    continue
            segments.append(LiveSegment(start=abs_start, end=abs_end, text=text))
            self.committed_until = max(self.committed_until, abs_end)
            self._record_committed(text)
        return segments
