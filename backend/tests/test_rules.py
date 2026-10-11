import copy

import pytest

from app.db import session_scope
from app.enums import ConfigKind
from app.rules.defaults import CHECKLIST_DEFAULTS, RULE_DEFAULTS
from app.rules.jdm import run_tests, validate_jdm
from app.services import config_store


@pytest.mark.parametrize("key", sorted(RULE_DEFAULTS))
def test_default_rule_tables_are_valid_and_pass_their_tests(key):
    rs = RULE_DEFAULTS[key]
    assert validate_jdm(rs["jdm"]) == []
    report = run_tests(rs["jdm"], rs["tests"])
    assert report["passed"], [r for r in report["results"] if not r["passed"]]


def test_broken_cell_is_rejected():
    rs = copy.deepcopy(RULE_DEFAULTS["coverage"])
    rs["jdm"]["nodes"][1]["content"]["rules"][2]["i2"] = "< < 0"
    errors = validate_jdm(rs["jdm"])
    assert errors and "row 3" in errors[0]


def test_bad_output_expression_is_rejected():
    rs = copy.deepcopy(RULE_DEFAULTS["recommendation"])
    rs["jdm"]["nodes"][1]["content"]["rules"][0]["o0"] = '"LIKELY_NOT_COVERED" +'
    assert any("output" in e for e in validate_jdm(rs["jdm"]))


def test_publish_requires_passing_tests(client):
    with session_scope() as db:
        content = copy.deepcopy(RULE_DEFAULTS["red_flags"])
        # claims ops raise the early-claim window to 45 days, but forget to update the test -> still passes (subset)
        content["jdm"]["nodes"][1]["content"]["rules"][0]["i0"] = "[0..45]"
        draft = config_store.create_draft(db, ConfigKind.RULE, "red_flags", content, None, "45 day window")
        published = config_store.publish(db, draft, None)
        assert published.status == "PUBLISHED"
        # a version whose own test fails cannot be published
        bad = copy.deepcopy(content)
        bad["tests"].append({"name": "contradiction", "input": {"history": {"claims_12m": 5}}, "expect_absent": ["RF_FREQUENT_CLAIMS"]})
        bad_draft = config_store.create_draft(db, ConfigKind.RULE, "red_flags", bad, None, "bad")
        with pytest.raises(config_store.ConfigError) as exc:
            config_store.publish(db, bad_draft, None)
        assert "tests failed" in exc.value.errors[0]
        # restore the default for the rest of the session
        config_store.publish(db, config_store.create_draft(db, ConfigKind.RULE, "red_flags", copy.deepcopy(RULE_DEFAULTS["red_flags"]), None, "restore"), None)
        versions = config_store.list_versions(db, ConfigKind.RULE, "red_flags")
        assert sum(1 for v in versions if v.status == "PUBLISHED") == 1


def test_checklist_validation():
    errors, _ = config_store.validate_content(ConfigKind.CHECKLIST, "MOTOR_OD", {"items": [{"key": "A", "doc_type": "NOPE"}]})
    assert any("unknown doc_type" in e for e in errors)
    errors, _ = config_store.validate_content(ConfigKind.CHECKLIST, "MOTOR_OD", CHECKLIST_DEFAULTS["MOTOR_OD"])
    assert errors == []
    bad_expr = copy.deepcopy(CHECKLIST_DEFAULTS["MOTOR_OD"])
    bad_expr["items"][4]["required_if"] = "claim.third_party == "
    assert any("required_if" in e for e in config_store.validate_content(ConfigKind.CHECKLIST, "MOTOR_OD", bad_expr)[0])


def test_authority_settings_validation():
    errors, _ = config_store.validate_content(ConfigKind.SETTINGS, "authority", {"limits": {"officer": 200_000_000, "supervisor": 100_000_000}})
    assert any("cannot exceed" in e for e in errors)
