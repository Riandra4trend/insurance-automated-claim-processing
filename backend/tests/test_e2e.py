"""End-to-end: every recommendation outcome, decisions with authority limits and four-eyes sign-off, SIU loop,
request-info loop with the customer, dashboard and link analysis."""
from sqlalchemy import select

from app.db import session_scope
from app.demo import synthetic as S
from app.demo.scenarios import _people
from app.models import Decision, Flag, Job, MessageDraft
from app.pipeline.worker import drain
from tests.conftest import claim_id

API = "/api/v1"


def _view_evidence(client, detail):
    client.get(detail["pages"][0]["image_url"])


def test_demo_scenarios_reach_expected_recommendations(demo):
    for key, row in demo.items():
        assert row["actual"] == row["expected"], f"scenario {key}: {row}"


def test_prd_example_card(client, tokens, demo):
    h = tokens("officer")
    cid = claim_id(client, h, demo["B"]["claim_number"])
    detail = client.post(f"{API}/claims/{cid}/open", headers=h).json()
    _view_evidence(client, detail)
    rec = client.get(f"{API}/claims/{cid}", headers=h).json()["recommendation"]
    assert rec["status"] == "REQUIRES_REVIEW" and 0.6 < rec["confidence"] < 0.95
    assert 15_000_000 <= rec["damage_low"] < rec["damage_high"] <= 26_000_000
    assert rec["net_payable_high"] == rec["damage_high"] - 300_000  # deductible Rp300k per event
    assert [r["polarity"] for r in rec["reasons"]].count("+") == 2
    assert rec["next_step"]["code"] == "VERIFY_ESTIMATE_LINES" and rec["next_step"]["params"]["lines"] == [7, 9]
    assert rec["narrative"]["id"] and rec["narrative"]["en"] and rec["rule_versions"]["recommendation"] >= 1
    invoice = next(d for d in client.get(f"{API}/claims/{cid}", headers=h).json()["documents"] if d["doc_type"] == "INVOICE")
    items = next(f for f in invoice["fields"] if f["field_name"] == "line_items")["value"]
    assert len(items) == 9 and all(i["bbox"] for i in items)


def test_approve_within_authority_is_final(client, tokens, demo):
    h = tokens("officer")
    cid = claim_id(client, h, demo["A"]["claim_number"])
    detail = client.post(f"{API}/claims/{cid}/open", headers=h).json()
    _view_evidence(client, detail)
    rec = client.get(f"{API}/claims/{cid}", headers=h).json()["recommendation"]
    bad = client.post(f"{API}/claims/{cid}/decisions", json={"decision_type": "APPROVE", "reason_code": "NOT_COVERED_PERIOD", "amount_approved": 1}, headers=h)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "INVALID_REASON_CODE"
    r = client.post(f"{API}/claims/{cid}/decisions", json={"decision_type": "APPROVE", "reason_code": "COVERED_DAMAGE_VERIFIED",
                                                           "amount_approved": rec["net_payable_high"]}, headers=h)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["decision"]["status"] == "FINAL" and body["decision"]["agrees_with_recommendation"] is True
    assert body["claim"]["status"] == "APPROVED"
    with session_scope() as db:
        assert db.scalar(select(Job).where(Job.claim_id == cid, Job.kind == "CORE_PUSH")) is not None
    again = client.post(f"{API}/claims/{cid}/decisions", json={"decision_type": "APPROVE", "reason_code": "COVERED_DAMAGE_VERIFIED", "amount_approved": 1}, headers=h)
    assert again.status_code == 409
    assert client.get(f"{API}/claims/{cid}/status", headers=tokens("siti")).json()["approved_amount"] == rec["net_payable_high"]


def test_above_authority_needs_supervisor_and_four_eyes(client, tokens, demo):
    o2 = tokens("officer2")  # personal limit Rp15M
    cid = claim_id(client, o2, demo["B"]["claim_number"])
    r = client.post(f"{API}/claims/{cid}/decisions", json={"decision_type": "APPROVE", "reason_code": "WORKSHOP_CONFIRMED",
                                                           "amount_approved": 19_000_000, "notes": "lines 7 and 9 removed"}, headers=o2)
    assert r.status_code == 201, r.text
    decision = r.json()["decision"]
    assert decision["status"] == "PENDING_APPROVAL" and decision["required_approval_role"] == "supervisor"
    assert r.json()["claim"]["status"] == "PENDING_APPROVAL"
    pending = client.get(f"{API}/queues/approvals", headers=tokens("supervisor")).json()["items"]
    assert any(i["id"] == cid and i["pending_decision"]["id"] == decision["id"] for i in pending)
    assert client.post(f"{API}/decisions/{decision['id']}/review", json={"approve": True}, headers=o2).status_code == 403
    assert client.post(f"{API}/decisions/{decision['id']}/review", json={"approve": False}, headers=tokens("supervisor")).status_code == 422  # note needed
    ok = client.post(f"{API}/decisions/{decision['id']}/review", json={"approve": True, "note": "verified with workshop"}, headers=tokens("supervisor"))
    assert ok.status_code == 200 and ok.json()["status"] == "APPROVED"
    assert client.get(f"{API}/claims/{cid}", headers=tokens("supervisor")).json()["status"] == "APPROVED"


def test_decline_requires_supervisor_sign_off(client, tokens, demo):
    h = tokens("officer")
    cid = claim_id(client, h, demo["E"]["claim_number"])
    r = client.post(f"{API}/claims/{cid}/decisions", json={"decision_type": "DECLINE", "reason_code": "NOT_COVERED_PERIOD"}, headers=h)
    assert r.status_code == 201 and r.json()["decision"]["status"] == "PENDING_APPROVAL"
    assert r.json()["decision"]["agrees_with_recommendation"] is True
    did = r.json()["decision"]["id"]
    assert client.post(f"{API}/decisions/{did}/review", json={"approve": True}, headers=h).status_code == 403
    assert client.post(f"{API}/decisions/{did}/review", json={"approve": True, "note": "policy expired"}, headers=tokens("supervisor")).status_code == 200
    assert client.get(f"{API}/claims/{cid}", headers=h).json()["status"] == "DECLINED"
    draft = client.post(f"{API}/claims/{cid}/messages", json={"kind": "DECLINE_EXPLANATION"}, headers=h).json()
    assert "periode" in draft["body"]["id"].lower() or "period" in draft["body"]["en"].lower()


def test_siu_loop_never_declines_and_dismissed_flags_stay_dismissed(client, tokens, demo):
    h = tokens("officer")
    cid = claim_id(client, h, demo["D"]["claim_number"])
    r = client.post(f"{API}/claims/{cid}/decisions", json={"decision_type": "REFER_TO_INVESTIGATION", "reason_code": "SUSPICIOUS_EVIDENCE"}, headers=h)
    assert r.status_code == 201 and r.json()["claim"]["status"] == "REFERRED_TO_SIU"
    blocked = client.post(f"{API}/claims/{cid}/decisions", json={"decision_type": "APPROVE", "reason_code": "AI_FALSE_FLAG", "amount_approved": 1000}, headers=h)
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "SIU_CASE_OPEN"
    siu = tokens("siu")
    detail = client.get(f"{API}/claims/{cid}", headers=siu).json()
    case = detail["siu_cases"][-1]
    assert {"PHOTO_REUSED_OTHER_CLAIM", "RF_SHARED_BANK_ACCOUNT"} <= set(case["reason_codes"])
    graph = client.get(f"{API}/claims/{cid}/graph?hops=2", headers=siu).json()
    assert any(n["label"] == "H-2026-0420" for n in graph["nodes"]) and graph["linked_claims"] >= 1
    assert not any("8830456712" in n["label"] for n in graph["nodes"])  # identifiers are masked
    r = client.patch(f"{API}/siu-cases/{case['id']}", json={"status": "CLEARED", "outcome_note": "same owner, photo re-sent by agent"}, headers=siu)
    assert r.status_code == 200
    drain()
    after = client.get(f"{API}/claims/{cid}", headers=siu).json()
    assert after["status"] == "IN_REVIEW"
    assert all(f["status"] == "DISMISSED" for f in after["flags"])
    assert after["recommendation_status"] != "REFER_TO_INVESTIGATION"
    with session_scope() as db:
        assert db.scalar(select(Flag).where(Flag.claim_id == cid, Flag.is_current.is_(True), Flag.status == "OPEN")) is None


def test_request_info_loop_with_customer(client, tokens, demo):
    h = tokens("officer")
    cid = claim_id(client, h, demo["C"]["claim_number"])
    r = client.post(f"{API}/claims/{cid}/decisions", json={"decision_type": "REQUEST_INFO", "reason_code": "MISSING_DOCUMENTS",
                                                           "requested_items": ["SIM pengemudi", "Formulir klaim"]}, headers=h)
    assert r.status_code == 201 and r.json()["claim"]["status"] == "INFO_REQUESTED"
    detail = client.get(f"{API}/claims/{cid}", headers=h).json()
    draft = next(m for m in detail["messages"] if m["status"] == "DRAFT")
    sent = client.post(f"{API}/messages/{draft['id']}/send", json={}, headers=h)
    assert sent.status_code == 200
    with session_scope() as db:
        assert db.get(MessageDraft, draft["id"]).status == "SENT"
    # the claim was officer-assisted: the officer uploads the SIM on the customer's behalf
    p = _people()["ratna"]
    up = client.post(f"{API}/claims/{cid}/files", files=[("files", ("sim.jpg", S.sim(p, seed=99), "image/jpeg"))], data={"declared_type": "SIM"}, headers=h)
    assert up.json()["results"][0]["ok"]
    drain()
    detail = client.get(f"{API}/claims/{cid}", headers=h).json()
    assert detail["status"] == "AWAITING_DOCUMENTS"  # claim form still missing
    sim_item = next(i for i in detail["checklist"]["items"] if i["key"] == "SIM")
    assert sim_item["status"] == "SATISFIED"


def test_dashboard_and_timeline(client, tokens, demo):
    m = client.get(f"{API}/dashboard?days=30", headers=tokens("supervisor")).json()
    assert m["volume"]["submitted"] >= 5
    assert m["triage"]["triaged_automatically_pct"] > 0
    assert m["overrides"]["decisions"] >= 1 and m["fraud"]["referrals"] >= 1
    h = tokens("officer")
    cid = claim_id(client, h, demo["B"]["claim_number"])
    tl = client.get(f"{API}/claims/{cid}/timeline", headers=h).json()
    assert tl["pipeline_runs"] and {s["name"] for s in tl["pipeline_runs"][0]["steps"]} >= {"ingest", "assess"}
    assert any(e["action"] == "DECISION" for e in tl["events"])
    with session_scope() as db:
        assert db.scalar(select(Decision).where(Decision.claim_id == cid)) is not None


def test_flag_review_on_superseded_row_is_kept(client, tokens, demo):
    """A reviewer acting on a flag row that a newer pipeline run replaced must not lose the review."""
    siu, officer = tokens("siu"), tokens("officer")
    cid = claim_id(client, officer, demo["D"]["claim_number"])
    old = next(f for f in client.get(f"{API}/claims/{cid}", headers=siu).json()["flags"] if f["code"] == "RF_EARLY_CLAIM_INCEPTION")
    assert client.post(f"{API}/claims/{cid}/rerun", headers=officer).status_code == 200
    drain()  # a new run supersedes the flag rows the reviewer is looking at
    r = client.post(f"{API}/flags/{old['id']}/review", json={"status": "CONFIRMED", "note": "new policy, verified"}, headers=siu)
    assert r.status_code == 200
    current = next(f for f in client.get(f"{API}/claims/{cid}", headers=siu).json()["flags"] if f["code"] == "RF_EARLY_CLAIM_INCEPTION")
    assert current["status"] == "CONFIRMED"
    drain()  # the review queued another run: the outcome must survive it
    current = next(f for f in client.get(f"{API}/claims/{cid}", headers=siu).json()["flags"] if f["code"] == "RF_EARLY_CLAIM_INCEPTION")
    assert current["status"] == "CONFIRMED" and current["review_note"] == "new policy, verified"
