"""Shared transcript formatting helpers."""
from __future__ import annotations

from typing import Iterable

LANGUAGE_NAMES: dict[str, str] = {
    "en": "english",
    "ml": "malayalam",
    "hi": "hindi",
    "ta": "tamil",
    "te": "telugu",
    "kn": "kannada",
    "mr": "marathi",
    "bn": "bengali",
    "gu": "gujarati",
    "pa": "punjabi",
    "ur": "urdu",
    "ar": "arabic",
    "es": "spanish",
    "fr": "french",
    "de": "german",
    "pt": "portuguese",
    "ru": "russian",
    "zh": "chinese",
    "ja": "japanese",
    "ko": "korean",
    "it": "italian",
    "nl": "dutch",
    "tr": "turkish",
    "id": "indonesian",
    "vi": "vietnamese",
    "th": "thai",
    "si": "sinhala",
}


def format_timestamp(seconds: float | None, *, with_ms: bool = False) -> str:
    """Format seconds as MM:SS (or HH:MM:SS for long audio)."""
    total = max(0.0, float(seconds or 0.0))
    hours = int(total // 3600)
    minutes = int((total % 3600) // 60)
    secs = total % 60
    if with_ms:
        whole = int(secs)
        millis = int(round((secs - whole) * 1000))
        if millis == 1000:
            whole += 1
            millis = 0
        base = f"{hours:02d}:{minutes:02d}:{whole:02d}" if hours else f"{minutes:02d}:{whole:02d}"
        return f"{base}.{millis:03d}"
    if hours:
        return f"{hours:02d}:{minutes:02d}:{int(secs):02d}"
    return f"{minutes:02d}:{int(secs):02d}"


def format_srt_timestamp(seconds: float) -> str:
    total = max(0.0, float(seconds))
    hours = int(total // 3600)
    minutes = int((total % 3600) // 60)
    secs = int(total % 60)
    millis = int(round((total - int(total)) * 1000))
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"


def language_name(code: str | None) -> str:
    if not code:
        return "unknown"
    return LANGUAGE_NAMES.get(code.lower(), str(code))


def same_language(code: str | None, language: str | None) -> bool:
    """True when a language code (e.g. 'en') matches a language name or code (e.g. 'English')."""
    if not code or not language:
        return False
    target = language.strip().lower()
    return target == code.lower() or target == language_name(code) or target[:2] == code.lower()[:2]


def build_transcript_lines(
    segments: Iterable,
    speakers: dict[str, str] | None = None,
    *,
    use_translation: bool = False,
) -> list[str]:
    """Render segments as '[MM:SS] Speaker: text' lines."""
    speaker_names = speakers or {}
    lines: list[str] = []
    for seg in segments:
        who = speaker_names.get(getattr(seg, "speaker_id", None) or "", "Speaker")
        text = (seg.translated_text if use_translation and seg.translated_text else seg.original_text) or ""
        lines.append(f"[{format_timestamp(seg.start_time)}] {who}: {text.strip()}")
    return lines
