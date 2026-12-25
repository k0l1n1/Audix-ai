"""Recording CRUD, HTTP Range audio streaming, SSE progress, processing triggers, exports and translation."""
from __future__ import annotations

import asyncio
import json
import logging
import re
import tempfile
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, Response, UploadFile, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_owned_recording, get_owned_recording_detail
from app.core.config import settings
from app.core.security import get_current_user
from app.db.database import SessionLocal, get_db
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
    AnalyzeRequest,
    ExportFormat,
    MeetingSummaryOut,
    MessageResponse,
    RecordingDetail,
    RecordingListItem,
    RecordingOut,
    RecordingUpdate,
    SpeakerOut,
    TranscriptCreate,
    TranscriptSegmentOut,
    TranslateRequest,
)
from app.services.audio import AudioError, validate_upload
from app.services.exports import build_export
from app.services.llm.base import LLMError
from app.services.pipeline import (
    PipelineError,
    analyze_existing_recording,
    compute_word_count,
    proofread_existing_recording,
    translate_recording,
)
from app.services.registry import get_embedder, get_llm
from app.services.transcription.base import TranscriptionError
from app.services.transcription.faster_whisper_provider import resolve_language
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
RANGE_RE = re.compile(r"^bytes=(\d*)-(\d*)$")
UPLOAD_CHUNK_BYTES = 1024 * 1024


def _clean_language_code(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip().lower()
    if not cleaned or cleaned == "auto":
        return None
    if not LANGUAGE_CODE_RE.match(cleaned):
        raise HTTPException(
            status_code=422,
            detail="Language must be a code such as 'en', 'ml', 'hi' or 'ta', or 'auto'.",
        )
    return cleaned


def _word_count(segments: list[TranscriptSegment]) -> int:
    return sum(len((s.original_text or "").split()) for s in segments)


def _to_detail(recording: Recording) -> RecordingDetail:
    segments = sorted(recording.segments, key=lambda s: (s.start_time, s.segment_index))
    computed_words = recording.word_count if recording.word_count is not None else _word_count(segments)
    return RecordingDetail(
        **RecordingOut.model_validate(recording).model_dump(),
        speakers=[SpeakerOut.model_validate(s) for s in recording.speakers],
        segments=[TranscriptSegmentOut.model_validate(s) for s in segments],
        summary=MeetingSummaryOut.model_validate(recording.summary) if recording.summary else None,
        action_items=[ActionItemOut.model_validate(a) for a in recording.action_items],
        word_count=computed_words,
    )


def _list_items(db: Session, recordings: list[Recording]) -> list[RecordingListItem]:
    if not recordings:
        return []
    ids = [r.id for r in recordings]

    # Only scan transcript segments for rows whose cached word_count has not been populated yet.
    word_counts: dict[str, int] = {r.id: int(r.word_count) for r in recordings if r.word_count is not None}
    uncomputed_ids = [r.id for r in recordings if r.word_count is None]
    if uncomputed_ids:
        for rid in uncomputed_ids:
            word_counts[rid] = 0
        for rid, text in db.execute(
            select(TranscriptSegment.recording_id, TranscriptSegment.original_text).where(
                TranscriptSegment.recording_id.in_(uncomputed_ids)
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
        items.append(
            RecordingListItem(
                **RecordingOut.model_validate(rec).model_dump(),
                word_count=word_counts.get(rec.id, 0),
                speaker_count=int(speaker_counts.get(rec.id, 0)),
                pending_action_items=int(pending_counts.get(rec.id, 0)),
                short_summary=summaries.get(rec.id),
            )
        )
    return items


def _parse_byte_range(header_value: str, total_size: int) -> tuple[int, int] | None:
    match = RANGE_RE.match(header_value.strip())
    if not match or total_size <= 0:
        return None
    raw_start, raw_end = match.group(1), match.group(2)
    if raw_start == "" and raw_end == "":
        return None
    if raw_start == "":
        suffix = int(raw_end)
        if suffix <= 0:
            return None
        start = max(0, total_size - suffix)
        end = total_size - 1
    else:
        start = int(raw_start)
        end = total_size - 1 if raw_end == "" else min(int(raw_end), total_size - 1)
    if start < 0 or start >= total_size or end < start:
        return None
    return start, end


# --------------------------------------------------------------------------- #
# List + streaming upload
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
    initial_prompt: str | None = Form(default=None, max_length=1000),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecordingOut:
    if not file.filename:
        raise HTTPException(status_code=422, detail="A file name is required.")
    try:
        # Pre-validate extension and MIME before reading the upload body.
        validate_upload(file.filename, file.content_type, 1)
    except AudioError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    lang_code = _clean_language_code(language)
    if settings.whisper_provider == "faster_whisper":
        try:
            resolve_language(settings.whisper_model, lang_code, settings.whisper_language)
        except TranscriptionError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
    target = (target_language or "").strip() or None
    prompt_hint = (initial_prompt or "").strip()[:1000] or None
    if folder_id:
        folder = db.get(Folder, folder_id)
        if folder is None or folder.user_id != user.id:
            raise HTTPException(status_code=404, detail="Folder not found")

    ext = Path(file.filename).suffix.lower().lstrip(".")
    if not ext:
        ext = EXT_BY_MIME.get((file.content_type or "").lower(), "webm")
    recording_id = str(uuid4())
    key = f"{user.id}/{recording_id}/original.{ext}"

    # Stream upload chunks to a temporary file on disk to avoid buffering up to 200 MB in RAM.
    max_bytes = settings.max_upload_bytes
    size_bytes = 0
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(prefix="voxai_up_", suffix=f".{ext}", delete=False) as tmp:
            tmp_path = Path(tmp.name)
            while True:
                chunk = await file.read(UPLOAD_CHUNK_BYTES)
                if not chunk:
                    break
                size_bytes += len(chunk)
                if size_bytes > max_bytes:
                    raise HTTPException(
                        status_code=422,
                        detail=f"File is too large. Maximum size is {settings.max_upload_mb} MB.",
                    )
                tmp.write(chunk)
        validate_upload(file.filename, file.content_type, size_bytes)
        storage = get_storage()
        storage.save_file(key, tmp_path, file.content_type or "application/octet-stream")
    except AudioError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except StorageError as exc:
        raise HTTPException(status_code=502, detail=f"Could not store audio: {exc}") from exc
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)

    recording = Recording(
        id=recording_id,
        user_id=user.id,
        title=(title or "").strip() or Path(file.filename).stem or "Untitled recording",
        audio_url=key,
        original_filename=file.filename[:300],
        mime_type=file.content_type,
        size_bytes=size_bytes,
        language=lang_code,
        target_language=target,
        folder_id=folder_id,
        initial_prompt=prompt_hint,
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
# Detail + SSE events + update + delete + analyze-only
# --------------------------------------------------------------------------- #
@router.get("/{recording_id}", response_model=RecordingDetail)
def get_recording(recording: Recording = Depends(get_owned_recording_detail)) -> RecordingDetail:
    return _to_detail(recording)


@router.get("/{recording_id}/events")
async def stream_recording_events(
    request: Request,
    recording: Recording = Depends(get_owned_recording),
) -> StreamingResponse:
    """Server-Sent Events stream for recording pipeline progress."""
    recording_id = recording.id

    async def _event_stream():
        last_state: tuple[str, int, str | None] | None = None
        idle_ticks = 0
        while True:
            if await request.is_disconnected():
                break
            with SessionLocal() as poll_db:
                row = poll_db.execute(
                    select(Recording.status, Recording.progress, Recording.error).where(Recording.id == recording_id)
                ).first()
            if row is None:
                yield f"data: {json.dumps({'status': 'deleted', 'progress': 0, 'error': None})}\n\n"
                break
            state = (row.status, int(row.progress), row.error)
            if state != last_state:
                last_state = state
                idle_ticks = 0
                payload = json.dumps({"status": state[0], "progress": state[1], "error": state[2]})
                yield f"data: {payload}\n\n"
            else:
                idle_ticks += 1
                if idle_ticks >= 25:  # ~15s keepalive
                    idle_ticks = 0
                    yield ": keepalive\n\n"
            if state[0] in {"completed", "failed"}:
                break
            await asyncio.sleep(0.6)

    return StreamingResponse(
        _event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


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
    if "initial_prompt" in fields:
        fields["initial_prompt"] = (fields["initial_prompt"] or "").strip()[:1000] or None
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


@router.post("/{recording_id}/analyze", response_model=RecordingDetail)
async def analyze_recording_route(
    payload: AnalyzeRequest | None = None,
    recording: Recording = Depends(get_owned_recording),
) -> RecordingDetail:
    """Re-run AI summary, action items, and missing embeddings on existing edited segments."""
    template = payload.template if payload is not None else "general"
    recording_id = recording.id
    llm = get_llm()
    embedder = get_embedder()

    def _run() -> RecordingDetail:
        with SessionLocal() as thread_db:
            rec = thread_db.get(Recording, recording_id)
            if rec is None:
                raise HTTPException(status_code=404, detail="Recording not found")
            try:
                analyze_existing_recording(thread_db, rec, llm=llm, embedder=embedder, template=template)
            except LLMError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            except PipelineError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            thread_db.refresh(rec)
            return _to_detail(rec)

    return await asyncio.to_thread(_run)


# --------------------------------------------------------------------------- #
# Audio streaming / HTTP Range 206 / download
# --------------------------------------------------------------------------- #
@router.get("/{recording_id}/audio")
def get_audio(
    request: Request,
    download: bool = False,
    recording: Recording = Depends(get_owned_recording),
) -> Response:
    storage = get_storage()
    try:
        total_size = storage.size(recording.audio_url)
    except StorageError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    ext = Path(recording.audio_url).suffix or ".webm"
    disposition = "attachment" if download else "inline"
    base_headers = {
        "Content-Disposition": f'{disposition}; filename="recording{ext}"',
        "Cache-Control": "private, max-age=3600",
        "Accept-Ranges": "bytes",
    }
    media_type = recording.mime_type or "application/octet-stream"

    range_header = request.headers.get("range")
    if range_header and not download:
        parsed = _parse_byte_range(range_header, total_size)
        if parsed is None:
            return Response(
                status_code=416,
                headers={"Content-Range": f"bytes */{total_size}", **base_headers},
            )
        start, end = parsed
        length = end - start + 1
        try:
            chunks: Iterator[bytes] = storage.iter_chunks(recording.audio_url, start=start, end=end)
        except StorageError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return StreamingResponse(
            chunks,
            status_code=206,
            media_type=media_type,
            headers={
                **base_headers,
                "Content-Range": f"bytes {start}-{end}/{total_size}",
                "Content-Length": str(length),
            },
        )

    try:
        chunks = storage.iter_chunks(recording.audio_url, start=0, end=None)
    except StorageError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return StreamingResponse(
        chunks,
        status_code=200,
        media_type=media_type,
        headers={**base_headers, "Content-Length": str(total_size)},
    )


# --------------------------------------------------------------------------- #
# Transcript segments
# --------------------------------------------------------------------------- #
@router.get("/{recording_id}/segments", response_model=list[TranscriptSegmentOut])
def list_segments(recording: Recording = Depends(get_owned_recording_detail)) -> list[TranscriptSegmentOut]:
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
    clean_text = payload.original_text.strip()
    segment = TranscriptSegment(
        recording_id=recording.id,
        speaker_id=payload.speaker_id,
        segment_index=next_index,
        start_time=payload.start_time,
        end_time=payload.end_time,
        original_text=clean_text,
        language=recording.language,
    )
    embedder = get_embedder()
    if embedder is not None and clean_text:
        try:
            segment.embedding = embedder.embed([clean_text])[0]
        except Exception:  # noqa: BLE001
            pass
    db.add(segment)
    db.flush()
    recording.word_count = compute_word_count(list(recording.segments))
    db.commit()
    db.refresh(segment)
    return TranscriptSegmentOut.model_validate(segment)


# --------------------------------------------------------------------------- #
# Translation + summary + export
# --------------------------------------------------------------------------- #
@router.post("/{recording_id}/translate", response_model=MessageResponse)
def translate_recording_route(
    payload: TranslateRequest,
    recording: Recording = Depends(get_owned_recording_detail),
    db: Session = Depends(get_db),
) -> MessageResponse:
    try:
        count = translate_recording(db, recording, payload.language.strip(), llm=get_llm())
    except LLMError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except PipelineError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return MessageResponse(message=f"Translated {count} segments into {payload.language}.")


@router.post("/{recording_id}/proofread", response_model=MessageResponse)
async def proofread_recording_route(
    recording: Recording = Depends(get_owned_recording),
) -> MessageResponse:
    """Fix ASR spelling, proper nouns, and punctuation on existing segments using an LLM."""
    recording_id = recording.id
    llm = get_llm()
    embedder = get_embedder()

    def _run() -> int:
        with SessionLocal() as thread_db:
            rec = thread_db.get(Recording, recording_id)
            if rec is None:
                raise HTTPException(status_code=404, detail="Recording not found")
            try:
                return proofread_existing_recording(thread_db, rec, llm=llm, embedder=embedder)
            except LLMError as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            except PipelineError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

    updated = await asyncio.to_thread(_run)
    return MessageResponse(message=f"Proofread complete. Updated {updated} segment{'s' if updated != 1 else ''}.")


@router.get("/{recording_id}/summary", response_model=MeetingSummaryOut)
def get_summary(recording: Recording = Depends(get_owned_recording_detail)) -> MeetingSummaryOut:
    if recording.summary is None:
        raise HTTPException(status_code=404, detail="No AI summary is available yet for this recording.")
    return MeetingSummaryOut.model_validate(recording.summary)


@router.get("/{recording_id}/export")
def export_recording(
    format: ExportFormat = Query(default=ExportFormat.txt),
    translated: bool = Query(default=False),
    recording: Recording = Depends(get_owned_recording_detail),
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
