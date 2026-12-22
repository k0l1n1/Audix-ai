"""Storage backends: local private disk (default) or private Supabase bucket."""
from __future__ import annotations

import shutil
import tempfile
from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import httpx

from app.core.config import settings


class StorageError(RuntimeError):
    pass


class StorageBackend(ABC):
    name: str

    @abstractmethod
    def save(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        """Store bytes under key and return the key."""

    @abstractmethod
    def read(self, key: str) -> bytes:
        ...

    @abstractmethod
    def delete(self, key: str) -> None:
        ...

    @abstractmethod
    def local_path(self, key: str) -> Iterator[Path]:
        """Yield a local filesystem path for processing. Temporary copies are removed after use."""


class LocalStorage(StorageBackend):
    name = "local"

    def __init__(self, root: str | Path | None = None) -> None:
        self.root = Path(root or settings.upload_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _resolve(self, key: str) -> Path:
        target = (self.root / key).resolve()
        if not str(target).startswith(str(self.root)):
            raise StorageError("Invalid storage key")
        return target

    def save(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return key

    def read(self, key: str) -> bytes:
        target = self._resolve(key)
        if not target.exists():
            raise StorageError("Audio file not found")
        return target.read_bytes()

    def delete(self, key: str) -> None:
        target = self._resolve(key)
        if target.exists():
            target.unlink()
        elif target.is_dir():
            shutil.rmtree(target, ignore_errors=True)

    @contextmanager
    def local_path(self, key: str) -> Iterator[Path]:
        target = self._resolve(key)
        if not target.exists():
            raise StorageError("Audio file not found")
        yield target


class SupabaseStorage(StorageBackend):
    name = "supabase"

    def __init__(self) -> None:
        if not settings.supabase_url or not settings.supabase_service_role_key:
            raise StorageError("SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are required for Supabase storage")
        self.base = settings.supabase_url.rstrip("/")
        self.bucket = settings.supabase_storage_bucket
        self.headers = {
            "Authorization": f"Bearer {settings.supabase_service_role_key}",
            "apikey": settings.supabase_service_role_key,
        }

    def _object_url(self, key: str) -> str:
        return f"{self.base}/storage/v1/object/{self.bucket}/{key}"

    def save(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        headers = {**self.headers, "Content-Type": content_type, "x-upsert": "true"}
        response = httpx.post(self._object_url(key), content=data, headers=headers, timeout=120)
        if response.status_code >= 300:
            raise StorageError(f"Supabase storage upload failed: {response.status_code} {response.text[:200]}")
        return key

    def read(self, key: str) -> bytes:
        response = httpx.get(self._object_url(key), headers=self.headers, timeout=120)
        if response.status_code >= 300:
            raise StorageError("Audio file not found")
        return response.content

    def delete(self, key: str) -> None:
        httpx.delete(self._object_url(key), headers=self.headers, timeout=60)

    @contextmanager
    def local_path(self, key: str) -> Iterator[Path]:
        suffix = Path(key).suffix or ".bin"
        tmp = Path(tempfile.mkstemp(prefix="voxai_", suffix=suffix)[1])
        try:
            tmp.write_bytes(self.read(key))
            yield tmp
        finally:
            tmp.unlink(missing_ok=True)


def build_storage() -> StorageBackend:
    if settings.storage_backend.lower() == "supabase":
        return SupabaseStorage()
    return LocalStorage()


_storage: StorageBackend | None = None


def get_storage() -> StorageBackend:
    global _storage
    if _storage is None:
        _storage = build_storage()
    return _storage


def set_storage(storage: StorageBackend | None) -> None:
    """Test hook to replace the storage backend."""
    global _storage
    _storage = storage
