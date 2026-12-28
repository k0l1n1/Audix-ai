import httpx
import pytest

from app.storage import base
from tests.support import upload_recording


@pytest.mark.parametrize("account", [True, False])
def test_failed_audio_cleanup_can_be_retried(client, auth, wav_bytes, monkeypatch, account):
    recording = upload_recording(client, auth, wav_bytes)
    path = f"/api/recordings/{recording['id']}"
    target = "/api/auth/account" if account else path

    def fail(key):
        raise base.StorageError("private storage detail")

    with monkeypatch.context() as patch:
        patch.setattr(base.get_storage(), "delete", fail)
        response = client.delete(target, headers=auth)
    assert response.status_code == 503
    assert "private storage detail" not in response.text
    assert client.get(path, headers=auth).status_code == 200
    assert client.delete(target, headers=auth).status_code == 200


def test_supabase_delete_reports_failure_and_accepts_missing_object(monkeypatch):
    monkeypatch.setattr(base.settings, "supabase_url", "https://example.org")
    monkeypatch.setattr(base.settings, "supabase_service_role_key", "test")
    storage = base.SupabaseStorage()
    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(503))) as client:
        monkeypatch.setattr(base, "get_http_client", lambda: client)
        with pytest.raises(base.StorageError):
            storage.delete("audio.wav")
    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(404))) as client:
        monkeypatch.setattr(base, "get_http_client", lambda: client)
        storage.delete("audio.wav")
