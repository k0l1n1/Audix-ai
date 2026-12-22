"""Live transcription WebSocket endpoint."""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.rate_limit import limiter
from app.core.security import get_user_from_token
from app.db.database import SessionLocal
from app.services.live import LiveTranscriber, has_speech
from app.services.registry import get_live_transcription_provider
from app.services.transcription.base import TranscriptionError
from app.core.config import settings

logger = logging.getLogger(__name__)
router = APIRouter(tags=["live"])


async def _process_and_send(websocket: WebSocket, live: LiveTranscriber, chunk: tuple[bytes, float, float], final: bool) -> None:
    pcm, start, end = chunk
    if not has_speech(pcm):
        return
    try:
        segments = await asyncio.to_thread(live.transcribe_chunk, pcm, start, end, final=final)
    except TranscriptionError as exc:
        await websocket.send_json({"type": "error", "message": str(exc)[:400], "recoverable": True})
        return
    if live.detected_language:
        await websocket.send_json({"type": "language", "language": live.detected_language})
    for seg in segments:
        await websocket.send_json(
            {
                "type": "segment",
                "start": seg.start,
                "end": seg.end,
                "text": seg.text,
                "language": live.detected_language,
                "final": final,
            }
        )


@router.websocket("/ws/transcribe")
async def ws_transcribe(websocket: WebSocket) -> None:
    """Protocol:
    - Connect with ?token=<jwt>&language=<code|auto>&sample_rate=16000&window_seconds=4
    - Send binary frames of raw PCM16 mono little-endian audio at sample_rate.
    - Send text frames: {"type":"finalize"} to flush the tail, {"type":"ping"}.
    - Receive JSON events: ready, segment, language, error, done, pong.
    """
    await websocket.accept()
    token = websocket.query_params.get("token") or ""
    db = SessionLocal()
    try:
        user = get_user_from_token(db, token)
    finally:
        db.close()
    if user is None:
        await websocket.send_json({"type": "error", "message": "Unauthorized. Sign in again."})
        await websocket.close(code=4401)
        return
    if not limiter.allow(f"ws:{user.id}"):
        await websocket.send_json({"type": "error", "message": "Rate limit reached. Try again in a minute."})
        await websocket.close(code=4429)
        return

    raw_language = (websocket.query_params.get("language") or "auto").strip().lower()
    language = None if raw_language in {"", "auto"} else raw_language
    try:
        sample_rate = int(websocket.query_params.get("sample_rate") or 16000)
    except ValueError:
        sample_rate = 16000
    sample_rate = max(8000, min(sample_rate, 48000))
    try:
        window_seconds = float(websocket.query_params.get("window_seconds") or 4.0)
    except ValueError:
        window_seconds = 4.0
    window_seconds = max(2.0, min(window_seconds, 12.0))

    try:
        transcriber = get_live_transcription_provider()
    except Exception as exc:  # noqa: BLE001
        await websocket.send_json({"type": "error", "message": f"Transcription is not available: {exc}"})
        await websocket.close(code=1011)
        return

    live = LiveTranscriber(
        transcriber,
        language=language,
        sample_rate=sample_rate,
        window_seconds=window_seconds,
        beam_size=settings.whisper_live_beam_size,
    )
    await websocket.send_json(
        {
            "type": "ready",
            "sample_rate": sample_rate,
            "window_seconds": live.window_seconds,
            "overlap_seconds": live.overlap_seconds,
            "language": language,
            "provider": getattr(transcriber, "name", "unknown"),
            "model": (
                getattr(transcriber, "model_name", None)
                or getattr(transcriber, "model", None)
                or settings.transcription_model
            ),
        }
    )

    try:
        while True:
            message = await websocket.receive()
            if message.get("type") == "websocket.disconnect":
                break
            data = message.get("bytes")
            if data is not None:
                live.feed(data)
                while live.has_chunk():
                    chunk = live.pop_chunk()
                    if chunk is not None:
                        await _process_and_send(websocket, live, chunk, final=False)
                continue
            text = message.get("text")
            if not text:
                continue
            try:
                command = json.loads(text)
            except json.JSONDecodeError:
                command = {"type": text.strip().lower()}
            kind = command.get("type")
            if kind == "ping":
                await websocket.send_json({"type": "pong"})
            elif kind == "finalize":
                flush = live.pop_flush_chunk()
                if flush is not None:
                    await _process_and_send(websocket, live, flush, final=True)
                await websocket.send_json(
                    {"type": "done", "language": live.detected_language, "seconds": round(live.total_seconds_received, 2)}
                )
    except WebSocketDisconnect:
        logger.info("Live session closed by client")
    except Exception as exc:  # noqa: BLE001
        logger.exception("Live WebSocket error")
        try:
            await websocket.send_json({"type": "error", "message": f"Live session error: {exc}"})
            await websocket.close(code=1011)
        except Exception:  # noqa: BLE001
            pass
