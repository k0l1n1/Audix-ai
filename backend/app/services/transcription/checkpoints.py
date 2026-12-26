"""Resolve the tested quantized checkpoint without running remote model code."""
from __future__ import annotations

import hashlib
from functools import lru_cache
from pathlib import Path

TURBO = "large-v3-turbo-int8"
REPO = "Zoont/faster-whisper-large-v3-turbo-int8-ct2"
REVISION = "846f74797293e5f605d509a6ab5395a1f2f2874e"
WEIGHT_SHA256 = "7482f978f9493b93b3d0bf68a148a1a62ca02547e8ee981358ff8ef2de8a9418"


@lru_cache(maxsize=8)
def checkpoint(name: str) -> str:
    if name != TURBO:
        return name
    from huggingface_hub import snapshot_download

    root = snapshot_download(REPO, revision=REVISION, allow_patterns=[
        "model.bin", "config.json", "tokenizer.json", "preprocessor_config.json", "vocabulary.json",
    ])
    with (Path(root) / "model.bin").open("rb") as weights:
        if hashlib.file_digest(weights, "sha256").hexdigest() != WEIGHT_SHA256:
            raise ValueError("Unexpected Whisper turbo weights. Check the local model cache.")
    return root


if __name__ == "__main__":
    import os
    from faster_whisper import WhisperModel

    for name in {os.getenv("WHISPER_MODEL"), os.getenv("WHISPER_LIVE_MODEL")}:
        if name:
            WhisperModel(checkpoint(name), device="cpu", compute_type="int8")
