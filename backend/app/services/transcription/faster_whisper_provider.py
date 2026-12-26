"""Local Whisper transcription using faster-whisper."""
from __future__ import annotations

import threading
from typing import Any

from app.services.transcription.checkpoints import TURBO, checkpoint
from app.services.transcription.base import (
    TranscriptSegmentData,
    TranscriptionError,
    TranscriptionProvider,
    TranscriptionResult,
    WordData,
)


def is_english_only_model(model_name: str) -> bool:
    """True for English-only Whisper checkpoints (.en and distil-whisper)."""
    name = model_name.lower()
    return name.endswith(".en") or "distil-" in name


def _clean_language(value: str | None) -> str:
    cleaned = (value or "").strip().lower()
    return "" if cleaned == "auto" else cleaned.split("-", 1)[0]


def resolve_language(model_name: str, requested: str | None, default_language: str | None) -> str | None:
    """Pick the language passed to Whisper.

    Reject incompatible requests before loading the model. Other models use the caller's choice,
    then the configured default, then auto-detection (None).
    """
    if is_english_only_model(model_name):
        if _clean_language(requested) not in ("", "en"):
            raise TranscriptionError(f"{model_name} supports English only. Choose a multilingual model for {requested}.")
        return "en"
    return _clean_language(requested) or _clean_language(default_language) or None


def _cuda_available() -> bool:
    """True when CTranslate2 can use a CUDA GPU."""
    try:
        import ctranslate2  # type: ignore

        if ctranslate2.get_cuda_device_count() > 0:
            return True
    except Exception:  # noqa: BLE001 - library missing or CUDA runtime broken
        pass
    try:
        import torch  # type: ignore

        return bool(torch.cuda.is_available())
    except Exception:  # noqa: BLE001
        return False


def resolve_device(device: str, *, cuda_available: bool | None = None) -> str:
    """Turn WHISPER_DEVICE into "cpu" or "cuda". "auto" uses CUDA when it works."""
    value = (device or "auto").strip().lower()
    if value in {"cpu", "cuda"}:
        return value
    if cuda_available is None:
        cuda_available = _cuda_available()
    return "cuda" if cuda_available else "cpu"


def resolve_compute_type(device: str, compute_type: str) -> str:
    """Pick a compute type that the selected device supports."""
    value = (compute_type or "int8").strip().lower()
    if device == "cuda" and value in {"int8", "auto"}:
        return "float16"
    if device == "cpu" and value in {"float16", "int8_float16", "float16_int8"}:
        return "int8"
    return value


class FasterWhisperProvider(TranscriptionProvider):
    name = "faster_whisper"

    def __init__(
        self,
        model_name: str = "small",
        device: str = "auto",
        compute_type: str = "int8",
        *,
        default_language: str | None = None,
        beam_size: int = 5,
        condition_on_previous_text: bool = True,
        cpu_threads: int = 0,
    ) -> None:
        self.model_name = model_name
        self.device = device
        self.compute_type = compute_type
        self.default_language = default_language
        self.beam_size = max(1, beam_size)
        self.condition_on_previous_text = condition_on_previous_text
        self.cpu_threads = max(0, cpu_threads)
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel  # type: ignore
                except ImportError as exc:  # pragma: no cover - depends on optional install
                    raise TranscriptionError(
                        "faster-whisper is not installed. Run: pip install -r requirements-ai.txt"
                    ) from exc
                device = resolve_device(self.device)
                compute_type = resolve_compute_type(device, self.compute_type)
                self._model = WhisperModel(
                    checkpoint(self.model_name),
                    device=device,
                    compute_type=compute_type,
                    cpu_threads=self.cpu_threads,
                )
            return self._model

    def warmup(self) -> None:
        """Load the model weights into memory ahead of the first request."""
        self._load()

    def _run_model(
        self,
        audio_input: Any,
        *,
        language: str | None = None,
        initial_prompt: str | None = None,
        translate_to_english: bool = False,
        beam_size: int | None = None,
        condition_on_previous_text: bool | None = None,
        word_timestamps: bool = False,
    ) -> TranscriptionResult:
        resolved_language = resolve_language(self.model_name, language, self.default_language)
        effective_beam = max(1, beam_size if beam_size is not None else self.beam_size)
        if condition_on_previous_text is None:
            use_previous = self.condition_on_previous_text
        else:
            use_previous = condition_on_previous_text
        extra_kwargs: dict[str, Any] = {}
        if self.model_name == TURBO:
            # Bound decoding on difficult speech instead of sampling up to six retries.
            extra_kwargs["temperature"] = 0.0
        if word_timestamps:
            extra_kwargs["word_timestamps"] = True
            if effective_beam == 1:
                extra_kwargs["temperature"] = 0.0
        try:
            model = self._load()
            segments_iter, info = model.transcribe(
                audio_input,
                language=resolved_language,
                task="translate" if translate_to_english else "transcribe",
                beam_size=effective_beam,
                vad_filter=True,
                # Default Whisper VAD waits 2s of silence before splitting, which clips
                # short pauses. 0.5s keeps more speech context and improves accuracy.
                vad_parameters={"min_silence_duration_ms": 500},
                condition_on_previous_text=use_previous,
                initial_prompt=initial_prompt or None,
                **extra_kwargs,
            )
            segments: list[TranscriptSegmentData] = []
            for seg in segments_iter:
                text = (seg.text or "").strip()
                if text:
                    words: list[WordData] = []
                    if word_timestamps:
                        for w in getattr(seg, "words", None) or []:
                            w_text = str(getattr(w, "word", "") or "")
                            if w_text.strip():
                                words.append(
                                    WordData(
                                        start=float(w.start),
                                        end=float(w.end),
                                        word=w_text,
                                        probability=getattr(w, "probability", None),
                                    )
                                )
                    segments.append(
                        TranscriptSegmentData(start=float(seg.start), end=float(seg.end), text=text, words=words)
                    )
            detected = getattr(info, "language", None) or resolved_language or language
            duration = float(getattr(info, "duration", 0.0) or 0.0)
            return TranscriptionResult(
                segments=segments,
                language=detected,
                language_probability=getattr(info, "language_probability", None),
                duration=round(duration, 3),
                provider=self.name,
            )
        except TranscriptionError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise TranscriptionError(f"Whisper transcription failed: {exc}") from exc

    def transcribe(
        self,
        audio_path: str,
        *,
        language: str | None = None,
        initial_prompt: str | None = None,
        translate_to_english: bool = False,
        beam_size: int | None = None,
        condition_on_previous_text: bool | None = None,
    ) -> TranscriptionResult:
        return self._run_model(
            audio_path,
            word_timestamps=True,
            language=language,
            initial_prompt=initial_prompt,
            translate_to_english=translate_to_english,
            beam_size=beam_size,
            condition_on_previous_text=condition_on_previous_text,
        )

    def transcribe_pcm(
        self,
        pcm: bytes,
        *,
        sample_rate: int = 16000,
        language: str | None = None,
        initial_prompt: str | None = None,
        beam_size: int | None = None,
        condition_on_previous_text: bool | None = None,
        word_timestamps: bool = False,
    ) -> TranscriptionResult:
        """Transcribe raw PCM16 directly from an in-memory float32 NumPy buffer (zero disk I/O)."""
        usable = len(pcm) - (len(pcm) % 2)
        if usable <= 0:
            return TranscriptionResult(segments=[], language=language, duration=0.0, provider=self.name)
        try:
            import numpy as np  # type: ignore

            audio = np.frombuffer(pcm[:usable], dtype="<i2").astype(np.float32) / 32768.0
            if sample_rate != 16000 and len(audio) > 1:
                target_len = max(1, int(round(len(audio) * (16000 / sample_rate))))
                xp = np.linspace(0.0, 1.0, num=len(audio), endpoint=False)
                x = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
                audio = np.interp(x, xp, audio).astype(np.float32)
        except ImportError:
            return super().transcribe_pcm(
                pcm,
                sample_rate=sample_rate,
                language=language,
                initial_prompt=initial_prompt,
                beam_size=beam_size,
                condition_on_previous_text=condition_on_previous_text,
                word_timestamps=word_timestamps,
            )

        return self._run_model(
            audio,
            language=language,
            initial_prompt=initial_prompt,
            beam_size=beam_size,
            condition_on_previous_text=condition_on_previous_text,
            word_timestamps=word_timestamps,
        )
