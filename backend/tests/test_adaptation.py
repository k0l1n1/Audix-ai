import pytest

from app.services.adaptation import adapt, fit_history, train
from app.services.transcription.base import TranscriptSegmentData, WordData
from app.services.transcription.checkpoints import TURBO, checkpoint
from app.db.database import SessionLocal
from app.db.models import Recording, TranscriptSegment, User


def example(probability=.4, previous="Install"):
    text = previous + " Kubernetis."
    return TranscriptSegmentData(0, 1, text, [
        WordData(0, .4, previous, .97), WordData(.4, 1, " Kubernetis.", probability)])


def test_requires_agreement_context_and_uncertainty():
    a = ("a", "Install Kubernetis now", "Install Kubernetes now")
    b = ("b", "Install Kubernetis again", "Install Kubernetes again")
    assert not train([a, a])
    model = train([a, b])
    seg = example()
    assert adapt(seg, model)
    assert seg.text == "Install Kubernetes."
    assert seg.first_pass == "Install Kubernetis."
    assert not adapt(seg, model)
    assert not adapt(example(.94), model)
    assert not adapt(example(previous="Remove"), model)
    assert not adapt(example(), train([a, b, ("c", a[1], a[1])]))


@pytest.mark.parametrize("raw,edited", [
    ("offer fifteen", "offer fifty"),
    ("price 14000", "price 15000"),
    ("This never happens", "This ever happens"),
    ("We like two", "They love two"),
])
def test_reject_unsafe_examples(raw, edited):
    assert not train([(x, raw, edited) for x in ("a", "b")])


def test_scope_and_forgetting():
    with SessionLocal() as db:
        db.add_all([User(id=k, email=k+"@example.org") for k in ["aa", "bb"]])
        db.flush()
        for rid, owner, language, source in [
            ("current", "aa", "en", "user"), ("first", "aa", "en", "user"),
            ("foreign", "bb", "en", "user"), ("other", "aa", "hi", "user"),
            ("ai", "aa", "en", "proofread"),
        ]:
            rec = Recording(id=rid, user_id=owner, language=language, status="completed")
            rec.segments = [TranscriptSegment(raw_text="Install Kubernetis", original_text="Install Kubernetes",
                                              correction_source=source)]
            db.add(rec)
        db.commit()
        current = db.get(Recording, "current")
        assert not fit_history(db, current)
        edited = db.get(Recording, "ai").segments[0]
        edited.correction_source = "user"
        db.flush()
        assert adapt(example(), fit_history(db, current))
        db.delete(edited)
        db.flush()
        assert not fit_history(db, current)


def test_checkpoint_refuses_bad_weights(tmp_path, monkeypatch):
    import huggingface_hub
    (tmp_path / "model.bin").write_bytes(b"invalid")
    monkeypatch.setattr(huggingface_hub, "snapshot_download", lambda *a, **kw: str(tmp_path))
    assert checkpoint("small") == "small"
    with pytest.raises(ValueError, match="Unexpected"):
        checkpoint(TURBO)


def test_stereo_split_preserves_overlapping_words(tmp_path, monkeypatch):
    import shutil
    import struct
    import wave
    from app.core.config import settings
    from app.services.audio import separate_call_channels
    from app.services.pipeline import _transcribe_channels
    from app.services.transcription.base import TranscriptionResult

    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        pytest.skip("needs FFmpeg")
    monkeypatch.setattr(settings, "audio_preprocess", False)
    monkeypatch.setattr(settings, "audio_denoise", False)
    source = tmp_path / "call.wav"
    with wave.open(str(source), "wb") as audio:
        audio.setparams((2, 2, 16000, 0, "NONE", ""))
        audio.writeframes(struct.pack("<hh", 200, -600) * 16000)
    tracks = separate_call_channels(source, tmp_path)
    assert len(tracks) == 2
    assert separate_call_channels(tracks[0], tmp_path) == []

    class Provider:
        name = "faster_whisper"

        def transcribe(self, path, **kwargs):
            with wave.open(path) as audio:
                sample, = struct.unpack("<h", audio.readframes(1))
            return TranscriptionResult([TranscriptSegmentData(0, 1, str(sample))], "en", 1)

    result, turns, _ = _transcribe_channels(Provider(), tracks, None, None)
    assert [s.text for s in result.segments] == ["200", "-600"]
    assert [s.speaker_label for s in result.segments] == [t.speaker for t in turns]
    assert len({t.speaker for t in turns}) == 2
    assert result.duration == 1


def test_turbo_profile_uses_bounded_decoding(monkeypatch):
    from types import SimpleNamespace
    from app.services.transcription.faster_whisper_provider import FasterWhisperProvider

    options = {}
    def run(audio, **kwargs):
        options.update(kwargs)
        return [], SimpleNamespace(language="hi", duration=2)

    provider = FasterWhisperProvider(model_name=TURBO, beam_size=3)
    monkeypatch.setattr(provider, "_load", lambda: SimpleNamespace(transcribe=run))
    provider.transcribe("test.wav", language="hi")
    assert options["temperature"] == 0.0
    assert options["word_timestamps"] and options["beam_size"] == 3
    assert options["language"] == "hi"


def test_alternate_pass_lazy_and_safe_failure(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from app.core.config import settings
    from app.services import quality
    from tests.support import make_wav_bytes

    path = tmp_path / "sample.wav"
    path.write_bytes(make_wav_bytes(2))
    calls = []
    def decode(pcm, **kwargs):
        calls.append(kwargs["beam_size"])
        raise OSError("offline")

    monkeypatch.setattr(settings, "whisper_retry_model", TURBO)
    monkeypatch.setattr(quality, "get_retry_provider", lambda name: SimpleNamespace(transcribe_pcm=decode))
    provider = SimpleNamespace(name="faster_whisper", model_name="small")
    seg = TranscriptSegmentData(0, 1.5, "Keep my words", [
        WordData(i / 2, (i + 1) / 2, w, .99) for i, w in enumerate(["Keep", " my", " words"])])
    quality.retry_uncertain(provider, path, [seg], "en", None)
    assert not calls
    for word in seg.words:
        word.probability = .4
    quality.retry_uncertain(provider, path, [seg], "en", None)
    assert calls == [3] and seg.text == "Keep my words" and seg.first_pass is None


def test_interrupted_eval_preserves_finished_clips(tmp_path, monkeypatch):
    import json
    from scripts import eval_wer
    from app.services import audio
    from app.services.transcription.faster_whisper_provider import FasterWhisperProvider
    from app.services.transcription.base import TranscriptionResult

    for name in ("a", "b"):
        (tmp_path / f"{name}.wav").touch()
        (tmp_path / f"{name}.txt").write_text("hello")
    monkeypatch.setattr(audio, "convert_to_wav", lambda path, *args, **kwargs: path)
    monkeypatch.setattr(audio, "probe_duration", lambda path: 1)
    result = TranscriptionResult([TranscriptSegmentData(0, 1, "hello")], "en", 1)
    answers = iter([result])
    monkeypatch.setattr(FasterWhisperProvider, "transcribe", lambda *a, **kw: next(answers))
    report = tmp_path / "scores.json"
    partial = tmp_path / "scores.json.partial.jsonl"
    args = ["--data-dir", str(tmp_path), "--report", str(report)]
    with pytest.raises(StopIteration):
        eval_wer.main(args)
    assert json.loads(partial.read_text())["clip"] == "a.wav"
    assert not report.exists()
    answers = iter([result, result])
    assert eval_wer.main(args) == 0
    assert len(json.loads(report.read_text())) == 2
    assert not partial.exists()


def test_accuracy_launcher_preserves_provider_configuration():
    from scripts.start_accuracy import profile
    from app.core.config import Settings
    from app.services.transcription.faster_whisper_provider import resolve_language

    for english in (True, False):
        values = profile(english)
        config = Settings(**{k.lower(): v for k, v in values.items()})
        assert not any(k.startswith(("SUMMARY_", "LLM_", "EMBEDDING_")) for k in values)
        assert config.whisper_provider == "faster_whisper"
        assert config.whisper_model == TURBO and config.whisper_beam_size == 3
        assert config.whisper_live_window_seconds == 8
        assert resolve_language(config.whisper_model, None, config.whisper_language) == ("en" if english else None)
        if not english:
            assert resolve_language(config.whisper_live_model, "hi", config.whisper_language) == "hi"
