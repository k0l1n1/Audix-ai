"""Smoke-test the configured speech recognition provider on a local audio file.

Usage:
    python scripts/smoke_transcribe.py path/to/audio.wav [language_code]
"""
from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.services.audio import convert_to_wav  # noqa: E402
from app.services.registry import get_transcription_provider  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print("usage: python scripts/smoke_transcribe.py <audio file> [language_code]")
        return 2
    source = Path(argv[1])
    if not source.exists():
        print(f"File not found: {source}")
        return 2
    language = argv[2] if len(argv) > 2 else None
    with tempfile.TemporaryDirectory(prefix="voxai_smoke_") as tmp:
        wav = convert_to_wav(source, Path(tmp) / "audio.wav")
        provider = get_transcription_provider()
        started = time.time()
        result = provider.transcribe(str(wav), language=language)
        elapsed = time.time() - started
    print(f"provider={result.provider} language={result.language} duration={result.duration:.2f}s elapsed={elapsed:.1f}s")
    for segment in result.segments:
        print(f"[{segment.start:7.2f} -> {segment.end:7.2f}] {segment.text}")
    if not result.segments:
        print("No speech segments were detected.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
