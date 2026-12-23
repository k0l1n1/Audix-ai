"""Action item routes (per-recording CRUD and cross-recording inbox)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_owned_recording, get_owned_recording_detail
from app.core.security import get_current_user
from app.db.database import get_db
from app.db.models import ActionItem, Recording, User
from app.schemas import (
    ActionItemCreate,
    ActionItemOut,
    ActionItemUpdate,
    GlobalActionItemOut,
    MessageResponse,
)

router = APIRouter(tags=["action-items"])


def _get_owned_action_item(action_id: str, db: Session, user: User) -> ActionItem:
    item = db.get(ActionItem, action_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Action item not found")
    recording = db.get(Recording, item.recording_id)
    if recording is None or recording.user_id != user.id:
        raise HTTPException(status_code=404, detail="Action item not found")
    return item


@router.get("/action-items", response_model=list[GlobalActionItemOut])
def list_all_action_items(
    status: str | None = Query(default=None),
    priority: str | None = Query(default=None),
    recording_id: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=150, ge=1, le=300),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[GlobalActionItemOut]:
    stmt = (
        select(ActionItem, Recording.title)
        .join(Recording, Recording.id == ActionItem.recording_id)
        .where(Recording.user_id == user.id)
    )
    if status:
        if status == "open":
            stmt = stmt.where(ActionItem.status != "completed")
        else:
            stmt = stmt.where(ActionItem.status == status)
    if priority:
        stmt = stmt.where(ActionItem.priority == priority)
    if recording_id:
        stmt = stmt.where(ActionItem.recording_id == recording_id)
    if q and q.strip():
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(
                ActionItem.title.ilike(pattern),
                ActionItem.description.ilike(pattern),
                ActionItem.assigned_to.ilike(pattern),
                Recording.title.ilike(pattern),
            )
        )
    done_last = case((ActionItem.status == "completed", 1), else_=0)
    rows = db.execute(stmt.order_by(done_last.asc(), ActionItem.created_at.desc()).limit(limit)).all()
    results: list[GlobalActionItemOut] = []
    for item, rec_title in rows:
        out = GlobalActionItemOut.model_validate(
            {
                **ActionItemOut.model_validate(item).model_dump(),
                "recording_title": rec_title,
            }
        )
        results.append(out)
    return results


@router.get("/recordings/{recording_id}/action-items", response_model=list[ActionItemOut])
def list_action_items(recording: Recording = Depends(get_owned_recording_detail)) -> list[ActionItemOut]:
    items = sorted(recording.action_items, key=lambda a: a.created_at)
    return [ActionItemOut.model_validate(a) for a in items]


@router.post("/recordings/{recording_id}/action-items", response_model=ActionItemOut, status_code=201)
def create_action_item(
    payload: ActionItemCreate,
    recording: Recording = Depends(get_owned_recording),
    db: Session = Depends(get_db),
) -> ActionItemOut:
    item = ActionItem(
        recording_id=recording.id,
        title=payload.title.strip(),
        description=payload.description.strip(),
        assigned_to=(payload.assigned_to or "").strip() or None,
        deadline=(payload.deadline or "").strip() or None,
        priority=payload.priority,
        status=payload.status,
        source_timestamp=payload.source_timestamp,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return ActionItemOut.model_validate(item)


@router.patch("/action-items/{action_id}", response_model=ActionItemOut)
def update_action_item(
    payload: ActionItemUpdate,
    action_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ActionItemOut:
    item = _get_owned_action_item(action_id, db, user)
    fields = payload.model_dump(exclude_unset=True)
    for key in ("assigned_to", "deadline"):
        if key in fields and isinstance(fields[key], str):
            fields[key] = fields[key].strip() or None
    for key in ("title", "description"):
        if key in fields and isinstance(fields[key], str):
            fields[key] = fields[key].strip()
    for key, value in fields.items():
        setattr(item, key, value)
    db.commit()
    db.refresh(item)
    return ActionItemOut.model_validate(item)


@router.delete("/action-items/{action_id}", response_model=MessageResponse)
def delete_action_item(
    action_id: str,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    item = _get_owned_action_item(action_id, db, user)
    db.delete(item)
    db.commit()
    return MessageResponse(message="Action item deleted.")
