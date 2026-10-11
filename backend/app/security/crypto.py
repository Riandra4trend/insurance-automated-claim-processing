"""Encryption at rest for personal data and documents.

* Field encryption: AES-256-GCM with a key derived (HKDF) from the master key; tokens carry a key id so the
  master key can be rotated (MASTER_KEY_PREVIOUS stays readable).
* Blind indexes: HMAC-SHA256 of normalised values (NIK, phone, bank account) so equality search works
  without decrypting — needed for "same bank account or phone across unrelated claimants" (CL-FR-60).
* Blob envelope encryption: every stored file gets its own data key, wrapped by the master key; the storage
  key is bound as associated data so a ciphertext cannot be swapped between objects.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import threading

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import get_settings

log = logging.getLogger(__name__)

BLOB_MAGIC = b"CLX1"
FIELD_PREFIX = "f1:"


class DecryptionError(Exception):
    pass


def _decode_key(value: str, name: str) -> bytes:
    try:
        raw = base64.b64decode(value, validate=True)
    except Exception as exc:  # noqa: BLE001
        raise ValueError(f"{name} is not valid base64") from exc
    if len(raw) != 32:
        raise ValueError(f"{name} must decode to 32 bytes, got {len(raw)}")
    return raw


def _hkdf(key: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=info).derive(key)


class CryptoService:
    def __init__(self, master_key: bytes, blind_index_key: bytes, previous_master_key: bytes | None = None):
        keys = [master_key] + ([previous_master_key] if previous_master_key else [])
        self._current_kid = self._kid(master_key)
        self._field_keys = {self._kid(k): _hkdf(k, b"claims/field-encryption/v1") for k in keys}
        self._wrap_keys = {self._kid(k): _hkdf(k, b"claims/blob-key-wrap/v1") for k in keys}
        self._blind_key = blind_index_key

    @staticmethod
    def _kid(key: bytes) -> bytes:
        return hashlib.sha256(key).digest()[:4]

    # --- fields --------------------------------------------------------------------------------
    def encrypt_field(self, plaintext: str) -> str:
        nonce = os.urandom(12)
        ct = AESGCM(self._field_keys[self._current_kid]).encrypt(nonce, plaintext.encode("utf-8"), b"field")
        return FIELD_PREFIX + base64.urlsafe_b64encode(self._current_kid + nonce + ct).decode("ascii")

    def decrypt_field(self, token: str) -> str:
        if not token.startswith(FIELD_PREFIX):
            raise DecryptionError("value is not an encrypted field token")
        raw = base64.urlsafe_b64decode(token[len(FIELD_PREFIX):].encode("ascii"))
        kid, nonce, ct = raw[:4], raw[4:16], raw[16:]
        key = self._field_keys.get(kid)
        if key is None:
            raise DecryptionError("unknown key id (was the master key rotated without MASTER_KEY_PREVIOUS?)")
        try:
            return AESGCM(key).decrypt(nonce, ct, b"field").decode("utf-8")
        except Exception as exc:  # noqa: BLE001
            raise DecryptionError("field authentication failed") from exc

    # --- blind index ---------------------------------------------------------------------------
    def blind_index(self, value: str | None, kind: str) -> str | None:
        """Deterministic keyed hash of an already-normalised value (digits only for NIK / phone / account)."""
        if not value:
            return None
        return hmac.new(self._blind_key, f"{kind}:{value}".encode("utf-8"), hashlib.sha256).hexdigest()[:40]

    # --- blobs ---------------------------------------------------------------------------------
    def encrypt_blob(self, data: bytes, aad: str) -> bytes:
        dek = AESGCM.generate_key(bit_length=256)
        wrap_nonce = os.urandom(12)
        wrapped = AESGCM(self._wrap_keys[self._current_kid]).encrypt(wrap_nonce, dek, aad.encode("utf-8"))
        data_nonce = os.urandom(12)
        ct = AESGCM(dek).encrypt(data_nonce, data, aad.encode("utf-8"))
        return BLOB_MAGIC + self._current_kid + wrap_nonce + wrapped + data_nonce + ct

    def decrypt_blob(self, blob: bytes, aad: str) -> bytes:
        if not blob.startswith(BLOB_MAGIC):
            raise DecryptionError("object is not encrypted with the expected envelope format")
        pos = len(BLOB_MAGIC)
        kid = blob[pos : pos + 4]
        pos += 4
        wrap_nonce = blob[pos : pos + 12]
        pos += 12
        wrapped = blob[pos : pos + 48]  # 32-byte key + 16-byte tag
        pos += 48
        data_nonce = blob[pos : pos + 12]
        pos += 12
        key = self._wrap_keys.get(kid)
        if key is None:
            raise DecryptionError("unknown key id for stored object")
        try:
            dek = AESGCM(key).decrypt(wrap_nonce, wrapped, aad.encode("utf-8"))
            return AESGCM(dek).decrypt(data_nonce, blob[pos:], aad.encode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            raise DecryptionError("object authentication failed (tampered or wrong key/location)") from exc


_crypto: CryptoService | None = None
_lock = threading.Lock()


def _dev_key(label: str) -> bytes:
    return hashlib.sha256(f"claims-dev-only::{label}".encode()).digest()


def get_crypto() -> CryptoService:
    global _crypto
    if _crypto is not None:
        return _crypto
    with _lock:
        if _crypto is not None:
            return _crypto
        s = get_settings()
        if s.master_key and s.blind_index_key:
            master = _decode_key(s.master_key, "MASTER_KEY")
            blind = _decode_key(s.blind_index_key, "BLIND_INDEX_KEY")
            previous = _decode_key(s.master_key_previous, "MASTER_KEY_PREVIOUS") if s.master_key_previous else None
        else:
            if s.is_production:
                raise RuntimeError("MASTER_KEY and BLIND_INDEX_KEY are required in production")
            log.warning("Using deterministic DEVELOPMENT encryption keys - never use this configuration with real data")
            master, blind, previous = _dev_key("master"), _dev_key("blind"), None
        _crypto = CryptoService(master, blind, previous)
        return _crypto


def reset_crypto() -> None:
    global _crypto
    _crypto = None


def digits_only(value: str | None) -> str:
    return "".join(ch for ch in (value or "") if ch.isdigit())


def mask_tail(value: str | None, keep: int = 4) -> str | None:
    """Display helper: '••••••1234'."""
    if not value:
        return value
    value = str(value)
    if len(value) <= keep:
        return "•" * len(value)
    return "•" * (len(value) - keep) + value[-keep:]
