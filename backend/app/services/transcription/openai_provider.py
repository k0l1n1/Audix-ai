"""Whisper API transcription (OpenAI or any Whisper-compatible endpoint)."""
from __future__ import annotations

from pathlib import Path

import httpx

from app.core.http import get_http_client

from app.services.transcription.base import (
    TranscriptSegmentData,
    TranscriptionError,
    TranscriptionProvider,
    TranscriptionResult,
)


class OpenAIWhisperProvider(TranscriptionProvider):
    name = "openai_whisper"

    def __init__(self, api_key: str, base_url: str, model: str = "whisper-1") -> None:
        if not api_key:
            raise TranscriptionError("OPENAI_API_KEY is required when WHISPER_PROVIDER=openai")
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model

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
        path = Path(audio_path)
        endpoint = "/audio/translations" if translate_to_english else "/audio/transcriptions"
        data: dict[str, str] = {
            "model": self.model,
            "response_format": "verbose_json",
            "timestamp_granularities[]": "segment",
        }
        if language and not translate_to_english:
            data["language"] = language
        if initial_prompt:
            data["prompt"] = initial_prompt
        try:
            with path.open("rb") as handle:
                response = get_http_client().post(
                    f"{self.base_url}{endpoint}",
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    data=data,
                    files={"file": (path.name, handle, "application/octet-stream")},
                    timeout=300,
                )
        except httpx.HTTPError as exc:
            raise TranscriptionError(f"Whisper API request failed: {exc}") from exc
        if response.status_code >= 300:
            raise TranscriptionError(f"Whisper API error {response.status_code}: {response.text[:300]}")
        payload = response.json()
        raw_segments = payload.get("segments") or []
        segments = [
            TranscriptSegmentData(
                start=float(item.get("start", 0.0)),
                end=float(item.get("end", 0.0)),
                text=str(item.get("text", "")).strip(),
            )
            for item in raw_segments
            if str(item.get("text", "")).strip()
        ]
        if not segments and payload.get("text"):
            duration = float(payload.get("duration", 0.0) or 0.0)
            segments = [TranscriptSegmentData(start=0.0, end=duration, text=str(payload["text"]).strip())]
        return TranscriptionResult(
            segments=segments,
            language=payload.get("language") or language,
            duration=round(float(payload.get("duration", 0.0) or 0.0), 3),
            provider=self.name,
        )
