from __future__ import annotations

from app.db.database import SessionLocal
from app.db.models import Speaker, TranscriptSegment
from tests.support import upload_recording


def _seed_segments(recording_id: str) -> tuple[str, str]:
    with SessionLocal() as db:
        s1 = Speaker(recording_id=recording_id, speaker_label="Speaker 1")
        s2 = Speaker(recording_id=recording_id, speaker_label="Speaker 2")
        db.add_all([s1, s2])
        db.flush()
        seg = TranscriptSegment(
            recording_id=recording_id, speaker_id=s1.id, segment_index=0,
            start_time=0.0, end_time=2.0, original_text="Original text here.",
        )
        db.add(seg)
        db.commit()
        return s1.id, s2.id


def test_segment_edit_text_and_speaker(client, auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes)
    s1, s2 = _seed_segments(rec["id"])
    seg = client.get(f"/api/recordings/{rec['id']}/segments", headers=auth).json()[0]

    res = client.patch(
        f"/api/segments/{seg['id']}",
        headers=auth,
        json={"original_text": "  Corrected text.  ", "speaker_id": s2, "translated_text": "Pareekshanam"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["original_text"] == "Corrected text."
    assert body["speaker_id"] == s2
    assert body["translated_text"] == "Pareekshanam"

    bad_times = client.patch(f"/api/segments/{seg['id']}", headers=auth, json={"end_time": -1})
    assert bad_times.status_code == 422


def test_segment_edit_from_other_recording_speaker_rejected(client, auth, wav_bytes):
    rec1 = upload_recording(client, auth, wav_bytes)
    rec2 = upload_recording(client, auth, wav_bytes)
    _seed_segments(rec1["id"])
    _, s2_other = _seed_segments(rec2["id"])
    seg = client.get(f"/api/recordings/{rec1['id']}/segments", headers=auth).json()[0]
    res = client.patch(f"/api/segments/{seg['id']}", headers=auth, json={"speaker_id": s2_other})
    assert res.status_code == 404


def test_add_and_delete_segment(client, auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes)
    created = client.post(
        f"/api/recordings/{rec['id']}/segments",
        headers=auth,
        json={"start_time": 1.0, "end_time": 2.0, "original_text": "Manual note"},
    )
    assert created.status_code == 201
    seg_id = created.json()["id"]
    assert client.patch(f"/api/segments/{seg_id}", headers=auth, json={"original_text": "Edited"}).json()["original_text"] == "Edited"
    assert client.delete(f"/api/segments/{seg_id}", headers=auth).status_code == 200
    assert client.get(f"/api/recordings/{rec['id']}/segments", headers=auth).json() == []


def test_speaker_rename_create_delete(client, auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes)
    s1, s2 = _seed_segments(rec["id"])

    renamed = client.patch(f"/api/speakers/{s1}", headers=auth, json={"display_name": "Priya"})
    assert renamed.status_code == 200
    assert renamed.json()["display_name"] == "Priya"

    # Clearing the display name falls back to the label.
    cleared = client.patch(f"/api/speakers/{s1}", headers=auth, json={"display_name": "  "})
    assert cleared.json()["display_name"] is None

    created = client.post(
        f"/api/recordings/{rec['id']}/speakers", headers=auth, json={"speaker_label": "Speaker 3"}
    )
    assert created.status_code == 201
    dup = client.post(f"/api/recordings/{rec['id']}/speakers", headers=auth, json={"speaker_label": "Speaker 3"})
    assert dup.status_code == 409

    assert client.delete(f"/api/speakers/{s2}", headers=auth).status_code == 200
    speakers = client.get(f"/api/recordings/{rec['id']}", headers=auth).json()["speakers"]
    assert "Speaker 2" not in {s["speaker_label"] for s in speakers}


def test_speakers_isolated_between_users(client, auth, other_auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes)
    s1, _ = _seed_segments(rec["id"])
    assert client.patch(f"/api/speakers/{s1}", headers=other_auth, json={"display_name": "X"}).status_code == 404
    assert client.delete(f"/api/speakers/{s1}", headers=other_auth).status_code == 404


def test_action_item_crud(client, auth, other_auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes)
    rid = rec["id"]
    created = client.post(
        f"/api/recordings/{rid}/action-items",
        headers=auth,
        json={"title": "Send invoice", "description": "Email the invoice to finance", "priority": "high"},
    )
    assert created.status_code == 201
    item = created.json()
    assert item["status"] == "pending"
    assert item["assigned_to"] is None

    listed = client.get(f"/api/recordings/{rid}/action-items", headers=auth).json()
    assert len(listed) == 1

    completed = client.patch(f"/api/action-items/{item['id']}", headers=auth, json={"status": "completed", "assigned_to": " Alex "})
    assert completed.json()["status"] == "completed"
    assert completed.json()["assigned_to"] == "Alex"

    assert client.patch(f"/api/action-items/{item['id']}", headers=other_auth, json={"status": "pending"}).status_code == 404
    assert client.delete(f"/api/action-items/{item['id']}", headers=other_auth).status_code == 404
    assert client.delete(f"/api/action-items/{item['id']}", headers=auth).status_code == 200
    assert client.get(f"/api/recordings/{rid}/action-items", headers=auth).json() == []


def test_action_item_validation(client, auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes)
    bad = client.post(f"/api/recordings/{rec['id']}/action-items", headers=auth, json={"title": ""})
    assert bad.status_code == 422
    bad_priority = client.post(
        f"/api/recordings/{rec['id']}/action-items", headers=auth, json={"title": "X", "priority": "urgent!!"}
    )
    assert bad_priority.status_code == 422


def test_translate_endpoint_requires_llm(client, auth, wav_bytes, monkeypatch):
    rec = upload_recording(client, auth, wav_bytes)
    _seed_segments(rec["id"])
    monkeypatch.setattr("app.api.routes.recordings.get_llm", lambda: None)
    res = client.post(f"/api/recordings/{rec['id']}/translate", headers=auth, json={"language": "Hindi"})
    assert res.status_code == 503


def test_translate_endpoint_success(client, auth, wav_bytes, monkeypatch):
    from tests.fakes import FakeLLM

    rec = upload_recording(client, auth, wav_bytes)
    _seed_segments(rec["id"])
    monkeypatch.setattr("app.api.routes.recordings.get_llm", lambda: FakeLLM())
    res = client.post(f"/api/recordings/{rec['id']}/translate", headers=auth, json={"language": "Hindi"})
    assert res.status_code == 200
    assert "Translated 1 segments" in res.json()["message"]
    detail = client.get(f"/api/recordings/{rec['id']}", headers=auth).json()
    assert detail["segments"][0]["translated_text"].startswith("[ml]")
    assert detail["target_language"] == "Hindi"
