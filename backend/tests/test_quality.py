from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, inspect, text

from app.core.config import settings
from app.db import database
from app.services import audio
from app.services.accuracy import char_error_rate, score
from app.services.diarization.base import DiarizationTurn, split_speaker_turns
from app.services.live import LiveTranscriber
from app.services.quality import retry_uncertain, safe_change
from app.services.transcription.base import (
    TranscriptSegmentData, TranscriptionResult, WordData, build_transcription_prompt,
)
from app.services.transcription.faster_whisper_provider import resolve_language
from tests.support import make_wav_bytes


@pytest.mark.parametrize("line", ["नमस्ते दुनिया", "സുഖമാണോ", "வணக்கம்", "你好", "مرحبا"])
def test_unicode_scoring(line):
    assert score(line, "wrong").wer > 0
    assert score(line, line).wer == 0
    assert char_error_rate(line, "") == 1


def test_silence_and_normalization():
    assert score("", "thank you").insertions == 2
    assert score("", "thank you").wer == 2
    assert char_error_rate("", "abc") == 3
    assert score("twenty five percent", "25%", normalize_numbers=True).wer == 0
    assert score("3.5", "3 5").wer > 0


def test_default_models_allow_detection_and_user_language():
    for model in (settings.whisper_model, settings.whisper_live_model):
        assert resolve_language(model, "ml", settings.whisper_language) == "ml"
        assert resolve_language(model, "auto", settings.whisper_language) is None


def test_shared_vocabulary(monkeypatch):
    monkeypatch.setattr(settings, "whisper_vocabulary", "Audix, audix, Kubernetes")
    assert build_transcription_prompt(explicit_prompt="Priya") == "Priya, Audix, Kubernetes"


def test_proofreading_preserves_facts():
    assert safe_change("Audix Ai.", "Audix AI!")
    assert not safe_change("Budget is fifteen thousand", "Budget is fifty thousand")
    assert not safe_change("The charge was $150.", "The charge was $1500.")
    assert not safe_change("Do not change it", "Do change it")
    assert not safe_change("There were 3.5 units", "There were 35 units")


def test_word_timing_handles_interruptions():
    seg = TranscriptSegmentData(0, 3, "Ready? Yes. Good.", [
        WordData(0, 1, "Ready?", .92), WordData(1, 1.5, " Yes.", .51), WordData(1.5, 3, " Good.", .91)])
    turns = [DiarizationTurn(0, 1, "A"), DiarizationTurn(1, 1.5, "B"), DiarizationTurn(1.5, 3, "A")]
    out = split_speaker_turns([seg], turns)
    assert [s.text for s in out] == ["Ready?", "Yes.", "Good."]
    assert out[1].confidence == .51
    seg.text += " Missing word"
    assert split_speaker_turns([seg], turns) == [seg]


def test_live_preserves_repetition_and_recovers_last_word():
    segments = [
        TranscriptSegmentData(1, 1.3, "No.", [WordData(1, 1.3, "No.")]),
        TranscriptSegmentData(1.6, 3.4, "No, wait.", [
            WordData(1.6, 1.9, " No,"), WordData(3, 3.4, " wait.", .95)])]
    fake = SimpleNamespace(transcribe_pcm=lambda *a, **kw: TranscriptionResult(segments))
    live = LiveTranscriber(fake, overlap_seconds=1.2)
    result = live.transcribe_chunk(b"x", 0, 4)
    assert [s.text for s in result] == ["No.", "No,"]
    segments.clear()
    assert live.transcribe_chunk(b"x", 2.8, 4, final=True)[0].text == "wait."
    assert not live.drain_pending()


@pytest.mark.parametrize("probability,accepted", [(.57, False), (.96, True)])
def test_retry_requires_improvement(tmp_path, probability, accepted):
    path = tmp_path / "sample.wav"
    path.write_bytes(make_wav_bytes(2))

    def segment(line, prob):
        return TranscriptSegmentData(0, 1.5, line, [
            WordData(i * .5, (i + 1) * .5, w, prob) for i, w in enumerate(line.split())])
    old = segment("Please call Pria", .55)
    new = segment("Please call Priya", probability)
    provider = SimpleNamespace(name="faster_whisper",
                               transcribe_pcm=lambda *a, **kw: TranscriptionResult([new]))
    retry_uncertain(provider, path, [old], "en", None)
    assert (old.text == new.text) is accepted
    assert old.first_pass == ("Please call Pria" if accepted else None)


def test_adaptive_audio_probe(monkeypatch):
    monkeypatch.setattr(audio, "_run", lambda *a, **kw: SimpleNamespace(returncode=0, stderr="mean_volume: -18.0 dB"))
    assert audio._well_leveled("sample.wav")
    assert "dynaudnorm" not in audio.build_preprocess_filter(level=False)


def test_sqlite_upgrade_is_idempotent(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'legacy.db'}")
    monkeypatch.setattr(database, "engine", engine)
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE recordings (id TEXT)"))
        conn.execute(text("CREATE TABLE transcript_segments (original_text TEXT)"))
        conn.execute(text("INSERT INTO transcript_segments VALUES ('existing')"))
    database._ensure_sqlite_columns()
    database._ensure_sqlite_columns()
    assert {"confidence", "raw_text", "correction_source"} <= {
        c["name"] for c in inspect(engine).get_columns("transcript_segments")}
    with engine.connect() as conn:
        assert conn.scalar(text("SELECT original_text FROM transcript_segments")) == "existing"


def test_unreliable_first_window_does_not_lock_language():
    result = TranscriptionResult([TranscriptSegmentData(0, 1, "Hello")], "es", language_probability=.36)
    live = LiveTranscriber(SimpleNamespace(transcribe_pcm=lambda *a, **kw: result))
    live.transcribe_chunk(b"x", 0, 4)
    assert live.detected_language is None
    result.language, result.language_probability = "en", .96
    live.transcribe_chunk(b"x", 3, 7)
    assert live.detected_language == "en"


def test_reject_mismatched_upload_before_processing(client, auth, wav_bytes, monkeypatch, queued):
    monkeypatch.setattr(settings, "whisper_model", "small.en")
    response = client.post("/api/recordings", headers=auth, data={"language": "ml"},
                           files={"file": ("test.wav", wav_bytes, "audio/wav")})
    assert response.status_code == 422
    assert "English only" in response.json()["detail"]
    assert not queued
