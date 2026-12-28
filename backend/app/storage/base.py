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
from app.core.http import get_http_client


class StorageError(RuntimeError):
    pass


class StorageBackend(ABC):
    name: str

    @abstractmethod
    def save(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        """Store bytes under key and return the key."""

    def save_file(self, key: str, src_path: Path, content_type: str = "application/octet-stream") -> str:
        """Store a local file under key without requiring callers to load all bytes into RAM."""
        return self.save(key, src_path.read_bytes(), content_type)

    @abstractmethod
    def read(self, key: str) -> bytes:
        ...

    @abstractmethod
    def size(self, key: str) -> int:
        ...

    @abstractmethod
    def iter_chunks(
        self,
        key: str,
        start: int = 0,
        end: int | None = None,
        chunk_size: int = 65_536,
    ) -> Iterator[bytes]:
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

    def save_file(self, key: str, src_path: Path, content_type: str = "application/octet-stream") -> str:
        target = self._resolve(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src_path, target)
        return key

    def read(self, key: str) -> bytes:
        target = self._resolve(key)
        if not target.exists():
            raise StorageError("Audio file not found")
        return target.read_bytes()

    def size(self, key: str) -> int:
        target = self._resolve(key)
        if not target.exists():
            raise StorageError("Audio file not found")
        return target.stat().st_size

    def iter_chunks(
        self,
        key: str,
        start: int = 0,
        end: int | None = None,
        chunk_size: int = 65_536,
    ) -> Iterator[bytes]:
        target = self._resolve(key)
        if not target.exists():
            raise StorageError("Audio file not found")
        total = target.stat().st_size
        if total == 0:
            return iter(())
        last = total - 1 if end is None else min(end, total - 1)
        remaining = max(0, last - start + 1)

        def _gen() -> Iterator[bytes]:
            with target.open("rb") as handle:
                handle.seek(start)
                left = remaining
                while left > 0:
                    block = handle.read(min(chunk_size, left))
                    if not block:
                        break
                    left -= len(block)
                    yield block

        return _gen()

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
        response = get_http_client().post(self._object_url(key), content=data, headers=headers, timeout=120)
        if response.status_code >= 300:
            raise StorageError(f"Supabase storage upload failed: {response.status_code} {response.text[:200]}")
        return key

    def save_file(self, key: str, src_path: Path, content_type: str = "application/octet-stream") -> str:
        headers = {**self.headers, "Content-Type": content_type, "x-upsert": "true"}
        with src_path.open("rb") as handle:
            response = get_http_client().post(self._object_url(key), content=handle, headers=headers, timeout=180)
        if response.status_code >= 300:
            raise StorageError(f"Supabase storage upload failed: {response.status_code} {response.text[:200]}")
        return key

    def read(self, key: str) -> bytes:
        response = get_http_client().get(self._object_url(key), headers=self.headers, timeout=120)
        if response.status_code >= 300:
            raise StorageError("Audio file not found")
        return response.content

    def size(self, key: str) -> int:
        response = get_http_client().head(self._object_url(key), headers=self.headers, timeout=30)
        if response.status_code >= 300:
            raise StorageError("Audio file not found")
        length = response.headers.get("content-length")
        if length is None:
            raise StorageError("Audio size unavailable")
        return int(length)

    def iter_chunks(
        self,
        key: str,
        start: int = 0,
        end: int | None = None,
        chunk_size: int = 65_536,
    ) -> Iterator[bytes]:
        req_headers = dict(self.headers)
        if start > 0 or end is not None:
            range_end = "" if end is None else str(end)
            req_headers["Range"] = f"bytes={start}-{range_end}"

        def _gen() -> Iterator[bytes]:
            with get_http_client().stream("GET", self._object_url(key), headers=req_headers, timeout=120) as res:
                if res.status_code >= 300:
                    raise StorageError("Audio file not found")
                yield from res.iter_bytes(chunk_size=chunk_size)

        return _gen()

    def delete(self, key: str) -> None:
        response = get_http_client().delete(self._object_url(key), headers=self.headers, timeout=60)
        if response.status_code >= 300 and response.status_code != 404:
            raise StorageError("Could not delete stored audio")

    @contextmanager
    def local_path(self, key: str) -> Iterator[Path]:
        suffix = Path(key).suffix or ".bin"
        with tempfile.NamedTemporaryFile(prefix="voxai_", suffix=suffix, delete=False) as handle:
            tmp = Path(handle.name)
        try:
            with get_http_client().stream("GET", self._object_url(key), headers=self.headers, timeout=180) as res:
                if res.status_code >= 300:
                    raise StorageError("Audio file not found")
                with tmp.open("wb") as out:
                    for chunk in res.iter_bytes(chunk_size=65_536):
                        out.write(chunk)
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
