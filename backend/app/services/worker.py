"""Background worker for long-running audio processing."""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor

from app.core.config import settings
from app.services.pipeline import run_pipeline

logger = logging.getLogger(__name__)

_executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="voxai-pipeline")


def _safe_run(recording_id: str) -> None:
    try:
        run_pipeline(recording_id)
    except Exception:  # noqa: BLE001  (run_pipeline already stores errors; this is a last resort)
        logger.exception("Unhandled worker error for recording %s", recording_id)


def enqueue_pipeline(recording_id: str) -> None:
    """Queue a recording for asynchronous processing (synchronous in test mode)."""
    if settings.sync_processing:
        _safe_run(recording_id)
        return
    _executor.submit(_safe_run, recording_id)


def recover_pending_recordings() -> int:
    """Requeue recordings left queued/processing by a previous server run (crash or restart)."""
    from sqlalchemy import select

    from app.db.database import SessionLocal
    from app.db.models import Recording

    pending_ids: list[str] = []
    with SessionLocal() as db:
        rows = list(db.scalars(select(Recording).where(Recording.status.in_(("queued", "processing")))))
        for rec in rows:
            if not rec.audio_url:
                continue
            rec.status = "queued"
            rec.progress = 0
            rec.error = None
            pending_ids.append(rec.id)
        db.commit()
    for recording_id in pending_ids:
        enqueue_pipeline(recording_id)
    return len(pending_ids)


def shutdown_worker() -> None:
    _executor.shutdown(wait=False, cancel_futures=False)
