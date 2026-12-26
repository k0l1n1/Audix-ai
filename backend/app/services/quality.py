"""Conservative checks for changes to recognized text."""
from __future__ import annotations

import logging
import re
import wave
from difflib import SequenceMatcher
from pathlib import Path

from app.core.config import settings
from app.services.registry import get_retry_provider
from app.services.accuracy import normalize_words
from app.services.transcription.base import TranscriptSegmentData, TranscriptionProvider

logger = logging.getLogger(__name__)


def protected_values(text: str) -> list[str]:
    # Keep explicit amounts, numeric punctuation, negation and spoken English numbers.
    words = normalize_words(text, normalize_numbers=True)
    return re.findall(r"[+−-]?\d+(?:[.,:/-]\d+)*%?|[$€£₹%]", text) + [
        w for w in words if any(c.isdigit() for c in w) or w in {"no", "not", "never"} or w.endswith("n't")
    ]


def safe_change(before: str, after: str) -> bool:
    if not after.strip() or len(after) > max(30, 2 * len(before)):
        return False
    return protected_values(before) == protected_values(after) and (
        SequenceMatcher(None, before.casefold(), after.casefold()).ratio() >= 0.55
    )


def retry_uncertain(provider: TranscriptionProvider, path: Path, segments: list[TranscriptSegmentData],
                    language: str | None, prompt: str | None) -> None:
    """Bound retries to four short spans per recording. Never call a paid API."""
    if provider.name != "faster_whisper":
        return
    candidates = [s for s in segments if s.confidence is not None and s.confidence < 0.70
                  and 1 <= s.end - s.start <= 15 and len(s.words) >= 3]
    if not candidates:
        return
    model = settings.whisper_retry_model.strip()
    alternate = bool(model and model != getattr(provider, "model_name", None))
    decoder = get_retry_provider(model) if alternate else provider
    with wave.open(str(path), "rb") as audio:
        rate = audio.getframerate()
        for seg in sorted(candidates, key=lambda s: s.confidence)[:4]:
            audio.setpos(min(audio.getnframes(), max(0, round(seg.start * rate))))
            pcm = audio.readframes(round((seg.end - seg.start) * rate))
            try:
                result = decoder.transcribe_pcm(
                    pcm, sample_rate=rate, language=language, initial_prompt=prompt,
                    beam_size=3 if alternate else 8, condition_on_previous_text=False,
                    word_timestamps=True,
                )
            except (OSError, RuntimeError, ValueError):
                if alternate:
                    logger.warning("Optional alternate decoder unavailable. Keeping the primary transcript.")
                    return
                logger.warning("Optional second pass failed at %.2fs", seg.start)
                continue
            if len(result.segments) != 1:
                continue
            new = result.segments[0]
            # Scores from different networks need not be on the same scale.
            minimum = .85 if alternate else seg.confidence + .10
            if (new.confidence is None or new.confidence < minimum
                    or new.text == seg.text or len(new.words) != len(seg.words)
                    or not safe_change(seg.text, new.text)):
                continue
            for word in new.words:
                word.start = min(seg.end, seg.start + word.start)
                word.end = min(seg.end, seg.start + word.end)
            seg.first_pass, seg.text, seg.words = seg.text, new.text, new.words
