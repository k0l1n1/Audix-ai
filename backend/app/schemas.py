"""Pydantic request/response schemas."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator


class ExportFormat(str, Enum):
    txt = "txt"
    pdf = "pdf"
    docx = "docx"
    srt = "srt"
    json = "json"
    csv = "csv"


# --------------------------------------------------------------------------- #
# Auth / users
# --------------------------------------------------------------------------- #
class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(default="", max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    full_name: str
    created_at: datetime


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# --------------------------------------------------------------------------- #
# Folders / speakers
# --------------------------------------------------------------------------- #
class FolderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class FolderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    created_at: datetime


class SpeakerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    speaker_label: str
    display_name: str | None = None


class SpeakerUpdate(BaseModel):
    display_name: str | None = Field(default=None, max_length=120)


class SpeakerCreate(BaseModel):
    speaker_label: str = Field(min_length=1, max_length=60)
    display_name: str | None = Field(default=None, max_length=120)


# --------------------------------------------------------------------------- #
# Transcript segments
# --------------------------------------------------------------------------- #
class TranscriptSegmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    recording_id: str
    speaker_id: str | None
    segment_index: int
    start_time: float
    end_time: float
    original_text: str
    raw_text: str | None = None
    confidence: float | None = None
    correction_source: str | None = None
    translated_text: str | None
    language: str | None


class TranscriptSegmentUpdate(BaseModel):
    original_text: str | None = Field(default=None, max_length=10000)
    translated_text: str | None = Field(default=None, max_length=10000)
    speaker_id: str | None = None
    start_time: float | None = None
    end_time: float | None = None

    @field_validator("start_time", "end_time")
    @classmethod
    def non_negative(cls, v: float | None) -> float | None:
        if v is not None and v < 0:
            raise ValueError("timestamp must be >= 0")
        return v


class TranscriptCreate(BaseModel):
    start_time: float = Field(ge=0)
    end_time: float = Field(ge=0)
    original_text: str = Field(min_length=1, max_length=10000)
    speaker_id: str | None = None


# --------------------------------------------------------------------------- #
# Summaries
# --------------------------------------------------------------------------- #
class MeetingSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    recording_id: str
    short_summary: str
    detailed_summary: str
    topics: list
    decisions: list
    key_points: list
    problems: list
    open_questions: list
    announcements: list
    created_at: datetime


# --------------------------------------------------------------------------- #
# Action items
# --------------------------------------------------------------------------- #
class ActionItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    recording_id: str
    title: str
    description: str
    assigned_to: str | None
    deadline: str | None
    priority: str
    status: str
    source_timestamp: float | None
    created_at: datetime
    updated_at: datetime


class ActionItemCreate(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=5000)
    assigned_to: str | None = Field(default=None, max_length=200)
    deadline: str | None = Field(default=None, max_length=120)
    priority: Literal["low", "medium", "high"] = "medium"
    status: Literal["pending", "in_progress", "completed"] = "pending"
    source_timestamp: float | None = None


class ActionItemUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    assigned_to: str | None = Field(default=None, max_length=200)
    deadline: str | None = Field(default=None, max_length=120)
    priority: Literal["low", "medium", "high"] | None = None
    status: Literal["pending", "in_progress", "completed"] | None = None
    source_timestamp: float | None = None


# --------------------------------------------------------------------------- #
# Recordings
# --------------------------------------------------------------------------- #
class RecordingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    title: str
    original_filename: str | None
    mime_type: str | None
    size_bytes: int
    duration: float
    language: str | None
    target_language: str | None
    status: str
    error: str | None
    progress: int
    category: str | None
    folder_id: str | None
    tags: list[str]
    initial_prompt: str | None = None
    created_at: datetime
    updated_at: datetime


class RecordingListItem(RecordingOut):
    word_count: int = 0
    speaker_count: int = 0
    pending_action_items: int = 0
    short_summary: str | None = None


class RecordingDetail(RecordingOut):
    speakers: list[SpeakerOut] = []
    segments: list[TranscriptSegmentOut] = []
    summary: MeetingSummaryOut | None = None
    action_items: list[ActionItemOut] = []
    word_count: int = 0


class RecordingUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    folder_id: str | None = None
    tags: list[str] | None = None
    target_language: str | None = Field(default=None, max_length=48)
    category: str | None = Field(default=None, max_length=80)
    initial_prompt: str | None = Field(default=None, max_length=1000)

    @field_validator("tags")
    @classmethod
    def clean_tags(cls, tags: list[str] | None) -> list[str] | None:
        if tags is None:
            return None
        seen: list[str] = []
        for tag in tags:
            cleaned = tag.strip()[:40]
            if cleaned and cleaned.lower() not in {s.lower() for s in seen}:
                seen.append(cleaned)
        return seen[:20]


class TranslateRequest(BaseModel):
    language: str = Field(min_length=2, max_length=48)


SummaryTemplate = Literal["general", "standup", "client-call", "interview", "1on1"]


class AnalyzeRequest(BaseModel):
    template: SummaryTemplate = "general"


class SpeakerMergeRequest(BaseModel):
    source_speaker_id: str
    target_speaker_id: str


class SegmentSplitRequest(BaseModel):
    split_at: int = Field(ge=1)


class GlobalActionItemOut(ActionItemOut):
    recording_title: str


class SearchMatchOut(BaseModel):
    recording_id: str
    recording_title: str
    segment_id: str | None = None
    start_time: float | None = None
    speaker: str | None = None
    snippet: str
    score: float
    match_type: str


# --------------------------------------------------------------------------- #
# Chat
# --------------------------------------------------------------------------- #
class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)


class Citation(BaseModel):
    segment_id: str
    start_time: float
    end_time: float
    speaker: str | None = None
    text: str


class ChatResponse(BaseModel):
    answer: str
    citations: list[Citation]
    used_llm: bool
    top_k: int


class ConversationMessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    role: str
    content: str
    citations: list
    created_at: datetime


# --------------------------------------------------------------------------- #
# Dashboard stats
# --------------------------------------------------------------------------- #
class InsightOut(BaseModel):
    recording_id: str
    recording_title: str
    kind: str
    text: str
    created_at: datetime


class StatsOut(BaseModel):
    total_recordings: int
    total_duration_seconds: float
    total_hours: float
    total_words: int
    meetings_processed: int
    pending_action_items: int
    completed_action_items: int
    language_count: int
    recent_insights: list[InsightOut]
    status_counts: dict[str, int]


class MessageResponse(BaseModel):
    message: str
