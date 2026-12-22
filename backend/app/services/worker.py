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


def shutdown_worker() -> None:
    _executor.shutdown(wait=False, cancel_futures=False)
