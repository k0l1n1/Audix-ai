"""Processing pipeline: audio -> transcript -> speakers -> parallel(embeddings, translation, AI analysis)."""
from __future__ import annotations

import ctypes
import logging
import os
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import settings
from app.db.database import SessionLocal
from app.db.models import (
    ActionItem,
    MeetingSummary,
    Recording,
    Speaker,
    TranscriptSegment,
)
from app.services.adaptation import adapt, fit_history
from app.services.analysis import analyze_long_transcript
from app.services.audio import AudioError, convert_to_wav, probe_duration, separate_call_channels
from app.services.diarization.base import DiarizationTurn, SpeakerDiarizationProvider, assign_speakers, split_speaker_turns
from app.services.quality import retry_uncertain
from app.services.embeddings.base import EmbeddingError, EmbeddingProvider
from app.services.formatting import build_transcript_lines, format_timestamp, same_language
from app.services.analysis import MeetingAnalysis, analyze_transcript
from app.services.summary_checks import UnsupportedClaim, check_summary
from app.services.keyless import OllamaSummary, ranked_excerpts
from app.services.llm.base import LLMError, LLMProvider
from app.services.registry import get_providers
from app.services.transcription.base import (
    TranscriptionError,
    TranscriptionProvider,
    TranscriptionResult,
    build_transcription_prompt,
)
from app.services.proofread import proofread_texts
from app.services.translation import translate_texts
from app.storage.base import StorageBackend, StorageError, get_storage

logger = logging.getLogger(__name__)

DEFAULT_TITLE = "Untitled recording"
EMBED_BATCH = 64


class PipelineError(RuntimeError):
    pass


@dataclass
class PipelineDeps:
    transcriber: TranscriptionProvider
    diarizer: SpeakerDiarizationProvider
    llm: LLMProvider | None
    embedder: EmbeddingProvider | None
    storage: StorageBackend

    @classmethod
    def from_settings(cls) -> "PipelineDeps":
        providers = get_providers()
        return cls(
            transcriber=providers.transcriber,
            diarizer=providers.diarizer,
            llm=providers.llm,
            embedder=providers.embedder,
            storage=get_storage(),
        )


def compute_word_count(segments: list[TranscriptSegment]) -> int:
    return sum(len((s.original_text or "").split()) for s in segments)


def _set_progress(db: Session, rec: Recording, progress: int) -> None:
    rec.progress = progress
    db.commit()


def _compute_embeddings(texts: list[str], embedder: EmbeddingProvider | None) -> list[list[float]] | None:
    if embedder is None or not texts:
        return None
    vectors: list[list[float]] = []
    for start in range(0, len(texts), EMBED_BATCH):
        vectors.extend(embedder.embed(texts[start : start + EMBED_BATCH]))
    return vectors


def _embed_segments(segments: list[TranscriptSegment], embedder: EmbeddingProvider | None) -> None:
    if embedder is None or not segments:
        return
    try:
        vectors = _compute_embeddings([seg.original_text for seg in segments], embedder)
        if vectors is not None:
            for seg, vector in zip(segments, vectors):
                seg.embedding = vector
    except EmbeddingError as exc:
        logger.warning("Embedding generation failed; chat will use keyword search: %s", exc)
        for seg in segments:
            seg.embedding = None


def summarize(llm, segments, speakers, *, template="general"):
    """Return analysis, whether it is extractive, and an optional processing warning."""
    mode = settings.summary_mode
    warning = None
    excerpts = None
    try:
        if mode == "auto" and llm is not None:
            return analyze_long_transcript(llm, segments, speakers, template=template), False, None
        if mode == "ollama" or (mode == "auto" and settings.llm_provider.lower() not in {"none", "off", ""}):
            text = "\n".join(build_transcript_lines(segments, speakers))
            # Reserve room for instructions and output even for multilingual text.
            reduced = len(text.encode()) > 4400
            if reduced:
                excerpts = ranked_excerpts(segments, speakers)
                rows, selected = excerpts
                lines, remaining = [], 4400
                for i in selected:
                    size = len(rows[i][1].encode()) + 1
                    if size <= remaining:
                        lines.append(i)
                        remaining -= size
                text = "\n".join(rows[i][1] for i in sorted(lines))
            result = analyze_transcript(OllamaSummary(), text, template=template)
            check_summary(result, text)
            if reduced:
                result.short_summary = "From selected excerpts — " + result.short_summary
            return result, False, None
    except UnsupportedClaim:
        warning = "The generated summary contained an unsupported detail. Showing transcript highlights."
    except LLMError:
        logger.warning("Summary model unavailable or invalid. Using local transcript excerpts.")
        warning = "AI analysis failed. Showing local transcript excerpts instead."
    rows, selected = excerpts or ranked_excerpts(segments, speakers)
    short = " … ".join(rows[i][0] for i in sorted(selected[:2]))
    details = [rows[i][1] for i in sorted(selected[:7])]
    return MeetingAnalysis(short_summary="Transcript highlights — " + short,
                           detailed_summary="\n\n".join(details)), True, warning


def _apply_analysis(db: Session, rec: Recording, analysis, speakers: dict[str, str], *, extractive=False) -> None:  # noqa: ARG001
    summary = db.scalars(select_summary(rec.id)).first()
    if summary is None:
        summary = MeetingSummary(recording_id=rec.id)
        db.add(summary)
    summary.short_summary = analysis.short_summary
    summary.detailed_summary = analysis.detailed_summary
    summary.topics = analysis.topics
    summary.decisions = analysis.decisions
    summary.key_points = analysis.key_points
    summary.problems = analysis.problems
    summary.open_questions = analysis.open_questions
    summary.announcements = analysis.announcements

    if extractive:
        return  # Excerpts contain no task predictions. Preserve existing tasks.

    # Replace auto-extracted action items on (re)processing.
    db.execute(delete(ActionItem).where(ActionItem.recording_id == rec.id))
    max_time = max((s.end_time for s in rec.segments), default=None)
    for item in analysis.action_items:
        stamp = item.source_timestamp
        if stamp is not None and max_time is not None and stamp > max_time:
            stamp = None
        db.add(
            ActionItem(
                recording_id=rec.id,
                title=item.title[:300],
                description=item.description,
                assigned_to=item.assigned_to,
                deadline=item.deadline,
                priority=item.priority,
                status="pending",
                source_timestamp=stamp,
            )
        )
    if analysis.suggested_title and (not rec.title or rec.title == DEFAULT_TITLE):
        rec.title = analysis.suggested_title[:300]
    if analysis.category:
        rec.category = analysis.category


def select_summary(recording_id: str):
    return select(MeetingSummary).where(MeetingSummary.recording_id == recording_id)


def run_pipeline(
    recording_id: str,
    *,
    db_factory: sessionmaker | None = None,
    deps: PipelineDeps | None = None,
    translate: bool = True,
    analyze: bool = True,
) -> None:
    """Process one recording end-to-end. Safe to run in a background thread."""
    db_factory = db_factory or SessionLocal
    deps = deps or PipelineDeps.from_settings()

    with db_factory() as db:
        rec = db.get(Recording, recording_id)
        if rec is None:
            logger.warning("Recording %s not found, skipping pipeline", recording_id)
            return
    try:
        _process(recording_id, db_factory, deps, translate=translate, analyze=analyze)
    except Exception as exc:  # noqa: BLE001
        logger.exception("Pipeline failed for recording %s", recording_id)
        with db_factory() as db:
            rec = db.get(Recording, recording_id)
            if rec is not None:
                rec.status = "failed"
                rec.error = str(exc)[:1500] or exc.__class__.__name__
                rec.progress = 0
                db.commit()


def get_total_ram_gb() -> float | None:
    """Return total physical memory in GiB using OS stdlib primitives, or None if unavailable."""
    try:
        if sys.platform == "win32":
            class _MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MemoryStatusEx()
            stat.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return round(stat.ullTotalPhys / (1024 ** 3), 2)
        elif hasattr(os, "sysconf"):
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            if pages > 0 and page_size > 0:
                return round((pages * page_size) / (1024 ** 3), 2)
    except Exception:  # noqa: BLE001
        return None
    return None


def should_parallelize_diarization(ram_gb: float | None = None, *, cuda_available: bool | None = None) -> bool:
    """Run Whisper + pyannote concurrently only on CPU hosts with >= 12 GB RAM unless forced."""
    from app.services.transcription.faster_whisper_provider import resolve_device

    mode = (settings.parallel_diarization or "auto").strip().lower()
    if mode in {"false", "0", "no", "off"}:
        return False
    if resolve_device(settings.whisper_device, cuda_available=cuda_available) == "cuda":
        return False
    if mode in {"true", "1", "yes", "on"}:
        return True
    total_ram = get_total_ram_gb() if ram_gb is None else ram_gb
    return total_ram is None or total_ram >= 12.0


def _transcribe_and_diarize(
    wav_path: Path,
    *,
    deps: PipelineDeps,
    language: str | None,
    initial_prompt: str | None,
) -> tuple[object, list[DiarizationTurn], str | None]:
    """Run Whisper and diarization concurrently when diarization is active and CPU/RAM-safe."""
    use_diarizer = getattr(deps.diarizer, "name", "single") != "single"
    can_parallel = use_diarizer and should_parallelize_diarization()

    if can_parallel:
        with ThreadPoolExecutor(max_workers=2, thread_name_prefix="voxai-asr") as pool:
            t_fut = pool.submit(
                deps.transcriber.transcribe,
                str(wav_path),
                language=language,
                initial_prompt=initial_prompt,
            )
            d_fut = pool.submit(deps.diarizer.diarize, str(wav_path))
            transcription = t_fut.result()
            diar_warning: str | None = None
            turns: list[DiarizationTurn] = []
            try:
                turns = d_fut.result()
            except Exception as exc:  # noqa: BLE001
                logger.warning("Diarization failed: %s", exc)
                diar_warning = f"Speaker detection was skipped: {exc}"
            return transcription, turns, diar_warning

    transcription = deps.transcriber.transcribe(
        str(wav_path),
        language=language,
        initial_prompt=initial_prompt,
    )
    diar_warning = None
    turns = []
    try:
        turns = deps.diarizer.diarize(str(wav_path))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Diarization failed: %s", exc)
        diar_warning = f"Speaker detection was skipped: {exc}"
    return transcription, turns, diar_warning


def _transcribe_channels(
    provider: TranscriptionProvider, tracks: list[Path], language: str | None, prompt: str | None,
) -> tuple[TranscriptionResult, list[DiarizationTurn], str | None]:
    """Keep concurrent utterances intact and bind speakers to physical channels."""
    combined = TranscriptionResult(language=language, provider=provider.name)
    turns = []
    languages = set()
    for index, path in enumerate(tracks):
        result = provider.transcribe(str(path), language=language, initial_prompt=prompt)
        combined.duration = max(combined.duration, result.duration)
        if not result.segments:
            continue
        if result.language:
            languages.add(result.language)
        if settings.whisper_retry_uncertain:
            retry_uncertain(provider, path, result.segments, result.language, prompt)
        label = f"channel-{index}"
        for seg in result.segments:
            seg.speaker_label = label
            turns.append(DiarizationTurn(seg.start, seg.end, label))
        combined.segments.extend(result.segments)
    combined.segments.sort(key=lambda seg: seg.start)
    if len(languages) == 1:
        combined.language = next(iter(languages))
    return combined, turns, None


def _process(
    recording_id: str,
    db_factory: sessionmaker,
    deps: PipelineDeps,
    *,
    translate: bool,
    analyze: bool,
) -> None:
    with db_factory() as db:
        rec = db.get(Recording, recording_id)
        if rec is None:
            return
        rec.status = "processing"
        rec.progress = 5
        rec.error = None
        db.commit()

        warnings: list[str] = []

        try:
            audio_ctx = deps.storage.local_path(rec.audio_url)
        except (StorageError, Exception) as exc:  # noqa: BLE001
            raise PipelineError(f"Audio file is not available: {exc}") from exc

        with audio_ctx as audio_file, tempfile.TemporaryDirectory(prefix="voxai_") as tmp:
            try:
                tracks = []
                if settings.audio_separate_channels and deps.transcriber.name == "faster_whisper":
                    tracks = separate_call_channels(audio_file, Path(tmp))
                wav_path = tracks[0] if tracks else convert_to_wav(audio_file, Path(tmp) / "audio.wav")
            except AudioError as exc:
                raise PipelineError(str(exc)) from exc

            probed = probe_duration(wav_path)
            if probed > 0:
                rec.duration = probed

            # --- Speech recognition + speaker diarization ---
            prompt_hint = build_transcription_prompt(
                explicit_prompt=rec.initial_prompt,
                title=rec.title,
                folder_name=rec.folder.name if rec.folder else None,
                tags=list(rec.tags or []),
                speaker_names=[s.display_name for s in rec.speakers if s.display_name],
            )
            try:
                if tracks:
                    transcription, turns, diar_warning = _transcribe_channels(
                        deps.transcriber, tracks, rec.language, prompt_hint
                    )
                else:
                    transcription, turns, diar_warning = _transcribe_and_diarize(
                        wav_path, deps=deps, language=rec.language or None, initial_prompt=prompt_hint
                    )
            except TranscriptionError as exc:
                raise PipelineError(str(exc)) from exc

            if diar_warning:
                warnings.append(diar_warning)
            if transcription.language:
                rec.language = transcription.language.lower()[:16]
            if transcription.duration > 0:
                rec.duration = transcription.duration
            if not transcription.segments:
                raise PipelineError("No speech was detected in this audio.")
            _set_progress(db, rec, 50)

            segments_data = transcription.segments if tracks else split_speaker_turns(transcription.segments, turns)
            if settings.whisper_retry_uncertain and not tracks:
                retry_uncertain(deps.transcriber, wav_path, segments_data, rec.language, prompt_hint)

            spelling = {}
            if settings.whisper_learn_from_edits and deps.transcriber.name == "faster_whisper":
                spelling = fit_history(db, rec)

            # --- Persist speakers + segments (replace old ones on reprocess) ---
            db.execute(delete(TranscriptSegment).where(TranscriptSegment.recording_id == rec.id))
            db.execute(delete(Speaker).where(Speaker.recording_id == rec.id))
            db.flush()

            label_map: dict[str, str] = {}
            normalized: list[DiarizationTurn] = []
            for turn in turns:
                if turn.speaker not in label_map:
                    label_map[turn.speaker] = f"Speaker {len(label_map) + 1}"
                normalized.append(
                    DiarizationTurn(start=turn.start, end=turn.end, speaker=label_map[turn.speaker])
                )
            turns = normalized
            labels: list[str] = []
            for turn in turns:
                if turn.speaker not in labels:
                    labels.append(turn.speaker)
            if not labels:
                labels = ["Speaker 1"]
            speaker_rows: dict[str, Speaker] = {}
            for label in labels:
                row = Speaker(recording_id=rec.id, speaker_label=label)
                db.add(row)
                speaker_rows[label] = row
            db.flush()

            fallback = iter(assign_speakers([s for s in segments_data if not s.speaker_label], turns))
            assigned = [label_map[s.speaker_label] if s.speaker_label else next(fallback) for s in segments_data]
            segments: list[TranscriptSegment] = []
            for idx, (seg_data, label) in enumerate(zip(segments_data, assigned)):
                adapted = adapt(seg_data, spelling)
                speaker = speaker_rows.get(label) or speaker_rows[labels[0]]
                row = TranscriptSegment(
                    recording_id=rec.id,
                    speaker_id=speaker.id,
                    segment_index=idx,
                    start_time=round(max(0.0, seg_data.start), 3),
                    end_time=round(max(seg_data.start, seg_data.end), 3),
                    original_text=seg_data.text.strip(),
                    raw_text=seg_data.first_pass or seg_data.text.strip(),
                    correction_source="learned" if adapted else ("retry" if seg_data.first_pass else None),
                    confidence=seg_data.confidence,
                    language=rec.language,
                )
                db.add(row)
                segments.append(row)
            db.flush()
            rec.segments = segments  # type: ignore[assignment]
            rec.word_count = compute_word_count(segments)
            db.commit()
            _set_progress(db, rec, 60)

            speakers_map = {s.id: (s.display_name or s.speaker_label) for s in speaker_rows.values()}
            if settings.enable_llm_proofread and deps.llm is not None and segments:
                try:
                    corrected = proofread_texts(
                        deps.llm,
                        [s.original_text for s in segments],
                        context_hint=prompt_hint,
                    )
                    for seg, fixed in zip(segments, corrected):
                        if fixed != seg.original_text and seg.correction_source != "learned":
                            seg.correction_source = "proofread"
                            seg.original_text = fixed
                    rec.word_count = compute_word_count(segments)
                except LLMError as exc:
                    logger.warning("LLM proofreading skipped for %s: %s", recording_id, exc)
                    warnings.append(f"AI proofreading skipped: {exc}")

            texts = [s.original_text for s in segments]
            should_translate = bool(
                translate
                and rec.target_language
                and deps.llm is not None
                and not same_language(rec.language, rec.target_language)
            )
            # --- Run embeddings, translation, and AI analysis concurrently (DB writes happen back on this thread) ---
            with ThreadPoolExecutor(max_workers=3, thread_name_prefix="voxai-post") as pool:
                embed_fut = (
                    pool.submit(_compute_embeddings, texts, deps.embedder)
                    if deps.embedder is not None and texts
                    else None
                )
                trans_fut = (
                    pool.submit(translate_texts, deps.llm, texts, rec.target_language)  # type: ignore[arg-type]
                    if should_translate
                    else None
                )
                analysis_fut = (
                    pool.submit(summarize, deps.llm, segments, speakers_map)
                    if analyze
                    else None
                )

                if embed_fut is not None:
                    try:
                        vectors = embed_fut.result()
                        if vectors is not None:
                            for seg, vector in zip(segments, vectors):
                                seg.embedding = vector
                    except EmbeddingError as exc:
                        logger.warning("Embedding generation failed; chat will use keyword search: %s", exc)
                        for seg in segments:
                            seg.embedding = None

                if trans_fut is not None:
                    try:
                        translated = trans_fut.result()
                        for seg, text in zip(segments, translated):
                            seg.translated_text = text
                    except LLMError as exc:
                        logger.warning("Translation failed for %s: %s", recording_id, exc)
                        warnings.append(f"Translation failed: {exc}")

                if analysis_fut is not None:
                    try:
                        analysis, extractive, warning = analysis_fut.result()
                        if warning:
                            warnings.append(warning)
                        _apply_analysis(db, rec, analysis, speakers_map, extractive=extractive)
                    except LLMError as exc:
                        logger.warning("Analysis failed for %s: %s", recording_id, exc)
                        warnings.append(f"AI analysis failed: {exc}")

            _set_progress(db, rec, 95)

        rec.status = "completed"
        rec.progress = 100
        rec.error = "; ".join(warnings) if warnings else None
        db.commit()


def analyze_existing_recording(
    db: Session,
    rec: Recording,
    *,
    llm: LLMProvider | None,
    embedder: EmbeddingProvider | None = None,
    template: str = "general",
) -> None:
    """Re-run AI summary, action items, and missing embeddings on the existing edited transcript."""
    segments = sorted(rec.segments, key=lambda s: (s.start_time, s.segment_index))
    if not segments:
        raise PipelineError("This recording has no transcript segments to analyse.")

    speakers_map = {s.id: (s.display_name or s.speaker_label) for s in rec.speakers}
    missing_embed = [s for s in segments if not s.embedding]

    with ThreadPoolExecutor(max_workers=2, thread_name_prefix="voxai-analyze") as pool:
        analysis_fut = pool.submit(summarize, llm, segments, speakers_map, template=template)
        embed_fut = (
            pool.submit(_compute_embeddings, [s.original_text for s in missing_embed], embedder)
            if embedder is not None and missing_embed
            else None
        )
        analysis, extractive, warning = analysis_fut.result()
        if embed_fut is not None:
            try:
                vectors = embed_fut.result()
                if vectors is not None:
                    for seg, vector in zip(missing_embed, vectors):
                        seg.embedding = vector
            except EmbeddingError as exc:
                logger.warning("Embedding refresh skipped: %s", exc)

    _apply_analysis(db, rec, analysis, speakers_map, extractive=extractive)
    rec.word_count = compute_word_count(segments)
    rec.error = warning
    db.commit()


def proofread_existing_recording(
    db: Session,
    rec: Recording,
    *,
    llm: LLMProvider | None,
    embedder: EmbeddingProvider | None = None,
) -> int:
    """Fix ASR spelling/proper-noun errors on existing segments using recording metadata hints."""
    if llm is None:
        raise LLMError("Proofreading needs an LLM provider. Set LLM_API_KEY (or OPENAI_API_KEY) and LLM_PROVIDER.")
    segments = sorted(rec.segments, key=lambda s: (s.start_time, s.segment_index))
    if not segments:
        raise PipelineError("This recording has no transcript segments to proofread.")

    context_hint = build_transcription_prompt(
        explicit_prompt=rec.initial_prompt,
        title=rec.title,
        folder_name=rec.folder.name if rec.folder else None,
        tags=list(rec.tags or []),
        speaker_names=[s.display_name for s in rec.speakers if s.display_name],
    )
    segments_to_check = [s for s in segments if s.correction_source not in {"user", "learned"}]
    corrected = proofread_texts(llm, [s.original_text for s in segments_to_check], context_hint=context_hint)

    changed: list[TranscriptSegment] = []
    for seg, fixed in zip(segments_to_check, corrected):
        if fixed and fixed != seg.original_text:
            seg.raw_text = seg.raw_text or seg.original_text
            seg.correction_source = "proofread"
            seg.translated_text = None
            seg.embedding = None
            seg.original_text = fixed
            changed.append(seg)

    if changed and embedder is not None:
        try:
            vectors = _compute_embeddings([s.original_text for s in changed], embedder)
            if vectors is not None:
                for seg, vec in zip(changed, vectors):
                    seg.embedding = vec
        except EmbeddingError as exc:
            logger.warning("Embedding refresh skipped after proofread: %s", exc)

    rec.word_count = compute_word_count(segments)
    db.commit()
    return len(changed)


def translate_recording(
    db: Session,
    rec: Recording,
    target_language: str,
    *,
    llm: LLMProvider | None,
) -> int:
    """Translate existing transcript segments into target_language. Returns segment count."""
    if llm is None:
        raise LLMError("Translation needs an LLM provider. Set LLM_API_KEY (or OPENAI_API_KEY) and LLM_PROVIDER.")
    segments = sorted(rec.segments, key=lambda s: s.start_time)
    if not segments:
        raise PipelineError("This recording has no transcript to translate.")
    translated = translate_texts(llm, [s.original_text for s in segments], target_language)
    for seg, text in zip(segments, translated):
        seg.translated_text = text
    rec.target_language = target_language
    db.commit()
    return len(segments)


__all__ = [
    "PipelineDeps",
    "PipelineError",
    "analyze_existing_recording",
    "compute_word_count",
    "proofread_existing_recording",
    "run_pipeline",
    "translate_recording",
    "format_timestamp",
]
