from __future__ import annotations

import pytest

from app.db.database import SessionLocal
from app.db.models import Recording
from app.services.chat import answer_question
from app.services.pipeline import run_pipeline
from app.storage.base import LocalStorage
from tests.support import TMP_ROOT, upload_recording
from tests.fakes import FakeDiarizer, FakeEmbedder, FakeLLM, FakeTranscriber


@pytest.fixture()
def processed(client, auth, wav_bytes, monkeypatch):
    import app.services.pipeline as pipeline_module

    monkeypatch.setattr(pipeline_module, "convert_to_wav", lambda src, dst, sample_rate=16000: _copy(src, dst))
    monkeypatch.setattr(pipeline_module, "probe_duration", lambda p: 8.0)
    deps = pipeline_module.PipelineDeps(
        transcriber=FakeTranscriber(),
        diarizer=FakeDiarizer(),
        llm=FakeLLM(),
        embedder=FakeEmbedder(),
        storage=LocalStorage(TMP_ROOT / "uploads"),
    )
    rec = upload_recording(client, auth, wav_bytes, title="Release review")
    run_pipeline(rec["id"], deps=deps)
    return rec["id"]


def _copy(src, dst):
    from pathlib import Path

    path = Path(dst)
    path.write_bytes(Path(src).read_bytes())
    return path


def test_chat_without_llm_returns_excerpts_and_citations(client, auth, processed, monkeypatch):
    monkeypatch.setattr("app.api.routes.chat.get_llm", lambda: None)
    monkeypatch.setattr("app.api.routes.chat.get_embedder", lambda: None)
    res = client.post(
        f"/api/recordings/{processed}/chat",
        headers=auth,
        json={"question": "What tasks were assigned?"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["used_llm"] is False
    assert len(body["citations"]) > 0
    assert "AI chat is not configured" in body["answer"]
    assert "Priya" in body["answer"]


def test_chat_with_llm_returns_answer_and_history(client, auth, processed, monkeypatch):
    llm = FakeLLM()
    monkeypatch.setattr("app.api.routes.chat.get_llm", lambda: llm)
    monkeypatch.setattr("app.api.routes.chat.get_embedder", lambda: None)
    res = client.post(
        f"/api/recordings/{processed}/chat",
        headers=auth,
        json={"question": "What did Speaker 2 say about the launch?"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["used_llm"] is True
    assert "[00:05]" in body["answer"]
    assert body["citations"]
    prompt = llm.prompts[-1]
    assert "TRANSCRIPT EXCERPTS" in prompt
    assert "Speaker 2" in prompt

    history = client.get(f"/api/recordings/{processed}/chat", headers=auth).json()
    assert [m["role"] for m in history] == ["user", "assistant"]
    assert history[1]["citations"]

    cleared = client.delete(f"/api/recordings/{processed}/chat", headers=auth)
    assert cleared.status_code == 200
    assert client.get(f"/api/recordings/{processed}/chat", headers=auth).json() == []


def test_chat_requires_auth_and_ownership(client, auth, other_auth, processed):
    assert client.post(f"/api/recordings/{processed}/chat", json={"question": "hi"}).status_code == 401
    assert (
        client.post(
            f"/api/recordings/{processed}/chat", headers=other_auth, json={"question": "hi"}
        ).status_code
        == 404
    )


def test_chat_on_unprocessed_recording_reports_no_transcript(client, auth, wav_bytes, monkeypatch):
    monkeypatch.setattr("app.api.routes.chat.get_llm", lambda: None)
    monkeypatch.setattr("app.api.routes.chat.get_embedder", lambda: None)
    rec = upload_recording(client, auth, wav_bytes)
    res = client.post(f"/api/recordings/{rec['id']}/chat", headers=auth, json={"question": "Summarise"})
    assert res.status_code == 200
    assert "no transcript" in res.json()["answer"].lower()


def test_retrieval_prefers_relevant_segments_and_speaker(processed):
    from app.db.database import SessionLocal
    from app.db.models import Recording
    from app.services.chat import retrieve_segments

    with SessionLocal() as db:
        rec = db.get(Recording, processed)
        hits = retrieve_segments(db, rec, "launch checklist budget", embedder=None, top_k=2)
        assert len(hits) == 2
        assert any("checklist" in h.segment.original_text or "budget" in h.segment.original_text for h in hits)

        from app.db.models import Speaker

        speaker_hits = retrieve_segments(db, rec, "What did Speaker 2 say about the budget?", embedder=None, top_k=2)
        assert len(speaker_hits) == 2
        # All returned segments must belong to Speaker 2.
        s2 = db.query(Speaker).filter(Speaker.recording_id == processed, Speaker.speaker_label == "Speaker 2").first()
        assert all(h.segment.speaker_id == s2.id for h in speaker_hits)
        # An unknown speaker falls back to the whole transcript.
        unknown_hits = retrieve_segments(db, rec, "What did Speaker 9 say?", embedder=None, top_k=2)
        assert len(unknown_hits) == 2

        vector_hits = retrieve_segments(db, rec, "budget question", embedder=FakeEmbedder(), top_k=3)
        assert len(vector_hits) == 3


def test_answer_question_handles_llm_error_gracefully(processed):
    from app.services.llm.base import LLMError, LLMProvider

    class Broken(LLMProvider):
        name = "broken"

        def complete(self, **kwargs):
            raise LLMError("rate limited")

    with SessionLocal() as db:
        rec = db.get(Recording, processed)
        answer, citations, used = answer_question(db, rec, "What decisions were made?", llm=Broken(), embedder=None)
    assert used is False
    assert citations
    assert "unavailable" in answer.lower()
