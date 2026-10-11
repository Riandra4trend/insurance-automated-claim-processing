"""Versioned configuration: decision tables (RULE), document checklists (CHECKLIST) and settings (SETTINGS).

Lifecycle: DRAFT -> PUBLISHED (exactly one per key) -> ARCHIVED. Publishing validates the content and, for
rules, requires every embedded test to pass. Claims store the versions they were evaluated with.
"""
from __future__ import annotations

import copy
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import utcnow
from app.enums import ConfigKind, ConfigStatus, DocType
from app.models import ConfigVersion
from app.rules.defaults import CHECKLIST_DEFAULTS, RULE_DEFAULTS, SETTINGS_DEFAULTS
from app.rules.jdm import run_tests, validate_expression, validate_jdm


class ConfigError(Exception):
    def __init__(self, message: str, errors: list[str] | None = None, report: dict | None = None):
        super().__init__(message)
        self.errors = errors or []
        self.report = report or {}


def get_published(db: Session, kind: str, key: str) -> ConfigVersion | None:
    return db.scalar(
        select(ConfigVersion).where(ConfigVersion.kind == kind, ConfigVersion.key == key, ConfigVersion.status == ConfigStatus.PUBLISHED)
    )


def get_content(db: Session, kind: str, key: str) -> dict[str, Any]:
    cv = get_published(db, kind, key)
    if cv is not None:
        return cv.content
    defaults = {ConfigKind.RULE: RULE_DEFAULTS, ConfigKind.CHECKLIST: CHECKLIST_DEFAULTS, ConfigKind.SETTINGS: SETTINGS_DEFAULTS}[ConfigKind(kind)]
    if key not in defaults:
        raise ConfigError(f"no configuration for {kind}/{key}")
    return copy.deepcopy(defaults[key])


def business_settings(db: Session) -> dict[str, Any]:
    merged = copy.deepcopy(SETTINGS_DEFAULTS["business"])
    merged.update(get_content(db, ConfigKind.SETTINGS, "business"))
    return merged


def authority_settings(db: Session) -> dict[str, Any]:
    merged = copy.deepcopy(SETTINGS_DEFAULTS["authority"])
    merged.update(get_content(db, ConfigKind.SETTINGS, "authority"))
    return merged


def list_keys(db: Session, kind: str) -> list[dict[str, Any]]:
    rows = db.execute(
        select(ConfigVersion.key, func.max(ConfigVersion.version)).where(ConfigVersion.kind == kind).group_by(ConfigVersion.key)
    ).all()
    out = []
    for key, latest in rows:
        pub = get_published(db, kind, key)
        out.append({"key": key, "latest_version": latest, "published_version": pub.version if pub else None,
                    "description": (pub.content.get("description") if pub else None)})
    return sorted(out, key=lambda r: r["key"])


def list_versions(db: Session, kind: str, key: str) -> list[ConfigVersion]:
    return list(
        db.scalars(select(ConfigVersion).where(ConfigVersion.kind == kind, ConfigVersion.key == key).order_by(ConfigVersion.version.desc()))
    )


def get_version(db: Session, kind: str, key: str, version: int) -> ConfigVersion | None:
    return db.scalar(select(ConfigVersion).where(ConfigVersion.kind == kind, ConfigVersion.key == key, ConfigVersion.version == version))


def validate_content(kind: str, key: str, content: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """Return (errors, test_report)."""
    errors: list[str] = []
    report: dict[str, Any] = {}
    if not isinstance(content, dict):
        return ["content must be an object"], report
    if kind == ConfigKind.RULE:
        jdm = content.get("jdm")
        errors.extend(validate_jdm(jdm or {}))
        tests = content.get("tests") or []
        if not tests:
            errors.append("at least one test case is required for a rule table")
        if not errors:
            report = run_tests(jdm, tests)
            if not report["passed"]:
                failed = [r["name"] for r in report["results"] if not r["passed"]]
                errors.append(f"tests failed: {', '.join(str(f) for f in failed)}")
    elif kind == ConfigKind.CHECKLIST:
        items = content.get("items")
        if not isinstance(items, list) or not items:
            errors.append("checklist needs a non-empty 'items' list")
        else:
            keys = set()
            valid_types = {d.value for d in DocType}
            for i, item in enumerate(items):
                if item.get("key") in keys:
                    errors.append(f"item {i + 1}: duplicate key {item.get('key')}")
                keys.add(item.get("key"))
                if item.get("doc_type") not in valid_types:
                    errors.append(f"item {i + 1}: unknown doc_type {item.get('doc_type')}")
                if int(item.get("min_count") or 1) < 1:
                    errors.append(f"item {i + 1}: min_count must be >= 1")
                if item.get("required_if"):
                    err = validate_expression(item["required_if"])
                    if err:
                        errors.append(f"item {i + 1}: required_if: {err}")
    elif kind == ConfigKind.SETTINGS:
        if key == "authority":
            limits = content.get("limits") or {}
            for role in ("officer", "supervisor"):
                if not isinstance(limits.get(role), int) or limits[role] <= 0:
                    errors.append(f"limits.{role} must be a positive integer (IDR)")
            if isinstance(limits.get("officer"), int) and isinstance(limits.get("supervisor"), int) and limits["officer"] > limits["supervisor"]:
                errors.append("officer limit cannot exceed supervisor limit")
        if key == "business":
            tl = content.get("total_loss_threshold", 0.75)
            if not (0 < float(tl) <= 1):
                errors.append("total_loss_threshold must be in (0, 1]")
    return errors, report


def create_draft(db: Session, kind: str, key: str, content: dict[str, Any], user_id: str | None, notes: str | None = None) -> ConfigVersion:
    latest = db.scalar(select(func.max(ConfigVersion.version)).where(ConfigVersion.kind == kind, ConfigVersion.key == key)) or 0
    errors, report = validate_content(kind, key, content)
    cv = ConfigVersion(kind=kind, key=key, version=latest + 1, content=content, status=ConfigStatus.DRAFT, notes=notes,
                       created_by_user_id=user_id, test_report={"errors": errors, **report})
    db.add(cv)
    db.flush()
    return cv


def publish(db: Session, cv: ConfigVersion, user_id: str | None) -> ConfigVersion:
    errors, report = validate_content(cv.kind, cv.key, cv.content)
    cv.test_report = {"errors": errors, **report}
    if errors:
        raise ConfigError("validation failed; version not published", errors, report)
    current = get_published(db, cv.kind, cv.key)
    if current is not None and current.id != cv.id:
        current.status = ConfigStatus.ARCHIVED
        db.flush()  # keep the "one published version" invariant at every flush
    cv.status = ConfigStatus.PUBLISHED
    cv.published_by_user_id = user_id
    cv.published_at = utcnow()
    db.flush()
    return cv


def seed_defaults(db: Session) -> int:
    created = 0
    for kind, defaults in ((ConfigKind.RULE, RULE_DEFAULTS), (ConfigKind.CHECKLIST, CHECKLIST_DEFAULTS), (ConfigKind.SETTINGS, SETTINGS_DEFAULTS)):
        for key, content in defaults.items():
            if db.scalar(select(ConfigVersion.id).where(ConfigVersion.kind == kind, ConfigVersion.key == key).limit(1)):
                continue
            cv = create_draft(db, kind, key, copy.deepcopy(content), None, "seeded default")
            publish(db, cv, None)
            created += 1
    return created
