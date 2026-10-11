"""Test configuration: isolated SQLite database + object store in a temp dir, demo data loaded once per session."""
from __future__ import annotations

import os
import tempfile

import pytest

_TMP = tempfile.mkdtemp(prefix="claims-tests-")
os.environ.update({
    "DATA_DIR": _TMP,
    "DATABASE_URL": os.environ.get("TEST_DATABASE_URL", ""),  # e.g. postgresql+psycopg://claims:claims@localhost:55432/claims_test
    "ENVIRONMENT": "development",
    "EMBEDDED_WORKER": "false",
    "LOG_LEVEL": "WARNING",
    "LLM_ENABLED": "false",
    "AUTH_MODE": "local",
    "CORE_SYSTEM_BACKEND": "local",
    "STORAGE_BACKEND": "local",
})

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

PASSWORD = "demo1234"


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture(scope="session")
def demo(client):
    """The five demo scenarios, processed through the full pipeline once (OCR included, ~1 minute)."""
    from app.demo.load import load

    return {row["scenario"]: row for row in load()}


@pytest.fixture(scope="session")
def tokens(client):
    cache: dict[str, dict[str, str]] = {}

    def get(username: str) -> dict[str, str]:
        if username not in cache:
            r = client.post("/api/v1/auth/login", json={"username": username, "password": PASSWORD})
            assert r.status_code == 200, r.text
            cache[username] = {"Authorization": f"Bearer {r.json()['access_token']}"}
        return cache[username]

    return get


def claim_id(client, headers, claim_number: str) -> str:
    r = client.get("/api/v1/claims", params={"q": claim_number}, headers=headers)
    assert r.status_code == 200, r.text
    items = [c for c in r.json()["items"] if c["claim_number"] == claim_number]
    assert items, f"{claim_number} not found"
    return items[0]["id"]
