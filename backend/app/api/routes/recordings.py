"""Recording CRUD, audio streaming, processing triggers, exports and translation."""
from __future__ import annotations

import logging
import re
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_owned_recording
from app.core.config import settings
from app.core.security import get_current_user
from app.db.database import get_db
from app.db.models import (
    ActionItem,
    Folder,
    MeetingSummary,
    Recording,
    Speaker,
    TranscriptSegment,
    User,
)
from app.schemas import (
    ActionItemOut,
    ExportFormat,
    MeetingSummaryOut,
    MessageResponse,
    RecordingDetail,
    RecordingListItem,
    RecordingOut,
    RecordingUpdate,
    SpeakerCreate,
    SpeakerOut,
    SpeakerUpdate,
    TranscriptCreate,
    TranscriptSegmentOut,
    TranscriptSegmentUpdate,
    TranslateRequest,
)
from app.services.audio import AudioError, validate_upload
from app.services.exports import build_export
from app.services.llm.base import LLMError
from app.services.pipeline import PipelineError, translate_recording
from app.services.registry import get_llm
from app.services.worker import enqueue_pipeline
from app.storage.base import StorageError, get_storage

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/recordings", tags=["recordings"])

EXT_BY_MIME = {
    "audio/webm": "webm",
    "video/webm": "webm",
    "audio/ogg": "ogg",
    "audio/mpeg": "mp3",
    "audio/mp4": "m4a",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/flac": "flac",
}
LANGUAGE_CODE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})?$")


def _clean_language_code(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    if not cleaned or cleaned == "auto":
        return None
    if not LANGUAGE_CODE_RE.match(cleaned):
        raise HTTPException(status_code=422, detail="Language must be a code such as 'en', 'ml', 'hi' or 'ta', or 'auto'.")
    return cleaned


def _speaker_names(recording: Recording) -> dict[str, str]:
    return {s.id: (s.display_name or s.speaker_label) for s in recording.speakers}


def _word_count(segments: list[TranscriptSegment]) -> int:
    return sum(len((s.original_text or "").split()) for s in segments)


def _to_detail(recording: Recording) -> RecordingDetail:
    segments = sorted(recording.segments, key=lambda s: (s.start_time, s.segment_index))
    detail = RecordingDetail.model_validate(recording)
    detail.speakers = [SpeakerOut.model_validate(s) for s in recording.speakers]
    detail.segments = [TranscriptSegmentOut.model_validate(s) for s in segments]
    detail.summary = MeetingSummaryOut.model_validate(recording.summary) if recording.summary else None
    detail.action_items = [ActionItemOut.model_validate(a) for a in recording.action_items]
    detail.word_count = _word_count(segments)
    return detail


def _list_items(db: Session, recordings: list[Recording]) -> list[RecordingListItem]:
    if not recordings:
        return []
    ids = [r.id for r in recordings]
    word_counts: dict[str, int] = {rid: 0 for rid in ids}
    for rid, text in db.execute(
        select(TranscriptSegment.recording_id, TranscriptSegment.original_text).where(
            TranscriptSegment.recording_id.in_(ids)
        )
    ):
        word_counts[rid] = word_counts.get(rid, 0) + len((text or "").split())
    speaker_counts = dict(
        db.execute(
            select(Speaker.recording_id, func.count(Speaker.id))
            .where(Speaker.recording_id.in_(ids))
            .group_by(Speaker.recording_id)
        ).all()
    )
    pending_counts = dict(
        db.execute(
            select(ActionItem.recording_id, func.count(ActionItem.id))
            .where(ActionItem.recording_id.in_(ids), ActionItem.status != "completed")
            .group_by(ActionItem.recording_id)
        ).all()
    )
    summaries = dict(
        db.execute(
            select(MeetingSummary.recording_id, MeetingSummary.short_summary).where(
                MeetingSummary.recording_id.in_(ids)
            )
        ).all()
    )
    items: list[RecordingListItem] = []
    for rec in recordings:
        item = RecordingListItem.model_validate(rec)
        item.word_count = word_counts.get(rec.id, 0)
        item.speaker_count = int(speaker_counts.get(rec.id, 0))
        item.pending_action_items = int(pending_counts.get(rec.id, 0))
        item.short_summary = summaries.get(rec.id)
        items.append(item)
    return items


# --------------------------------------------------------------------------- #
# List + upload
# --------------------------------------------------------------------------- #
@router.get("", response_model=list[RecordingListItem])
def list_recordings(
    q: str | None = Query(default=None, max_length=200),
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    min_duration: float | None = Query(default=None, ge=0),
    max_duration: float | None = Query(default=None, ge=0),
    folder_id: str | None = None,
    tag: str | None = Query(default=None, max_length=40),
    status_filter: str | None = Query(default=None, alias="status"),
    sort: str = Query(default="newest", pattern="^(newest|oldest|longest|shortest|title)$"),
    limit: int = Query(default=100, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RecordingListItem]:
    stmt = select(Recording).where(Recording.user_id == user.id)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        matching_ids = select(TranscriptSegment.recording_id).where(
            or_(
                TranscriptSegment.original_text.ilike(pattern),
                TranscriptSegment.translated_text.ilike(pattern),
            )
        )
        summary_ids = select(MeetingSummary.recording_id).where(MeetingSummary.short_summary.ilike(pattern))
        stmt = stmt.where(
            or_(Recording.title.ilike(pattern), Recording.id.in_(matching_ids), Recording.id.in_(summary_ids))
        )
    if date_from is not None:
        stmt = stmt.where(Recording.created_at >= date_from)
    if date_to is not None:
        stmt = stmt.where(Recording.created_at <= date_to)
    if min_duration is not None:
        stmt = stmt.where(Recording.duration >= min_duration)
    if max_duration is not None:
        stmt = stmt.where(Recording.duration <= max_duration)
    if folder_id:
        stmt = stmt.where(Recording.folder_id == folder_id)
    if status_filter:
        stmt = stmt.where(Recording.status == status_filter)
    order = {
        "newest": Recording.created_at.desc(),
        "oldest": Recording.created_at.asc(),
        "longest": Recording.duration.desc(),
        "shortest": Recording.duration.asc(),
        "title": Recording.title.asc(),
    }[sort]
    stmt = stmt.order_by(order)
    if tag:
        # Tags are a JSON list, so filter before applying limit/offset for correct pages.
        wanted = tag.strip().lower()
        matches = [
            rec for rec in db.scalars(stmt) if any(t.lower() == wanted for t in (rec.tags or []))
        ]
        recordings = matches[offset : offset + limit]
    else:
        recordings = list(db.scalars(stmt.offset(offset).limit(limit)))
    return _list_items(db, recordings)


@router.post("", response_model=RecordingOut, status_code=status.HTTP_201_CREATED)
async def upload_recording(
    file: UploadFile = File(...),
    title: str | None = Form(default=None, max_length=300),
    language: str | None = Form(default=None),
    target_language: str | None = Form(default=None),
    folder_id: str | None = Form(default=None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecordingOut:
    if not file.filename:
        raise HTTPException(status_code=422, detail="A file name is required.")
    data = await file.read(settings.max_upload_bytes + 1)
    try:
        validate_upload(file.filename, file.content_type, len(data))
    except AudioError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    lang_code = _clean_language_code(language)
    target = (target_language or "").strip() or None
    if folder_id:
        folder = db.get(Folder, folder_id)
        if folder is None or folder.user_id != user.id:
            raise HTTPException(status_code=404, detail="Folder not found")

    ext = Path(file.filename).suffix.lower().lstrip(".")
    if not ext:
        ext = EXT_BY_MIME.get((file.content_type or "").lower(), "webm")
    recording_id = str(uuid4())
    key = f"{user.id}/{recording_id}/original.{ext}"
    storage = get_storage()
    try:
        storage.save(key, data, file.content_type or "application/octet-stream")
    except StorageError as exc:
        raise HTTPException(status_code=502, detail=f"Could not store audio: {exc}") from exc

    recording = Recording(
        id=recording_id,
        user_id=user.id,
        title=(title or "").strip() or Path(file.filename).stem or "Untitled recording",
        audio_url=key,
        original_filename=file.filename[:300],
        mime_type=file.content_type,
        size_bytes=len(data),
        language=lang_code,
        target_language=target,
        folder_id=folder_id,
        status="queued",
        progress=0,
        tags=[],
    )
    db.add(recording)
    db.commit()
    db.refresh(recording)
    enqueue_pipeline(recording.id)
    return RecordingOut.model_validate(recording)


# --------------------------------------------------------------------------- #
# Detail + update + delete
# --------------------------------------------------------------------------- #
@router.get("/{recording_id}", response_model=RecordingDetail)
def get_recording(recording: Recording = Depends(get_owned_recording)) -> RecordingDetail:
    return _to_detail(recording)


@router.patch("/{recording_id}", response_model=RecordingOut)
def update_recording(
    payload: RecordingUpdate,
    recording: Recording = Depends(get_owned_recording),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecordingOut:
    fields = payload.model_dump(exclude_unset=True)
    if "folder_id" in fields and fields["folder_id"]:
        folder = db.get(Folder, fields["folder_id"])
        if folder is None or folder.user_id != user.id:
            raise HTTPException(status_code=404, detail="Folder not found")
    if "target_language" in fields:
        fields["target_language"] = (fields["target_language"] or "").strip() or None
    for key, value in fields.items():
        setattr(recording, key, value)
    db.commit()
    db.refresh(recording)
    return RecordingOut.model_validate(recording)


@router.delete("/{recording_id}", response_model=MessageResponse)
def delete_recording(
    recording: Recording = Depends(get_owned_recording),
    db: Session = Depends(get_db),
) -> MessageResponse:
    try:
        if recording.audio_url:
            get_storage().delete(recording.audio_url)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not delete audio object %s: %s", recording.audio_url, exc)
    db.delete(recording)
    db.commit()
    return MessageResponse(message="Recording deleted.")


@router.post("/{recording_id}/process", response_model=RecordingOut)
def reprocess_recording(
    recording: Recording = Depends(get_owned_recording),
    db: Session = Depends(get_db),
) -> RecordingOut:
    if not recording.audio_url:
        raise HTTPException(status_code=400, detail="This recording has no audio file.")
    recording.status = "queued"
    recording.progress = 0
    recording.error = None
    db.commit()
    db.refresh(recording)
    enqueue_pipeline(recording.id)
    return RecordingOut.model_validate(recording)


# --------------------------------------------------------------------------- #
# Audio streaming / download
# --------------------------------------------------------------------------- #
@router.get("/{recording_id}/audio")
def get_audio(
    download: bool = False,
    recording: Recording = Depends(get_owned_recording),
) -> Response:
    try:
        content = get_storage().read(recording.audio_url)
    except StorageError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    ext = Path(recording.audio_url).suffix or ".webm"
    filename = recording.original_filename or f"{recording.title}{ext}"
    disposition = "attachment" if download else "inline"
    return Response(
        content=content,
        media_type=recording.mime_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'{disposition}; filename="recording{ext}"',
            "Cache-Control": "private, max-age=3600",
            "Accept-Ranges": "none",
        },
    )


# --------------------------------------------------------------------------- #
# Transcript segments
# --------------------------------------------------------------------------- #
@router.get("/{recording_id}/segments", response_model=list[TranscriptSegmentOut])
def list_segments(recording: Recording = Depends(get_owned_recording)) -> list[TranscriptSegmentOut]:
    segments = sorted(recording.segments, key=lambda s: (s.start_time, s.segment_index))
    return [TranscriptSegmentOut.model_validate(s) for s in segments]


@router.post("/{recording_id}/segments", response_model=TranscriptSegmentOut, status_code=201)
def create_segment(
    payload: TranscriptCreate,
    recording: Recording = Depends(get_owned_recording),
    db: Session = Depends(get_db),
) -> TranscriptSegmentOut:
    if payload.end_time < payload.start_time:
        raise HTTPException(status_code=422, detail="end_time must be greater than or equal to start_time.")
    if payload.speaker_id:
        speaker = db.get(Speaker, payload.speaker_id)
        if speaker is None or speaker.recording_id != recording.id:
            raise HTTPException(status_code=404, detail="Speaker not found in this recording")
    next_index = max((s.segment_index for s in recording.segments), default=-1) + 1
    segment = TranscriptSegment(
        recording_id=recording.id,
        speaker_id=payload.speaker_id,
        segment_index=next_index,
        start_time=payload.start_time,
        end_time=payload.end_time,
        original_text=payload.original_text.strip(),
        language=recording.language,
    )
    db.add(segment)
    db.commit()
    db.refresh(segment)
    return TranscriptSegmentOut.model_validate(segment)


# --------------------------------------------------------------------------- #
# Translation + summary + export
# --------------------------------------------------------------------------- #
@router.post("/{recording_id}/translate", response_model=MessageResponse)
def translate_recording_route(
    payload: TranslateRequest,
    recording: Recording = Depends(get_owned_recording),
    db: Session = Depends(get_db),
) -> MessageResponse:
    try:
        count = translate_recording(db, recording, payload.language.strip(), llm=get_llm())
    except LLMError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PipelineError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return MessageResponse(message=f"Translated {count} segments into {payload.language}.")


@router.get("/{recording_id}/summary", response_model=MeetingSummaryOut)
def get_summary(recording: Recording = Depends(get_owned_recording)) -> MeetingSummaryOut:
    if recording.summary is None:
        raise HTTPException(status_code=404, detail="No AI summary is available yet for this recording.")
    return MeetingSummaryOut.model_validate(recording.summary)


@router.get("/{recording_id}/export")
def export_recording(
    format: ExportFormat = Query(default=ExportFormat.txt),
    translated: bool = Query(default=False),
    recording: Recording = Depends(get_owned_recording),
) -> Response:
    segments: list[SimpleNamespace] = []
    for seg in sorted(recording.segments, key=lambda s: s.start_time):
        main_text = seg.translated_text if translated and seg.translated_text else seg.original_text
        segments.append(
            SimpleNamespace(
                id=seg.id,
                speaker_id=seg.speaker_id,
                start_time=seg.start_time,
                end_time=seg.end_time,
                original_text=main_text,
                translated_text=None,
                language=seg.language,
            )
        )
    try:
        export = build_export(
            format.value, recording, segments, list(recording.speakers), recording.summary, list(recording.action_items)
        )
    except Exception as exc:  # noqa: BLE001
        logger.exception("Export failed")
        raise HTTPException(status_code=500, detail=f"Export failed: {exc}") from exc
    return Response(
        content=export.content,
        media_type=export.media_type,
        headers={"Content-Disposition": f'attachment; filename="{export.filename}"'},
    )
