"""Live transcription WebSocket endpoint with decoupled reader/inference queue."""
from __future__ import annotations

import asyncio
import json
import logging

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.core.config import settings
from app.core.rate_limit import limiter
from app.core.security import get_user_from_token
from app.db.database import SessionLocal
from app.services.live import LiveTranscriber, has_voice_activity
from app.services.registry import get_live_transcription_provider
from app.services.transcription.faster_whisper_provider import FasterWhisperProvider, resolve_language
from app.services.transcription.base import TranscriptionError, build_transcription_prompt

logger = logging.getLogger(__name__)
router = APIRouter(tags=["live"])


async def _process_and_send(
    websocket: WebSocket,
    live: LiveTranscriber,
    chunk: tuple[bytes, float, float],
    final: bool,
) -> None:
    pcm, start, end = chunk
    try:
        if await asyncio.to_thread(has_voice_activity, pcm, sample_rate=live.sample_rate):
            segments = await asyncio.to_thread(live.transcribe_chunk, pcm, start, end, final=final)
        else:
            segments = live.drain_pending()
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
    - Connect with ?token=<jwt>&language=<code|auto>&sample_rate=16000&window_seconds=4&initial_prompt=...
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
    raw_prompt = (websocket.query_params.get("initial_prompt") or "").strip()[:500] or None
    raw_title = (websocket.query_params.get("title") or "").strip()[:300] or None
    effective_prompt = build_transcription_prompt(explicit_prompt=raw_prompt, title=raw_title)
    try:
        sample_rate = int(websocket.query_params.get("sample_rate") or 16000)
    except ValueError:
        sample_rate = 16000
    sample_rate = max(8000, min(sample_rate, 48000))
    try:
        window_seconds = float(websocket.query_params.get("window_seconds") or settings.whisper_live_window_seconds)
    except ValueError:
        window_seconds = settings.whisper_live_window_seconds
    window_seconds = max(2.0, min(window_seconds, 12.0))

    try:
        transcriber = get_live_transcription_provider()
        if isinstance(transcriber, FasterWhisperProvider):
            resolve_language(transcriber.model_name, language, transcriber.default_language)
    except TranscriptionError as exc:
        await websocket.send_json({"type": "error", "message": str(exc), "recoverable": False})
        await websocket.close(code=4400)
        return
    except Exception as exc:  # noqa: BLE001
        await websocket.send_json({"type": "error", "message": f"Transcription is not available: {exc}"})
        await websocket.close(code=1011)
        return

    live = LiveTranscriber(
        transcriber,
        language=language,
        sample_rate=sample_rate,
        window_seconds=window_seconds,
        overlap_seconds=round(min(1.2, window_seconds * 0.3), 2),
        initial_prompt=effective_prompt,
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

    queue: asyncio.Queue[tuple[str, tuple[bytes, float, float] | None]] = asyncio.Queue(maxsize=8)
    finalize_done = asyncio.Event()

    async def _worker() -> None:
        while True:
            kind, chunk = await queue.get()
            try:
                if kind == "chunk" and chunk is not None:
                    await _process_and_send(websocket, live, chunk, final=False)
                elif kind == "flush":
                    try:
                        if chunk is not None:
                            await _process_and_send(websocket, live, chunk, final=True)
                        await websocket.send_json(
                            {
                                "type": "done",
                                "language": live.detected_language,
                                "seconds": round(live.total_seconds_received, 2),
                            }
                        )
                    finally:
                        finalize_done.set()
                elif kind == "stop":
                    break
            except WebSocketDisconnect:
                finalize_done.set()
                break
            except Exception as exc:  # noqa: BLE001
                logger.exception("Live worker error")
                finalize_done.set()
                try:
                    await websocket.send_json({"type": "error", "message": f"Live worker error: {exc}"})
                except Exception:  # noqa: BLE001
                    pass
                break
            finally:
                queue.task_done()

    worker_task = asyncio.create_task(_worker())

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
                        await queue.put(("chunk", chunk))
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
                finalize_done.clear()
                flush = live.pop_flush_chunk()
                await queue.put(("flush", flush))
                await finalize_done.wait()
    except WebSocketDisconnect:
        logger.info("Live session closed by client")
    except Exception as exc:  # noqa: BLE001
        logger.exception("Live WebSocket error")
        try:
            await websocket.send_json({"type": "error", "message": f"Live session error: {exc}"})
            await websocket.close(code=1011)
        except Exception:  # noqa: BLE001
            pass
    finally:
        if not worker_task.done():
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass
