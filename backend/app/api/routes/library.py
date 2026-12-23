"""Recording library helpers: folders, dashboard statistics, and global cross-recording search."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session, undefer

from app.core.security import get_current_user
from app.db.database import get_db
from app.db.models import ActionItem, Folder, MeetingSummary, Recording, Speaker, TranscriptSegment, User
from app.schemas import FolderCreate, FolderOut, InsightOut, MessageResponse, SearchMatchOut, StatsOut
from app.services.chat import _tokenize
from app.services.embeddings.base import EmbeddingError, cosine_similarity
from app.services.registry import get_embedder

router = APIRouter(tags=["library"])


# --------------------------------------------------------------------------- #
# Folders
# --------------------------------------------------------------------------- #
@router.get("/folders", response_model=list[FolderOut])
def list_folders(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FolderOut]:
    folders = db.scalars(select(Folder).where(Folder.user_id == user.id).order_by(Folder.name.asc()))
    return [FolderOut.model_validate(f) for f in folders]


@router.post("/folders", response_model=FolderOut, status_code=201)
def create_folder(
    payload: FolderCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FolderOut:
    name = payload.name.strip()
    existing = db.scalars(select(Folder).where(Folder.user_id == user.id, Folder.name == name)).first()
    if existing is not None:
        raise HTTPException(status_code=409, detail="A folder with this name already exists.")
    folder = Folder(user_id=user.id, name=name)
    db.add(folder)
    db.commit()
    db.refresh(folder)
    return FolderOut.model_validate(folder)


@router.delete("/folders/{folder_id}", response_model=MessageResponse)
def delete_folder(
    folder_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    folder = db.get(Folder, folder_id)
    if folder is None or folder.user_id != user.id:
        raise HTTPException(status_code=404, detail="Folder not found")
    db.execute(update(Recording).where(Recording.folder_id == folder.id).values(folder_id=None))
    db.delete(folder)
    db.commit()
    return MessageResponse(message="Folder deleted. Its recordings are still in your library.")


# --------------------------------------------------------------------------- #
# Dashboard stats (zero N+1 queries, skips segment scans for cached word_count)
# --------------------------------------------------------------------------- #
@router.get("/stats", response_model=StatsOut)
def get_stats(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StatsOut:
    rec_rows = db.execute(
        select(
            Recording.id,
            Recording.duration,
            Recording.status,
            Recording.language,
            Recording.word_count,
        ).where(Recording.user_id == user.id)
    ).all()

    total_duration = sum(float(r.duration or 0.0) for r in rec_rows)
    status_counts: dict[str, int] = {}
    languages: set[str] = set()
    total_words = 0
    uncomputed_ids: list[str] = []

    for row in rec_rows:
        status_counts[row.status] = status_counts.get(row.status, 0) + 1
        if row.language:
            languages.add(row.language)
        if row.word_count is not None:
            total_words += int(row.word_count)
        else:
            uncomputed_ids.append(row.id)

    if uncomputed_ids:
        for text in db.scalars(
            select(TranscriptSegment.original_text).where(TranscriptSegment.recording_id.in_(uncomputed_ids))
        ):
            total_words += len((text or "").split())

    action_rows = db.execute(
        select(ActionItem.status, func.count(ActionItem.id))
        .join(Recording, Recording.id == ActionItem.recording_id)
        .where(Recording.user_id == user.id)
        .group_by(ActionItem.status)
    ).all()
    status_action = {status: int(count) for status, count in action_rows}
    pending = sum(count for status, count in status_action.items() if status != "completed")
    completed = status_action.get("completed", 0)
    meetings_processed = status_counts.get("completed", 0)

    # Single joined query for recent insights (no N+1 lazy loads).
    summary_rows = db.execute(
        select(
            Recording.id,
            Recording.title,
            Recording.created_at,
            MeetingSummary.decisions,
            MeetingSummary.key_points,
        )
        .join(MeetingSummary, MeetingSummary.recording_id == Recording.id)
        .where(Recording.user_id == user.id)
        .order_by(Recording.created_at.desc())
        .limit(6)
    ).all()

    insights: list[InsightOut] = []
    for row in summary_rows:
        for decision in (row.decisions or [])[:3]:
            insights.append(
                InsightOut(
                    recording_id=row.id,
                    recording_title=row.title,
                    kind="decision",
                    text=str(decision),
                    created_at=row.created_at,
                )
            )
        for point in (row.key_points or [])[:2]:
            insights.append(
                InsightOut(
                    recording_id=row.id,
                    recording_title=row.title,
                    kind="key point",
                    text=str(point),
                    created_at=row.created_at,
                )
            )
    insights.sort(key=lambda i: i.created_at, reverse=True)

    return StatsOut(
        total_recordings=len(rec_rows),
        total_duration_seconds=round(total_duration, 2),
        total_hours=round(total_duration / 3600.0, 3),
        total_words=total_words,
        meetings_processed=meetings_processed,
        pending_action_items=pending,
        completed_action_items=completed,
        language_count=len(languages),
        recent_insights=insights[:12],
        status_counts=status_counts,
    )


# --------------------------------------------------------------------------- #
# Cross-recording semantic & keyword search
# --------------------------------------------------------------------------- #
@router.get("/search", response_model=list[SearchMatchOut])
def search_library(
    q: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=20, ge=1, le=50),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[SearchMatchOut]:
    query = q.strip()
    if not query:
        return []
    q_lower = query.lower()
    pattern = f"%{query}%"
    tokens = _tokenize(query) or [w for w in q_lower.split() if len(w) > 1]

    matches: list[SearchMatchOut] = []

    # 1. Recording title + summary matches
    rec_rows = db.execute(
        select(Recording.id, Recording.title, MeetingSummary.short_summary)
        .outerjoin(MeetingSummary, MeetingSummary.recording_id == Recording.id)
        .where(
            Recording.user_id == user.id,
            or_(Recording.title.ilike(pattern), MeetingSummary.short_summary.ilike(pattern)),
        )
        .order_by(Recording.created_at.desc())
        .limit(limit)
    ).all()
    for row in rec_rows:
        if q_lower in (row.title or "").lower():
            matches.append(
                SearchMatchOut(
                    recording_id=row.id,
                    recording_title=row.title,
                    snippet=row.short_summary or row.title,
                    score=3.0,
                    match_type="title",
                )
            )
        elif row.short_summary and q_lower in row.short_summary.lower():
            matches.append(
                SearchMatchOut(
                    recording_id=row.id,
                    recording_title=row.title,
                    snippet=row.short_summary[:240],
                    score=2.5,
                    match_type="summary",
                )
            )

    # 2. Segment keyword matches
    seg_stmt = (
        select(
            TranscriptSegment.id,
            TranscriptSegment.recording_id,
            TranscriptSegment.start_time,
            TranscriptSegment.original_text,
            TranscriptSegment.translated_text,
            Recording.title,
            Speaker.display_name,
            Speaker.speaker_label,
        )
        .join(Recording, Recording.id == TranscriptSegment.recording_id)
        .outerjoin(Speaker, Speaker.id == TranscriptSegment.speaker_id)
        .where(
            Recording.user_id == user.id,
            or_(
                TranscriptSegment.original_text.ilike(pattern),
                TranscriptSegment.translated_text.ilike(pattern),
            ),
        )
        .order_by(Recording.created_at.desc(), TranscriptSegment.start_time.asc())
        .limit(limit * 2)
    )
    seen_segments: set[str] = set()
    for row in db.execute(seg_stmt).all():
        seen_segments.add(row.id)
        text = row.original_text or ""
        lower = text.lower()
        score = 1.0 + sum(0.4 for tok in tokens if tok in lower) + (1.0 if q_lower in lower else 0.0)
        matches.append(
            SearchMatchOut(
                recording_id=row.recording_id,
                recording_title=row.title,
                segment_id=row.id,
                start_time=row.start_time,
                speaker=row.display_name or row.speaker_label,
                snippet=text[:240],
                score=round(score, 3),
                match_type="transcript",
            )
        )

    # 3. Semantic vector boost across embedded segments when an embedder is available.
    embedder = get_embedder()
    if embedder is not None:
        try:
            q_vec = embedder.embed([query])[0]
            emb_rows = db.execute(
                select(
                    TranscriptSegment,
                    Recording.title,
                    Speaker.display_name,
                    Speaker.speaker_label,
                )
                .join(Recording, Recording.id == TranscriptSegment.recording_id)
                .outerjoin(Speaker, Speaker.id == TranscriptSegment.speaker_id)
                .options(undefer(TranscriptSegment.embedding))
                .where(Recording.user_id == user.id, TranscriptSegment.embedding.is_not(None))
                .order_by(Recording.created_at.desc())
                .limit(250)
            ).all()
            scored_sem: list[tuple[float, object, str, str | None]] = []
            for seg, rec_title, disp, label in emb_rows:
                if seg.id in seen_segments:
                    continue
                sim = cosine_similarity(q_vec, seg.embedding or [])
                if sim > 0.2:
                    scored_sem.append((sim, seg, rec_title, disp or label))
            scored_sem.sort(key=lambda item: -item[0])
            for sim, seg, rec_title, spk in scored_sem[:limit]:
                matches.append(
                    SearchMatchOut(
                        recording_id=seg.recording_id,
                        recording_title=rec_title,
                        segment_id=seg.id,
                        start_time=seg.start_time,
                        speaker=spk,
                        snippet=(seg.original_text or "")[:240],
                        score=round(float(sim) * 2.0, 3),
                        match_type="semantic",
                    )
                )
        except EmbeddingError:
            pass

    matches.sort(key=lambda m: -m.score)
    return matches[:limit]
