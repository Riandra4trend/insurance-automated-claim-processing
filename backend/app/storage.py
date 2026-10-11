"""Object storage for original uploads and rendered page images.

Backends: local filesystem (development) or any S3-compatible store (SeaweedFS in the reference deployment).
Every object is envelope-encrypted before it leaves the process (see app.security.crypto).
"""
from __future__ import annotations

import logging
import re
import threading
from pathlib import Path
from typing import Protocol

from app.config import get_settings
from app.security.crypto import get_crypto

log = logging.getLogger(__name__)

_SAFE_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9/_.=-]{0,250}$")


class StorageError(Exception):
    pass


def _validate_key(key: str) -> str:
    if not _SAFE_KEY.match(key) or ".." in key or key.startswith("/"):
        raise StorageError(f"unsafe storage key: {key!r}")
    return key


class ObjectStore(Protocol):
    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...
    def exists(self, key: str) -> bool: ...
    def ping(self) -> bool: ...


class LocalObjectStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        return self.root / _validate_key(key)

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)  # atomic on the same filesystem

    def get(self, key: str) -> bytes:
        path = self._path(key)
        if not path.exists():
            raise StorageError(f"object not found: {key}")
        return path.read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def exists(self, key: str) -> bool:
        return self._path(key).exists()

    def ping(self) -> bool:
        return self.root.exists()


class S3ObjectStore:
    def __init__(self, endpoint_url: str | None, bucket: str, access_key: str | None, secret_key: str | None, region: str):
        import boto3
        from botocore.config import Config

        self.bucket = bucket
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            aws_access_key_id=access_key,
            aws_secret_access_key=secret_key,
            region_name=region,
            config=Config(retries={"max_attempts": 5, "mode": "standard"}, s3={"addressing_style": "path"}),
        )
        self._bucket_checked = False

    def _ensure_bucket(self) -> None:
        if self._bucket_checked:
            return
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except Exception:  # noqa: BLE001 - create on first use
            self.client.create_bucket(Bucket=self.bucket)
        self._bucket_checked = True

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self._ensure_bucket()
        self.client.put_object(Bucket=self.bucket, Key=_validate_key(key), Body=data, ContentType=content_type)

    def get(self, key: str) -> bytes:
        try:
            return self.client.get_object(Bucket=self.bucket, Key=_validate_key(key))["Body"].read()
        except Exception as exc:  # noqa: BLE001
            raise StorageError(f"object not readable: {key}: {exc}") from exc

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=_validate_key(key))

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=_validate_key(key))
            return True
        except Exception:  # noqa: BLE001
            return False

    def ping(self) -> bool:
        try:
            self._ensure_bucket()
            return True
        except Exception:  # noqa: BLE001
            return False


class EncryptingStore:
    """Wraps a backend with envelope encryption bound to the object key."""

    def __init__(self, inner: ObjectStore):
        self.inner = inner

    def put(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        self.inner.put(key, get_crypto().encrypt_blob(data, aad=key), "application/octet-stream")

    def get(self, key: str) -> bytes:
        return get_crypto().decrypt_blob(self.inner.get(key), aad=key)

    def delete(self, key: str) -> None:
        self.inner.delete(key)

    def exists(self, key: str) -> bool:
        return self.inner.exists(key)

    def ping(self) -> bool:
        return self.inner.ping()


_store: EncryptingStore | None = None
_lock = threading.Lock()


def get_store() -> EncryptingStore:
    global _store
    if _store is not None:
        return _store
    with _lock:
        if _store is None:
            s = get_settings()
            if s.storage_backend == "s3":
                inner: ObjectStore = S3ObjectStore(s.s3_endpoint_url, s.s3_bucket, s.s3_access_key, s.s3_secret_key, s.s3_region)
            else:
                inner = LocalObjectStore(Path(s.storage_dir or (s.data_dir / "objects")))
            _store = EncryptingStore(inner)
    return _store


def reset_store() -> None:
    global _store
    _store = None
