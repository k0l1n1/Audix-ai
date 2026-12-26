"""Measure speech-recognition accuracy (WER, CER, and RTF) on local audio clips.

Put audio files and a matching reference transcript next to each other:
    clips/sample1.wav   clips/sample1.txt
    clips/sample2.mp3   clips/sample2.txt

Run from the backend folder:
    python scripts/eval_wer.py --data-dir ../my_clips --models small.en,base.en
    python scripts/eval_wer.py --data-dir ../my_clips --models settings --mode both --normalize-numbers
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
import wave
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
        pairs.append((audio, reference_file.read_text(encoding="utf-8-sig").strip()))
    if limit is not None:
        pairs = pairs[:limit]
    return pairs


def _run_live(provider, wav_path: Path, *, language: str | None, prompt: str | None, beam: int) -> tuple[str, float, float]:
    from app.core.config import settings
    from app.services.live import LiveTranscriber, has_voice_activity

    with wave.open(str(wav_path), "rb") as w:
        rate = w.getframerate()
        duration = w.getnframes() / float(rate)
        pcm = w.readframes(w.getnframes())

    live = LiveTranscriber(
        provider,
        language=language,
        sample_rate=rate,
        window_seconds=settings.whisper_live_window_seconds,
        overlap_seconds=round(min(1.2, settings.whisper_live_window_seconds * 0.3), 2),
        initial_prompt=prompt,
        beam_size=beam,
    )
    frame_bytes = 2048 * 2
    segs = []
    infer_s = 0.0
    for off in range(0, len(pcm), frame_bytes):
        live.feed(pcm[off : off + frame_bytes])
        while live.has_chunk():
            chunk = live.pop_chunk()
            if chunk:
                if not has_voice_activity(chunk[0], sample_rate=rate):
                    segs.extend(live.drain_pending())
                    continue
                t0 = time.perf_counter()
                segs.extend(live.transcribe_chunk(*chunk, final=False))
                infer_s += time.perf_counter() - t0
    flush = live.pop_flush_chunk()
    if flush and has_voice_activity(flush[0], sample_rate=rate):
        t0 = time.perf_counter()
        segs.extend(live.transcribe_chunk(*flush, final=True))
        infer_s += time.perf_counter() - t0
    segs.extend(live.drain_pending())
    return " ".join(s.text for s in segs), duration, infer_s


def main(argv: list[str]) -> int:
    from app.core.config import settings
    from app.services.accuracy import char_error_rate, score, normalize_words
    from app.services.transcription.base import build_transcription_prompt
    from app.services.audio import convert_to_wav, probe_duration
    from app.services.quality import retry_uncertain
    from app.services.transcription.faster_whisper_provider import FasterWhisperProvider

    parser = argparse.ArgumentParser(description="Word/character error rate and RTF benchmark for faster-whisper models.")
    parser.add_argument("--data-dir", required=True, help="Folder with audio files and matching .txt references")
    parser.add_argument("--models", default="settings", help="Comma-separated model names, or 'settings'")
    parser.add_argument("--mode", choices=["upload", "live", "both"], default="upload", help="Benchmark upload, live chunked mode, or both")
    parser.add_argument("--device", default=settings.whisper_device, help="auto, cpu or cuda")
    parser.add_argument("--compute-type", default=settings.whisper_compute_type, help="int8, float16, float32")
    parser.add_argument("--beam-size", type=int, default=settings.whisper_beam_size, help="Beam size for upload decoding")
    parser.add_argument("--prompt", default=None, help="Optional initial_prompt vocabulary hint")
    parser.add_argument("--normalize-numbers", action="store_true", help="Treat '12%'/'twelve percent' and '80'/'eighty' as equivalent")
    parser.add_argument("--show-cer", action="store_true", help="Print character error rate (CER) alongside WER")
    parser.add_argument("--report", type=Path, help="Write per-clip metrics without transcript text to JSON")
    parser.add_argument("--limit", type=int, default=None, help="Use only the first N pairs")
    args = parser.parse_args(argv)
    args.prompt = build_transcription_prompt(explicit_prompt=args.prompt)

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

    modes = ["upload", "live"] if args.mode == "both" else [args.mode]
    print(
        f"Clips: {len(pairs)} | models: {requested} | modes: {', '.join(modes)} | "
        f"normalize_numbers: {args.normalize_numbers}"
    )

    if args.report:
        partial = args.report.with_name(args.report.name + ".partial.jsonl")
    report = []
    summary: list[tuple[str, str, float, float, int, int, float]] = []
    for mode in modes:
        if requested == "settings":
            names = [(settings.whisper_live_model or settings.whisper_model) if mode == "live" else settings.whisper_model]
        for name in names:
            beam = settings.whisper_live_beam_size if mode == "live" else args.beam_size
            provider = FasterWhisperProvider(
                model_name=name,
                device=args.device,
                cpu_threads=settings.whisper_cpu_threads,
                compute_type=args.compute_type,
                default_language=settings.whisper_language or None,
                beam_size=beam,
                condition_on_previous_text=(mode == "upload" and settings.whisper_condition_on_previous_text),
            )
            print(f"\n=== {name} ({mode}, beam={beam}) ===")
            total_errors = 0
            total_words = 0
            total_dur = 0.0
            total_infer = 0.0
            char_errors = char_count = silent_insertions = 0
            with tempfile.TemporaryDirectory(prefix="voxai_eval_") as tmp:
                for audio, reference in pairs:
                    wav = convert_to_wav(audio, Path(tmp) / f"{audio.stem}.wav", preprocess=mode == "upload")
                    if mode == "live":
                        hypothesis, dur, dt = _run_live(
                            provider,
                            wav,
                            language=settings.whisper_language or None,
                            prompt=args.prompt,
                            beam=beam,
                        )
                    else:
                        dur = probe_duration(wav)
                        t0 = time.perf_counter()
                        result = provider.transcribe(
                            str(wav),
                            language=settings.whisper_language or None,
                            initial_prompt=args.prompt,
                        )
                        if settings.whisper_retry_uncertain:
                            retry_uncertain(provider, wav, result.segments, result.language, args.prompt)
                        dt = time.perf_counter() - t0
                        dur = dur or result.duration
                        hypothesis = " ".join(seg.text.strip() for seg in result.segments)

                    scored = score(reference, hypothesis, normalize_numbers=args.normalize_numbers)
                    c_err = char_error_rate(reference, hypothesis, normalize_numbers=args.normalize_numbers)
                    total_errors += scored.substitutions + scored.deletions + scored.insertions
                    total_words += scored.reference_words
                    total_dur += dur
                    total_infer += dt
                    chars = len(" ".join(normalize_words(reference, normalize_numbers=args.normalize_numbers)))
                    char_errors += round(c_err * max(chars, 1))
                    char_count += chars
                    if not scored.reference_words:
                        silent_insertions += scored.insertions
                    rtf = dt / dur if dur else 0.0
                    report.append(dict(clip=audio.name, mode=mode, model=name, beam=beam, duration=dur,
                                       wer=scored.wer, cer=c_err, rtf=rtf, insertions=scored.insertions,
                                       substitutions=scored.substitutions, deletions=scored.deletions,
                                       reference_words=scored.reference_words))
                    if args.report:
                        # Keep a recoverable record if a long evaluation is interrupted.
                        with partial.open("a" if len(report) > 1 else "w", encoding="utf-8") as stream:
                            print(json.dumps(report[-1], ensure_ascii=False), file=stream)
                    cer_part = f" CER {c_err * 100:4.1f}%" if args.show_cer else ""
                    print(
                        f"  {audio.name}: WER {scored.wer * 100:5.1f}%{cer_part} "
                        f"(sub {scored.substitutions}, del {scored.deletions}, ins {scored.insertions}) | RTF {rtf:.3f}"
                    )
            corpus_wer = total_errors / max(total_words, 1)
            avg_cer = char_errors / max(char_count, 1)
            print(f"  Words hallucinated on silence: {silent_insertions}")
            total_rtf = total_infer / total_dur if total_dur else 0.0
            print(
                f"  TOTAL: WER {corpus_wer * 100:.1f}% over {total_words} words | "
                f"CER {avg_cer * 100:.1f}% | RTF {total_rtf:.3f} ({total_infer:.2f}s / {total_dur:.2f}s)"
            )
            summary.append((name, mode, corpus_wer, avg_cer, total_errors, total_words, total_rtf))

    print("\nSummary")
    for name, mode, corpus_wer, avg_cer, errors, words, rtf in summary:
        print(
            f"  {name:16s} [{mode:6s}] {corpus_wer * 100:5.1f}% WER ({errors}/{words}) | "
            f"CER {avg_cer * 100:4.1f}% | RTF {rtf:.3f}"
        )
    if args.report:
        args.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        partial.unlink()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
