from __future__ import annotations

from app.db.database import SessionLocal
from app.db.models import Recording
from app.services import worker
from tests.support import upload_recording


def test_recover_pending_recordings_requeues_stuck_work(client, auth, wav_bytes, monkeypatch):
    done_id = upload_recording(client, auth, wav_bytes, title="Done")["id"]
    stuck_id = upload_recording(client, auth, wav_bytes, title="Stuck")["id"]
    with SessionLocal() as db:
        db.get(Recording, done_id).status = "completed"
        rec = db.get(Recording, stuck_id)
        rec.status = "processing"
        rec.progress = 40
        db.commit()

    queued: list[str] = []
    monkeypatch.setattr(worker, "enqueue_pipeline", lambda recording_id: queued.append(recording_id))

    assert worker.recover_pending_recordings() == 1
    assert queued == [stuck_id]
    with SessionLocal() as db:
        rec = db.get(Recording, stuck_id)
        assert rec.status == "queued"
        assert rec.progress == 0
        assert rec.error is None
        assert db.get(Recording, done_id).status == "completed"
