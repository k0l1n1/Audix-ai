"""Recording library helpers: folders and dashboard statistics."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.db.models import ActionItem, Folder, MeetingSummary, Recording, TranscriptSegment, User
from app.schemas import FolderCreate, FolderOut, InsightOut, MessageResponse, StatsOut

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
# Dashboard stats
# --------------------------------------------------------------------------- #
@router.get("/stats", response_model=StatsOut)
def get_stats(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StatsOut:
    recordings = list(
        db.scalars(select(Recording).where(Recording.user_id == user.id).order_by(Recording.created_at.desc()))
    )
    total_duration = sum(float(r.duration or 0.0) for r in recordings)
    status_counts: dict[str, int] = {}
    for rec in recordings:
        status_counts[rec.status] = status_counts.get(rec.status, 0) + 1

    total_words = 0
    for text in db.scalars(
        select(TranscriptSegment.original_text)
        .join(Recording, Recording.id == TranscriptSegment.recording_id)
        .where(Recording.user_id == user.id)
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

    languages = {r.language for r in recordings if r.language}
    meetings_processed = sum(1 for r in recordings if r.status == "completed")

    # Recent AI insights from the newest summaries.
    insights: list[InsightOut] = []
    recent_with_summary = [r for r in recordings if r.summary is not None][:6]
    for rec in recent_with_summary:
        summary: MeetingSummary = rec.summary  # type: ignore[assignment]
        for decision in (summary.decisions or [])[:3]:
            insights.append(
                InsightOut(
                    recording_id=rec.id, recording_title=rec.title, kind="decision",
                    text=str(decision), created_at=rec.created_at,
                )
            )
        for point in (summary.key_points or [])[:2]:
            insights.append(
                InsightOut(
                    recording_id=rec.id, recording_title=rec.title, kind="key point",
                    text=str(point), created_at=rec.created_at,
                )
            )
    insights.sort(key=lambda i: i.created_at, reverse=True)

    return StatsOut(
        total_recordings=len(recordings),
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
