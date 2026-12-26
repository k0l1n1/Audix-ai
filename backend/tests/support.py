"""Test environment setup and shared helpers. Importing this module sets env vars
before any app module is loaded, so settings point at a throwaway SQLite database."""
from __future__ import annotations

import math
import os
import struct
import tempfile
import wave
from pathlib import Path

TMP_ROOT = Path(tempfile.mkdtemp(prefix="voxai_tests_"))

os.environ["DATABASE_URL"] = f"sqlite:///{(TMP_ROOT / 'test.db').as_posix()}"
os.environ["UPLOAD_DIR"] = str(TMP_ROOT / "uploads")
os.environ["JWT_SECRET"] = "test-secret-key-at-least-32-bytes-long-for-hs256"
os.environ["RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["SYNC_PROCESSING"] = "false"
os.environ["LLM_PROVIDER"] = "none"
os.environ["LLM_API_KEY"] = ""
os.environ["LLM_BASE_URL"] = ""
os.environ["SUMMARY_MODE"] = "auto"
os.environ["OLLAMA_SUMMARY_MODEL"] = "qwen3:8b"
os.environ["OLLAMA_SUMMARY_HOST"] = "127.0.0.1"
os.environ["EMBEDDING_PROVIDER"] = "none"
os.environ["EMBEDDING_API_KEY"] = ""
os.environ["EMBEDDING_BASE_URL"] = ""
os.environ["DIARIZATION_PROVIDER"] = "none"
os.environ["PARALLEL_DIARIZATION"] = "auto"
os.environ["WHISPER_PROVIDER"] = "faster_whisper"
os.environ["WHISPER_MODEL"] = "small"
os.environ["WHISPER_LIVE_MODEL"] = "base"
os.environ["WHISPER_LANGUAGE"] = ""
os.environ["WHISPER_RETRY_UNCERTAIN"] = "false"
os.environ["WHISPER_LEARN_FROM_EDITS"] = "false"
os.environ["WHISPER_RETRY_MODEL"] = ""
os.environ["WHISPER_VOCABULARY"] = ""
os.environ["AUDIO_ADAPTIVE"] = "false"
os.environ["AUDIO_SEPARATE_CHANNELS"] = "false"
os.environ["WHISPER_LIVE_WINDOW_SECONDS"] = "4"
os.environ["AUDIO_PREPROCESS"] = "true"
os.environ["AUDIO_DENOISE"] = "false"
os.environ["ENABLE_LLM_PROOFREAD"] = "false"
os.environ["OPENAI_API_KEY"] = ""
os.environ["OPENAI_BASE_URL"] = "https://api.openai.com/v1"
os.environ["STORAGE_BACKEND"] = "local"
os.environ["ENVIRONMENT"] = "test"


def make_wav_bytes(seconds: float = 1.0, rate: int = 16000, amplitude: int = 8000) -> bytes:
    """Generate a simple PCM16 sine wave WAV file in memory."""
    frames = bytearray()
    for i in range(int(seconds * rate)):
        frames += struct.pack("<h", int(amplitude * math.sin(2 * math.pi * 220 * i / rate)))
    path = TMP_ROOT / "sample.wav"
    with wave.open(str(path), "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        handle.writeframes(bytes(frames))
    return path.read_bytes()


def upload_recording(client, headers: dict[str, str], wav: bytes, **form) -> dict:
    data = {"title": form.pop("title", "Test meeting"), **{k: v for k, v in form.items() if v is not None}}
    response = client.post(
        "/api/recordings",
        headers=headers,
        files={"file": ("sample.wav", wav, "audio/wav")},
        data=data,
    )
    assert response.status_code == 201, response.text
    return response.json()
