"""Meeting analysis: summaries, topics, decisions, action items (LLM structured output)."""
from __future__ import annotations

import logging
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.services.formatting import build_transcript_lines, format_timestamp
from app.services.llm.base import LLMError, LLMProvider, extract_json

logger = logging.getLogger(__name__)

MAX_TRANSCRIPT_CHARS = 48_000
_PLACEHOLDERS = {"not mentioned", "not specified", "unknown", "none", "n/a", "na", "null", "-", "tbd?"}


def _clean_optional(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in _PLACEHOLDERS:
        return None
    return text[:300]


def _to_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value.strip()] if value.strip() else []
    if isinstance(value, list):
        items: list[str] = []
        for item in value:
            if isinstance(item, dict):
                text = item.get("text") or item.get("title") or item.get("point") or ""
                items.append(str(text).strip())
            elif item is not None:
                items.append(str(item).strip())
        return [i for i in items if i][:40]
    return []


class ExtractedActionItem(BaseModel):
    title: str = Field(min_length=1)
    description: str = ""
    assigned_to: str | None = None
    deadline: str | None = None
    priority: Literal["low", "medium", "high"] = "medium"
    source_timestamp: float | None = None

    @field_validator("title", "description", mode="before")
    @classmethod
    def _stringify(cls, value: Any) -> str:
        return "" if value is None else str(value).strip()

    @field_validator("assigned_to", "deadline", mode="before")
    @classmethod
    def _optional(cls, value: Any) -> str | None:
        return _clean_optional(value)

    @field_validator("priority", mode="before")
    @classmethod
    def _priority(cls, value: Any) -> str:
        text = str(value or "medium").strip().lower()
        if text in {"high", "urgent", "critical", "p1"}:
            return "high"
        if text in {"low", "p3", "minor"}:
            return "low"
        return "medium"

    @field_validator("source_timestamp", mode="before")
    @classmethod
    def _timestamp(cls, value: Any) -> float | None:
        if value is None or value == "":
            return None
        if isinstance(value, (int, float)):
            return max(0.0, float(value))
        text = str(value).strip().strip("[]")
        parts = text.split(":")
        try:
            if len(parts) == 2:
                return int(parts[0]) * 60 + float(parts[1])
            if len(parts) == 3:
                return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
            return max(0.0, float(text))
        except ValueError:
            return None


class MeetingAnalysis(BaseModel):
    short_summary: str = ""
    detailed_summary: str = ""
    topics: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    key_points: list[str] = Field(default_factory=list)
    problems: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    announcements: list[str] = Field(default_factory=list)
    suggested_title: str | None = None
    category: str | None = None
    action_items: list[ExtractedActionItem] = Field(default_factory=list)

    @field_validator(
        "topics",
        "decisions",
        "key_points",
        "problems",
        "open_questions",
        "announcements",
        mode="before",
    )
    @classmethod
    def _lists(cls, value: Any) -> list[str]:
        return _to_str_list(value)

    @field_validator("suggested_title", "category", mode="before")
    @classmethod
    def _optional(cls, value: Any) -> str | None:
        result = _clean_optional(value)
        return result[:120] if result else None


ANALYSIS_SYSTEM_PROMPT = """You are VoxAI, an expert meeting analyst. You read a timestamped transcript of a \
real conversation and return structured meeting intelligence. Follow these rules exactly:
1. Use ONLY information present in the transcript. Never invent facts, names, dates or numbers.
2. Never invent an assignee. Set "assigned_to" to null unless a person is explicitly named as responsible.
3. Never invent a deadline. Set "deadline" to null unless a date or time frame is explicitly stated.
4. "source_timestamp" must be the start time in seconds of the transcript line where the task is mentioned, \
or null when it cannot be located.
5. Text may be in any language (English, Malayalam, Hindi, Tamil, mixed). Write all output fields in English.
6. Empty categories must be empty arrays. Do not add commentary.
Return ONLY a valid JSON object with this exact shape:
{
  "short_summary": "2-3 sentence overview",
  "detailed_summary": "3-6 paragraph detailed summary covering context, discussion flow and outcome",
  "topics": ["main discussion topic"],
  "key_points": ["important point discussed"],
  "decisions": ["decision that was actually made"],
  "problems": ["problem or concern raised"],
  "open_questions": ["question that was left unresolved"],
  "announcements": ["important announcement made"],
  "suggested_title": "short specific meeting title",
  "category": "one of: team-standup, client-call, interview, sales, planning, review, brainstorming, support, lecture, other",
  "action_items": [
    {
      "title": "concise task title",
      "description": "what needs to be done, based only on the transcript",
      "assigned_to": "explicitly named person or null",
      "deadline": "explicitly stated deadline or null",
      "priority": "low | medium | high",
      "source_timestamp": 0
    }
  ]
}"""


def transcript_for_analysis(segments: list, speakers: dict[str, str]) -> str:
    lines = build_transcript_lines(segments, speakers)
    text = "\n".join(lines)
    if len(text) > MAX_TRANSCRIPT_CHARS:
        head = MAX_TRANSCRIPT_CHARS - 6000
        text = text[:head] + "\n[... middle of transcript omitted for length ...]\n" + text[-5000:]
    return text


def analyze_transcript(llm: LLMProvider, transcript_text: str) -> MeetingAnalysis:
    if not transcript_text.strip():
        raise LLMError("Cannot analyse an empty transcript.")
    user_prompt = (
        "Analyse this transcript and return the JSON object described in the instructions.\n\n"
        f"TRANSCRIPT (timestamps are [MM:SS]):\n{transcript_text}"
    )
    raw = llm.complete(system=ANALYSIS_SYSTEM_PROMPT, user=user_prompt, json_mode=True, max_tokens=3000)
    data = extract_json(raw)
    try:
        analysis = MeetingAnalysis.model_validate(data)
    except Exception as exc:  # noqa: BLE001
        raise LLMError(f"The model returned an incomplete analysis: {exc}") from exc
    if not analysis.short_summary:
        analysis.short_summary = _fallback_short_summary(analysis)
    if not analysis.detailed_summary:
        analysis.detailed_summary = analysis.short_summary
    # Keep the source timestamps inside the recording bounds.
    analysis.action_items = [item for item in analysis.action_items if item.title.strip()]
    return analysis


def _fallback_short_summary(analysis: MeetingAnalysis) -> str:
    if analysis.key_points:
        return analysis.key_points[0]
    if analysis.topics:
        return "Discussion of " + ", ".join(analysis.topics[:3]) + "."
    return "No summary text was generated."


__all__ = [
    "ExtractedActionItem",
    "MeetingAnalysis",
    "analyze_transcript",
    "transcript_for_analysis",
    "format_timestamp",
]
