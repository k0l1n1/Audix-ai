from __future__ import annotations

import json
import math
import struct

import pytest

from app.services.live import LiveTranscriber, has_speech
from app.services.transcription.base import TranscriptSegmentData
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
    # Absolute segment (1.6 - 1.9) ... wait: start 0.5+0.1=0.6, end 0.9 -> fully committed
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


def test_websocket_live_transcription_flow(client, auth, monkeypatch):
    fake = FakeTranscriber(segments=[TranscriptSegmentData(0.1, 0.9, "hello from live audio")], language="en")
    monkeypatch.setattr("app.api.routes.ws.get_transcription_provider", lambda: fake)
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

    # Window started at 0 and the overlapping second window started at 1.5.
    assert [c["language"] for c in fake.calls][0] is None
    assert fake.calls[-1]["language"] == "en"


def test_websocket_rejects_invalid_token(client):
    with client.websocket_connect("/api/ws/transcribe?token=invalid") as socket:
        message = socket.receive_json()
        assert message["type"] == "error"
        assert "unauthorized" in message["message"].lower()
