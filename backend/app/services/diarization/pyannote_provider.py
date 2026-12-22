"""Speaker diarization with pyannote.audio (optional dependency)."""
from __future__ import annotations

import threading

from app.services.diarization.base import (
    DiarizationError,
    DiarizationTurn,
    SpeakerDiarizationProvider,
)


class PyannoteDiarizer(SpeakerDiarizationProvider):
    name = "pyannote"

    def __init__(self, model_name: str, token: str | None, max_speakers: int = 10) -> None:
        self.model_name = model_name
        self.token = token
        self.max_speakers = max_speakers
        self._pipeline = None
        self._lock = threading.Lock()

    def _load(self):
        with self._lock:
            if self._pipeline is None:
                try:
                    from pyannote.audio import Pipeline  # type: ignore
                except ImportError as exc:
                    raise DiarizationError(
                        "pyannote.audio is not installed. Install requirements-ai.txt, or set "
                        "DIARIZATION_PROVIDER=none to use the single-speaker fallback."
                    ) from exc
                if not self.token:
                    raise DiarizationError(
                        "HUGGINGFACE_TOKEN is required for pyannote diarization. Accept the model "
                        "terms on Hugging Face, or set DIARIZATION_PROVIDER=none."
                    )
                try:
                    self._pipeline = Pipeline.from_pretrained(self.model_name, token=self.token)
                except TypeError:  # older pyannote versions
                    self._pipeline = Pipeline.from_pretrained(self.model_name, use_auth_token=self.token)
                try:  # move to GPU when available
                    import torch  # type: ignore

                    if torch.cuda.is_available():
                        self._pipeline.to(torch.device("cuda"))
                except Exception:  # noqa: BLE001
                    pass
            return self._pipeline

    def diarize(self, audio_path: str, *, num_speakers: int | None = None) -> list[DiarizationTurn]:
        pipeline = self._load()
        try:
            kwargs: dict[str, int] = {}
            if num_speakers:
                kwargs["num_speakers"] = num_speakers
            elif self.max_speakers:
                kwargs["max_speakers"] = self.max_speakers
            output = pipeline(audio_path, **kwargs)
        except Exception as exc:  # noqa: BLE001
            raise DiarizationError(f"Speaker diarization failed: {exc}") from exc

        annotation = getattr(output, "speaker_diarization", output)  # pyannote 4.x compat
        turns: list[DiarizationTurn] = []
        label_map: dict[str, str] = {}
        try:
            for turn, _, raw_label in annotation.itertracks(yield_label=True):
                if raw_label not in label_map:
                    label_map[raw_label] = f"Speaker {len(label_map) + 1}"
                turns.append(
                    DiarizationTurn(start=float(turn.start), end=float(turn.end), speaker=label_map[raw_label])
                )
        except Exception as exc:  # noqa: BLE001
            raise DiarizationError(f"Could not read diarization output: {exc}") from exc
        turns.sort(key=lambda t: t.start)
        return turns
