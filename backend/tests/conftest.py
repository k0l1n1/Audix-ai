"""Pytest fixtures. `support` sets the test environment before the app is imported."""
from __future__ import annotations

import shutil

import pytest
from fastapi.testclient import TestClient

from tests.support import TMP_ROOT, make_wav_bytes  # noqa: F401  (sets env vars first)

from app.core.rate_limit import auth_limiter, limiter  # noqa: E402
from app.db import models  # noqa: E402,F401
from app.db.database import Base, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.storage.base import LocalStorage, set_storage  # noqa: E402


@pytest.fixture(autouse=True)
def _clean_state(monkeypatch):
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    limiter.reset()
    auth_limiter.reset()
    uploads = TMP_ROOT / "uploads"
    if uploads.exists():
        shutil.rmtree(uploads, ignore_errors=True)
    set_storage(LocalStorage(uploads))
    # Uploads must not start real background processing inside unit tests.
    queued: list[str] = []
    monkeypatch.setattr("app.api.routes.recordings.enqueue_pipeline", lambda recording_id: queued.append(recording_id))
    yield queued
    set_storage(None)


@pytest.fixture()
def queued() -> list[str]:
    return []


@pytest.fixture()
def client() -> TestClient:
    return TestClient(app)


@pytest.fixture()
def auth(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/auth/register",
        json={"email": "ada@example.com", "password": "supersecret1", "full_name": "Ada Lovelace"},
    )
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture()
def other_auth(client: TestClient) -> dict[str, str]:
    response = client.post(
        "/api/auth/register",
        json={"email": "grace@example.com", "password": "supersecret2", "full_name": "Grace Hopper"},
    )
    assert response.status_code == 201, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture()
def wav_bytes() -> bytes:
    return make_wav_bytes(0.5)
