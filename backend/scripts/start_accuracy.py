"""Launch the local Audix backend with a tested speech profile, without changing .env."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys


def profile(english: bool = False) -> dict[str, str]:
    return {
        "WHISPER_PROVIDER": "faster_whisper",
        "WHISPER_MODEL": "large-v3-turbo-int8",
        "WHISPER_LIVE_MODEL": "base.en" if english else "base",
        "WHISPER_BEAM_SIZE": "3",
        "WHISPER_LIVE_BEAM_SIZE": "1",
        "WHISPER_LIVE_WINDOW_SECONDS": "8",
        "WHISPER_CPU_THREADS": "2",
        "WHISPER_DEVICE": "cpu",
        "WHISPER_COMPUTE_TYPE": "int8",
        "WHISPER_LANGUAGE": "en" if english else "auto",
        "WHISPER_RETRY_UNCERTAIN": "false",
        "WHISPER_LEARN_FROM_EDITS": "false",
        "AUDIO_SEPARATE_CHANNELS": "false",
        "AUDIO_PREPROCESS": "true",
        "AUDIO_DENOISE": "false",
        "AUDIO_ADAPTIVE": "false",
        "SUMMARY_MODE": "ollama",
        "OLLAMA_SUMMARY_HOST": "127.0.0.1",
        "OLLAMA_SUMMARY_MODEL": "qwen3:8b",
        "LLM_PROVIDER": "none",
        "EMBEDDING_PROVIDER": "none",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--english", action="store_true", help="Only for English speech")
    parser.add_argument("--check", action="store_true", help="Print the profile without starting or downloading")
    args = parser.parse_args()
    values = profile(args.english)
    for key, value in values.items():
        print(f"{key}={value}")
    if args.check:
        return
    os.environ.update(values)
    backend = Path(__file__).resolve().parents[1]
    os.chdir(backend)
    sys.path.insert(0, str(backend))
    import uvicorn
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000)


if __name__ == "__main__":
    main()
