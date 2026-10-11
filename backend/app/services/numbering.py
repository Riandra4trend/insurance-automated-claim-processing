"""Human-readable claim numbers (CLM-2026-000123) from an atomic counter."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Counter


def next_value(db: Session, name: str) -> int:
    for _ in range(3):
        result = db.execute(update(Counter).where(Counter.name == name).values(value=Counter.value + 1))
        if result.rowcount:
            return int(db.scalar(select(Counter.value).where(Counter.name == name)))
        try:
            with db.begin_nested():
                db.add(Counter(name=name, value=1))
            return 1
        except IntegrityError:
            continue  # another transaction created it; retry the increment
    raise RuntimeError(f"could not allocate counter {name}")


def next_claim_number(db: Session) -> str:
    year = datetime.now(ZoneInfo(get_settings().timezone)).year
    return f"CLM-{year}-{next_value(db, f'claim-{year}'):06d}"
