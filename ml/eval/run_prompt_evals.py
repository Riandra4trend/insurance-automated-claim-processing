"""Run the 50-case evaluation sets against the configured LLM routes (or the rule-based extractor baseline).

Gate before switching a model ID or prompt version: exit code 1 when a metric is below its threshold.

    python ml/eval/run_prompt_evals.py --steps extraction,narrative          # uses LLM_* settings
    python ml/eval/run_prompt_evals.py --steps extraction --baseline rules    # no LLM: deterministic extractors
Cases are synthetic, so DATA classification SYNTHETIC is used for the privacy gate.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common  # noqa: E402,F401

THRESHOLDS = {"extraction": 0.95, "contradiction": 0.80, "narrative": 0.95, "message_draft": 0.95}
PII = re.compile(r"(?<!\d)\d{16}(?!\d)|(?:\+?62|0)8\d{8,12}")


def load(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def eval_extraction(cases: list[dict], baseline: bool) -> dict:
    from app.extract.fields import normalize_value
    from app.extract.lines import DocText
    from app.extract.rule_extractors import EXTRACTORS
    from app.extract.specs import spec_for
    from app.llm.gateway import LLMInvalidOutput, get_gateway
    from app.llm.prompts import EXTRACTION_SYSTEM, extraction_model, extraction_prompt

    total = correct = invalid = 0
    misses: list[dict] = []
    for case in cases:
        doc = DocText([("p0", [{"id": l["id"].split(":", 1)[1], "text": l["text"], "conf": l["conf"], "bbox": l.get("bbox") or [0, 0, 1, 1]} for l in case["lines"]])])
        kinds = {s.name: s.kind for s in spec_for(case["doc_type"])}
        if baseline:
            raw = {k: c.value for k, c in EXTRACTORS[case["doc_type"]](doc).items()}
        else:
            try:
                out = get_gateway().structured("extraction", EXTRACTION_SYSTEM, extraction_prompt(case["doc_type"], doc.lines),
                                               extraction_model(case["doc_type"]), "SYNTHETIC").data
                raw = {k: (v.value if hasattr(v, "value") else v) for k, v in out}
            except LLMInvalidOutput:
                invalid += 1
                raw = {}
        for field, expected in case["expected"].items():
            total += 1
            got = normalize_value(kinds.get(field, "text"), raw.get(field)).value if raw.get(field) not in (None, "") else None
            if got == expected or (isinstance(got, str) and isinstance(expected, str) and got.upper() == expected.upper()):
                correct += 1
            else:
                misses.append({"case": case["id"], "field": field, "expected": expected, "got": got})
    return {"score": correct / total if total else 0.0, "fields": total, "correct": correct, "invalid_outputs": invalid, "misses": misses[:25]}


def eval_contradiction(cases: list[dict]) -> dict:
    from app.llm.gateway import get_gateway
    from app.llm.prompts import CONTRADICTION_SYSTEM, ContradictionOut, contradiction_prompt

    tp = fp = fn = tn = 0
    for case in cases:
        out = get_gateway().structured("contradiction", CONTRADICTION_SYSTEM, contradiction_prompt(case["payload"]), ContradictionOut, "SYNTHETIC").data
        predicted, actual = bool(out.contradictions), case["expected"]["has_contradiction"]
        tp += predicted and actual
        fp += predicted and not actual
        fn += actual and not predicted
        tn += not predicted and not actual
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {"score": f1, "precision": precision, "recall": recall, "tp": tp, "fp": fp, "fn": fn, "tn": tn}


def eval_narrative(cases: list[dict]) -> dict:
    from app.llm.gateway import get_gateway
    from app.llm.prompts import NARRATIVE_SYSTEM, NarrativeOut, narrative_prompt

    ok = 0
    failures = []
    for case in cases:
        out = get_gateway().structured("narrative", NARRATIVE_SYSTEM, narrative_prompt(case["findings"]), NarrativeOut, "SYNTHETIC").data
        text = (out.narrative_id + " " + out.narrative_en)
        status_words = {"FAST_TRACK_APPROVE": "approv", "REQUIRES_REVIEW": "review", "REQUEST_MORE_INFO": "info",
                        "REFER_TO_INVESTIGATION": "investig", "LIKELY_NOT_COVERED": "cover"}
        checks = [status_words[case["findings"]["recommendation"]] in out.narrative_en.lower(), not PII.search(text),
                  len(out.narrative_id) > 40 and len(out.narrative_en) > 40]
        if all(checks):
            ok += 1
        else:
            failures.append({"case": case["id"], "checks": checks})
    return {"score": ok / len(cases), "passed": ok, "failures": failures[:20]}


def eval_messages(cases: list[dict]) -> dict:
    from app.llm.gateway import get_gateway
    from app.llm.prompts import MESSAGE_SYSTEM, MessageOut, message_prompt

    banned = re.compile(r"\b(fraud|penipuan|investigasi|investigation|pasti dibayar|guaranteed)\b", re.IGNORECASE)
    ok = 0
    failures = []
    for case in cases:
        out = get_gateway().structured("message_draft", MESSAGE_SYSTEM, message_prompt(case["facts"]), MessageOut, "SYNTHETIC").data
        body = out.body_id + " " + out.body_en
        checks = [case["facts"]["claim_number"] in (out.subject_id + out.subject_en + body), not banned.search(body), not PII.search(body)]
        if all(checks):
            ok += 1
        else:
            failures.append({"case": case["id"], "checks": checks})
    return {"score": ok / len(cases), "passed": ok, "failures": failures[:20]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cases", type=Path, default=Path(__file__).parent / "cases")
    ap.add_argument("--steps", default="extraction,contradiction,narrative,message_draft")
    ap.add_argument("--baseline", choices=["rules"], default=None)
    ap.add_argument("--report", type=Path, default=Path(__file__).parent / "reports")
    args = ap.parse_args()

    from app.config import get_settings

    s = get_settings()
    report: dict = {"at": datetime.now().isoformat(timespec="seconds"), "routes": {k: v.model_dump() for k, v in s.llm_routes.items()},
                    "baseline": args.baseline, "results": {}}
    failed = False
    for step in [x.strip() for x in args.steps.split(",") if x.strip()]:
        cases = load(args.cases / f"{step}.jsonl")
        started = time.time()
        if step == "extraction":
            result = eval_extraction(cases, args.baseline == "rules")
        elif args.baseline:
            continue
        elif step == "contradiction":
            result = eval_contradiction(cases)
        elif step == "narrative":
            result = eval_narrative(cases)
        else:
            result = eval_messages(cases)
        result["seconds"] = round(time.time() - started, 1)
        result["threshold"] = THRESHOLDS[step]
        result["passed_gate"] = result["score"] >= THRESHOLDS[step]
        failed |= not result["passed_gate"]
        report["results"][step] = result
        print(f"{step:15s} score={result['score']:.3f} threshold={THRESHOLDS[step]} {'PASS' if result['passed_gate'] else 'FAIL'}")
    args.report.mkdir(parents=True, exist_ok=True)
    out = args.report / f"eval-{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps(report, indent=2, default=str), encoding="utf-8")
    print("report:", out)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
