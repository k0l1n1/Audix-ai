"""Local Whisper transcription using faster-whisper."""
from __future__ import annotations

import threading

from app.services.transcription.base import (
    TranscriptSegmentData,
    TranscriptionError,
    TranscriptionProvider,
    TranscriptionResult,
)


class FasterWhisperProvider(TranscriptionProvider):
    name = "faster_whisper"

    def __init__(self, model_name: str = "base", device: str = "auto", compute_type: str = "int8") -> None:
        self.model_name = model_name
        self.device = device
        self.compute_type = compute_type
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
                device = self.device
                if device == "auto":
                    device = "cpu"
                    try:  # pragma: no cover - needs CUDA
                        import torch  # type: ignore

                        if torch.cuda.is_available():
                            device = "cuda"
                    except ImportError:
                        pass
                compute_type = self.compute_type
                if device == "cuda" and compute_type == "int8":
                    compute_type = "float16"
                self._model = WhisperModel(self.model_name, device=device, compute_type=compute_type)
            return self._model

    def transcribe(
        self,
        audio_path: str,
        *,
        language: str | None = None,
        initial_prompt: str | None = None,
        translate_to_english: bool = False,
    ) -> TranscriptionResult:
        model = self._load()
        try:
            segments_iter, info = model.transcribe(
                audio_path,
                language=language or None,
                task="translate" if translate_to_english else "transcribe",
                beam_size=1,
                vad_filter=True,
                condition_on_previous_text=False,
                initial_prompt=initial_prompt or None,
            )
            segments: list[TranscriptSegmentData] = []
            for seg in segments_iter:
                text = (seg.text or "").strip()
                if text:
                    segments.append(TranscriptSegmentData(start=float(seg.start), end=float(seg.end), text=text))
            detected = getattr(info, "language", None) or language
            duration = float(getattr(info, "duration", 0.0) or 0.0)
            return TranscriptionResult(
                segments=segments,
                language=detected,
                duration=round(duration, 3),
                provider=self.name,
            )
        except TranscriptionError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise TranscriptionError(f"Whisper transcription failed: {exc}") from exc
