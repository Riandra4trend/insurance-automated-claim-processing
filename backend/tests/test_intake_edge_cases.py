"""Intake edge cases: HEIC photos, password-protected PDFs, several documents in one PDF."""
import io
from datetime import date, timedelta

import pymupdf
from PIL import Image

from app.demo import synthetic as S
from app.demo.scenarios import _cars, _people
from app.pipeline.worker import drain
from app.vision.imageio import sniff_kind

API = "/api/v1"


def _claim(client, headers):
    r = client.post(f"{API}/claims", headers=headers, json={"claim_type": "MOTOR_OD", "policy_number": "MV-2026-000102", "peril": "COLLISION",
                                                           "incident_date": (date.today() - timedelta(days=1)).isoformat()})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_heic_photo_is_accepted_and_rendered(client, tokens):
    import pillow_heif

    pillow_heif.register_heif_opener()
    jpeg = S.vehicle_photo("FRONT_LEFT", _cars()["hrv"], [], None, seed=12)
    buf = io.BytesIO()
    Image.open(io.BytesIO(jpeg)).save(buf, format="HEIF", quality=85)
    heic = buf.getvalue()
    assert sniff_kind(heic) == "heic"
    h = tokens("budi")
    cid = _claim(client, h)
    res = client.post(f"{API}/claims/{cid}/files", headers=h, files=[("files", ("IMG_0001.HEIC", heic, "image/heic"))],
                      data={"declared_slot": "FRONT_LEFT"}).json()["results"][0]
    assert res["ok"] and res["file"]["kind"] == "heic"
    drain()
    status = client.get(f"{API}/claims/{cid}/status", headers=h).json()
    assert status["files"][0]["status"] == "PROCESSED"


def test_password_protected_pdf_is_rejected_with_guidance(client, tokens):
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "STNK rahasia")
    locked = doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="user")
    h = tokens("budi")
    cid = _claim(client, h)
    res = client.post(f"{API}/claims/{cid}/files", headers=h, files=[("files", ("stnk.pdf", locked, "application/pdf"))]).json()["results"][0]
    assert res["ok"] is False and res["error"]["code"] == "PDF_PASSWORD"


def test_multi_document_pdf_is_split(client, tokens):
    p, c = _people()["budi"], _cars()["hrv"]
    parts = [
        S.policy_schedule("MV-2026-000102", p.name, date(2026, 1, 15), date(2027, 1, 15), "COMPREHENSIVE", 310_000_000, 300_000, ["TPL"], c),
        S.claim_form("MV-2026-000102", p, c.plate, date.today() - timedelta(days=1), "10.00", "Jl. Dago, Bandung", p.name, ["Diserempet."]),
        S.workshop_doc("INVOICE", "INV-A-001", date.today(), c.plate, [S.Item("Spion kiri (ganti)", 1, 2_400_000)]),
        S.workshop_doc("INVOICE", "INV-B-002", date.today(), c.plate, [S.Item("Cat pintu depan kiri", 1, 1_100_000)]),
    ]
    merged = pymupdf.open()
    for pdf in parts:
        merged.insert_pdf(pymupdf.open(stream=pdf, filetype="pdf"))
    h, officer = tokens("budi"), tokens("officer")
    cid = _claim(client, h)
    res = client.post(f"{API}/claims/{cid}/files", headers=h, files=[("files", ("scan_semua.pdf", merged.tobytes(), "application/pdf"))]).json()["results"][0]
    assert res["ok"] and res["file"]["page_count"] == 4
    drain()
    detail = client.get(f"{API}/claims/{cid}", headers=officer).json()
    assert sorted(d["doc_type"] for d in detail["documents"]) == ["CLAIM_FORM", "INVOICE", "INVOICE", "POLICY_SCHEDULE"]
    checklist = {i["key"]: i["status"] for i in detail["checklist"]["items"]}
    assert checklist["CLAIM_FORM"] == "SATISFIED" and checklist["INVOICE"] == "SATISFIED"
