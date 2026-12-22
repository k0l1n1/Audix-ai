"""Transcript segment editing and speaker management."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import get_owned_recording, get_owned_segment
from app.core.security import get_current_user
from app.db.database import get_db
from app.db.models import Recording, Speaker, TranscriptSegment, User
from app.schemas import (
    MessageResponse,
    SpeakerCreate,
    SpeakerOut,
    SpeakerUpdate,
    TranscriptSegmentOut,
    TranscriptSegmentUpdate,
)

router = APIRouter(tags=["transcript"])


def _get_owned_speaker(speaker_id: str, db: Session, user: User) -> Speaker:
    speaker = db.get(Speaker, speaker_id)
    if speaker is None:
        raise HTTPException(status_code=404, detail="Speaker not found")
    recording = db.get(Recording, speaker.recording_id)
    if recording is None or recording.user_id != user.id:
        raise HTTPException(status_code=404, detail="Speaker not found")
    return speaker


# --------------------------------------------------------------------------- #
# Segments
# --------------------------------------------------------------------------- #
@router.patch("/segments/{segment_id}", response_model=TranscriptSegmentOut)
def update_segment(
    payload: TranscriptSegmentUpdate,
    segment: TranscriptSegment = Depends(get_owned_segment),
    db: Session = Depends(get_db),
) -> TranscriptSegmentOut:
    fields = payload.model_dump(exclude_unset=True)
    if "speaker_id" in fields and fields["speaker_id"]:
        speaker = db.get(Speaker, fields["speaker_id"])
        if speaker is None or speaker.recording_id != segment.recording_id:
            raise HTTPException(status_code=404, detail="Speaker not found in this recording")
    new_start = fields.get("start_time", segment.start_time)
    new_end = fields.get("end_time", segment.end_time)
    if new_end < new_start:
        raise HTTPException(status_code=422, detail="end_time must be greater than or equal to start_time.")
    for key, value in fields.items():
        if key in {"original_text", "translated_text"} and isinstance(value, str):
            value = value.strip()
        setattr(segment, key, value)
    db.commit()
    db.refresh(segment)
    return TranscriptSegmentOut.model_validate(segment)


@router.delete("/segments/{segment_id}", response_model=MessageResponse)
def delete_segment(
    segment: TranscriptSegment = Depends(get_owned_segment),
    db: Session = Depends(get_db),
) -> MessageResponse:
    db.delete(segment)
    db.commit()
    return MessageResponse(message="Transcript segment deleted.")


# --------------------------------------------------------------------------- #
# Speakers
# --------------------------------------------------------------------------- #
@router.post("/recordings/{recording_id}/speakers", response_model=SpeakerOut, status_code=201)
def create_speaker(
    payload: SpeakerCreate,
    recording: Recording = Depends(get_owned_recording),
    db: Session = Depends(get_db),
) -> SpeakerOut:
    exists = db.scalars(
        select(Speaker).where(
            Speaker.recording_id == recording.id, Speaker.speaker_label == payload.speaker_label.strip()
        )
    ).first()
    if exists is not None:
        raise HTTPException(status_code=409, detail="A speaker with this label already exists.")
    speaker = Speaker(
        recording_id=recording.id,
        speaker_label=payload.speaker_label.strip(),
        display_name=(payload.display_name or "").strip() or None,
    )
    db.add(speaker)
    db.commit()
    db.refresh(speaker)
    return SpeakerOut.model_validate(speaker)


@router.patch("/speakers/{speaker_id}", response_model=SpeakerOut)
def update_speaker(
    payload: SpeakerUpdate,
    speaker_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SpeakerOut:
    speaker = _get_owned_speaker(speaker_id, db, user)
    fields = payload.model_dump(exclude_unset=True)
    if "display_name" in fields:
        speaker.display_name = (fields["display_name"] or "").strip() or None
    db.commit()
    db.refresh(speaker)
    return SpeakerOut.model_validate(speaker)


@router.delete("/speakers/{speaker_id}", response_model=MessageResponse)
def delete_speaker(
    speaker_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    speaker = _get_owned_speaker(speaker_id, db, user)
    db.execute(
        update(TranscriptSegment)
        .where(TranscriptSegment.speaker_id == speaker.id)
        .values(speaker_id=None)
    )
    db.delete(speaker)
    db.commit()
    return MessageResponse(message="Speaker deleted. Their segments are now unassigned.")
