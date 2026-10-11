"""API behaviour: authentication, role-based access, intake validation, signed media, evidence-first review."""
from datetime import date, timedelta

from sqlalchemy import func, select

from app.config import get_settings
from app.db import session_scope
from app.demo import synthetic as S
from app.demo.scenarios import _people
from app.models import AuditEvent, FieldCorrection, Job
from app.pipeline.worker import drain
from tests.conftest import claim_id

API = "/api/v1"


def _new_claim(client, headers, **overrides):
    body = {"claim_type": "MOTOR_OD", "policy_number": "MV-2026-000105", "incident_date": (date.today() - timedelta(days=1)).isoformat(),
            "incident_time": "10:00", "incident_location": "Jl. Gatot Subroto, Jakarta", "peril": "COLLISION", "narrative": "Tergores di parkiran."}
    body.update(overrides)
    r = client.post(f"{API}/claims", json=body, headers=headers)
    assert r.status_code == 201, r.text
    return r.json()


def test_login_and_me(client, tokens):
    assert client.post(f"{API}/auth/login", json={"username": "officer", "password": "wrong"}).status_code == 401
    me = client.get(f"{API}/auth/me", headers=tokens("officer")).json()
    assert me["roles"] == ["officer"]
    assert client.get(f"{API}/auth/me").status_code == 401
    assert client.get(f"{API}/auth/me", headers={"Authorization": "Bearer nonsense"}).status_code == 401
    assert client.get(f"{API}/auth/config").json()["mode"] == "local"


def test_policyholder_isolation_and_role_checks(client, tokens, demo):
    siti, budi = tokens("siti"), tokens("budi")
    mine = client.get(f"{API}/claims", headers=siti).json()["items"]
    assert mine and all(c["claim_number"] == demo["A"]["claim_number"] for c in mine)
    a_id = mine[0]["id"]
    assert client.get(f"{API}/claims/{a_id}", headers=budi).status_code == 404  # existence is not revealed
    status = client.get(f"{API}/claims/{a_id}", headers=siti).json()
    assert "recommendation" not in status and "flags" not in status  # customers never see internal assessment
    assert client.get(f"{API}/queues/officer", headers=siti).status_code == 403
    assert client.post(f"{API}/admin/users", json={"username": "x1", "full_name": "X", "roles": ["officer"]}, headers=tokens("officer")).status_code == 403
    assert client.get(f"{API}/dashboard", headers=tokens("officer")).status_code == 403


def test_claim_validation(client, tokens):
    h = tokens("budi")
    r = client.post(f"{API}/claims", json={"claim_type": "MOTOR_OD", "incident_date": (date.today() + timedelta(days=3)).isoformat()}, headers=h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "INCIDENT_IN_FUTURE"
    r = client.post(f"{API}/claims", json={"claim_type": "HEALTH"}, headers=h)
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_CLAIM_TYPE"
    claim = _new_claim(client, h, policy_number=None)
    r = client.post(f"{API}/claims/{claim['id']}/submit", headers=h)
    assert r.status_code == 422 and r.json()["error"]["code"] in ("MISSING_CLAIM_DETAILS", "NO_DOCUMENTS")
    r = client.post(f"{API}/claims", json={"claim_type": "MOTOR_OD", "data_class": "SYNTHETIC"}, headers=h)
    assert r.status_code == 403  # customers cannot mark their own data as synthetic (privacy gate bypass)


def test_upload_validation_quality_and_live_checklist(client, tokens):
    h = tokens("budi")
    claim = _new_claim(client, h)
    cid = claim["id"]
    p = _people()["budi"]
    ktp = S.ktp(p, seed=91)
    files = [("files", ("ktp.jpg", ktp, "image/jpeg"))]
    r = client.post(f"{API}/claims/{cid}/files", files=files, data={"declared_type": "KTP"}, headers=h)
    assert r.status_code == 201 and r.json()["results"][0]["ok"] is True
    item = next(i for i in r.json()["checklist"]["items"] if i["key"] == "KTP")
    assert item["status"] == "PENDING_CLASSIFICATION"  # live status before processing
    dup = client.post(f"{API}/claims/{cid}/files", files=files, data={"declared_type": "KTP"}, headers=h).json()["results"][0]
    assert dup["ok"] and dup["duplicate"] is True
    bad = client.post(f"{API}/claims/{cid}/files", files=[("files", ("x.gif", b"GIF89a....", "image/gif")), ("files", ("e.pdf", b"", "application/pdf"))],
                      headers=h).json()["results"]
    assert [x["error"]["code"] for x in bad] == ["UNSUPPORTED_TYPE", "EMPTY_FILE"]
    assert bad[0]["error"]["message"]["id"]  # bilingual message
    blurry = S.vehicle_photo("CLOSE_UP", S.Car("B 8642 UVW", "SUZUKI", "ERTIGA", 2022, 1462, "MHYKZE81SNJ864200", "K15B", "PUTIH", "WHITE"),
                             [S.Damage("REAR_BUMPER", "DENT", 0.2)], None, seed=5, blur=8)
    res = client.post(f"{API}/claims/{cid}/files", files=[("files", ("blur.jpg", blurry, "image/jpeg"))], data={"declared_slot": "DAMAGE_CLOSEUP"},
                      headers=h).json()["results"][0]
    assert res["file"]["needs_retake"] is True and any(i["code"] == "QUALITY_BLURRY" for i in res["quality_issues"])
    drain()
    status = client.get(f"{API}/claims/{cid}/status", headers=h).json()
    ktp_item = next(i for i in status["checklist"]["items"] if i["key"] == "KTP")
    assert ktp_item["status"] == "SATISFIED"
    assert any(rq["file_id"] == res["file"]["id"] for rq in status["retake_requests"])
    # retake: replace the blurry photo
    sharp = S.vehicle_photo("CLOSE_UP", S.Car("B 8642 UVW", "SUZUKI", "ERTIGA", 2022, 1462, "MHYKZE81SNJ864200", "K15B", "PUTIH", "WHITE"),
                            [S.Damage("REAR_BUMPER", "DENT", 0.2)], None, seed=6)
    rep = client.post(f"{API}/claims/{cid}/files", files=[("files", ("sharp.jpg", sharp, "image/jpeg"))],
                      data={"replaces_file_id": res["file"]["id"]}, headers=h).json()["results"][0]
    assert rep["ok"] and not rep["file"]["needs_retake"] and rep["file"]["declared_slot"] == "DAMAGE_CLOSEUP"
    drain()
    status = client.get(f"{API}/claims/{cid}/status", headers=h).json()
    assert not status["retake_requests"]


def test_upload_limit(client, tokens):
    h = tokens("budi")
    claim = _new_claim(client, h)
    s = get_settings()
    original = s.max_files_per_claim
    s.max_files_per_claim = 1
    try:
        first = client.post(f"{API}/claims/{claim['id']}/files", files=[("files", ("a.jpg", S.ktp(_people()["budi"], seed=1), "image/jpeg"))], headers=h)
        second = client.post(f"{API}/claims/{claim['id']}/files", files=[("files", ("b.jpg", S.ktp(_people()["budi"], seed=2), "image/jpeg"))], headers=h)
        assert first.json()["results"][0]["ok"] and second.json()["results"][0]["error"]["code"] == "TOO_MANY_FILES"
    finally:
        s.max_files_per_claim = original


def test_signed_media_and_evidence_first_review(client, tokens, demo):
    officer2 = tokens("officer2")
    cid = claim_id(client, officer2, demo["A"]["claim_number"])
    detail = client.get(f"{API}/claims/{cid}", headers=officer2).json()
    assert detail["recommendation"]["hidden"] is True  # evidence first (anti rubber-stamping)
    assert detail["claimant"]["masked"] and "•" in (detail["claimant"]["nik"] or "•")
    url = detail["pages"][0]["image_url"]
    assert client.get(url.replace("sig=", "sig=x")).status_code == 403
    img = client.get(url)
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    detail = client.get(f"{API}/claims/{cid}", headers=officer2).json()
    assert detail["recommendation"]["hidden"] is False and detail["recommendation"]["status"] == "FAST_TRACK_APPROVE"
    pii = client.get(f"{API}/claims/{cid}/pii", headers=officer2).json()
    assert pii["nik"] == "3174055708900003" and pii["masked"] is False
    with session_scope() as db:
        views = db.scalar(select(func.count(AuditEvent.id)).where(AuditEvent.claim_id == cid, AuditEvent.action == "VIEW_PAGE"))
        reveals = db.scalar(select(func.count(AuditEvent.id)).where(AuditEvent.claim_id == cid, AuditEvent.action == "PII_REVEALED"))
    assert views >= 1 and reveals == 1


def test_field_correction_is_logged_and_survives_reprocessing(client, tokens, demo):
    h = tokens("supervisor")
    cid = claim_id(client, h, demo["C"]["claim_number"])
    detail = client.get(f"{API}/claims/{cid}", headers=h).json()
    ktp = next(d for d in detail["documents"] if d["doc_type"] == "KTP")
    name = next(f for f in ktp["fields"] if f["field_name"] == "name")
    bad = client.patch(f"{API}/fields/{name['id']}", json={"action": "correct", "value": "!!"}, headers=h)
    assert bad.status_code == 422
    ok = client.patch(f"{API}/fields/{name['id']}", json={"action": "correct", "value": "Ratna Sari Dewi", "note": "per KTP"}, headers=h)
    assert ok.status_code == 200 and ok.json()["status"] == "CORRECTED" and ok.json()["value"] == "RATNA SARI DEWI"
    with session_scope() as db:
        assert db.scalar(select(func.count(FieldCorrection.id)).where(FieldCorrection.field_id == name["id"])) == 1
        assert db.scalar(select(func.count(Job.id)).where(Job.claim_id == cid, Job.status == "QUEUED")) >= 1
    drain()
    detail = client.get(f"{API}/claims/{cid}", headers=h).json()
    field = next(f for d in detail["documents"] for f in d["fields"] if f["id"] == name["id"])
    assert field["status"] == "CORRECTED" and field["value"] == "RATNA SARI DEWI"


def test_admin_endpoints(client, tokens):
    h = tokens("admin")
    rules = client.get(f"{API}/admin/configs/RULE", headers=h).json()["items"]
    assert {r["key"] for r in rules} >= {"coverage", "consistency", "red_flags", "recommendation", "routing"}
    version = client.get(f"{API}/admin/configs/RULE/coverage/versions/1", headers=h).json()
    bad = dict(version["content"])
    bad["jdm"] = {"nodes": [], "edges": []}
    draft = client.post(f"{API}/admin/configs/RULE/coverage/drafts", json={"content": bad, "notes": "broken"}, headers=h).json()
    pub = client.post(f"{API}/admin/configs/RULE/coverage/versions/{draft['version']}/publish", headers=h)
    assert pub.status_code == 422 and pub.json()["error"]["code"] == "CONFIG_INVALID"
    users = client.get(f"{API}/admin/users", headers=h).json()["items"]
    officer2 = next(u for u in users if u["username"] == "officer2")
    assert officer2["effective_authority"] == 15_000_000
    assert client.get(f"{API}/admin/price-list?make=TOYOTA", headers=h).json()["items"]
    r = client.post(f"{API}/admin/price-list/import", files={"file": ("p.csv", b"make,model,part,price_low,price_high\nTOYOTA,RUSH,FRONT_BUMPER,2000000,2600000\nX,Y,NOPE,1,2\n", "text/csv")},
                    headers=h).json()
    assert r["added"] == 1 and len(r["errors"]) == 1
    wh = client.post(f"{API}/admin/webhooks", json={"name": "core", "url": "http://127.0.0.1:9/hook", "secret": "s" * 20, "events": ["claim.decided"]}, headers=h)
    assert wh.status_code == 201
    assert client.post(f"{API}/admin/webhooks", json={"name": "x", "url": "http://x", "secret": "s" * 20, "events": ["nope"]}, headers=h).status_code == 422
    assert client.get(f"{API}/health/ready").json()["status"] == "ready"


def test_login_throttle(client):
    from app.api.routes_auth import throttle

    for _ in range(8):
        assert client.post(f"{API}/auth/login", json={"username": "committee", "password": "wrong"}).status_code == 401
    blocked = client.post(f"{API}/auth/login", json={"username": "committee", "password": "demo1234"})
    assert blocked.status_code == 429 and int(blocked.headers["Retry-After"]) > 0
    throttle._failures.clear()
    assert client.post(f"{API}/auth/login", json={"username": "committee", "password": "demo1234"}).status_code == 200


def test_review_fixes_customer_view_authority_and_surveyors(client, tokens, demo):
    item = client.get(f"{API}/claims", headers=tokens("siti")).json()["items"][0]
    for internal in ("recommendation_status", "recommendation_confidence", "fraud_score", "queue", "assigned_to", "priority_score", "net_payable_high"):
        assert internal not in item, internal
    assert {"claim_number", "status", "status_label", "action_needed"} <= set(item)
    me = client.get(f"{API}/auth/me", headers=tokens("officer2")).json()
    assert me["effective_authority"] == 15_000_000 and me["role_limits"]["officer"] == 25_000_000
    assert client.get(f"{API}/auth/me", headers=tokens("committee")).json()["effective_authority"] is None  # unlimited
    surveyors = client.get(f"{API}/users/surveyors", headers=tokens("officer")).json()["items"]
    assert surveyors and set(surveyors[0]) == {"id", "full_name", "region", "open_surveys"}
    assert client.get(f"{API}/users/surveyors", headers=tokens("siti")).status_code == 403
    meta = client.get(f"{API}/meta").json()
    assert meta["labels"]["perils"]["FLOOD"]["id"] == "Banjir" and "APPROVE" in meta["labels"]["decision_types"]


def test_bilingual_part_names_in_estimate_check(client, tokens, demo):
    h = tokens("supervisor")
    cid = claim_id(client, h, demo["B"]["claim_number"])
    check = next(c for c in client.get(f"{API}/claims/{cid}", headers=h).json()["checks"] if c["code"] == "ESTIMATE_LINES_NOT_VISIBLE")
    assert "Spion kiri" in check["message"]["id"] and "Left mirror" in check["message"]["en"]
