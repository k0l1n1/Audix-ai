"""Retrieval-Augmented Generation chat over a single recording."""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, undefer

from app.db.models import ConversationMessage, Recording, Speaker, TranscriptSegment
from app.services.embeddings.base import EmbeddingError, EmbeddingProvider, cosine_similarity
from app.services.formatting import format_timestamp
from app.services.llm.base import LLMError, LLMProvider

logger = logging.getLogger(__name__)

DEFAULT_TOP_K = 6
STOPWORDS = {
    "the", "and", "for", "that", "this", "with", "what", "when", "where", "which", "who", "whom",
    "did", "does", "was", "were", "are", "about", "from", "have", "has", "had", "say", "said",
    "said", "they", "them", "their", "there", "then", "than", "into", "onto", "your", "you",
    "our", "was", "were", "will", "would", "could", "should", "can", "how", "why", "any", "all",
    "tell", "give", "summarise", "summarize", "conversation", "meeting", "recording", "please",
    "speaker", "mention", "mentioned", "discuss", "discussed", "explain",
}


@dataclass
class RetrievedSegment:
    segment: TranscriptSegment
    score: float


def _tokenize(text: str) -> list[str]:
    return [t for t in re.findall(r"[\w']+", text.lower(), flags=re.UNICODE) if len(t) > 2 and t not in STOPWORDS]


def _speaker_filter(question: str) -> str | None:
    match = re.search(r"speaker\s*(\d+)", question.lower())
    return f"Speaker {match.group(1)}" if match else None


def keyword_retrieve(segments: list[TranscriptSegment], question: str, top_k: int) -> list[RetrievedSegment]:
    tokens = _tokenize(question)
    wanted_speaker = _speaker_filter(question)
    scored: list[RetrievedSegment] = []
    for seg in segments:
        text = (seg.original_text or "").lower()
        tokens_hit = sum(1 for token in tokens if token in text)
        phrase_bonus = 2 if question.lower().strip("? ") in text and len(question) > 6 else 0
        speaker_bonus = 0
        if wanted_speaker and seg.speaker_id:
            speaker_bonus = 0  # resolved by caller when speakers are known
        scored.append(RetrievedSegment(segment=seg, score=float(tokens_hit + phrase_bonus + speaker_bonus)))
    scored.sort(key=lambda item: (-item.score, item.segment.start_time))
    if scored and scored[0].score > 0:
        return scored[:top_k]
    # No keyword hit: return the opening segments so the model still has context.
    return scored[:top_k]


def vector_retrieve(
    segments: list[TranscriptSegment],
    query_vector: list[float],
    top_k: int,
) -> list[RetrievedSegment]:
    scored = [
        RetrievedSegment(segment=seg, score=cosine_similarity(query_vector, seg.embedding or []))
        for seg in segments
    ]
    scored.sort(key=lambda item: (-item.score, item.segment.start_time))
    return scored[:top_k]


def retrieve_segments(
    db: Session,
    recording: Recording,
    question: str,
    *,
    embedder: EmbeddingProvider | None,
    top_k: int = DEFAULT_TOP_K,
) -> list[RetrievedSegment]:
    stmt = (
        select(TranscriptSegment)
        .where(TranscriptSegment.recording_id == recording.id)
        .order_by(TranscriptSegment.start_time)
    )
    if embedder is not None:
        stmt = stmt.options(undefer(TranscriptSegment.embedding))
    segments = list(db.scalars(stmt))
    if not segments:
        return []

    # Speaker-aware retrieval: for "What did Speaker 2 say about X?" search only that
    # speaker's segments when they exist (matched by label or renamed display name).
    wanted = _speaker_filter(question)
    pool = segments
    matching_ids: set[str] = set()
    if wanted:
        speaker_rows = {
            s.id: (s.display_name or s.speaker_label)
            for s in db.scalars(select(Speaker).where(Speaker.recording_id == recording.id))
        }
        matching_ids = {
            sid
            for sid, name in speaker_rows.items()
            if name.lower() == wanted.lower() or (sid or "").lower() == wanted.lower()
        }
        speaker_segments = [s for s in segments if s.speaker_id in matching_ids]
        if speaker_segments:
            pool = speaker_segments
        else:
            matching_ids = set()

    if embedder is not None and any(seg.embedding for seg in pool):
        try:
            query_vector = embedder.embed([question])[0]
            # On PostgreSQL with pgvector, push cosine distance into SQL via HNSW index.
            bind = db.get_bind()
            if bind is not None and bind.dialect.name == "postgresql":
                try:
                    dist = TranscriptSegment.embedding.cosine_distance(query_vector)
                    pg_stmt = select(TranscriptSegment).where(
                        TranscriptSegment.recording_id == recording.id,
                        TranscriptSegment.embedding.is_not(None),
                    )
                    if matching_ids:
                        pg_stmt = pg_stmt.where(TranscriptSegment.speaker_id.in_(matching_ids))
                    pg_rows = list(db.scalars(pg_stmt.order_by(dist).limit(top_k)))
                    if pg_rows:
                        return [
                            RetrievedSegment(
                                segment=row,
                                score=cosine_similarity(query_vector, row.embedding or []),
                            )
                            for row in pg_rows
                        ]
                except Exception as exc:  # noqa: BLE001
                    logger.debug("pgvector query fallback to Python cosine search: %s", exc)
            return vector_retrieve(pool, query_vector, top_k)
        except EmbeddingError as exc:
            logger.warning("Vector retrieval failed, using keyword retrieval: %s", exc)

    return keyword_retrieve(pool, question, top_k)


CHAT_SYSTEM_PROMPT = """You are VoxAI's meeting assistant. You answer questions about one \
recording using ONLY the transcript excerpts provided. Rules:
- Use only the excerpts. Do not use outside knowledge and do not guess.
- If the excerpts do not contain the answer, say clearly that the recording does not mention it.
- Cite the timestamp of every claim in square brackets, for example [01:23].
- Refer to people by their speaker names exactly as shown in the excerpts.
- Be concise and direct. Use short bullet points when listing items."""


def _context_block(retrieved: list[RetrievedSegment], speakers: dict[str, str]) -> str:
    lines: list[str] = []
    for item in retrieved:
        seg = item.segment
        who = speakers.get(seg.speaker_id or "", "Speaker")
        lines.append(f"[{format_timestamp(seg.start_time)}] {who}: {seg.original_text}")
        if seg.translated_text and seg.translated_text != seg.original_text:
            lines.append(f"    (translation: {seg.translated_text})")
    return "\n".join(lines)


def _citation(item: RetrievedSegment, speakers: dict[str, str]) -> dict:
    seg = item.segment
    return {
        "segment_id": seg.id,
        "start_time": seg.start_time,
        "end_time": seg.end_time,
        "speaker": speakers.get(seg.speaker_id or ""),
        "text": (seg.original_text or "")[:400],
    }


def answer_question(
    db: Session,
    recording: Recording,
    question: str,
    *,
    llm: LLMProvider | None,
    embedder: EmbeddingProvider | None,
    top_k: int = DEFAULT_TOP_K,
) -> tuple[str, list[dict], bool]:
    """Answer a question from the recording. Returns (answer, citations, used_llm)."""
    speakers = {
        s.id: (s.display_name or s.speaker_label)
        for s in db.scalars(select(Speaker).where(Speaker.recording_id == recording.id))
    }
    retrieved = retrieve_segments(db, recording, question, embedder=embedder, top_k=top_k)
    if not retrieved:
        return "This recording has no transcript yet. Wait for processing to finish, then ask again.", [], False

    citations = [_citation(item, speakers) for item in retrieved[: top_k]]

    if llm is None:
        excerpts = _context_block(retrieved[:3], speakers)
        answer = (
            "AI chat is not configured on this server (set LLM_API_KEY or OPENAI_API_KEY, and LLM_PROVIDER). "
            "Here are the transcript excerpts that best match your question:\n\n" + excerpts
        )
        return answer, citations, False

    history = list(
        db.scalars(
            select(ConversationMessage)
            .where(ConversationMessage.recording_id == recording.id)
            .order_by(ConversationMessage.created_at.desc())
            .limit(6)
        )
    )
    history.reverse()
    history_text = "\n".join(f"{m.role}: {m.content}" for m in history)
    context = _context_block(retrieved, speakers)
    user_prompt = (
        f"Recording title: {recording.title}\n"
        f"Recording language: {recording.language or 'unknown'}\n\n"
        f"TRANSCRIPT EXCERPTS:\n{context}\n\n"
    )
    if history_text:
        user_prompt += f"PREVIOUS CONVERSATION:\n{history_text}\n\n"
    user_prompt += f"QUESTION: {question}"
    try:
        answer = llm.complete(system=CHAT_SYSTEM_PROMPT, user=user_prompt, max_tokens=900).strip()
        used_llm = True
    except LLMError as exc:
        logger.warning("Chat LLM failed: %s", exc)
        answer = (
            "The AI assistant is temporarily unavailable. "
            "Here are the transcript excerpts that best match your question:\n\n"
            + _context_block(retrieved[:3], speakers)
        )
        used_llm = False
    return answer or "The assistant returned an empty answer.", citations, used_llm
