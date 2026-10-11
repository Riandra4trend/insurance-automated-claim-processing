"""Evaluate the published version of a rule-set with the ZEN engine (compiled decisions cached per version)."""
from __future__ import annotations

import json
import threading
from datetime import date, datetime
from decimal import Decimal
from enum import Enum
from typing import Any

import zen
from sqlalchemy.orm import Session

from app.enums import ConfigKind
from app.rules.defaults import RULE_DEFAULTS
from app.services import config_store


def jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [jsonable(v) for v in value]
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return value


class RuleRuntime:
    def __init__(self) -> None:
        self._engine = zen.ZenEngine()
        self._decisions: dict[tuple[str, int], Any] = {}
        self._lock = threading.Lock()

    def evaluate(self, db: Session, key: str, facts: dict[str, Any]) -> tuple[Any, int]:
        cv = config_store.get_published(db, ConfigKind.RULE, key)
        if cv is None:  # not seeded yet (tests / first boot): evaluate the built-in default as version 0
            content, version = RULE_DEFAULTS[key], 0
        else:
            content, version = cv.content, cv.version
        cache_key = (key, version)
        with self._lock:
            decision = self._decisions.get(cache_key)
            if decision is None:
                decision = self._engine.create_decision(json.dumps(content["jdm"]))
                self._decisions[cache_key] = decision
            result = decision.evaluate(jsonable(facts))["result"]
        return result, version

    def collect(self, db: Session, key: str, facts: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
        result, version = self.evaluate(db, key, facts)
        rows = result if isinstance(result, list) else ([result] if result else [])
        return [r for r in rows if isinstance(r, dict)], version

    def first(self, db: Session, key: str, facts: dict[str, Any]) -> tuple[dict[str, Any], int]:
        result, version = self.evaluate(db, key, facts)
        if isinstance(result, list):
            result = result[0] if result else {}
        return (result or {}), version


_runtime: RuleRuntime | None = None


def get_rules() -> RuleRuntime:
    global _runtime
    if _runtime is None:
        _runtime = RuleRuntime()
    return _runtime


def evaluate_expression(expression: str, context: dict[str, Any]) -> Any:
    return zen.evaluate_expression(expression, jsonable(context))
