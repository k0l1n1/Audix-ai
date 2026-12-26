"""Audio validation and ffmpeg helpers."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from app.core.config import settings

ALLOWED_MIME_PREFIXES = ("audio/", "video/webm", "video/mp4", "video/ogg", "application/ogg")


class AudioError(ValueError):
    pass


def validate_upload(filename: str, content_type: str | None, size_bytes: int) -> None:
    if size_bytes <= 0:
        raise AudioError("The file is empty.")
    if size_bytes > settings.max_upload_bytes:
        raise AudioError(f"File is too large. Maximum size is {settings.max_upload_mb} MB.")
    ext = Path(filename or "").suffix.lower().lstrip(".")
    if ext not in settings.allowed_extension_set:
        allowed = ", ".join(sorted(settings.allowed_extension_set))
        raise AudioError(f"Unsupported file type '.{ext}'. Allowed types: {allowed}.")
    if content_type and not (
        content_type.startswith(ALLOWED_MIME_PREFIXES) or content_type == "application/octet-stream"
    ):
        raise AudioError(f"Unsupported content type '{content_type}'.")


def _run(cmd: list[str], timeout: int = 600) -> subprocess.CompletedProcess[str]:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)


def probe_duration(path: str | Path) -> float:
    """Return duration in seconds using ffprobe. Falls back to 0.0 when unavailable."""
    if not shutil.which(settings.ffprobe_bin):
        return 0.0
    result = _run(
        [
            settings.ffprobe_bin,
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "json",
            str(path),
        ],
        timeout=60,
    )
    if result.returncode != 0:
        return 0.0
    try:
        data = json.loads(result.stdout or "{}")
        return round(float(data.get("format", {}).get("duration", 0.0)), 3)
    except (ValueError, TypeError):
        return 0.0


SPEECH_PREPROCESS_FILTER = "highpass=f=80,dynaudnorm=f=200:g=15:m=10:p=0.9"


def _well_leveled(src: str | Path) -> bool:
    """Avoid boosting already loud recordings. Limit the probe to 30 seconds."""
    try:
        probe = _run([settings.ffmpeg_bin, "-nostdin", "-i", str(src), "-t", "30",
                      "-vn", "-af", "volumedetect", "-f", "null", "-"], timeout=45)
    except (OSError, subprocess.TimeoutExpired):
        return False
    level = re.search(r"mean_volume: (-?[0-9.]+) dB", probe.stderr)
    return bool(probe.returncode == 0 and level and float(level.group(1)) >= -24)


def build_preprocess_filter(*, level: bool = True) -> str | None:
    """Assemble the active ffmpeg audio filter chain from settings."""
    parts: list[str] = []
    if settings.audio_preprocess:
        parts.append("highpass=f=80")
    if settings.audio_denoise:
        parts.append("afftdn=nf=-25")
    if settings.audio_preprocess and level:
        parts.append("dynaudnorm=f=200:g=15:m=10:p=0.9")
    return ",".join(parts) if parts else None


def convert_to_wav(src: str | Path, dst: str | Path, sample_rate: int = 16000, *, preprocess: bool = True) -> Path:
    """Convert any input to mono 16 kHz PCM WAV with speech-safe rumble filtering & dynamic leveling."""
    dst = Path(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not shutil.which(settings.ffmpeg_bin):
        raise AudioError("ffmpeg is not installed on the server.")

    base_cmd = [
        settings.ffmpeg_bin,
        "-y",
        "-i",
        str(src),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
    ]
    skip_leveling = preprocess and settings.audio_preprocess and settings.audio_adaptive and _well_leveled(src)
    filter_chain = build_preprocess_filter(level=not skip_leveling) if preprocess else None
    if filter_chain:
        result = _run([*base_cmd, "-af", filter_chain, "-c:a", "pcm_s16le", str(dst)])
        if result.returncode == 0 and dst.exists():
            return dst
    result = _run([*base_cmd, "-c:a", "pcm_s16le", str(dst)])
    if result.returncode != 0 or not dst.exists():
        raise AudioError(f"Could not decode audio file: {result.stderr[-300:]}")
    return dst


def separate_call_channels(src: str | Path, directory: Path) -> list[Path]:
    """Return two aligned tracks only for an explicitly selected stereo call."""
    if not shutil.which(settings.ffprobe_bin):
        raise AudioError("Separate-channel transcription requires ffprobe.")
    probe = _run([settings.ffprobe_bin, "-v", "error", "-select_streams", "a:0",
                  "-show_entries", "stream=channels", "-of", "csv=p=0", str(src)], timeout=60)
    if probe.returncode or probe.stdout.strip() != "2":
        return []
    tracks = []
    for channel in range(2):
        path = directory / f"caller-{channel}.wav"
        filters = f"pan=mono|c0=c{channel}"
        if chain := build_preprocess_filter():
            filters += "," + chain
        result = _run([settings.ffmpeg_bin, "-nostdin", "-y", "-i", str(src), "-map", "0:a:0",
                       "-af", filters, "-ar", "16000", "-c:a", "pcm_s16le", str(path)])
        if result.returncode or not path.exists():
            raise AudioError(f"Could not extract call channel {channel + 1}.")
        tracks.append(path)
    return tracks
