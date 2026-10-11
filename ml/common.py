"""Shared helpers for the ML scripts: make the backend package importable and open a DB session."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

MODELS_DIR = BACKEND / "models"
DATA_DIR = ROOT / "ml" / "data"


def session():
    """Context manager yielding a SQLAlchemy session on the configured database (DATABASE_URL / DATA_DIR)."""
    from app.db import session_scope

    return session_scope()
