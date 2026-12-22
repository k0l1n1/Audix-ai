from __future__ import annotations

import csv
import io
import json
import zipfile

import pytest

from app.services.pipeline import run_pipeline
from app.storage.base import LocalStorage
from tests.support import TMP_ROOT, upload_recording
from tests.fakes import FakeDiarizer, FakeEmbedder, FakeLLM, FakeTranscriber


@pytest.fixture()
def processed(client, auth, wav_bytes, monkeypatch):
    import app.services.pipeline as pipeline_module
    from pathlib import Path

    monkeypatch.setattr(
        pipeline_module,
        "convert_to_wav",
        lambda src, dst, sample_rate=16000: (Path(dst).write_bytes(Path(src).read_bytes()), Path(dst))[1],
    )
    monkeypatch.setattr(pipeline_module, "probe_duration", lambda p: 8.0)
    deps = pipeline_module.PipelineDeps(
        transcriber=FakeTranscriber(),
        diarizer=FakeDiarizer(),
        llm=FakeLLM(),
        embedder=FakeEmbedder(),
        storage=LocalStorage(TMP_ROOT / "uploads"),
    )
    rec = upload_recording(client, auth, wav_bytes, title="Release Plan Review")
    run_pipeline(rec["id"], deps=deps)
    return rec["id"]


def test_export_txt(client, auth, processed):
    res = client.get(f"/api/recordings/{processed}/export", headers=auth, params={"format": "txt"})
    assert res.status_code == 200
    text = res.content.decode("utf-8")
    assert "Release Plan Review" in text
    assert "[00:00] Speaker 1: Good morning everyone." in text
    assert "text/plain" in res.headers["content-type"]
    assert "attachment" in res.headers["content-disposition"]


def test_export_srt(client, auth, processed):
    res = client.get(f"/api/recordings/{processed}/export", headers=auth, params={"format": "srt"})
    assert res.status_code == 200
    text = res.content.decode("utf-8")
    assert "1\n00:00:00,000 --> 00:00:02,500\nSpeaker 1: Good morning everyone." in text
    assert "2\n00:00:02,600 --> 00:00:05,500\nSpeaker 2:" in text


def test_export_json(client, auth, processed):
    res = client.get(f"/api/recordings/{processed}/export", headers=auth, params={"format": "json"})
    assert res.status_code == 200
    data = json.loads(res.content)
    assert data["recording"]["title"] == "Release Plan Review"
    assert len(data["segments"]) == 3
    assert data["segments"][0]["speaker"] == "Speaker 1"
    assert data["summary"]["decisions"] == ["Move the launch to next month"]
    assert len(data["action_items"]) == 2
    assert data["speakers"][0]["label"] == "Speaker 1"


def test_export_csv(client, auth, processed):
    res = client.get(f"/api/recordings/{processed}/export", headers=auth, params={"format": "csv"})
    assert res.status_code == 200
    rows = list(csv.DictReader(io.StringIO(res.content.decode("utf-8"))))
    assert len(rows) == 2
    assert rows[0]["title"] == "Prepare the launch checklist"
    assert rows[0]["assigned_to"] == "Priya"
    assert rows[0]["deadline"] == "Friday"
    assert rows[1]["assigned_to"] == ""
    assert rows[0]["source_timestamp"] == "00:02"


def test_export_pdf(client, auth, processed):
    res = client.get(f"/api/recordings/{processed}/export", headers=auth, params={"format": "pdf"})
    assert res.status_code == 200
    assert res.headers["content-type"] == "application/pdf"
    assert res.content.startswith(b"%PDF")
    assert len(res.content) > 1500
    assert b"Release Plan Review" in res.content


def test_export_docx(client, auth, processed):
    res = client.get(f"/api/recordings/{processed}/export", headers=auth, params={"format": "docx"})
    assert res.status_code == 200
    assert res.content[:2] == b"PK"
    with zipfile.ZipFile(io.BytesIO(res.content)) as archive:
        xml = archive.read("word/document.xml").decode("utf-8")
    assert "Release Plan Review" in xml
    assert "Prepare the launch checklist" in xml


def test_export_translated_variant(client, auth, wav_bytes, monkeypatch):
    import app.services.pipeline as pipeline_module
    from pathlib import Path

    monkeypatch.setattr(
        pipeline_module,
        "convert_to_wav",
        lambda src, dst, sample_rate=16000: (Path(dst).write_bytes(Path(src).read_bytes()), Path(dst))[1],
    )
    monkeypatch.setattr(pipeline_module, "probe_duration", lambda p: 8.0)
    deps = pipeline_module.PipelineDeps(
        transcriber=FakeTranscriber(),
        diarizer=FakeDiarizer(),
        llm=FakeLLM(),
        embedder=FakeEmbedder(),
        storage=LocalStorage(TMP_ROOT / "uploads"),
    )
    rec = upload_recording(client, auth, wav_bytes, title="Translated", language="en", target_language="Malayalam")
    run_pipeline(rec["id"], deps=deps)
    res = client.get(f"/api/recordings/{rec['id']}/export", headers=auth, params={"format": "txt", "translated": "true"})
    text = res.content.decode("utf-8")
    assert "[ml]" in text
    # Original text must stay untouched in the database.
    detail = client.get(f"/api/recordings/{rec['id']}", headers=auth).json()
    assert detail["segments"][0]["original_text"].startswith("Good morning")


def test_export_rejects_unknown_format(client, auth, processed):
    res = client.get(f"/api/recordings/{processed}/export", headers=auth, params={"format": "xml"})
    assert res.status_code == 422
