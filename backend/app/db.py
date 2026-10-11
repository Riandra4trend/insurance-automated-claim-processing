"""Database engine, session handling and portable column types (SQLite for dev, PostgreSQL + pgvector in prod)."""
from __future__ import annotations

import json
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import JSON, DateTime, Engine, Text, create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from app.config import get_settings


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC datetimes on every backend (SQLite stores naive UTC)."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        value = value.astimezone(timezone.utc)
        return value.replace(tzinfo=None) if dialect.name == "sqlite" else value

    def process_result_value(self, value: datetime | None, dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


JSONType = JSON().with_variant(JSONB(), "postgresql")


class Vector(TypeDecorator):
    """pgvector column on PostgreSQL, JSON array elsewhere (similarity search falls back to numpy)."""

    impl = JSON
    cache_ok = True

    def __init__(self, dim: int):
        super().__init__()
        self.dim = dim

    def load_dialect_impl(self, dialect):
        if dialect.name == "postgresql":
            from pgvector.sqlalchemy import VECTOR

            return dialect.type_descriptor(VECTOR(self.dim))
        return dialect.type_descriptor(JSON())

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        values = [float(x) for x in value]
        if len(values) != self.dim:
            raise ValueError(f"vector has {len(values)} dims, column expects {self.dim}")
        return values

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return [float(x) for x in value]


class EncryptedString(TypeDecorator):
    """Application-level AES-GCM encryption for personal data (NIK, phone, bank account, OCR text...)."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        from app.security.crypto import get_crypto

        return get_crypto().encrypt_field(str(value))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        from app.security.crypto import get_crypto

        return get_crypto().decrypt_field(value)


class EncryptedJSON(TypeDecorator):
    """Encrypted JSON document (field values, OCR lines)."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        from app.security.crypto import get_crypto

        return get_crypto().encrypt_field(json.dumps(value, ensure_ascii=False, default=str))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        from app.security.crypto import get_crypto

        return json.loads(get_crypto().decrypt_field(value))


_engine: Engine | None = None
_session_factory: sessionmaker | None = None
_lock = threading.Lock()


def get_engine() -> Engine:
    global _engine, _session_factory
    if _engine is not None:
        return _engine
    with _lock:
        if _engine is not None:
            return _engine
        settings = get_settings()
        url = settings.database_url
        kwargs: dict[str, Any] = {"pool_pre_ping": True, "echo": settings.sql_echo}
        if url.startswith("sqlite"):
            if ":///" in url and not url.endswith(":memory:"):
                from pathlib import Path

                Path(url.split(":///", 1)[1]).parent.mkdir(parents=True, exist_ok=True)
            kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
        else:
            kwargs.update(pool_size=10, max_overflow=20)
        engine = create_engine(url, **kwargs)
        if url.startswith("sqlite"):

            @event.listens_for(engine, "connect")
            def _sqlite_pragmas(dbapi_conn, _record):  # pragma: no cover - trivial
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA busy_timeout=30000")
                cur.execute("PRAGMA synchronous=NORMAL")
                cur.close()

        _engine = engine
        _session_factory = sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
        return _engine


def SessionLocal() -> Session:  # noqa: N802 - conventional name
    get_engine()
    assert _session_factory is not None
    return _session_factory()


def reset_engine() -> None:
    """Dispose the engine (tests switch databases between runs)."""
    global _engine, _session_factory
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = None
        _session_factory = None


@contextmanager
def session_scope() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
        session.commit()
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency. Endpoints commit explicitly; anything uncommitted is rolled back."""
    session = SessionLocal()
    try:
        yield session
    except BaseException:
        session.rollback()
        raise
    finally:
        session.close()


def create_schema() -> None:
    import app.models  # noqa: F401 - register mappers

    engine = get_engine()
    if engine.dialect.name == "postgresql":
        with engine.begin() as conn:
            conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS vector")
            conn.exec_driver_sql("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    Base.metadata.create_all(engine)
