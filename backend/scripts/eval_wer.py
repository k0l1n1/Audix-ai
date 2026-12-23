"""Measure speech-recognition accuracy (word error rate) on your own audio clips.

Put audio files and a matching reference transcript next to each other:
    clips/sample1.wav   clips/sample1.txt
    clips/sample2.mp3   clips/sample2.txt

Run from the backend folder:
    python scripts/eval_wer.py --data-dir ../my_clips --models small.en,base.en
    python scripts/eval_wer.py --data-dir ../my_clips --models settings

`settings` uses WHISPER_MODEL / beam / device from the app settings. Other names
download (or reuse cached) faster-whisper models. The report shows the word error
rate per file and the total for each model.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

AUDIO_EXTENSIONS = {".wav", ".mp3", ".m4a", ".mp4", ".flac", ".ogg", ".oga", ".webm"}


def _find_pairs(data_dir: Path, limit: int | None) -> list[tuple[Path, str]]:
    pairs: list[tuple[Path, str]] = []
    for audio in sorted(data_dir.iterdir()):
        if audio.suffix.lower() not in AUDIO_EXTENSIONS:
            continue
        reference_file = audio.with_suffix(".txt")
        if not reference_file.exists():
            continue
        pairs.append((audio, reference_file.read_text(encoding="utf-8").strip()))
    if limit is not None:
        pairs = pairs[:limit]
    return pairs


def main(argv: list[str]) -> int:
    from app.core.config import settings
    from app.services.accuracy import score
    from app.services.transcription.faster_whisper_provider import FasterWhisperProvider

    parser = argparse.ArgumentParser(description="Word error rate benchmark for faster-whisper models.")
    parser.add_argument("--data-dir", required=True, help="Folder with audio files and matching .txt references")
    parser.add_argument("--models", default="settings", help="Comma-separated model names, or 'settings'")
    parser.add_argument("--device", default=settings.whisper_device, help="auto, cpu or cuda")
    parser.add_argument("--compute-type", default=settings.whisper_compute_type, help="int8, float16, float32")
    parser.add_argument("--beam-size", type=int, default=settings.whisper_beam_size, help="Beam size for decoding")
    parser.add_argument("--limit", type=int, default=None, help="Use only the first N pairs")
    args = parser.parse_args(argv)

    data_dir = Path(args.data_dir)
    if not data_dir.is_dir():
        print(f"Data folder not found: {data_dir}")
        return 2
    pairs = _find_pairs(data_dir, args.limit)
    if not pairs:
        print("No audio + .txt reference pairs found in", data_dir)
        return 2

    requested = args.models.strip()
    names = (
        [settings.whisper_model]
        if requested == "settings"
        else [name.strip() for name in requested.split(",") if name.strip()]
    )
    if not names:
        print("Give at least one model name, e.g. --models small.en,base.en")
        return 2

    print(f"Clips: {len(pairs)} | models: {', '.join(names)} | beam: {args.beam_size}")
    summary: list[tuple[str, float, int, int]] = []
    for name in names:
        provider = FasterWhisperProvider(
            model_name=name,
            device=args.device,
            compute_type=args.compute_type,
            default_language=settings.whisper_language or None,
            beam_size=args.beam_size,
            condition_on_previous_text=settings.whisper_condition_on_previous_text,
        )
        print(f"\n=== {name} ===")
        total_errors = 0
        total_words = 0
        for audio, reference in pairs:
            result = provider.transcribe(str(audio), language=settings.whisper_language or None)
            hypothesis = " ".join(seg.text.strip() for seg in result.segments)
            scored = score(reference, hypothesis)
            total_errors += scored.substitutions + scored.deletions + scored.insertions
            total_words += scored.reference_words
            print(
                f"  {audio.name}: WER {scored.wer * 100:5.1f}% "
                f"(sub {scored.substitutions}, del {scored.deletions}, ins {scored.insertions})"
            )
        corpus_wer = total_errors / total_words if total_words else 0.0
        print(f"  TOTAL: WER {corpus_wer * 100:.1f}% over {total_words} reference words")
        summary.append((name, corpus_wer, total_errors, total_words))

    print("\nSummary")
    for name, corpus_wer, errors, words in summary:
        print(f"  {name:20s} {corpus_wer * 100:5.1f}% WER ({errors}/{words} words)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
