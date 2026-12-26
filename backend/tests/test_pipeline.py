from __future__ import annotations

import pytest
from sqlalchemy import select

from app.db.database import SessionLocal
from app.db.models import ActionItem, MeetingSummary, Recording, Speaker, TranscriptSegment
from app.services.diarization.base import DiarizationTurn
from app.services.pipeline import PipelineDeps, run_pipeline
from app.storage.base import LocalStorage
from tests.support import TMP_ROOT, upload_recording
from tests.fakes import FakeDiarizer, FakeEmbedder, FakeLLM, FakeTranscriber


def _deps(**overrides) -> PipelineDeps:
    return PipelineDeps(
        transcriber=overrides.get("transcriber", FakeTranscriber()),
        diarizer=overrides.get("diarizer", FakeDiarizer()),
        llm=overrides.get("llm", FakeLLM()),
        embedder=overrides.get("embedder", FakeEmbedder()),
        storage=overrides.get("storage", LocalStorage(TMP_ROOT / "uploads")),
    )


@pytest.fixture()
def no_ffmpeg(monkeypatch):
    """Audio conversion is not needed for fake providers; skip ffmpeg in tests."""
    import app.services.pipeline as pipeline_module

    def fake_convert(src, dst, sample_rate=16000):
        from pathlib import Path

        path = Path(dst)
        path.write_bytes(Path(src).read_bytes())
        return path

    monkeypatch.setattr(pipeline_module, "convert_to_wav", fake_convert)
    monkeypatch.setattr(pipeline_module, "probe_duration", lambda p: 8.0)


def _create_recording(client, auth, wav_bytes, **form) -> str:
    return upload_recording(client, auth, wav_bytes, **form)["id"]


def test_full_pipeline_produces_transcript_speakers_summary_and_actions(client, auth, wav_bytes, no_ffmpeg):
    rid = _create_recording(client, auth, wav_bytes, title="Untitled recording")
    run_pipeline(rid, deps=_deps())

    detail = client.get(f"/api/recordings/{rid}", headers=auth).json()
    assert detail["status"] == "completed"
    assert detail["progress"] == 100
    assert detail["error"] is None
    assert detail["language"] == "en"
    assert detail["title"] == "Release Plan Review"  # AI title applied to the default title
    assert detail["category"] == "planning"
    assert len(detail["segments"]) == 3
    assert len(detail["speakers"]) == 2
    assert {s["speaker_label"] for s in detail["speakers"]} == {"Speaker 1", "Speaker 2"}
    assert detail["word_count"] > 10

    speaker_names = {s["id"]: s["speaker_label"] for s in detail["speakers"]}
    labels = [speaker_names[seg["speaker_id"]] for seg in detail["segments"]]
    assert labels == ["Speaker 1", "Speaker 2", "Speaker 2"]

    summary = detail["summary"]
    assert summary is not None
    assert "release plan" in summary["short_summary"].lower()
    assert summary["decisions"] == ["Move the launch to next month"]
    assert summary["topics"] == ["Release planning", "Budget"]

    actions = detail["action_items"]
    assert len(actions) == 2
    first = next(a for a in actions if a["title"] == "Prepare the launch checklist")
    assert first["assigned_to"] == "Priya" and first["deadline"] == "Friday"
    second = next(a for a in actions if a["title"] == "Clarify the launch budget")
    assert second["assigned_to"] is None and second["deadline"] is None  # never invented
    assert all(a["status"] == "pending" for a in actions)


def test_pipeline_embeddings_are_stored(client, auth, wav_bytes, no_ffmpeg):
    rid = _create_recording(client, auth, wav_bytes)
    run_pipeline(rid, deps=_deps())
    with SessionLocal() as db:
        segments = list(db.scalars(select(TranscriptSegment).where(TranscriptSegment.recording_id == rid)))
    assert len(segments) == 3
    assert all(seg.embedding is not None and len(seg.embedding) == FakeEmbedder.dims for seg in segments)


def test_pipeline_translates_to_target_language(client, auth, wav_bytes, no_ffmpeg):
    rid = _create_recording(client, auth, wav_bytes, language="en", target_language="Malayalam")
    llm = FakeLLM()
    run_pipeline(rid, deps=_deps(llm=llm))
    detail = client.get(f"/api/recordings/{rid}", headers=auth).json()
    assert all(seg["translated_text"].startswith("[ml]") for seg in detail["segments"])
    assert all(seg["original_text"] for seg in detail["segments"])  # original preserved
    assert any("Target language: Malayalam" in p for p in llm.prompts)


def test_pipeline_skips_translation_when_target_matches_source(client, auth, wav_bytes, no_ffmpeg):
    rid = _create_recording(client, auth, wav_bytes, language="en", target_language="English")
    run_pipeline(rid, deps=_deps())
    detail = client.get(f"/api/recordings/{rid}", headers=auth).json()
    assert all(seg["translated_text"] is None for seg in detail["segments"])


def test_pipeline_falls_back_to_single_speaker_when_diarization_fails(client, auth, wav_bytes, no_ffmpeg):
    rid = _create_recording(client, auth, wav_bytes)
    run_pipeline(rid, deps=_deps(diarizer=FakeDiarizer(fail=True)))
    detail = client.get(f"/api/recordings/{rid}", headers=auth).json()
    assert detail["status"] == "completed"
    assert [s["speaker_label"] for s in detail["speakers"]] == ["Speaker 1"]
    assert "Speaker detection was skipped" in detail["error"]


def test_pipeline_without_llm_generates_highlights(client, auth, wav_bytes, no_ffmpeg):
    rid = _create_recording(client, auth, wav_bytes)
    run_pipeline(rid, deps=_deps(llm=None, embedder=None))
    detail = client.get(f"/api/recordings/{rid}", headers=auth).json()
    assert detail["status"] == "completed"
    assert detail["summary"]["short_summary"].startswith("Transcript highlights")
    assert "[00:" in detail["summary"]["detailed_summary"]
    assert len(detail["segments"]) == 3
    assert not detail["action_items"]


def test_pipeline_llm_failure_keeps_transcript(client, auth, wav_bytes, no_ffmpeg):
    from app.services.llm.base import LLMError

    class FailingLLM(FakeLLM):
        def complete(self, **kwargs):
            raise LLMError("provider down")

    rid = _create_recording(client, auth, wav_bytes)
    run_pipeline(rid, deps=_deps(llm=FailingLLM()))
    detail = client.get(f"/api/recordings/{rid}", headers=auth).json()
    assert detail["status"] == "completed"
    assert "AI analysis failed" in detail["error"]
    assert detail["summary"]["short_summary"].startswith("Transcript highlights")
    assert len(detail["segments"]) == 3


def test_pipeline_marks_failed_when_no_speech(client, auth, wav_bytes, no_ffmpeg):
    rid = _create_recording(client, auth, wav_bytes)
    run_pipeline(rid, deps=_deps(transcriber=FakeTranscriber(segments=[])))
    detail = client.get(f"/api/recordings/{rid}", headers=auth).json()
    assert detail["status"] == "failed"
    assert "No speech" in detail["error"]


def test_pipeline_marks_failed_when_transcription_errors(client, auth, wav_bytes, no_ffmpeg):
    from app.services.transcription.base import TranscriptionError, TranscriptionProvider, TranscriptionResult

    class BrokenTranscriber(TranscriptionProvider):
        name = "broken"

        def transcribe(self, audio_path, **kwargs):
            raise TranscriptionError("model failed to load")

    rid = _create_recording(client, auth, wav_bytes)
    run_pipeline(rid, deps=_deps(transcriber=BrokenTranscriber()))
    detail = client.get(f"/api/recordings/{rid}", headers=auth).json()
    assert detail["status"] == "failed"
    assert "model failed to load" in detail["error"]


def test_pipeline_reprocess_replaces_segments_and_actions(client, auth, wav_bytes, no_ffmpeg):
    rid = _create_recording(client, auth, wav_bytes)
    run_pipeline(rid, deps=_deps())
    run_pipeline(rid, deps=_deps(transcriber=FakeTranscriber(language="hi")))
    with SessionLocal() as db:
        rec = db.get(Recording, rid)
        assert len(rec.segments) == 3
        assert len(rec.speakers) == 2
        assert db.scalars(select(ActionItem).where(ActionItem.recording_id == rid)).all().__len__() == 2
        summaries = db.scalars(select(MeetingSummary).where(MeetingSummary.recording_id == rid)).all()
        assert len(summaries) == 1
        speakers = db.scalars(select(Speaker).where(Speaker.recording_id == rid)).all()
        assert len(speakers) == 2
    detail = client.get(f"/api/recordings/{rid}", headers=auth).json()
    assert detail["language"] == "hi"


def test_assign_speakers_uses_overlap_and_nearest():
    from types import SimpleNamespace

    from app.services.diarization.base import assign_speakers

    segments = [
        SimpleNamespace(start=0.0, end=1.0),
        SimpleNamespace(start=1.2, end=2.0),
        SimpleNamespace(start=10.0, end=11.0),
    ]
    turns = [
        DiarizationTurn(0.0, 1.05, "Speaker 1"),
        DiarizationTurn(1.1, 3.0, "Speaker 2"),
    ]
    assert assign_speakers(segments, turns) == ["Speaker 1", "Speaker 2", "Speaker 2"]
    assert assign_speakers(segments, []) == ["Speaker 1", "Speaker 1", "Speaker 1"]
    assert assign_speakers([], turns) == []


def test_word_level_pipeline_keeps_speaker_and_confidence(client, auth, wav_bytes, no_ffmpeg):
    from app.services.transcription.base import TranscriptSegmentData, TranscriptionResult, WordData

    class WordProvider(FakeTranscriber):
        def transcribe(self, *args, **kwargs):
            return TranscriptionResult([TranscriptSegmentData(0, 4, "Ready? Yes.", [
                WordData(0, 2.5, "Ready?", .93), WordData(2.6, 4, " Yes.", .54)])], "en")

    rid = _create_recording(client, auth, wav_bytes)
    run_pipeline(rid, deps=_deps(transcriber=WordProvider()))
    detail = client.get(f"/api/recordings/{rid}", headers=auth).json()
    first, second = detail["segments"]
    assert first["speaker_id"] != second["speaker_id"]
    assert first["raw_text"] == "Ready?"
    assert second["raw_text"] == "Yes."
    assert second["confidence"] == .54


def test_regenerate_without_model_preserves_tasks(client, auth, wav_bytes, no_ffmpeg, monkeypatch):
    rid = _create_recording(client, auth, wav_bytes)
    run_pipeline(rid, deps=_deps())
    before = client.get(f"/api/recordings/{rid}", headers=auth).json()
    monkeypatch.setattr("app.api.routes.recordings.get_llm", lambda: None)
    monkeypatch.setattr("app.api.routes.recordings.get_embedder", lambda: None)
    response = client.post(f"/api/recordings/{rid}/analyze", headers=auth, json={})
    assert response.status_code == 200
    detail = response.json()
    assert detail["summary"]["short_summary"].startswith("Transcript highlights")
    assert detail["action_items"] == before["action_items"] != []


def test_refresh_preserves_completed_and_manual_tasks(client, auth, wav_bytes, no_ffmpeg, monkeypatch):
    rid = _create_recording(client, auth, wav_bytes)
    run_pipeline(rid, deps=_deps())
    before = client.get(f"/api/recordings/{rid}", headers=auth).json()
    task_id = before["action_items"][0]["id"]
    client.patch(f"/api/action-items/{task_id}", headers=auth, json={"status": "completed"})
    manual = client.post(f"/api/recordings/{rid}/action-items", headers=auth, json={"title": "My private note"}).json()
    monkeypatch.setattr("app.api.routes.recordings.get_llm", lambda: FakeLLM())
    res = client.post(f"/api/recordings/{rid}/analyze", headers=auth, json={})
    tasks = {t["id"]: t for t in res.json()["action_items"]}
    assert len(tasks) == 3
    assert tasks[task_id]["status"] == "completed"
    assert tasks[manual["id"]]["title"] == "My private note"


def test_invalid_refresh_retains_saved_report(client, auth, wav_bytes, no_ffmpeg, monkeypatch):
    rid = _create_recording(client, auth, wav_bytes)
    run_pipeline(rid, deps=_deps())
    before = client.get(f"/api/recordings/{rid}", headers=auth).json()
    monkeypatch.setattr("app.api.routes.recordings.get_llm", lambda: FakeLLM(analysis={}))
    res = client.post(f"/api/recordings/{rid}/analyze", headers=auth, json={})
    assert res.status_code == 503
    after = client.get(f"/api/recordings/{rid}", headers=auth).json()
    assert after["summary"] == before["summary"]
    assert after["action_items"] == before["action_items"]
