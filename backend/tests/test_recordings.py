from __future__ import annotations

from tests.support import make_wav_bytes, upload_recording


def test_health_endpoint(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["status"] == "ok"


def test_upload_validation_rejects_bad_files(client, auth):
    bad_ext = client.post(
        "/api/recordings",
        headers=auth,
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert bad_ext.status_code == 422
    empty = client.post(
        "/api/recordings",
        headers=auth,
        files={"file": ("empty.wav", b"", "audio/wav")},
    )
    assert empty.status_code == 422


def test_upload_creates_processing_recording(client, auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes, title="Kickoff")
    assert rec["title"] == "Kickoff"
    assert rec["status"] in {"queued", "processing"}
    assert rec["target_language"] is None
    assert rec["size_bytes"] == len(wav_bytes)


def test_upload_accepts_language_and_target(client, auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes, language="ml", target_language="English")
    assert rec["language"] == "ml"
    assert rec["target_language"] == "English"


def test_list_search_filters_and_rename(client, auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes, title="Design review")
    client.patch(f"/api/recordings/{rec['id']}", headers=auth, json={"tags": ["design", "Design", " q3 "], "folder_id": None})

    renamed = client.patch(f"/api/recordings/{rec['id']}", headers=auth, json={"title": "Design review v2"})
    assert renamed.status_code == 200
    assert renamed.json()["title"] == "Design review v2"
    assert renamed.json()["tags"] == ["design", "q3"]

    items = client.get("/api/recordings", headers=auth, params={"q": "v2"}).json()
    assert len(items) == 1 and items[0]["title"] == "Design review v2"

    assert client.get("/api/recordings", headers=auth, params={"q": "nothing-matches"}).json() == []
    assert len(client.get("/api/recordings", headers=auth, params={"tag": "design"}).json()) == 1
    assert client.get("/api/recordings", headers=auth, params={"tag": "other"}).json() == []


def test_tag_filter_paginates_after_filtering(client, auth, wav_bytes):
    tagged = []
    for index in range(3):
        rec = upload_recording(client, auth, wav_bytes, title=f"Tagged {index}")
        tagged.append(rec["id"])
        client.patch(f"/api/recordings/{rec['id']}", headers=auth, json={"tags": ["client"]})
    for index in range(2):
        rec = upload_recording(client, auth, wav_bytes, title=f"Untagged {index}")
        client.patch(f"/api/recordings/{rec['id']}", headers=auth, json={"tags": ["other"]})

    page1 = client.get("/api/recordings", headers=auth, params={"tag": "client", "limit": 2}).json()
    page2 = client.get("/api/recordings", headers=auth, params={"tag": "client", "limit": 2, "offset": 2}).json()
    assert [r["id"] for r in page1] == list(reversed(tagged))[:2]
    assert [r["id"] for r in page2] == [tagged[0]]


def test_other_user_cannot_access_recording(client, auth, other_auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes)
    rid = rec["id"]
    assert client.get(f"/api/recordings/{rid}", headers=other_auth).status_code == 404
    assert client.patch(f"/api/recordings/{rid}", headers=other_auth, json={"title": "Stolen"}).status_code == 404
    assert client.delete(f"/api/recordings/{rid}", headers=other_auth).status_code == 404
    assert client.get(f"/api/recordings/{rid}/audio", headers=other_auth).status_code == 404
    assert client.get(f"/api/recordings/{rid}/export", headers=other_auth).status_code == 404


def test_audio_download_and_delete(client, auth, wav_bytes):
    rec = upload_recording(client, auth, wav_bytes)
    rid = rec["id"]
    audio = client.get(f"/api/recordings/{rid}/audio", headers=auth)
    assert audio.status_code == 200
    assert audio.content == wav_bytes
    # Query token works for browser audio elements.
    token = auth["Authorization"].split(" ", 1)[1]
    assert client.get(f"/api/recordings/{rid}/audio", params={"token": token}).status_code == 200
    download = client.get(f"/api/recordings/{rid}/audio", headers=auth, params={"download": "true"})
    assert "attachment" in download.headers["content-disposition"]

    assert client.delete(f"/api/recordings/{rid}", headers=auth).status_code == 200
    assert client.get(f"/api/recordings/{rid}", headers=auth).status_code == 404


def test_folders_crud_and_assignment(client, auth, wav_bytes):
    folder = client.post("/api/folders", headers=auth, json={"name": "Client calls"})
    assert folder.status_code == 201
    fid = folder.json()["id"]
    assert client.post("/api/folders", headers=auth, json={"name": "Client calls"}).status_code == 409

    rec = upload_recording(client, auth, wav_bytes)
    patched = client.patch(f"/api/recordings/{rec['id']}", headers=auth, json={"folder_id": fid})
    assert patched.json()["folder_id"] == fid

    filtered = client.get("/api/recordings", headers=auth, params={"folder_id": fid}).json()
    assert len(filtered) == 1

    assert client.delete(f"/api/folders/{fid}", headers=auth).status_code == 200
    after = client.get(f"/api/recordings/{rec['id']}", headers=auth).json()
    assert after["folder_id"] is None


def test_stats_counts(client, auth, wav_bytes):
    upload_recording(client, auth, wav_bytes)
    stats = client.get("/api/stats", headers=auth).json()
    assert stats["total_recordings"] == 1
    assert stats["meetings_processed"] == 0
    assert stats["pending_action_items"] == 0


def test_transcript_search_finds_segment_text(client, auth, wav_bytes):
    from app.db.database import SessionLocal
    from app.db.models import TranscriptSegment
    from sqlalchemy import select

    rec = upload_recording(client, auth, wav_bytes, title="Weekly sync")
    with SessionLocal() as db:
        db.add(
            TranscriptSegment(
                recording_id=rec["id"], segment_index=0, start_time=0.0, end_time=1.0,
                original_text="The quarterly budget needs approval from finance.",
            )
        )
        db.commit()
    found = client.get("/api/recordings", headers=auth, params={"q": "finance"}).json()
    assert [r["id"] for r in found] == [rec["id"]]
    assert found[0]["word_count"] == 7


def test_upload_size_limit(client, auth, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "max_upload_mb", 0.0001)  # ~100 bytes
    res = client.post(
        "/api/recordings",
        headers=auth,
        files={"file": ("big.wav", make_wav_bytes(0.5), "audio/wav")},
    )
    assert res.status_code == 422
    assert "too large" in res.json()["detail"].lower()
