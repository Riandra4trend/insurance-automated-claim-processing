import base64
import os

import pytest

from app.config import LLMRoute, Settings
from app.enums import DataClass
from app.llm.privacy import PrivacyGateBlocked, assert_allowed, route_violations, scrub
from app.logging_setup import mask_pii
from app.security.crypto import CryptoService, DecryptionError
from app.services.calibration import fit_isotonic


def _key() -> bytes:
    return os.urandom(32)


def test_field_encryption_roundtrip_and_rotation():
    old, blind = _key(), _key()
    c_old = CryptoService(old, blind)
    token = c_old.encrypt_field("3174055708900003")
    assert token.startswith("f1:") and "3174" not in token
    c_new = CryptoService(_key(), blind, previous_master_key=old)
    assert c_new.decrypt_field(token) == "3174055708900003"  # rotated key still reads old data
    with pytest.raises(DecryptionError):
        CryptoService(_key(), blind).decrypt_field(token)
    assert c_old.blind_index("5270123456", "bank") == c_new.blind_index("5270123456", "bank")
    assert c_old.blind_index("5270123456", "bank") != c_old.blind_index("5270123456", "phone")  # domain separation


def test_blob_encryption_is_bound_to_its_key():
    c = CryptoService(_key(), _key())
    blob = c.encrypt_blob(b"page image bytes", "claims/a/pages/1.png")
    assert c.decrypt_blob(blob, "claims/a/pages/1.png") == b"page image bytes"
    with pytest.raises(DecryptionError):
        c.decrypt_blob(blob, "claims/b/pages/1.png")  # swapped between objects
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(DecryptionError):
        c.decrypt_blob(tampered, "claims/a/pages/1.png")


def test_log_masking():
    text = mask_pii("NIK 3174055708900003 phone 081234567801 rek 5270123456 mail siti@example.com Bearer abc.def.ghi")
    assert "3174055708900003" not in text and "081234567801" not in text and "5270123456" not in text
    assert "siti@example.com" not in text and "abc.def.ghi" not in text


def _settings(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


def test_privacy_gate():
    free, paid = LLMRoute(model="gemini-3.5-flash-lite", tier="free"), LLMRoute(model="gemini-3.5-flash-lite", tier="paid")
    dev, prod = _settings(environment="development"), _settings(environment="production")
    assert_allowed("extraction", free, dev, DataClass.SYNTHETIC)  # development on synthetic data: allowed
    with pytest.raises(PrivacyGateBlocked):
        assert_allowed("extraction", free, dev, DataClass.REAL)  # real personal data never goes to the free tier
    with pytest.raises(PrivacyGateBlocked):
        assert_allowed("extraction", free, prod, DataClass.SYNTHETIC)  # production never uses the free tier for PII steps
    assert_allowed("extraction", paid, prod, DataClass.REAL)
    with pytest.raises(PrivacyGateBlocked):
        assert_allowed("narrative", free, prod, DataClass.REAL)  # de-identified step, but free tier not opted in
    prod_opt_in = _settings(environment="production", llm_allow_free_tier_non_pii=True)
    assert_allowed("narrative", free, prod_opt_in, DataClass.REAL)


def test_production_refuses_unsafe_configuration():
    s = _settings(environment="production", llm_enabled=True)
    problems = s.production_problems()
    assert any("MASTER_KEY" in p for p in problems)
    assert any("JWT_SECRET" in p for p in problems)
    assert any("SQLite" in p for p in problems)
    assert any("privacy gate" in p for p in problems)
    k = base64.b64encode(os.urandom(32)).decode()
    ok = _settings(environment="production", master_key=k, blind_index_key=k, jwt_secret="x" * 40,
                   database_url="postgresql+psycopg://u:p@db/claims", llm_enabled=True,
                   llm_routes={s: LLMRoute(model="qwen3.5", tier="self_hosted") for s in ("extraction", "contradiction", "narrative", "message_draft")})
    assert ok.production_problems() == []
    assert route_violations(ok) == []


def test_scrub_removes_personal_data():
    text, n = scrub("Claimant SITI RAHAYU NIK 3174055708900003 phone 081234567801", ["SITI RAHAYU"])
    assert "SITI" not in text and "3174055708900003" not in text and "081234567801" not in text and n == 3


def test_isotonic_calibration_is_monotonic_and_needs_data():
    assert fit_isotonic([0.5] * 10, [True] * 10) is None  # not enough decisions yet
    raw = [i / 100 for i in range(100)]
    agree = [r > 0.6 for r in raw]
    model = fit_isotonic(raw, agree)
    preds = [model.predict(x) for x in (0.1, 0.4, 0.65, 0.9)]
    assert preds == sorted(preds) and preds[0] < 0.2 and preds[-1] > 0.8
