"""VoxAI FastAPI application entry point."""
from __future__ import annotations

import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import action_items, auth, chat, library, recordings, segments, ws
from app.core.config import settings
from app.core.http import close_http_client
from app.core.rate_limit import RateLimitMiddleware
from app.db.database import init_db
from app.services.audio import AudioError
from app.services.diarization.base import DiarizationError
from app.services.embeddings.base import EmbeddingError
from app.services.llm.base import LLMError
from app.services.pipeline import should_parallelize_diarization
from app.services.registry import get_diarizer, get_embedder, get_llm
from app.services.transcription.base import TranscriptionError
from app.storage.base import StorageError

class _PrivateRequestLog(logging.Filter):
    """Keep URL query data out of Uvicorn HTTP and WebSocket request logs."""

    def filter(self, record: logging.LogRecord) -> bool:
        # Keep the argument tuple intact for Uvicorn's AccessFormatter.
        if isinstance(record.args, tuple):
            record.args = tuple(
                arg.partition("?")[0] if isinstance(arg, str) and arg.startswith("/") else arg
                for arg in record.args
            )
        return True


for name in ("uvicorn.access", "uvicorn.error"):
    logging.getLogger(name).addFilter(_PrivateRequestLog())


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("voxai")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    try:
        from app.services.worker import recover_pending_recordings

        recovered = recover_pending_recordings()
        if recovered:
            logger.info("Requeued %d recording(s) left pending by a previous run", recovered)
    except Exception:  # noqa: BLE001 - startup must continue even if recovery fails
        logger.exception("Could not recover pending recordings")
    if not settings.llm_is_configured:
        logger.info("No language model configured. Using local transcript highlights.")
    if settings.environment != "test" and settings.whisper_provider.lower() == "faster_whisper":
        def _warm() -> None:
            try:
                from app.services.registry import warmup_models

                warmup_models()
                logger.info("Whisper models pre-warmed and ready")
            except Exception as exc:  # noqa: BLE001
                logger.warning("Whisper model pre-warming skipped: %s", exc)

        threading.Thread(target=_warm, daemon=True, name="voxai-warmup").start()
    yield
    close_http_client()


def create_app() -> FastAPI:
    app = FastAPI(
        title="VoxAI API",
        description="Voice intelligence platform: transcription, diarization, summaries, action items and RAG chat.",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Content-Disposition"],
    )
    app.add_middleware(RateLimitMiddleware)

    prefix = settings.api_prefix
    app.include_router(auth.router, prefix=prefix)
    app.include_router(recordings.router, prefix=prefix)
    app.include_router(segments.router, prefix=prefix)
    app.include_router(action_items.router, prefix=prefix)
    app.include_router(chat.router, prefix=prefix)
    app.include_router(library.router, prefix=prefix)
    app.include_router(ws.router, prefix=prefix)

    @app.get(f"{prefix}/health")
    def health() -> dict:
        llm = get_llm()
        diarizer = get_diarizer()
        embedder = get_embedder()
        diarization_active = diarizer.name != "single"
        return {
            "status": "ok",
            "app": settings.app_name,
            "environment": settings.environment,
            "ai": {
                "llm_configured": llm is not None,
                "summary_mode": "provider" if llm and settings.summary_mode == "auto" else "extractive",
                "llm_provider": llm.name if llm is not None else "none",
                "llm_proofread_enabled": bool(settings.enable_llm_proofread and llm is not None),
                "transcription_provider": settings.whisper_provider,
                "diarization_provider": settings.diarization_provider if diarization_active else "none",
                "diarization_active": diarization_active,
                "embedding_provider": embedder.name if embedder is not None else "keyword",
                "low_memory_mode": not should_parallelize_diarization(),
                "storage_backend": settings.storage_backend,
            },
        }

    @app.exception_handler(AudioError)
    async def _audio_error(request: Request, exc: AudioError) -> JSONResponse:
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    for exc_type in (TranscriptionError, DiarizationError, LLMError, EmbeddingError, StorageError):
        @app.exception_handler(exc_type)
        async def _service_error(request: Request, exc: Exception, _type=exc_type) -> JSONResponse:  # noqa: ANN001
            logger.warning("%s: %s", _type.__name__, exc)
            return JSONResponse(status_code=503, content={"detail": str(exc)})

    return app


app = create_app()
