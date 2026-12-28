from __future__ import annotations

from tests.support import upload_recording


def test_register_login_and_me(client):
    reg = client.post(
        "/api/auth/register",
        json={"email": "Ada@Example.com", "password": "supersecret1", "full_name": "Ada"},
    )
    assert reg.status_code == 201
    body = reg.json()
    assert body["user"]["email"] == "ada@example.com"
    assert body["token_type"] == "bearer"

    dup = client.post(
        "/api/auth/register",
        json={"email": "ada@example.com", "password": "supersecret1"},
    )
    assert dup.status_code == 409

    bad = client.post("/api/auth/login", json={"email": "ada@example.com", "password": "wrong-password"})
    assert bad.status_code == 401

    good = client.post("/api/auth/login", json={"email": "ada@example.com", "password": "supersecret1"})
    assert good.status_code == 200
    token = good.json()["access_token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.json()["full_name"] == "Ada"


def test_password_is_hashed_not_stored_plaintext(client):
    from sqlalchemy import select

    from app.db.database import SessionLocal
    from app.db.models import User

    client.post("/api/auth/register", json={"email": "hash@example.com", "password": "plaintext-pass-1"})
    with SessionLocal() as db:
        user = db.scalars(select(User).where(User.email == "hash@example.com")).first()
    assert user is not None
    assert user.password_hash is not None
    assert "plaintext-pass-1" not in user.password_hash
    assert user.password_hash.startswith("pbkdf2_sha256$")


def test_login_attempts_are_rate_limited(client, monkeypatch):
    from app.core.rate_limit import auth_limiter

    monkeypatch.setattr(auth_limiter, "limit", 2)
    body = {"email": "ada@example.com", "password": "wrong-password-1"}
    assert client.post("/api/auth/login", json=body).status_code == 401
    assert client.post("/api/auth/login", json=body).status_code == 401
    blocked = client.post("/api/auth/login", json=body)
    assert blocked.status_code == 429
    assert "Too many sign-in attempts" in blocked.json()["detail"]


def test_protected_routes_require_auth(client):
    assert client.get("/api/recordings").status_code == 401
    assert client.get("/api/stats").status_code == 401
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer bad.token.here"}).status_code == 401


def test_weak_password_rejected(client):
    res = client.post("/api/auth/register", json={"email": "not-an-email", "password": "long-enough-password"})
    assert res.status_code == 422
    weak = client.post("/api/auth/register", json={"email": "x@example.com", "password": "short"})
    assert weak.status_code == 422


def test_account_export_contains_only_own_data(client, auth, other_auth, wav_bytes):
    from tests.support import make_wav_bytes

    upload_recording(client, auth, wav_bytes, title="Mine")
    upload_recording(client, other_auth, make_wav_bytes(0.3), title="Theirs")
    export = client.get("/api/auth/export", headers=auth)
    assert export.status_code == 200
    data = export.json()
    assert data["user"]["email"] == "ada@example.com"
    assert [r["title"] for r in data["recordings"]] == ["Mine"]
    assert "attachment" in export.headers["content-disposition"]


def test_account_delete_removes_data(client, auth, wav_bytes):
    upload_recording(client, auth, wav_bytes)
    assert client.delete("/api/auth/account", headers=auth).status_code == 200
    assert client.get("/api/auth/me", headers=auth).status_code == 401


def test_export_preserves_chat_and_citations(client, auth, other_auth, wav_bytes):
    from app.db.database import SessionLocal
    from app.db.models import ConversationMessage

    recording = upload_recording(client, auth, wav_bytes)
    with SessionLocal() as db:
        db.add(ConversationMessage(
            recording_id=recording["id"], role="assistant",
            content="Pilot plan", citations=[{"start": 3}],
        ))
        db.commit()
    export = client.get("/api/auth/export", headers=auth).json()
    message, = export["recordings"][0]["messages"]
    assert message["content"] == "Pilot plan"
    assert message["citations"] == [{"start": 3}]
    assert "Pilot plan" not in client.get("/api/auth/export", headers=other_auth).text


def test_development_uses_ephemeral_secrets_and_deployments_require_configuration():
    import pytest

    from app.core.config import Settings

    def local():
        return Settings(environment="development", jwt_secret="dev-secret-change-me")

    assert local().jwt_secret != local().jwt_secret
    for secret in ("", "replace-with-a-long-random-string", "short-key"):
        with pytest.raises(ValueError, match="JWT_SECRET"):
            Settings(environment=" Production ", jwt_secret=secret)


def test_request_logs_omit_query_data():
    import logging

    from app.main import _PrivateRequestLog

    for name, pattern, args in [
        ("uvicorn.access", '%s - "%s %s HTTP/%s" %d', ("host", "GET", "/audio?token=test", "1.1", 206)),
        ("uvicorn.error", '%s - "WebSocket %s"', ("host", "/ws?token=test&title=private")),
    ]:
        record = logging.LogRecord(name, logging.INFO, "", 0, pattern, args, None)
        assert _PrivateRequestLog().filter(record)
        assert "?" not in record.getMessage()
        assert "/" in record.getMessage()
