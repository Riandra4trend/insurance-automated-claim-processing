"""Build, validate and test JDM (JSON Decision Model) graphs for the GoRules ZEN engine.

A rule-set is stored as {"jdm": <graph>, "tests": [{"name", "input", "expect"}], "description"}. The JDM part
opens unchanged in the GoRules editor. Because ZEN silently treats a malformed cell as "no match", every cell
is syntax-checked and every embedded test must pass before a version can be published.
"""
from __future__ import annotations

import json
from typing import Any

import zen

Row = list[str]


def decision_table(
    name: str,
    hit_policy: str,
    inputs: list[tuple[str, str]],
    outputs: list[tuple[str, str]],
    rows: list[Row],
) -> dict[str, Any]:
    """inputs/outputs: (field path, label). rows: input cells then output cells, optional trailing description."""
    in_cols = [{"id": f"i{i}", "name": label, "field": field} for i, (field, label) in enumerate(inputs)]
    out_cols = [{"id": f"o{i}", "name": label, "field": field} for i, (field, label) in enumerate(outputs)]
    rules = []
    width = len(inputs) + len(outputs)
    for r, row in enumerate(rows):
        if len(row) not in (width, width + 1):
            raise ValueError(f"{name}: row {r} has {len(row)} cells, expected {width} (+ optional description)")
        rule: dict[str, Any] = {"_id": f"r{r}"}
        for i in range(len(inputs)):
            rule[f"i{i}"] = row[i]
        for o in range(len(outputs)):
            rule[f"o{o}"] = row[len(inputs) + o]
        if len(row) == width + 1:
            rule["_description"] = row[-1]
        rules.append(rule)
    return {
        "nodes": [
            {"id": "input", "type": "inputNode", "name": "Request", "position": {"x": 80, "y": 200}},
            {
                "id": "table",
                "type": "decisionTableNode",
                "name": name,
                "position": {"x": 380, "y": 200},
                "content": {"hitPolicy": hit_policy, "inputs": in_cols, "outputs": out_cols, "rules": rules},
            },
            {"id": "output", "type": "outputNode", "name": "Response", "position": {"x": 760, "y": 200}},
        ],
        "edges": [
            {"id": "e1", "sourceId": "input", "targetId": "table", "type": "edge"},
            {"id": "e2", "sourceId": "table", "targetId": "output", "type": "edge"},
        ],
    }


def _parser_error(exc: Exception) -> str | None:
    text = str(exc)
    try:
        info = json.loads(text)
    except (ValueError, TypeError):
        return text
    return info.get("source") or text if info.get("type") == "parserError" else None


def validate_unary(cell: str) -> str | None:
    if cell is None or str(cell).strip() == "":
        return None
    try:
        zen.evaluate_unary_expression(str(cell), {"$": None})
    except Exception as exc:  # noqa: BLE001 - runtime type errors against null are fine, syntax errors are not
        return _parser_error(exc)
    return None


def validate_expression(expr: str) -> str | None:
    if expr is None or str(expr).strip() == "":
        return None
    try:
        zen.compile_expression(str(expr))
    except Exception as exc:  # noqa: BLE001
        return _parser_error(exc) or str(exc)
    return None


def validate_jdm(jdm: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(jdm, dict) or not isinstance(jdm.get("nodes"), list) or not isinstance(jdm.get("edges"), list):
        return ["JDM must contain 'nodes' and 'edges' lists"]
    types = [n.get("type") for n in jdm["nodes"]]
    if "inputNode" not in types or "outputNode" not in types:
        errors.append("JDM needs an inputNode and an outputNode")
    node_ids = {n.get("id") for n in jdm["nodes"]}
    for edge in jdm["edges"]:
        if edge.get("sourceId") not in node_ids or edge.get("targetId") not in node_ids:
            errors.append(f"edge {edge.get('id')} references an unknown node")
    for node in jdm["nodes"]:
        if node.get("type") != "decisionTableNode":
            continue
        content = node.get("content") or {}
        name = node.get("name", node.get("id"))
        if content.get("hitPolicy") not in ("first", "collect"):
            errors.append(f"{name}: hitPolicy must be 'first' or 'collect'")
        inputs = content.get("inputs") or []
        outputs = content.get("outputs") or []
        if not outputs:
            errors.append(f"{name}: at least one output column is required")
        for col in inputs:
            err = validate_expression(col.get("field") or "")
            if err:
                errors.append(f"{name}: input column '{col.get('name')}' field: {err}")
        for idx, rule in enumerate(content.get("rules") or []):
            for col in inputs:
                err = validate_unary(rule.get(col["id"], ""))
                if err:
                    errors.append(f"{name}: row {idx + 1}, column '{col.get('name')}': {err}")
            for col in outputs:
                cell = rule.get(col["id"], "")
                if str(cell).strip() == "":
                    continue
                err = validate_expression(cell)
                if err:
                    errors.append(f"{name}: row {idx + 1}, output '{col.get('name')}': {err}")
    return errors


def _subset(expected: Any, actual: Any) -> bool:
    if isinstance(expected, dict):
        return isinstance(actual, dict) and all(_subset(v, actual.get(k)) for k, v in expected.items())
    if isinstance(expected, list):
        if not isinstance(actual, list):
            return False
        # every expected element must be matched by a distinct actual element (order-insensitive)
        remaining = list(actual)
        for exp in expected:
            hit = next((i for i, act in enumerate(remaining) if _subset(exp, act)), None)
            if hit is None:
                return False
            remaining.pop(hit)
        return True
    if isinstance(expected, (int, float)) and isinstance(actual, (int, float)) and not isinstance(expected, bool):
        return abs(float(expected) - float(actual)) < 1e-9
    return expected == actual


def run_tests(jdm: dict[str, Any], tests: list[dict[str, Any]]) -> dict[str, Any]:
    """Each test: {"name", "input", "expect"} where expect is matched as a subset of the result.
    For collect tables, {"expect_absent": ["CODE"]} asserts that no row with that code fired."""
    engine = zen.ZenEngine()
    decision = engine.create_decision(json.dumps(jdm))
    results = []
    for test in tests:
        try:
            out = decision.evaluate(test.get("input") or {})["result"]
            ok = _subset(test.get("expect"), out) if "expect" in test else True
            absent = test.get("expect_absent") or []
            if absent:
                codes = {r.get("code") for r in (out if isinstance(out, list) else [out])}
                ok = ok and not (codes & set(absent))
            results.append({"name": test.get("name"), "passed": ok, "actual": out})
        except Exception as exc:  # noqa: BLE001
            results.append({"name": test.get("name"), "passed": False, "error": str(exc)})
    return {"passed": all(r["passed"] for r in results), "total": len(results), "results": results}
