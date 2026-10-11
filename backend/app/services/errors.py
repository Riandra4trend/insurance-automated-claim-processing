"""Domain errors carrying a stable code and bilingual messages (mapped to HTTP responses by the API layer)."""
from __future__ import annotations

from typing import Any


class DomainError(Exception):
    status_code = 400

    def __init__(self, code: str, message_en: str, message_id: str | None = None, **details: Any):
        super().__init__(message_en)
        self.code = code
        self.message = {"en": message_en, "id": message_id or message_en}
        self.details = details


class NotFound(DomainError):
    status_code = 404


class Forbidden(DomainError):
    status_code = 403


class Conflict(DomainError):
    status_code = 409


class Invalid(DomainError):
    status_code = 422


class TooLarge(DomainError):
    status_code = 413


class Unsupported(DomainError):
    status_code = 415
