from __future__ import annotations

import json
import math
import struct

import pytest

from app.services.live import LiveTranscriber, _strip_repeated_prefix, has_speech
from app.services.transcription.base import TranscriptSegmentData
from app.services.transcription.faster_whisper_provider import (
    is_english_only_model,
    resolve_language,
)
from tests.fakes import FakeTranscriber


def _pcm(seconds: float, rate: int = 16000, amplitude: int = 6000) -> bytes:
    frames = bytearray()
    for i in range(int(seconds * rate)):
        frames += struct.pack("<h", int(amplitude * math.sin(2 * math.pi * 220 * i / rate)))
    return bytes(frames)


def _silence(seconds: float, rate: int = 16000) -> bytes:
    return b"\x00\x00" * int(seconds * rate)


def test_has_speech_detects_voice_and_silence():
    assert has_speech(_pcm(0.5)) is True
    assert has_speech(_silence(0.5)) is False
    assert has_speech(b"") is False


def test_live_transcriber_window_overlap_and_timestamps():
    transcriber = FakeTranscriber(segments=[TranscriptSegmentData(0.2, 1.2, "hello there")], language="en")
    live = LiveTranscriber(transcriber, sample_rate=16000, window_seconds=2.0, overlap_seconds=0.5)
    rate = 16000

    live.feed(_pcm(1.0))
    assert live.has_chunk() is False
    assert live.pop_chunk() is None

    live.feed(_pcm(1.0))  # total 2.0s -> first window ready
    assert live.has_chunk() is True
    pcm, start, end = live.pop_chunk()
    assert (start, end) == (0.0, 2.0)
    assert len(pcm) == 2 * rate * 2

    segments = live.transcribe_chunk(pcm, start, end)
    assert len(segments) == 1
    assert segments[0].start == 0.2 and segments[0].end == 1.2
    assert live.committed_until == 1.2
    assert live.detected_language == "en"

    # Next window starts 1.5s into the stream (2.0 - 0.5 overlap).
    live.feed(_pcm(1.5))
    pcm2, start2, end2 = live.pop_chunk()
    assert (start2, end2) == (1.5, 3.5)
    segments2 = live.transcribe_chunk(pcm2, start2, end2)
    # Segment (1.7 - 2.7) is new audio and must be reported with absolute timestamps.
    assert len(segments2) == 1
    assert segments2[0].start == 1.7
    assert segments2[0].end == 2.7
    assert live.committed_until == 2.7

    # The language is locked after first detection.
    assert transcriber.calls[-1]["language"] == "en"


def test_live_transcriber_drops_segments_inside_committed_audio():
    transcriber = FakeTranscriber(segments=[TranscriptSegmentData(0.1, 0.4, "dup")], language="en")
    live = LiveTranscriber(transcriber, sample_rate=16000, window_seconds=2.0, overlap_seconds=0.5)
    live.committed_until = 1.0
    # Window starts at 0.5, so the fake segment covers 0.6 - 0.9: fully committed.
    segments = live.transcribe_chunk(_pcm(2.0), 0.5, 2.5)
    assert segments == []


def test_flush_returns_tail_and_clears_buffer():
    live = LiveTranscriber(FakeTranscriber(), sample_rate=16000, window_seconds=4.0)
    live.feed(_pcm(1.0))
    tail = live.pop_flush_chunk()
    assert tail is not None
    pcm, start, end = tail
    assert start == 0.0 and round(end, 2) == 1.0
    assert len(pcm) == 32000
    assert live.pop_flush_chunk() is None


def test_live_transcriber_skips_trailing_overlap_until_next_window_or_final():
    transcriber = FakeTranscriber(segments=[TranscriptSegmentData(3.5, 3.9, "please transcribe")], language="en")
    live = LiveTranscriber(transcriber, sample_rate=16000, window_seconds=4.0, overlap_seconds=0.7)
    chunk = _pcm(4.0)
    # Mostly inside the 0.7s trailing overlap: held back for the next window.
    assert live.transcribe_chunk(chunk, 0.0, 4.0, final=False) == []
    assert live.committed_until == 0.0
    # Final flush keeps the same segment with absolute timestamps.
    flushed = live.transcribe_chunk(chunk, 0.0, 4.0, final=True)
    assert len(flushed) == 1
    assert flushed[0].start == 3.5 and flushed[0].end == 3.9
    assert _strip_repeated_prefix("", "please transcribe") == "please transcribe"


def test_live_transcriber_keeps_segments_that_cross_into_the_overlap():
    # A sentence that starts before the overlap must not be dropped, or its first words are lost.
    transcriber = FakeTranscriber(
        segments=[TranscriptSegmentData(0.2, 3.9, "Our customer retention rate increased")], language="en"
    )
    live = LiveTranscriber(transcriber, sample_rate=16000, window_seconds=4.0, overlap_seconds=0.7)
    segments = live.transcribe_chunk(_pcm(4.0), 0.0, 4.0, final=False)
    assert len(segments) == 1
    assert segments[0].text == "Our customer retention rate increased"
    assert segments[0].start == 0.2 and segments[0].end == 3.9
    assert live.committed_until == 3.9


def test_live_transcriber_removes_words_repeated_across_windows():
    transcriber = FakeTranscriber(
        segments=[TranscriptSegmentData(0.2, 0.9, "I just want to tell you that")], language="en"
    )
    live = LiveTranscriber(transcriber, sample_rate=16000, window_seconds=4.0, overlap_seconds=0.7)
    live.committed_until = 1.0
    live.last_text = "I just want"
    segments = live.transcribe_chunk(_pcm(4.0), 0.5, 4.5)
    assert len(segments) == 1
    assert segments[0].text == "to tell you that"
    assert segments[0].start == 0.7 and segments[0].end == 1.4
    # Live decoding asks for greedy decoding and no cross-window context.
    assert transcriber.calls[-1]["beam_size"] == 1
    assert transcriber.calls[-1]["condition_on_previous_text"] is False


def test_english_only_models_force_english_language():
    assert is_english_only_model("distil-small.en") is True
    assert is_english_only_model("small.en") is True
    assert is_english_only_model("distil-large-v3") is True
    assert is_english_only_model("large-v3") is False
    with pytest.raises(RuntimeError, match="English only"):
        resolve_language("distil-small.en", "hi", "en")
    assert resolve_language("distil-small.en", None, None) == "en"
    assert resolve_language("large-v3", "hi", "en") == "hi"
    assert resolve_language("large-v3", None, "en") == "en"
    assert resolve_language("large-v3", None, "") is None


class _FakeWhisperModel:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def transcribe(self, audio_path: str, **kwargs):
        from types import SimpleNamespace

        self.calls.append(kwargs)
        return iter([]), SimpleNamespace(language=kwargs.get("language"), duration=1.0)


def test_provider_applies_english_and_decode_settings():
    from app.services.transcription.faster_whisper_provider import FasterWhisperProvider

    model = _FakeWhisperModel()
    provider = FasterWhisperProvider(model_name="small.en")
    provider._model = model

    with pytest.raises(RuntimeError, match="English only"):
        provider.transcribe("audio.wav", language="hi")
    assert provider.transcribe("audio.wav", language="en").language == "en"
    call = model.calls[-1]
    assert call["language"] == "en"
    assert call["task"] == "transcribe"
    assert call["beam_size"] == 5
    assert call["condition_on_previous_text"] is True
    assert call["vad_filter"] is True
    assert call["vad_parameters"] == {"min_silence_duration_ms": 500}

    # Live windows request greedy decoding and no cross-window context.
    provider.transcribe("audio.wav", beam_size=1, condition_on_previous_text=False)
    call = model.calls[-1]
    assert call["beam_size"] == 1
    assert call["condition_on_previous_text"] is False

    # A multilingual model uses the requested language, then the configured default.
    multi = FasterWhisperProvider(model_name="large-v3", default_language="en")
    multi._model = model
    assert multi.transcribe("audio.wav").language == "en"
    assert model.calls[-1]["language"] == "en"
    assert multi.transcribe("audio.wav", language="hi").language == "hi"
    assert model.calls[-1]["language"] == "hi"


def test_gpu_switch_resolves_device_and_compute_type():
    from app.services.transcription.faster_whisper_provider import resolve_compute_type, resolve_device

    assert resolve_device("cpu", cuda_available=True) == "cpu"
    assert resolve_device("cuda", cuda_available=False) == "cuda"
    assert resolve_device("auto", cuda_available=True) == "cuda"
    assert resolve_device("auto", cuda_available=False) == "cpu"
    assert resolve_compute_type("cuda", "int8") == "float16"
    assert resolve_compute_type("cuda", "float16") == "float16"
    assert resolve_compute_type("cuda", "int8_float16") == "int8_float16"
    assert resolve_compute_type("cpu", "int8") == "int8"
    assert resolve_compute_type("cpu", "float16") == "int8"


def test_registry_separates_live_and_upload_models(monkeypatch):
    import app.services.registry as registry

    created: list[dict] = []

    class CaptureProvider:
        def __init__(self, **kwargs) -> None:
            created.append(kwargs)

    monkeypatch.setattr(registry, "FasterWhisperProvider", CaptureProvider)
    monkeypatch.setattr(registry.settings, "whisper_provider", "faster_whisper")
    monkeypatch.setattr(registry.settings, "whisper_model", "small.en")
    monkeypatch.setattr(registry.settings, "whisper_live_model", "base.en")
    monkeypatch.setattr(registry.settings, "whisper_language", "en")
    registry.reset_registry()
    try:
        registry.get_live_transcription_provider()
        registry.get_transcription_provider()
    finally:
        registry.reset_registry()

    assert created[0]["model_name"] == "base.en"
    assert created[0]["beam_size"] == 1
    assert created[0]["condition_on_previous_text"] is False
    assert created[0]["default_language"] == "en"
    assert created[1]["model_name"] == "small.en"
    assert created[1]["beam_size"] == 5
    assert created[1]["condition_on_previous_text"] is True


def test_websocket_live_transcription_flow(client, auth, monkeypatch):
    fake = FakeTranscriber(segments=[TranscriptSegmentData(0.1, 0.9, "hello from live audio")], language="en")
    monkeypatch.setattr("app.api.routes.ws.get_live_transcription_provider", lambda: fake)
    monkeypatch.setattr("app.api.routes.ws.has_voice_activity", lambda pcm, **kwargs: has_speech(pcm))
    token = auth["Authorization"].split(" ", 1)[1]
    url = f"/api/ws/transcribe?token={token}&language=auto&sample_rate=16000&window_seconds=2"

    with client.websocket_connect(url) as socket:
        ready = socket.receive_json()
        assert ready["type"] == "ready"
        assert ready["sample_rate"] == 16000
        assert ready["window_seconds"] == 2.0

        socket.send_text(json.dumps({"type": "ping"}))
        assert socket.receive_json()["type"] == "pong"

        socket.send_bytes(_pcm(2.2))
        events = []
        while True:
            event = socket.receive_json()
            events.append(event)
            if event["type"] == "segment":
                break
            assert event["type"] in {"language", "error"}
        segment = next(e for e in events if e["type"] == "segment")
        assert segment["text"] == "hello from live audio"
        assert segment["start"] == pytest.approx(0.1)
        assert segment["language"] == "en"

        socket.send_text(json.dumps({"type": "finalize"}))
        tail_events = []
        while True:
            event = socket.receive_json()
            tail_events.append(event)
            if event["type"] == "done":
                break
        assert tail_events[-1]["language"] == "en"

    # Window started at 0 and the overlapping second window started at 1.4.
    assert [c["language"] for c in fake.calls][0] is None
    assert fake.calls[-1]["language"] == "en"
    assert fake.calls[-1]["beam_size"] == 1


def test_live_transcriber_word_timestamps_and_rolling_prompt():
    from app.services.transcription.base import WordData

    class WordFakeTranscriber(FakeTranscriber):
        def __init__(self) -> None:
            super().__init__(language="en")
            self.prompts: list[str | None] = []
            self.turn = 0

        def transcribe_pcm(self, pcm, *, sample_rate=16000, language=None, initial_prompt=None, beam_size=None, condition_on_previous_text=None, word_timestamps=False):
            self.prompts.append(initial_prompt)
            self.turn += 1
            if self.turn == 1:
                segs = [
                    TranscriptSegmentData(
                        0.1,
                        3.8,
                        "Latency dropped to eighty milliseconds",
                        words=[
                            WordData(0.1, 0.7, "Latency"),
                            WordData(0.7, 1.3, " dropped"),
                            WordData(1.3, 1.6, " to"),
                            WordData(1.6, 3.0, " eighty"),
                            WordData(2.9, 3.8, " milliseconds"),  # inside trailing 1.2s overlap (>=2.8s)
                        ],
                    )
                ]
            else:
                segs = [
                    TranscriptSegmentData(
                        0.0,
                        1.8,
                        "80 milliseconds after streaming",
                        words=[
                            WordData(0.0, 0.4, "80"),
                            WordData(0.4, 1.0, " milliseconds"),
                            WordData(1.0, 1.3, " after"),
                            WordData(1.3, 1.8, " streaming"),
                        ],
                    )
                ]
            from app.services.transcription.base import TranscriptionResult

            return TranscriptionResult(segments=segs, language="en", duration=4.0, provider=self.name)

    fake = WordFakeTranscriber()
    live = LiveTranscriber(fake, sample_rate=16000, window_seconds=4.0, overlap_seconds=1.2, initial_prompt="VoxAI")

    first = live.transcribe_chunk(_pcm(4.0), 0.0, 4.0, final=False)
    assert len(first) == 1
    assert first[0].text == "Latency dropped to eighty"
    assert first[0].end == pytest.approx(3.0)

    # Window 2 starts at 2.8s: '80' (2.8..3.2) overlaps or matches 'eighty', and 'milliseconds after streaming' is cleanly kept.
    second = live.transcribe_chunk(_pcm(4.0), 2.8, 6.8, final=True)
    assert len(second) == 1
    assert second[0].text == "milliseconds after streaming"
    assert fake.prompts[0] == "VoxAI"
    assert "VoxAI" in (fake.prompts[1] or "") and "Latency dropped to eighty" in (fake.prompts[1] or "")


def test_websocket_rejects_invalid_token(client):
    with client.websocket_connect("/api/ws/transcribe?token=invalid") as socket:
        message = socket.receive_json()
        assert message["type"] == "error"
        assert "unauthorized" in message["message"].lower()


def test_very_quiet_windows_reach_the_speech_detector(monkeypatch):
    import faster_whisper.vad as vad
    from app.services.live import has_voice_activity

    calls = []
    def detector(samples, **kwargs):
        calls.append(len(samples))
        return [{"start": 0, "end": len(samples)}]

    monkeypatch.setattr(vad, "get_speech_timestamps", detector)
    quiet = _pcm(1, amplitude=35)
    assert not has_speech(quiet, threshold=40)
    assert has_voice_activity(quiet)
    assert not has_voice_activity(_silence(1))
    assert calls == [16000]
