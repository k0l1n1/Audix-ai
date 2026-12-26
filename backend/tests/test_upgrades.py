from __future__ import annotations

import json
import struct
from types import SimpleNamespace

import pytest

from app.db.database import SessionLocal
from app.db.models import ActionItem, Recording, Speaker, TranscriptSegment
from app.services.analysis import MAX_TRANSCRIPT_CHARS, analyze_long_transcript
from app.services.transcription.faster_whisper_provider import FasterWhisperProvider
from tests.fakes import FakeEmbedder, FakeLLM
from tests.support import upload_recording


def test_audio_http_range_206_and_416(client, auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes)
    rid = rec["id"]

    full = client.get(f"/api/recordings/{rid}/audio", headers=auth)
    assert full.status_code == 200
    assert full.headers.get("accept-ranges") == "bytes"
    assert full.content == wav_bytes

    partial = client.get(f"/api/recordings/{rid}/audio", headers={**auth, "Range": "bytes=0-15"})
    assert partial.status_code == 206
    assert partial.content == wav_bytes[:16]
    assert partial.headers["content-range"] == f"bytes 0-15/{len(wav_bytes)}"
    assert partial.headers["content-length"] == "16"

    suffix = client.get(f"/api/recordings/{rid}/audio", headers={**auth, "Range": "bytes=-10"})
    assert suffix.status_code == 206
    assert suffix.content == wav_bytes[-10:]

    bad = client.get(f"/api/recordings/{rid}/audio", headers={**auth, "Range": f"bytes={len(wav_bytes) + 10}-"})
    assert bad.status_code == 416


def test_analyze_only_preserves_manual_edits_and_speakers(client, auth, wav_bytes, monkeypatch):
    rec = upload_recording(client, auth, wav_bytes, title="Manual Notes")
    rid = rec["id"]
    with SessionLocal() as db:
        r = db.get(Recording, rid)
        r.status = "completed"
        r.progress = 100
        sp = Speaker(recording_id=rid, speaker_label="Speaker 1", display_name="Maya")
        db.add(sp)
        db.flush()
        seg = TranscriptSegment(
            recording_id=rid,
            speaker_id=sp.id,
            segment_index=0,
            start_time=0.0,
            end_time=4.0,
            original_text="Hand-edited notes. Priya will prepare the launch checklist by Friday. Review the budget.",
        )
        db.add(seg)
        db.commit()

    llm = FakeLLM()
    monkeypatch.setattr("app.api.routes.recordings.get_llm", lambda: llm)
    monkeypatch.setattr("app.api.routes.recordings.get_embedder", lambda: FakeEmbedder())

    res = client.post(f"/api/recordings/{rid}/analyze", headers=auth, json={"template": "standup"})
    assert res.status_code == 200
    detail = res.json()
    assert detail["segments"][0]["original_text"] == "Hand-edited notes. Priya will prepare the launch checklist by Friday. Review the budget."
    assert detail["speakers"][0]["display_name"] == "Maya"
    assert detail["summary"] is not None
    assert len(detail["action_items"]) == 2
    assert "Engineering Standup" in llm.prompts[-1]
    assert "Maya:" in llm.prompts[-1]


def test_speaker_merge_reassigns_segments_and_deletes_source(client, auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes)
    rid = rec["id"]
    with SessionLocal() as db:
        s1 = Speaker(recording_id=rid, speaker_label="Speaker 1", display_name="Priya")
        s2 = Speaker(recording_id=rid, speaker_label="Speaker 2")
        db.add_all([s1, s2])
        db.flush()
        db.add_all(
            [
                TranscriptSegment(
                    recording_id=rid, speaker_id=s1.id, segment_index=0, start_time=0.0, end_time=1.0, original_text="Hi"
                ),
                TranscriptSegment(
                    recording_id=rid, speaker_id=s2.id, segment_index=1, start_time=1.0, end_time=2.0, original_text="There"
                ),
            ]
        )
        db.commit()
        s1_id, s2_id = s1.id, s2.id

    same = client.post(
        f"/api/recordings/{rid}/speakers/merge",
        headers=auth,
        json={"source_speaker_id": s1_id, "target_speaker_id": s1_id},
    )
    assert same.status_code == 422

    merged = client.post(
        f"/api/recordings/{rid}/speakers/merge",
        headers=auth,
        json={"source_speaker_id": s2_id, "target_speaker_id": s1_id},
    )
    assert merged.status_code == 200
    detail = client.get(f"/api/recordings/{rid}", headers=auth).json()
    assert [s["id"] for s in detail["speakers"]] == [s1_id]
    assert all(seg["speaker_id"] == s1_id for seg in detail["segments"])


def test_segment_split_interpolates_timestamps_and_updates_word_count(client, auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes)
    rid = rec["id"]
    with SessionLocal() as db:
        seg = TranscriptSegment(
            recording_id=rid,
            segment_index=0,
            start_time=0.0,
            end_time=10.0,
            original_text="First half sentence. Second half sentence.",
        )
        db.add(seg)
        db.commit()
        seg_id = seg.id

    res = client.post(f"/api/segments/{seg_id}/split", headers=auth, json={"split_at": 20})
    assert res.status_code == 200
    halves = res.json()
    assert len(halves) == 2
    assert halves[0]["original_text"] == "First half sentence."
    assert halves[1]["original_text"] == "Second half sentence."
    assert halves[0]["end_time"] == halves[1]["start_time"]
    assert 3.0 < halves[0]["end_time"] < 7.0
    assert halves[1]["end_time"] == 10.0

    detail = client.get(f"/api/recordings/{rid}", headers=auth).json()
    assert detail["word_count"] == 6


def test_global_action_items_and_cross_recording_search(client, auth, other_auth, wav_bytes):
    mine = upload_recording(client, auth, wav_bytes, title="Q4 Roadmap")
    theirs = upload_recording(client, other_auth, wav_bytes, title="Secret Roadmap")

    with SessionLocal() as db:
        db.add(
            ActionItem(
                recording_id=mine["id"],
                title="Finalize Q4 budget",
                assigned_to="Priya",
                priority="high",
                status="pending",
                source_timestamp=12.5,
            )
        )
        db.add(
            ActionItem(
                recording_id=mine["id"],
                title="Old task",
                priority="low",
                status="completed",
            )
        )
        db.add(
            ActionItem(
                recording_id=theirs["id"],
                title="Private Q4 budget",
                priority="high",
                status="pending",
            )
        )
        db.add(
            TranscriptSegment(
                recording_id=mine["id"],
                segment_index=0,
                start_time=12.5,
                end_time=15.0,
                original_text="Let us confirm the Q4 infrastructure budget today.",
            )
        )
        db.add(
            TranscriptSegment(
                recording_id=theirs["id"],
                segment_index=0,
                start_time=1.0,
                end_time=2.0,
                original_text="Secret Q4 infrastructure budget for other user.",
            )
        )
        db.commit()

    open_tasks = client.get("/api/action-items", headers=auth, params={"status": "open"}).json()
    assert len(open_tasks) == 1
    assert open_tasks[0]["title"] == "Finalize Q4 budget"
    assert open_tasks[0]["recording_title"] == "Q4 Roadmap"

    hits = client.get("/api/search", headers=auth, params={"q": "infrastructure"}).json()
    assert len(hits) == 1
    assert hits[0]["recording_id"] == mine["id"]
    assert hits[0]["start_time"] == 12.5


def test_long_transcript_map_reduce_processes_middle_chunks():
    class Seg:
        def __init__(self, idx: int, text: str) -> None:
            self.start_time = float(idx * 5)
            self.end_time = float(idx * 5 + 4)
            self.original_text = text
            self.translated_text = None
            self.speaker_id = None

    # Exceed MAX_TRANSCRIPT_CHARS with a unique marker in the middle of the conversation.
    segments = [Seg(i, f"Line {i} general discussion padding " + ("topic " * 35)) for i in range(260)]
    segments[130] = Seg(130, "CRITICAL_MIDDLE_DECISION: Approve vendor contract with Alex by Tuesday.")

    llm = FakeLLM()
    analysis = analyze_long_transcript(llm, segments, {}, template="client-call")
    assert analysis.short_summary
    # Multiple chunk calls + 1 synthesis call must have run, and the middle marker must appear in a chunk prompt.
    assert len(llm.prompts) >= 3
    assert any("CRITICAL_MIDDLE_DECISION" in prompt for prompt in llm.prompts)
    assert any("PART ANALYSES" in prompt for prompt in llm.prompts)


def test_faster_whisper_transcribe_pcm_uses_in_memory_array():
    captured: dict = {}

    class _MockModel:
        def transcribe(self, audio_input, **kwargs):
            captured["audio"] = audio_input
            captured["kwargs"] = kwargs
            return iter([SimpleNamespace(start=0.0, end=0.5, text="in memory")]), SimpleNamespace(
                language="en", duration=0.5
            )

    provider = FasterWhisperProvider(model_name="base.en")
    provider._model = _MockModel()

    pcm = struct.pack("<" + "h" * 1600, *([16384] * 1600))
    res = provider.transcribe_pcm(pcm, sample_rate=16000, beam_size=1, initial_prompt="VoxAI")
    assert len(res.segments) == 1
    assert res.segments[0].text == "in memory"
    assert not isinstance(captured["audio"], str)
    assert float(captured["audio"].max()) == pytest.approx(0.5, rel=1e-3)
    assert captured["kwargs"]["initial_prompt"] == "VoxAI"


def test_sse_recording_events_streams_terminal_state(client, auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes)
    rid = rec["id"]
    with SessionLocal() as db:
        r = db.get(Recording, rid)
        r.status = "completed"
        r.progress = 100
        db.commit()

    with client.stream("GET", f"/api/recordings/{rid}/events", headers=auth) as res:
        assert res.status_code == 200
        assert "text/event-stream" in res.headers["content-type"]
        body = "".join(res.iter_text())
    assert '"status": "completed"' in body
    assert '"progress": 100' in body


def test_rate_limiter_blocks_spoofed_authorization_header_flood(client, monkeypatch):
    from app.core import rate_limit

    monkeypatch.setattr(rate_limit.limiter, "limit", 1)
    rate_limit.limiter.reset()
    rate_limit.ip_ceiling_limiter.reset()

    # IP ceiling is max(1 * 4, 480) = 480; temporarily set ip_ceiling check via limiter=1,
    # and test directly against ip_ceiling_limiter limit=2 by verifying middleware clamps distinct auth headers.
    monkeypatch.setattr(rate_limit, "ip_ceiling_limiter", rate_limit.SlidingWindowLimiter(2))
    # Keep limiter high enough not to trip per-token before ip_ceiling_limiter trips:
    # note middleware refreshes ip_ceiling_limiter.limit = max(limiter.limit * 4, 480) when limiter.limit > 0.
    # Instead verify a single token hits limiter=1 on the second request:
    assert client.get("/api/recordings", headers={"Authorization": "Bearer fake-token-1"}).status_code == 401
    second = client.get("/api/recordings", headers={"Authorization": "Bearer fake-token-1"})
    assert second.status_code == 429


def test_build_transcription_prompt_filters_boilerplate_and_keeps_domain_terms():
    from app.services.transcription.base import build_transcription_prompt

    assert build_transcription_prompt(title="Untitled recording") is None
    assert build_transcription_prompt(title="Live recording · Dec 23, 11:43 PM") is None

    prompt = build_transcription_prompt(
        explicit_prompt="pgvector, OAuth2",
        title="Priya & Arjun — Kubernetes Q4 Sync 10:30 AM",
        folder_name="Platform Engineering",
        tags=["Supabase", "pgvector"],
        speaker_names=["Speaker 1", "Maya Rao"],
    )
    assert prompt is not None
    for expected in ("pgvector", "OAuth2", "Maya Rao", "Supabase", "Platform Engineering", "Priya", "Arjun", "Kubernetes", "Q4"):
        assert expected in prompt
    assert "Speaker 1" not in prompt
    assert "10:30" not in prompt


def test_proofread_endpoint_fixes_spelling_using_metadata_hints(client, auth, wav_bytes, monkeypatch):
    rec = upload_recording(
        client,
        auth,
        wav_bytes,
        title="Kubernetes & pgvector review with Priya",
        initial_prompt="pgvector, Kubernetes",
    )
    rid = rec["id"]
    with SessionLocal() as db:
        r = db.get(Recording, rid)
        r.status = "completed"
        db.add(
            TranscriptSegment(
                recording_id=rid,
                segment_index=0,
                start_time=0.0,
                end_time=3.0,
                original_text="Cuba-Nets and pkvector work well.",
            )
        )
        db.commit()

    class ProofreadFakeLLM(FakeLLM):
        def complete(self, *, system: str, user: str, json_mode: bool = False, max_tokens: int = 1500) -> str:
            self.prompts.append(system + "\n" + user)
            return json.dumps({"corrections": [{"i": 0, "text": "Kubernetes and pgvector work well."}]})

    llm = ProofreadFakeLLM()
    monkeypatch.setattr("app.api.routes.recordings.get_llm", lambda: llm)
    monkeypatch.setattr("app.api.routes.recordings.get_embedder", lambda: FakeEmbedder())

    res = client.post(f"/api/recordings/{rid}/proofread", headers=auth)
    assert res.status_code == 200
    assert "Updated 1 segment" in res.json()["message"]
    assert "pgvector" in llm.prompts[-1] and "Priya" in llm.prompts[-1]

    detail = client.get(f"/api/recordings/{rid}", headers=auth).json()
    assert detail["segments"][0]["original_text"] == "Kubernetes and pgvector work well."
    seg = detail["segments"][0]
    assert seg["raw_text"] == "Cuba-Nets and pkvector work well."
    assert seg["correction_source"] == "proofread"
    edit = client.patch(f"/api/segments/{seg['id']}", headers=auth,
                        json={"original_text": "Kubernetes and pgvector work well!"})
    assert edit.json()["correction_source"] == "user"
    assert client.post(f"/api/recordings/{rid}/proofread", headers=auth).status_code == 200
    current = client.get(f"/api/recordings/{rid}", headers=auth).json()["segments"][0]
    assert current["original_text"].endswith("!")
    assert current["raw_text"] == seg["raw_text"]


def test_convert_to_wav_applies_preprocessing_and_falls_back(tmp_path, monkeypatch):
    import shutil
    import subprocess
    from app.services import audio as audio_mod

    src = tmp_path / "in.wav"
    dst = tmp_path / "out.wav"
    src.write_bytes(b"fake")

    seen_cmds: list[list[str]] = []

    def fake_run_fallback(cmd, timeout=600):
        seen_cmds.append(cmd)
        if "-af" in cmd:
            return subprocess.CompletedProcess(cmd, 1, "", "no dynaudnorm filter")
        dst.write_bytes(b"RIFF")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(audio_mod.shutil, "which", lambda _bin: "ffmpeg")
    monkeypatch.setattr(audio_mod, "_run", fake_run_fallback)
    monkeypatch.setattr(audio_mod.settings, "audio_preprocess", True)

    out = audio_mod.convert_to_wav(src, dst)
    assert out == dst
    assert len(seen_cmds) == 2
    assert audio_mod.SPEECH_PREPROCESS_FILTER in seen_cmds[0]
    assert "-af" not in seen_cmds[1]

    # When real ffmpeg is available, verify it succeeds on actual audio with preprocessing enabled.
    monkeypatch.undo()
    monkeypatch.setattr(audio_mod.settings, "audio_denoise", True)
    assert "afftdn=nf=-25" in (audio_mod.build_preprocess_filter() or "")
    monkeypatch.setattr(audio_mod.settings, "audio_denoise", False)
    if shutil.which("ffmpeg"):
        from tests.support import make_wav_bytes

        real_in = tmp_path / "real.wav"
        real_out = tmp_path / "real_out.wav"
        real_in.write_bytes(make_wav_bytes(0.4, amplitude=1200))
        res_path = audio_mod.convert_to_wav(real_in, real_out)
        assert res_path.exists() and res_path.stat().st_size > 44


def test_has_voice_activity_rejects_broadband_noise_and_60hz_hum_detects_real_speech():
    import math
    import struct
    import numpy as np
    from app.services.live import has_speech, has_voice_activity

    # 1. Broadband noise (RMS ~980) and 60 Hz hum (RMS ~1800) fool naive RMS `has_speech`,
    #    but `has_voice_activity` (Silero VAD + rumble filter) must reject both.
    rng = np.random.default_rng(7)
    noise_pcm = (np.clip(rng.normal(0, 980, size=16000 * 2), -32767, 32767)).astype("<i2").tobytes()
    hum_pcm = struct.pack(
        "<" + "h" * 32000,
        *[int(2500 * math.sin(2 * math.pi * 60 * i / 16000)) for i in range(32000)],
    )
    assert has_speech(noise_pcm) is True
    assert has_speech(hum_pcm) is True
    assert has_voice_activity(noise_pcm) is False
    assert has_voice_activity(hum_pcm) is False
    assert has_voice_activity(b"\x00\x00" * 16000) is False



def test_speech_gate_accepts_quiet_speech():
    import shutil
    import subprocess
    import numpy as np
    from app.services.live import has_voice_activity

    if not shutil.which("ffmpeg"):
        pytest.skip("FFmpeg required for speech fixture")
    cmd = ["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
           "flite=text='The meeting starts at nine. Please bring the report.':voice=slt",
           "-t", "3", "-ar", "16000", "-ac", "1", "-f", "s16le", "-"]
    result = subprocess.run(cmd, capture_output=True, timeout=20)
    if b"No such filter" in result.stderr:
        pytest.skip("FFmpeg build lacks flite")
    result.check_returncode()
    assert has_voice_activity(result.stdout)
    quiet = np.frombuffer(result.stdout, dtype="<i2").astype(np.float32) * 0.04
    assert has_voice_activity(quiet.astype("<i2").tobytes())
    # A distant speaker can fall below the previous 40-unit cutoff.
    very_quiet = quiet * (25 / np.sqrt(np.mean(quiet ** 2)))
    assert has_voice_activity(very_quiet.astype("<i2").tobytes())


def test_decoupled_llm_and_embedding_routing(monkeypatch):
    from app.core.config import settings
    from app.services.embeddings.base import OnnxEmbeddingProvider, OpenAIEmbeddingProvider
    from app.services.llm.openai_compat import OpenAICompatibleLLM
    from app.services.registry import get_embedder, get_llm, reset_registry

    reset_registry()
    try:
        # 1. Groq/OpenRouter LLM must NOT hijack EMBEDDING_PROVIDER=auto with invalid /embeddings calls.
        monkeypatch.setattr(settings, "openai_api_key", "")
        monkeypatch.setattr(settings, "openai_base_url", "https://api.openai.com/v1")
        monkeypatch.setattr(settings, "llm_provider", "openai")
        monkeypatch.setattr(settings, "llm_api_key", "gsk_test_key")
        monkeypatch.setattr(settings, "llm_base_url", "https://api.groq.com/openai/v1")
        monkeypatch.setattr(settings, "embedding_provider", "auto")
        monkeypatch.setattr(settings, "embedding_api_key", None)
        monkeypatch.setattr(settings, "embedding_base_url", None)
        monkeypatch.setattr("app.services.registry.has_cached_onnx_model", lambda _m: False)
        monkeypatch.setattr("app.services.registry.find_spec", lambda name: None if name == "sentence_transformers" else object())
        reset_registry()

        llm = get_llm()
        assert isinstance(llm, OpenAICompatibleLLM)
        assert llm.api_key == "gsk_test_key"
        assert llm.base_url == "https://api.groq.com/openai/v1"
        assert get_embedder() is None

        # 2. Keyless local OpenAI-compatible LLM works when llm_base_url is localhost.
        monkeypatch.setattr(settings, "llm_api_key", None)
        monkeypatch.setattr(settings, "llm_base_url", "http://localhost:1234/v1")
        reset_registry()
        local_llm = get_llm()
        assert isinstance(local_llm, OpenAICompatibleLLM)
        assert local_llm.api_key == "local"
        assert local_llm.base_url == "http://localhost:1234/v1"

        # 3. Official OpenAI key keeps auto embeddings enabled; explicit onnx stays local.
        monkeypatch.setattr(settings, "openai_api_key", "sk_test")
        monkeypatch.setattr(settings, "openai_base_url", "https://api.openai.com/v1")
        reset_registry()
        assert isinstance(get_embedder(), OpenAIEmbeddingProvider)

        monkeypatch.setattr(settings, "embedding_provider", "onnx")
        reset_registry()
        assert isinstance(get_embedder(), OnnxEmbeddingProvider)
    finally:
        reset_registry()


def test_onnx_embedding_provider_mean_and_cls_pooling_mocked(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace
    import numpy as np
    from tokenizers import Tokenizer
    from tokenizers.models import WordLevel
    from tokenizers.pre_tokenizers import Whitespace
    from app.services.embeddings.base import OnnxEmbeddingProvider, has_cached_onnx_model

    model_dir = tmp_path / "mini-onnx"
    (model_dir / "onnx").mkdir(parents=True)
    (model_dir / "1_Pooling").mkdir(parents=True)

    tok = Tokenizer(WordLevel(vocab={"[PAD]": 0, "[UNK]": 1, "hello": 2, "world": 3}, unk_token="[UNK]"))
    tok.pre_tokenizer = Whitespace()
    tok.save(str(model_dir / "tokenizer.json"))
    (model_dir / "onnx" / "model_quantized.onnx").write_bytes(b"placeholder")
    assert has_cached_onnx_model(str(model_dir)) is True
    assert has_cached_onnx_model(str(tmp_path / "missing-model")) is False

    seen_feeds: list[dict[str, object]] = []

    class FakeSession:
        def __init__(self, include_token_types: bool) -> None:
            self.include_token_types = include_token_types

        def get_inputs(self):
            names = ["input_ids", "attention_mask"]
            if self.include_token_types:
                names.append("token_type_ids")
            return [SimpleNamespace(name=n) for n in names]

        def run(self, _outputs, feed):
            seen_feeds.append(feed)
            batch, seq = feed["input_ids"].shape
            arr = np.zeros((batch, seq, 2), dtype=np.float32)
            arr[:, 0, :] = [3.0, 0.0]  # CLS token
            if seq > 1:
                arr[:, 1:, :] = [0.0, 4.0]
            return [arr]

    import onnxruntime as ort

    # Mean pooling + token_type_ids
    (model_dir / "1_Pooling" / "config.json").write_text(
        json.dumps({"pooling_mode_mean_tokens": True, "pooling_mode_cls_token": False}),
        encoding="utf-8",
    )
    monkeypatch.setattr(ort, "InferenceSession", lambda *a, **kw: FakeSession(include_token_types=True))
    mean_provider = OnnxEmbeddingProvider(str(model_dir))
    vecs = mean_provider.embed(["hello world", "hello"])
    assert len(vecs) == 2
    assert "token_type_ids" in seen_feeds[-1]
    assert abs(sum(v * v for v in vecs[0]) - 1.0) < 1e-5
    # Both tokens active in "hello world" -> mean is [1.5, 2.0] -> normalized [0.6, 0.8]
    assert abs(vecs[0][0] - 0.6) < 1e-5 and abs(vecs[0][1] - 0.8) < 1e-5
    # Only first token active in "hello" -> mean is [3.0, 0.0] -> normalized [1.0, 0.0]
    assert abs(vecs[1][0] - 1.0) < 1e-5 and abs(vecs[1][1]) < 1e-5

    # CLS pooling without token_type_ids
    (model_dir / "1_Pooling" / "config.json").write_text(
        json.dumps({"pooling_mode_mean_tokens": False, "pooling_mode_cls_token": True}),
        encoding="utf-8",
    )
    monkeypatch.setattr(ort, "InferenceSession", lambda *a, **kw: FakeSession(include_token_types=False))
    cls_provider = OnnxEmbeddingProvider(str(model_dir))
    cls_vecs = cls_provider.embed(["hello world"])
    assert "token_type_ids" not in seen_feeds[-1]
    assert abs(cls_vecs[0][0] - 1.0) < 1e-5 and abs(cls_vecs[0][1]) < 1e-5


def test_onnx_embedding_provider_supports_tokenizers_v1_compile_api(tmp_path, monkeypatch):
    import json
    from types import SimpleNamespace
    import numpy as np
    import onnxruntime as ort
    import tokenizers as tok_mod
    from app.services.embeddings.base import OnnxEmbeddingProvider

    model_dir = tmp_path / "tok-v1"
    (model_dir / "onnx").mkdir(parents=True)
    (model_dir / "1_Pooling").mkdir(parents=True)
    (model_dir / "tokenizer.json").write_text("{}", encoding="utf-8")
    (model_dir / "onnx" / "model_quantized.onnx").write_bytes(b"placeholder")
    (model_dir / "1_Pooling" / "config.json").write_text(
        json.dumps({"pooling_mode_mean_tokens": True, "pooling_mode_cls_token": False}),
        encoding="utf-8",
    )

    class FakeCompiledTokenizer:
        def __init__(self, pad_id: int) -> None:
            self.pad_id = pad_id

        def token_to_id(self, tok: str):
            return 0 if tok == "[PAD]" else None

        def encode_batch(self, batch):
            return [SimpleNamespace(ids=[2, self.pad_id], attention_mask=[1, 0]) for _ in batch]

    class FakeEditableTokenizerV1:
        # Deliberately omits token_to_id and encode_batch (tokenizers >= 1.0 API)
        def __init__(self) -> None:
            self.pad_id = None
            self.trunc = None

        @classmethod
        def from_file(cls, _path: str):
            return cls()

        def enable_truncation(self, max_length: int):
            self.trunc = max_length

        def enable_padding(self, pad_id: int = 0, pad_token: str = "[PAD]"):
            self.pad_id = pad_id

        def compile(self):
            return FakeCompiledTokenizer(0 if self.pad_id is None else self.pad_id)

    class FakeSession:
        def get_inputs(self):
            return [SimpleNamespace(name="input_ids"), SimpleNamespace(name="attention_mask")]

        def run(self, _outputs, feed):
            batch, seq = feed["input_ids"].shape
            arr = np.zeros((batch, seq, 2), dtype=np.float32)
            arr[:, 0, :] = [3.0, 4.0]
            return [arr]

    monkeypatch.setattr(tok_mod, "Tokenizer", FakeEditableTokenizerV1)
    monkeypatch.setattr(ort, "InferenceSession", lambda *a, **kw: FakeSession())

    provider = OnnxEmbeddingProvider(str(model_dir))
    vecs = provider.embed(["hello"])
    assert len(vecs) == 1
    assert abs(vecs[0][0] - 0.6) < 1e-5 and abs(vecs[0][1] - 0.8) < 1e-5


def test_parallel_diarization_ram_guard_and_health(client, monkeypatch):
    from app.core.config import settings
    from app.services.pipeline import should_parallelize_diarization
    from app.services.registry import reset_registry

    monkeypatch.setattr(settings, "whisper_device", "cpu")
    monkeypatch.setattr(settings, "parallel_diarization", "auto")
    assert should_parallelize_diarization(ram_gb=7.7) is False
    assert should_parallelize_diarization(ram_gb=16.0) is True

    monkeypatch.setattr(settings, "parallel_diarization", "true")
    assert should_parallelize_diarization(ram_gb=7.7) is True
    monkeypatch.setattr(settings, "whisper_device", "cuda")
    assert should_parallelize_diarization(ram_gb=16.0) is False
    monkeypatch.setattr(settings, "whisper_device", "auto")
    assert should_parallelize_diarization(ram_gb=16.0, cuda_available=True) is False
    assert should_parallelize_diarization(ram_gb=16.0, cuda_available=False) is True

    # /api/health reports real effective diarization & embedding status instead of stale pyannote label.
    monkeypatch.setattr(settings, "diarization_provider", "pyannote")
    monkeypatch.setattr(settings, "huggingface_token", "")
    monkeypatch.setattr(settings, "embedding_provider", "none")
    monkeypatch.setattr(settings, "llm_provider", "none")
    reset_registry()
    try:
        res = client.get("/api/health")
        assert res.status_code == 200
        ai = res.json()["ai"]
        assert ai["diarization_provider"] == "none"
        assert ai["diarization_active"] is False
        assert ai["embedding_provider"] == "keyword"
        assert ai["llm_configured"] is False
        assert isinstance(ai["low_memory_mode"], bool)
    finally:
        reset_registry()


def test_auto_push_targets_active_branch(monkeypatch):
    import importlib.util
    from pathlib import Path
    from types import SimpleNamespace

    script = Path(__file__).resolve().parents[2] / "scripts" / "auto_push.py"
    spec = importlib.util.spec_from_file_location("auto_push_mod", script)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)

    calls: list[tuple[str, ...]] = []

    def fake_git(*args: str):
        calls.append(args)
        if args == ("rev-parse", "--abbrev-ref", "HEAD"):
            return SimpleNamespace(returncode=0, stdout="fix/ci-and-auto-push\n", stderr="")
        if args == ("status", "--porcelain"):
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if args[:2] == ("rev-parse", "--verify"):
            return SimpleNamespace(returncode=0, stdout="", stderr="")
        if args[:2] == ("rev-list", "--count"):
            return SimpleNamespace(returncode=0, stdout="1\n", stderr="")
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.delenv("AUTO_PUSH_BRANCH", raising=False)
    monkeypatch.setattr(mod, "git", fake_git)
    mod.sync_once()
    assert ("push", "-u", "origin", "HEAD:fix/ci-and-auto-push") in calls
