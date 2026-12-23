"""Shared API dependencies and helpers."""
from __future__ import annotations

from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, defer, selectinload

from app.core.security import get_current_user
from app.db.database import get_db
from app.db.models import Recording, TranscriptSegment, User


def get_owned_recording(
    recording_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Recording:
    recording = db.get(Recording, recording_id)
    if recording is None or recording.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recording not found")
    return recording


def get_owned_recording_detail(
    recording_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Recording:
    """Load a recording with relations eagerly, deferring large segment embedding vectors."""
    stmt = (
        select(Recording)
        .where(Recording.id == recording_id, Recording.user_id == user.id)
        .options(
            selectinload(Recording.speakers),
            selectinload(Recording.segments).defer(TranscriptSegment.embedding),
            selectinload(Recording.summary),
            selectinload(Recording.action_items),
        )
    )
    recording = db.scalars(stmt).first()
    if recording is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recording not found")
    return recording


def get_owned_segment(
    segment_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TranscriptSegment:
    segment = db.get(TranscriptSegment, segment_id)
    if segment is None:
        raise HTTPException(status_code=404, detail="Transcript segment not found")
    recording = db.get(Recording, segment.recording_id)
    if recording is None or recording.user_id != user.id:
        raise HTTPException(status_code=404, detail="Transcript segment not found")
    return segment
