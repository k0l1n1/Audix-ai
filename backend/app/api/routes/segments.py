"""Transcript segment editing, splitting, and speaker management."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import get_owned_recording, get_owned_segment
from app.core.security import get_current_user
from app.db.database import get_db
from app.db.models import Recording, Speaker, TranscriptSegment, User
from app.schemas import (
    MessageResponse,
    SegmentSplitRequest,
    SpeakerCreate,
    SpeakerMergeRequest,
    SpeakerOut,
    SpeakerUpdate,
    TranscriptSegmentOut,
    TranscriptSegmentUpdate,
)
from app.services.pipeline import compute_word_count
from app.services.registry import get_embedder

router = APIRouter(tags=["transcript"])


def _get_owned_speaker(speaker_id: str, db: Session, user: User) -> Speaker:
    speaker = db.get(Speaker, speaker_id)
    if speaker is None:
        raise HTTPException(status_code=404, detail="Speaker not found")
    recording = db.get(Recording, speaker.recording_id)
    if recording is None or recording.user_id != user.id:
        raise HTTPException(status_code=404, detail="Speaker not found")
    return speaker


def _refresh_segment_embedding(segment: TranscriptSegment) -> None:
    embedder = get_embedder()
    if embedder is None or not segment.original_text.strip():
        return
    try:
        segment.embedding = embedder.embed([segment.original_text])[0]
    except Exception:  # noqa: BLE001
        pass


def _sync_word_count(db: Session, recording_id: str) -> None:
    rec = db.get(Recording, recording_id)
    if rec is None:
        return
    segments = list(db.scalars(select(TranscriptSegment).where(TranscriptSegment.recording_id == recording_id)))
    rec.word_count = compute_word_count(segments)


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
    text_changed = (
        "original_text" in fields
        and isinstance(fields["original_text"], str)
        and fields["original_text"].strip() != segment.original_text
    )
    if text_changed:
        if fields.get("translated_text") == segment.translated_text:
            fields.pop("translated_text", None)
        segment.raw_text = segment.raw_text or segment.original_text
        segment.correction_source = "user"
        segment.translated_text = None
        segment.embedding = None
    for key, value in fields.items():
        if key in {"original_text", "translated_text"} and isinstance(value, str):
            value = value.strip()
        setattr(segment, key, value)
    if text_changed:
        _refresh_segment_embedding(segment)
        _sync_word_count(db, segment.recording_id)
    db.commit()
    db.refresh(segment)
    return TranscriptSegmentOut.model_validate(segment)


@router.post("/segments/{segment_id}/split", response_model=list[TranscriptSegmentOut])
def split_segment(
    payload: SegmentSplitRequest,
    segment: TranscriptSegment = Depends(get_owned_segment),
    db: Session = Depends(get_db),
) -> list[TranscriptSegmentOut]:
    """Split a segment into two timed segments at character offset `split_at`."""
    text = segment.original_text or ""
    if payload.split_at >= len(text):
        raise HTTPException(status_code=422, detail="Split position is outside the segment text.")
    left = text[: payload.split_at].strip()
    right = text[payload.split_at :].strip()
    if not left or not right:
        raise HTTPException(status_code=422, detail="Both halves must contain text after splitting.")

    total_len = max(1, len(text))
    ratio = len(left) / total_len
    duration = max(0.0, segment.end_time - segment.start_time)
    split_time = round(segment.start_time + duration * ratio, 3)
    original_end = segment.end_time
    original_idx = segment.segment_index

    # Shift following segment indexes so ordering remains deterministic.
    db.execute(
        update(TranscriptSegment)
        .where(
            TranscriptSegment.recording_id == segment.recording_id,
            TranscriptSegment.segment_index > original_idx,
        )
        .values(segment_index=TranscriptSegment.segment_index + 1)
    )

    # Keep the complete pre-split source on the first half if edits changed offsets.
    raw = segment.raw_text or text
    segment.raw_text = left if raw == text else raw
    segment.correction_source = "user"
    segment.translated_text = None
    segment.confidence = None
    segment.original_text = left
    segment.end_time = split_time
    _refresh_segment_embedding(segment)

    second = TranscriptSegment(
        recording_id=segment.recording_id,
        speaker_id=segment.speaker_id,
        segment_index=original_idx + 1,
        start_time=split_time,
        end_time=max(split_time, original_end),
        original_text=right,
        raw_text=right if raw == text else None,
        correction_source="user",
        translated_text=None,
        language=segment.language,
    )
    _refresh_segment_embedding(second)
    db.add(second)
    db.flush()
    _sync_word_count(db, segment.recording_id)
    db.commit()
    db.refresh(segment)
    db.refresh(second)
    return [TranscriptSegmentOut.model_validate(segment), TranscriptSegmentOut.model_validate(second)]


@router.delete("/segments/{segment_id}", response_model=MessageResponse)
def delete_segment(
    segment: TranscriptSegment = Depends(get_owned_segment),
    db: Session = Depends(get_db),
) -> MessageResponse:
    recording_id = segment.recording_id
    db.delete(segment)
    db.flush()
    _sync_word_count(db, recording_id)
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


@router.post("/recordings/{recording_id}/speakers/merge", response_model=SpeakerOut)
def merge_speakers(
    payload: SpeakerMergeRequest,
    recording: Recording = Depends(get_owned_recording),
    db: Session = Depends(get_db),
) -> SpeakerOut:
    """Reassign all segments from source_speaker_id to target_speaker_id and remove the duplicate speaker."""
    if payload.source_speaker_id == payload.target_speaker_id:
        raise HTTPException(status_code=422, detail="Choose two different speakers to merge.")
    source = db.get(Speaker, payload.source_speaker_id)
    target = db.get(Speaker, payload.target_speaker_id)
    if (
        source is None
        or target is None
        or source.recording_id != recording.id
        or target.recording_id != recording.id
    ):
        raise HTTPException(status_code=404, detail="Speaker not found in this recording")
    db.execute(
        update(TranscriptSegment)
        .where(
            TranscriptSegment.recording_id == recording.id,
            TranscriptSegment.speaker_id == source.id,
        )
        .values(speaker_id=target.id)
    )
    db.delete(source)
    db.commit()
    db.refresh(target)
    return SpeakerOut.model_validate(target)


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
