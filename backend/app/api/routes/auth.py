"""Authentication routes: register, login, current user, account export."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.security import create_access_token, get_current_user, hash_password, verify_password
from app.db.database import get_db
from app.db.models import Folder, Recording, User
from app.schemas import LoginRequest, MessageResponse, RegisterRequest, TokenResponse, UserOut

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> TokenResponse:
    email = payload.email.lower().strip()
    existing = db.scalars(select(User).where(User.email == email)).first()
    if existing is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists.")
    user = User(
        id=str(uuid4()),
        email=email,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return TokenResponse(access_token=create_access_token(user.id, user.email), user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    email = payload.email.lower().strip()
    user = db.scalars(select(User).where(User.email == email)).first()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password.")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="This account is disabled.")
    return TokenResponse(access_token=create_access_token(user.id, user.email), user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)) -> UserOut:
    return UserOut.model_validate(user)


@router.get("/export")
def export_account(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Data portability: download every record that belongs to the signed-in user."""
    recordings = db.scalars(
        select(Recording)
        .where(Recording.user_id == user.id)
        .options(
            selectinload(Recording.speakers),
            selectinload(Recording.segments),
            selectinload(Recording.summary),
            selectinload(Recording.action_items),
            selectinload(Recording.messages),
        )
        .order_by(Recording.created_at, Recording.id)
    )
    payload = {
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "user": {
            "id": user.id,
            "email": user.email,
            "full_name": user.full_name,
            "created_at": user.created_at.isoformat(),
        },
        "folders": [
            {"id": f.id, "name": f.name, "created_at": f.created_at.isoformat()}
            for f in db.scalars(select(Folder).where(Folder.user_id == user.id))
        ],
        "recordings": [
            {
                "id": r.id,
                "title": r.title,
                "status": r.status,
                "duration": r.duration,
                "language": r.language,
                "created_at": r.created_at.isoformat(),
                "tags": r.tags,
                "folder_id": r.folder_id,
                "category": r.category,
                "target_language": r.target_language,
                "initial_prompt": r.initial_prompt,
                "messages": [
                    {
                        "id": m.id,
                        "role": m.role,
                        "content": m.content,
                        "citations": m.citations,
                        "created_at": m.created_at.isoformat(),
                    }
                    for m in sorted(r.messages, key=lambda m: (m.created_at, m.id))
                ],
                "speakers": [
                    {"id": s.id, "label": s.speaker_label, "display_name": s.display_name} for s in r.speakers
                ],
                "segments": [
                    {
                        "id": seg.id,
                        "start": seg.start_time,
                        "end": seg.end_time,
                        "text": seg.original_text,
                        "translated_text": seg.translated_text,
                        "speaker_id": seg.speaker_id,
                    }
                    for seg in r.segments
                ],
                "summary": (
                    {
                        "short_summary": r.summary.short_summary,
                        "detailed_summary": r.summary.detailed_summary,
                        "decisions": r.summary.decisions,
                        "topics": r.summary.topics,
                        "key_points": r.summary.key_points,
                        "problems": r.summary.problems,
                        "open_questions": r.summary.open_questions,
                        "announcements": r.summary.announcements,
                    }
                    if r.summary
                    else None
                ),
                "action_items": [
                    {
                        "id": a.id,
                        "source_timestamp": a.source_timestamp,
                        "title": a.title,
                        "description": a.description,
                        "assigned_to": a.assigned_to,
                        "deadline": a.deadline,
                        "priority": a.priority,
                        "status": a.status,
                    }
                    for a in r.action_items
                ],
            }
            for r in recordings
        ],
    }
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": 'attachment; filename="voxai-account-export.json"'},
    )


@router.delete("/account", response_model=MessageResponse)
def delete_account(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    """Delete the account and all recordings. Audio files are removed by each recording service call."""
    from app.storage.base import get_storage

    storage = get_storage()
    for recording in list(db.scalars(select(Recording).where(Recording.user_id == user.id))):
        try:
            if recording.audio_url:
                storage.delete(recording.audio_url)
        except Exception as exc:
            raise HTTPException(
                status_code=503,
                detail="Some audio could not be removed. Retry account deletion.",
            ) from exc
        db.delete(recording)
    db.flush()
    db.delete(user)
    db.commit()
    return MessageResponse(message="Account and all recordings were deleted.")
