"""Generate a 50-case evaluation set per LLM prompt (PRD: "model ID in config with a 50-case evaluation set per
prompt"). Cases are synthetic (no personal data), so they may be run against any tier.

    python ml/eval/make_cases.py --out ml/eval/cases
Produces extraction.jsonl, contradiction.jsonl, narrative.jsonl, message_draft.jsonl.
"""
from __future__ import annotations

import argparse
import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import common  # noqa: E402,F401

N = 50
FIRST = ["SITI", "BUDI", "DEWI", "AGUS", "RINA", "HENDRA", "RATNA", "YUSUF", "LINA", "FAJAR", "INDAH", "ARIF"]
LAST = ["RAHAYU", "SANTOSO", "KARTIKA", "SETIAWAN", "WIJAYA", "SAPUTRA", "SARI", "HIDAYAT", "PURNAMA", "NUGROHO"]
CARS = [("TOYOTA", "AVANZA 1.3 G MT"), ("HONDA", "HR-V 1.5 E CVT"), ("DAIHATSU", "XENIA 1.3 R MT"), ("SUZUKI", "ERTIGA GX AT"),
        ("MITSUBISHI", "XPANDER ULTIMATE CVT"), ("HONDA", "BRIO SATYA E")]


def person(rng: random.Random):
    from app.demo.synthetic import Person

    female = rng.random() < 0.5
    bd = date(1965, 1, 1) + timedelta(days=rng.randint(0, 365 * 38))
    day = bd.day + (40 if female else 0)
    nik = f"3174{rng.randint(1, 9):02d}{day:02d}{bd.month:02d}{bd.year % 100:02d}{rng.randint(1, 9999):04d}"
    name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    return Person(name, nik, "JAKARTA", bd, "PEREMPUAN" if female else "LAKI-LAKI", f"JL. MAWAR NO. {rng.randint(1, 99)}",
                  f"{rng.randint(1, 15):03d}/{rng.randint(1, 15):03d}", "MENTENG", "MENTENG", "JAKARTA PUSAT", "DKI JAKARTA",
                  f"0812{rng.randint(10000000, 99999999)}", "BCA", f"{rng.randint(10**9, 10**10 - 1)}",
                  f"{rng.randint(1000, 9999)}-{rng.randint(1000, 9999)}-{rng.randint(100000, 999999)}", rng.choice(["A", "B1", "C"]),
                  date(2026, 1, 1) + timedelta(days=rng.randint(0, 1500)))


def car(rng: random.Random):
    from app.demo.synthetic import Car

    make, model = rng.choice(CARS)
    vin = "MHK" + "".join(rng.choice("ABCDEFGHJKLMNPRSTUVWXYZ0123456789") for _ in range(14))
    plate = f"B {rng.randint(1000, 9999)} {''.join(rng.choice('ABCDEFGHJKLMNPRSTUVWXYZ') for _ in range(3))}"
    return Car(plate, make, model, rng.randint(2015, 2025), rng.choice([1197, 1329, 1496, 1498]), vin, f"1NR{rng.randint(100000, 999999)}",
               rng.choice(["PUTIH", "HITAM", "SILVER METALIK", "MERAH"]), "WHITE")


def ocr_lines(data: bytes, kind: str) -> list[dict]:
    import pymupdf

    from app.ocr.engines import get_document_ocr
    from app.ocr.pdf_text import extract_text_layer
    from app.vision.imageio import open_image, render_pdf_page

    if kind == "pdf":
        doc = pymupdf.open(stream=data, filetype="pdf")
        res = extract_text_layer(doc.load_page(0))
        if res is None:
            res = get_document_ocr().run(render_pdf_page(doc.load_page(0), 144, 2000))
    else:
        res = get_document_ocr().run(open_image(data))
    return [{"id": f"p0:{l.id}", "text": l.text, "conf": l.conf, "bbox": l.bbox} for l in res.lines]


def extraction_cases(rng: random.Random) -> list[dict]:
    from app.demo import synthetic as S

    makers = ["KTP", "SIM", "STNK", "POLICY_SCHEDULE", "CLAIM_FORM", "INVOICE", "KWITANSI", "BANK_BOOK"]
    cases = []
    for i in range(N):
        doc_type = makers[i % len(makers)]
        p, c = person(rng), car(rng)
        inc = date(2026, 9, 1) + timedelta(days=rng.randint(0, 30))
        if doc_type == "KTP":
            data, kind = S.ktp(p, seed=i), "jpg"
            exp = {"nik": p.nik, "name": p.name, "birth_date": p.birth_date.isoformat(), "gender": "F" if p.gender == "PEREMPUAN" else "M"}
        elif doc_type == "SIM":
            data, kind = S.sim(p, seed=i), "jpg"
            exp = {"name": p.name, "sim_class": p.sim_class, "expiry_date": p.sim_expiry.isoformat()}
        elif doc_type == "STNK":
            valid = inc + timedelta(days=rng.randint(30, 1500))
            data, kind = S.stnk(c, p, valid, seed=i), "pdf"
            exp = {"plate": c.plate, "chassis_number": c.chassis, "year": c.year, "owner_name": p.name, "valid_until": valid.isoformat()}
        elif doc_type == "POLICY_SCHEDULE":
            start = inc - timedelta(days=rng.randint(10, 300))
            si = rng.randint(100, 400) * 1_000_000
            data, kind = S.policy_schedule(f"MV-2026-{rng.randint(100000, 999999)}", p.name, start, start + timedelta(days=365), "COMPREHENSIVE",
                                           si, 300_000, ["FLOOD", "TPL"], c), "pdf"
            exp = {"insured_name": p.name, "period_start": start.isoformat(), "sum_insured": si, "plate": c.plate}
        elif doc_type == "CLAIM_FORM":
            data, kind = S.claim_form("MV-2026-000101", p, c.plate, inc, "08.15", "Jl. Thamrin, Jakarta", p.name,
                                      ["Kendaraan diserempet saat berhenti."]), "pdf"
            exp = {"incident_date": inc.isoformat(), "plate": c.plate, "claimant_name": p.name, "incident_time": "08:15"}
        elif doc_type == "INVOICE":
            items = [S.Item("Bumper depan (ganti)", 1, rng.randint(15, 40) * 100_000), S.Item("Cat bumper depan", 1, rng.randint(5, 12) * 100_000)]
            sub = sum(it.total for it in items)
            data, kind = S.workshop_doc("INVOICE", f"INV-{i}", inc, c.plate, items), "pdf"
            exp = {"subtotal": sub, "total": sub + round(sub * 0.11), "plate": c.plate}
        elif doc_type == "KWITANSI":
            amount = rng.randint(10, 300) * 50_000
            data, kind = S.kwitansi(f"KW-{i}", "PT ASURANSI CONTOH", amount, "Perbaikan", inc), "pdf"
            exp = {"amount": amount}
        else:
            data, kind = S.bank_book(p, seed=i), "jpg"
            exp = {"account_number": p.bank_account, "account_holder": p.name}
        cases.append({"id": f"extraction-{i:03d}", "doc_type": doc_type, "lines": ocr_lines(data, kind), "expected": exp})
        print(f"extraction case {i + 1}/{N}", end="\r")
    print()
    return cases


def contradiction_cases(rng: random.Random) -> list[dict]:
    cases = []
    for i in range(N):
        contradictory = i % 2 == 1
        plate = f"B {rng.randint(1000, 9999)} XYZ"
        narrative = "Mobil terparkir di garasi saat tertimpa pohon tumbang." if contradictory and i % 4 == 1 else "Ditabrak dari belakang saat berhenti."
        payload = {
            "claim": {"type": "MOTOR_OD", "peril": "COLLISION", "incident_time": "21:00" if contradictory and i % 4 == 3 else "08:00", "narrative": narrative},
            "claim_form": {"incident_time": "08:00", "plate": plate, "narrative": "Ditabrak dari belakang saat berhenti di lampu merah."},
            "stnk": {"plate": plate},
            "invoice": {"plate": plate},
        }
        cases.append({"id": f"contradiction-{i:03d}", "payload": payload, "expected": {"has_contradiction": contradictory}})
    return cases


def narrative_cases(rng: random.Random) -> list[dict]:
    statuses = ["FAST_TRACK_APPROVE", "REQUIRES_REVIEW", "REQUEST_MORE_INFO", "REFER_TO_INVESTIGATION", "LIKELY_NOT_COVERED"]
    cases = []
    for i in range(N):
        low = rng.randint(2, 40) * 1_000_000
        cases.append({"id": f"narrative-{i:03d}", "findings": {
            "recommendation": statuses[i % 5], "confidence": round(rng.uniform(0.55, 0.97), 2),
            "damage_range_idr": [low, int(low * 1.25)], "net_payable_idr": [low - 300_000, int(low * 1.25) - 300_000],
            "fraud_score": rng.choice([0, 12, 45, 75]),
            "reasons": [{"code": "COV_WITHIN_PERIOD", "polarity": "+", "text": "Incident is within the policy period."},
                        {"code": "ESTIMATE_LINES_NOT_VISIBLE", "polarity": "-", "text": "Invoice lines 7, 9 show no visible damage in photos."}],
            "next_step": "Verify lines 7, 9 with the workshop"}})
    return cases


def message_cases(rng: random.Random) -> list[dict]:
    kinds = ["MISSING_DOCUMENTS", "RETAKE_REQUEST", "STATUS_UPDATE", "DECLINE_EXPLANATION"]
    return [{"id": f"message-{i:03d}", "facts": {"kind": kinds[i % 4], "claim_number": f"CLM-2026-{i + 1:06d}", "customer_name": "Nasabah",
                                                  "status": "Waiting for documents", "items": ["Driver's licence (SIM)", "Police report"][: 1 + i % 2],
                                                  "officer_note": None}} for i in range(N)]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "cases")
    ap.add_argument("--seed", type=int, default=2026)
    args = ap.parse_args()
    rng = random.Random(args.seed)
    args.out.mkdir(parents=True, exist_ok=True)
    for name, cases in (("extraction", extraction_cases(rng)), ("contradiction", contradiction_cases(rng)),
                        ("narrative", narrative_cases(rng)), ("message_draft", message_cases(rng))):
        (args.out / f"{name}.jsonl").write_text("\n".join(json.dumps(c, ensure_ascii=False, default=str) for c in cases) + "\n", encoding="utf-8")
        print(f"{name}: {len(cases)} cases")


if __name__ == "__main__":
    main()
