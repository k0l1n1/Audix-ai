"""Conversation chat routes (RAG over transcript segments)."""
from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_owned_recording
from app.db.database import get_db
from app.db.models import ConversationMessage, Recording
from app.schemas import (
    ChatRequest,
    ChatResponse,
    Citation,
    ConversationMessageOut,
    MessageResponse,
)
from app.services.chat import answer_question
from app.services.registry import get_embedder, get_llm

router = APIRouter(prefix="/recordings/{recording_id}/chat", tags=["chat"])


@router.get("", response_model=list[ConversationMessageOut])
def get_history(
    recording: Recording = Depends(get_owned_recording),
    db: Session = Depends(get_db),
) -> list[ConversationMessageOut]:
    messages = db.scalars(
        select(ConversationMessage)
        .where(ConversationMessage.recording_id == recording.id)
        .order_by(ConversationMessage.created_at.asc())
    ).all()
    return [ConversationMessageOut.model_validate(m) for m in messages]


@router.post("", response_model=ChatResponse)
def ask_question(
    payload: ChatRequest,
    recording: Recording = Depends(get_owned_recording),
    db: Session = Depends(get_db),
) -> ChatResponse:
    question = payload.question.strip()
    answer, citations, used_llm = answer_question(
        db,
        recording,
        question,
        llm=get_llm(),
        embedder=get_embedder(),
    )
    db.add(ConversationMessage(recording_id=recording.id, role="user", content=question, citations=[]))
    db.add(
        ConversationMessage(
            recording_id=recording.id,
            role="assistant",
            content=answer,
            citations=citations,
        )
    )
    db.commit()
    return ChatResponse(
        answer=answer,
        citations=[Citation(**c) for c in citations],
        used_llm=used_llm,
        top_k=len(citations),
    )


@router.delete("", response_model=MessageResponse)
def clear_history(
    recording: Recording = Depends(get_owned_recording),
    db: Session = Depends(get_db),
) -> MessageResponse:
    db.execute(delete(ConversationMessage).where(ConversationMessage.recording_id == recording.id))
    db.commit()
    return MessageResponse(message="Chat history cleared.")
