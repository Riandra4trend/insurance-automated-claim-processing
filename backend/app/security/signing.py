"""Short-lived signed URLs for page images and original files.

<img> tags cannot send Authorization headers, so the API hands out URLs signed for one user and one object.
The media endpoint verifies the signature and writes the audit event for the viewing user (PRD: audit log on
every document view).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import time

from app.config import get_settings


def _key() -> bytes:
    return hashlib.sha256(("media-url::" + get_settings().jwt_secret).encode()).digest()


def _sig(kind: str, object_id: str, user_id: str, exp: int) -> str:
    msg = f"{kind}:{object_id}:{user_id}:{exp}".encode()
    return base64.urlsafe_b64encode(hmac.new(_key(), msg, hashlib.sha256).digest()[:24]).decode().rstrip("=")


def signed_media_url(kind: str, object_id: str, user_id: str, ttl_seconds: int | None = None) -> str:
    settings = get_settings()
    exp = int(time.time()) + (ttl_seconds or settings.media_url_ttl_seconds)
    sig = _sig(kind, object_id, user_id, exp)
    return f"{settings.api_prefix}/media/{kind}/{object_id}?u={user_id}&exp={exp}&sig={sig}"


def verify_media_signature(kind: str, object_id: str, user_id: str, exp: int, sig: str) -> bool:
    if exp < int(time.time()):
        return False
    return hmac.compare_digest(_sig(kind, object_id, user_id, exp), sig)
