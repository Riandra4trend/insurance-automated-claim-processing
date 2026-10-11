"""Demo scenarios covering every recommendation outcome (dates relative to today so they never go stale).

A  clean rear-end collision, complete evidence ................... FAST_TRACK_APPROVE
B  front collision, invoice bills 2 parts not visible (PRD card) .. REQUIRES_REVIEW ("verify invoice lines 7 and 9")
C  missing SIM + claim form, blurry close-up ...................... REQUEST_MORE_INFO (waiting for the customer)
D  new policy + SI increase, photo reused from an old claim, shared
   bank account with an unrelated claimant ........................ REFER_TO_INVESTIGATION
E  incident after the policy expired, flood without extension ..... LIKELY_NOT_COVERED
"""
from __future__ import annotations

import io
import json
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

from app.demo import synthetic as S

JAKARTA = (-6.2297, 106.8261)


@dataclass
class Scenario:
    key: str
    title: str
    expected: str
    customer: str | None  # demo username that owns the claim
    claim: dict[str, Any]
    bundle: S.Bundle = field(default_factory=S.Bundle)
    submit: bool = True


def _people() -> dict[str, S.Person]:
    return {
        "siti": S.Person("SITI RAHAYU", "3174055708900003", "JAKARTA", date(1990, 8, 17), "PEREMPUAN", "JL. MELATI NO. 12", "005/003",
                         "GANDARIA UTARA", "KEBAYORAN BARU", "JAKARTA SELATAN", "DKI JAKARTA", "081234567801", "BCA", "5270123456",
                         "9008-1234-567890", "A", date(2029, 8, 17)),
        "budi": S.Person("BUDI SANTOSO", "3273011203850007", "BANDUNG", date(1985, 3, 12), "LAKI-LAKI", "JL. DAGO NO. 45", "002/007",
                         "DAGO", "COBLONG", "KOTA BANDUNG", "JAWA BARAT", "081234567802", "MANDIRI", "1310098765432",
                         "8503-1203-456789", "A", date(2028, 3, 12)),
        "ratna": S.Person("RATNA SARI", "3404064102910001", "SLEMAN", date(1991, 2, 1), "PEREMPUAN", "JL. KALIURANG KM 7", "004/012",
                          "SINDUHARJO", "NGAGLIK", "KABUPATEN SLEMAN", "DI YOGYAKARTA", "081234567806", "BRI", "002101234567508",
                          "9102-0102-345678", "A", date(2030, 2, 1)),
        "dewi": S.Person("DEWI KARTIKA", "3174014506920002", "JAKARTA", date(1992, 6, 5), "PEREMPUAN", "JL. KEMANG RAYA NO. 9", "001/004",
                         "BANGKA", "MAMPANG PRAPATAN", "JAKARTA SELATAN", "DKI JAKARTA", "081234567804", "BCA", "8830456712",
                         "9206-0506-112233", "A", date(2027, 6, 5)),
        "hendra": S.Person("HENDRA SAPUTRA", "3171052009870005", "JAKARTA", date(1987, 9, 20), "LAKI-LAKI", "JL. CIKINI RAYA NO. 3", "003/002",
                           "CIKINI", "MENTENG", "JAKARTA PUSAT", "DKI JAKARTA", "081234567805", "BNI", "0123456789",
                           "8709-2009-998877", "A", date(2028, 9, 20)),
    }


def _cars() -> dict[str, S.Car]:
    return {
        "avanza": S.Car("B 1234 XYZ", "TOYOTA", "AVANZA 1.3 G MT", 2021, 1329, "MHKA1BA3JMK123456", "1NRF123456", "SILVER METALIK", "SILVER"),
        "hrv": S.Car("D 1789 ABC", "HONDA", "HR-V 1.5 E CVT", 2022, 1498, "MHRRU1830NJ200789", "L15ZF1200789", "PUTIH", "WHITE", body="JEEP"),
        "veloz": S.Car("AB 1122 CD", "TOYOTA", "AVANZA 1.5 VELOZ", 2019, 1496, "MHKA1BA3JKK112233", "1NRF112233", "ABU-ABU METALIK", "GRAY"),
        "xenia": S.Car("B 1357 PQR", "DAIHATSU", "XENIA 1.3 R MT", 2020, 1329, "MHKV1BA2JLK135790", "1NRF135790", "MERAH", "RED"),
        "brio": S.Car("B 9753 RST", "HONDA", "BRIO SATYA E", 2019, 1199, "MHRDD1730KJ975310", "L12B975310", "KUNING", "YELLOW", body="HATCHBACK"),
    }


def _at(d: date, hh: int, mm: int = 0) -> datetime:
    return datetime.combine(d, time(hh, mm))


def _standard_photos(b: S.Bundle, car: S.Car, damages: list[S.Damage], closeups: list[S.Damage], taken: datetime, seed: int,
                     include: tuple[str, ...] = ("FRONT_LEFT", "FRONT_RIGHT", "REAR_LEFT", "REAR_RIGHT", "PLATE", "ODOMETER", "CHASSIS"),
                     blur_closeup: bool = False) -> None:
    for i, view in enumerate(v for v in include if v in ("FRONT_LEFT", "FRONT_RIGHT", "REAR_LEFT", "REAR_RIGHT")):
        b.add(f"{view.lower()}.jpg", S.vehicle_photo(view, car, damages, taken + timedelta(minutes=i), seed=seed + i), "DAMAGE_PHOTO", view)
    for j, d in enumerate(closeups):
        b.add(f"closeup_{j + 1}.jpg", S.vehicle_photo("CLOSE_UP", car, [d], taken + timedelta(minutes=10 + j), seed=seed + 20 + j,
                                                      blur=7.5 if blur_closeup and j == 0 else 0.0), "DAMAGE_PHOTO", "DAMAGE_CLOSEUP")
    if "PLATE" in include:
        b.add("plate.jpg", S.plate_photo(car, taken + timedelta(minutes=15), seed=seed + 40), "DAMAGE_PHOTO", "PLATE")
    if "ODOMETER" in include:
        b.add("odometer.jpg", S.odometer_photo(45231, taken + timedelta(minutes=16), seed=seed + 41), "DAMAGE_PHOTO", "ODOMETER")
    if "CHASSIS" in include:
        b.add("chassis.jpg", S.chassis_photo(car.chassis, taken + timedelta(minutes=17), seed=seed + 42), "DAMAGE_PHOTO", "CHASSIS")


def build(today: date | None = None) -> tuple[list[Scenario], bytes, bytes]:
    """Return (scenarios, historical_claims_jsonl, historical_photos_zip)."""
    today = today or date.today()
    P, C = _people(), _cars()
    scenarios: list[Scenario] = []

    # ---------------------------------------------------------------- A: fast-track
    inc = today - timedelta(days=2)
    a = Scenario("A", "Rear-ended at a traffic light - complete, consistent evidence", "FAST_TRACK_APPROVE", "siti", {
        "claim_type": "MOTOR_OD", "policy_number": "MV-2026-000101", "incident_date": inc.isoformat(), "incident_time": "17:30",
        "incident_location": "Jl. Jend. Sudirman, Jakarta Selatan", "incident_lat": JAKARTA[0], "incident_lon": JAKARTA[1],
        "incident_region": "DKI JAKARTA", "peril": "COLLISION", "driver_name": "SITI RAHAYU", "workshop_name": "BENGKEL MAJU JAYA MOTOR",
        "narrative": "Saat berhenti di lampu merah, kendaraan saya ditabrak dari belakang oleh sepeda motor. Bumper belakang penyok dan lampu belakang kiri pecah.",
    })
    dmg = [S.Damage("REAR_BUMPER", "DENT", 0.12, 0.91), S.Damage("LEFT_TAIL_LAMP", "BROKEN_LAMP", 0.4, 0.9)]
    p = P["siti"]
    a.bundle.add("ktp_siti.jpg", S.ktp(p, seed=11), "KTP")
    a.bundle.add("sim_siti.jpg", S.sim(p, seed=12), "SIM")
    a.bundle.add("stnk_avanza.pdf", S.stnk(C["avanza"], p, today + timedelta(days=400), seed=13), "STNK")
    a.bundle.add("formulir_klaim.pdf", S.claim_form("MV-2026-000101", p, "B 1234 XYZ", inc, "17.30", "Jl. Jend. Sudirman, Jakarta Selatan", "SITI RAHAYU",
                                                    ["Saat berhenti di lampu merah, kendaraan saya ditabrak dari belakang",
                                                     "oleh sepeda motor. Bumper belakang penyok dan lampu belakang kiri pecah."]), "CLAIM_FORM")
    a.bundle.add("estimasi_bengkel.pdf", S.workshop_doc("ESTIMATE", "EST-2026-0915", today, "B 1234 XYZ", [
        S.Item("Bumper belakang (perbaikan)", 1, 650_000), S.Item("Lampu belakang kiri (ganti)", 1, 1_250_000),
        S.Item("Cat bumper belakang", 1, 1_050_000)]), "REPAIR_ESTIMATE")
    _standard_photos(a.bundle, C["avanza"], dmg, [dmg[0]], _at(inc, 17, 50), 100)
    scenarios.append(a)

    # ---------------------------------------------------------------- B: requires review (PRD example card)
    inc = today - timedelta(days=3)
    b = Scenario("B", "Front collision - invoice bills two parts not visible in photos", "REQUIRES_REVIEW", "budi", {
        "claim_type": "MOTOR_OD", "policy_number": "MV-2026-000102", "incident_date": inc.isoformat(), "incident_time": "21:10",
        "incident_location": "Jl. Soekarno-Hatta, Bandung", "incident_region": "JAWA BARAT", "peril": "COLLISION", "driver_name": "BUDI SANTOSO",
        "workshop_name": "BENGKEL SINAR JAYA", "narrative": "Hujan deras, kendaraan tergelincir dan menabrak pembatas jalan. Bagian depan rusak.",
    })
    dmg = [S.Damage("FRONT_BUMPER", "DENT", 0.35, 0.88), S.Damage("HOOD", "DENT", 0.15, 0.84), S.Damage("RIGHT_HEADLAMP", "BROKEN_LAMP", 0.5, 0.9),
           S.Damage("GRILLE", "CRACK", 0.2, 0.8), S.Damage("WINDSHIELD", "CRACK", 0.1, 0.82)]
    p = P["budi"]
    b.bundle.add("ktp.jpg", S.ktp(p, seed=21), "KTP")
    b.bundle.add("sim.jpg", S.sim(p, seed=22), "SIM")
    b.bundle.add("stnk.pdf", S.stnk(C["hrv"], p, today + timedelta(days=700), seed=23), "STNK")
    b.bundle.add("klaim.pdf", S.claim_form("MV-2026-000102", p, "D 1789 ABC", inc, "21.10", "Jl. Soekarno-Hatta, Bandung", "BUDI SANTOSO",
                                           ["Hujan deras, kendaraan tergelincir dan menabrak pembatas jalan.", "Bagian depan rusak."]), "CLAIM_FORM")
    b.bundle.add("invoice.pdf", S.workshop_doc("INVOICE", "INV-2026-1188", today, "D 1789 ABC", [
        S.Item("Bumper depan (ganti)", 1, 3_600_000), S.Item("Kap mesin (perbaikan + cat)", 1, 1_900_000),
        S.Item("Lampu depan kanan (ganti)", 1, 7_400_000), S.Item("Gril depan (ganti)", 1, 2_000_000),
        S.Item("Kaca depan (ganti)", 1, 4_100_000), S.Item("Jasa bongkar pasang", 1, 1_200_000),
        S.Item("Spion kiri (ganti)", 1, 2_400_000), S.Item("Cat bumper depan", 1, 1_000_000),
        S.Item("Pintu depan kiri (ketok + cat)", 1, 2_800_000)], workshop="BENGKEL SINAR JAYA"), "INVOICE")
    _standard_photos(b.bundle, C["hrv"], dmg, [dmg[0], dmg[2]], _at(inc, 21, 40), 200)
    scenarios.append(b)

    # ---------------------------------------------------------------- C: request more info
    inc = today - timedelta(days=1)
    c = Scenario("C", "Missing SIM and claim form, blurry close-up", "REQUEST_MORE_INFO", None, {
        "claim_type": "MOTOR_OD", "policy_number": "MV-2026-000106", "incident_date": inc.isoformat(), "incident_time": "08:15",
        "incident_location": "Jl. Kaliurang, Sleman", "incident_region": "DI YOGYAKARTA", "peril": "COLLISION", "driver_name": "RATNA SARI",
        "narrative": "Diserempet mobil lain dari sisi kanan saat menyalip.",
        "claimant": {"name": "RATNA SARI", "nik": "3404064102910001", "phone": "081234567806"},
    })
    dmg = [S.Damage("FRONT_RIGHT_DOOR", "SCRATCH", 0.2, 0.86), S.Damage("RIGHT_MIRROR", "CRACK", 0.3, 0.8)]
    p = P["ratna"]
    c.bundle.add("ktp.jpg", S.ktp(p, seed=31), "KTP")
    c.bundle.add("stnk.pdf", S.stnk(C["veloz"], p, today + timedelta(days=200), seed=33), "STNK")
    _standard_photos(c.bundle, C["veloz"], dmg, [dmg[0]], _at(inc, 8, 40), 300, include=("FRONT_RIGHT", "REAR_RIGHT", "PLATE"), blur_closeup=True)
    scenarios.append(c)

    # ---------------------------------------------------------------- D: refer to investigation
    inc = today - timedelta(days=8)  # 12 days after inception, 7 days after the SI increase
    hist_photo = S.vehicle_photo("FRONT_LEFT", C["xenia"], [S.Damage("FRONT_BUMPER", "DENT", 0.3, 0.9), S.Damage("LEFT_HEADLAMP", "BROKEN_LAMP", 0.5, 0.9)],
                                 _at(today - timedelta(days=210), 10), seed=777)
    d = Scenario("D", "New policy, reused photo, shared bank account", "REFER_TO_INVESTIGATION", "dewi.k", {
        "claim_type": "MOTOR_OD", "policy_number": "MV-2026-000104", "incident_date": inc.isoformat(), "incident_time": "23:40",
        "incident_location": "Jl. Kemang Raya, Jakarta Selatan", "incident_lat": JAKARTA[0], "incident_lon": JAKARTA[1], "incident_region": "DKI JAKARTA",
        "peril": "COLLISION", "driver_name": "DEWI KARTIKA", "workshop_name": "BENGKEL CEPAT JAYA",
        "narrative": "Menabrak tiang listrik saat menghindari kucing. Bumper depan dan lampu depan kiri rusak.",
        "claimant": {"name": "DEWI KARTIKA", "nik": "3174014506920002", "phone": "081234567804", "bank_name": "BCA", "bank_account": "8830456712",
                     "bank_account_holder": "DEWI KARTIKA"},
    })
    p = P["dewi"]
    dmg = [S.Damage("FRONT_BUMPER", "DENT", 0.3, 0.9), S.Damage("LEFT_HEADLAMP", "BROKEN_LAMP", 0.5, 0.9)]
    d.bundle.add("ktp.jpg", S.ktp(p, seed=41), "KTP")
    d.bundle.add("sim.jpg", S.sim(p, seed=42), "SIM")
    d.bundle.add("stnk.pdf", S.stnk(C["xenia"], p, today + timedelta(days=500), seed=43), "STNK")
    d.bundle.add("klaim.pdf", S.claim_form("MV-2026-000104", p, "B 1357 PQR", inc, "23.40", "Jl. Kemang Raya, Jakarta Selatan", "DEWI KARTIKA",
                                           ["Menabrak tiang listrik saat menghindari kucing.", "Bumper depan dan lampu depan kiri rusak."]), "CLAIM_FORM")
    d.bundle.add("front_left.jpg", S.reencode(hist_photo, _at(inc, 23, 55)), "DAMAGE_PHOTO", "FRONT_LEFT")  # reused
    for i, view in enumerate(("FRONT_RIGHT", "REAR_LEFT", "REAR_RIGHT")):
        d.bundle.add(f"{view.lower()}.jpg", S.vehicle_photo(view, C["xenia"], dmg, _at(inc, 23, 56 + i), seed=400 + i), "DAMAGE_PHOTO", view)
    d.bundle.add("closeup.jpg", S.vehicle_photo("CLOSE_UP", C["xenia"], [dmg[0]], _at(inc - timedelta(days=9), 14), seed=420), "DAMAGE_PHOTO", "DAMAGE_CLOSEUP")
    d.bundle.add("plate.jpg", S.plate_photo(C["xenia"], _at(inc, 23, 59), seed=440), "DAMAGE_PHOTO", "PLATE")
    d.bundle.add("rekening.jpg", S.bank_book(p, seed=45), "BANK_BOOK")
    scenarios.append(d)

    # ---------------------------------------------------------------- E: likely not covered
    inc = today - timedelta(days=4)  # the policy ended 65 days ago
    e = Scenario("E", "Flood damage after the policy expired (no flood extension)", "LIKELY_NOT_COVERED", None, {
        "claim_type": "MOTOR_OD", "policy_number": "MV-2025-000088", "incident_date": inc.isoformat(), "incident_time": "02:00",
        "incident_location": "Jl. Cikini Raya, Jakarta Pusat", "incident_region": "DKI JAKARTA", "peril": "FLOOD", "driver_name": "HENDRA SAPUTRA",
        "narrative": "Mobil terendam banjir setinggi 80 cm saat terparkir di depan rumah.",
        "claimant": {"name": "HENDRA SAPUTRA", "nik": "3171052009870005", "phone": "081234567805"},
    })
    p = P["hendra"]
    e.bundle.add("ktp.jpg", S.ktp(p, seed=51), "KTP")
    e.bundle.add("sim.jpg", S.sim(p, seed=52), "SIM")
    e.bundle.add("stnk.pdf", S.stnk(C["brio"], p, today + timedelta(days=300), seed=53), "STNK")
    e.bundle.add("klaim.pdf", S.claim_form("MV-2025-000088", p, "B 9753 RST", inc, "02.00", "Jl. Cikini Raya, Jakarta Pusat", "HENDRA SAPUTRA",
                                           ["Mobil terendam banjir setinggi 80 cm saat terparkir di depan rumah."]), "CLAIM_FORM")
    _standard_photos(e.bundle, C["brio"], [S.Damage("FRONT_BUMPER", "SCRATCH", 0.1, 0.7)], [], _at(inc, 8), 500,
                     include=("FRONT_LEFT", "REAR_RIGHT", "PLATE"))
    scenarios.append(e)

    jsonl, photos = historical(today, hist_photo)
    return scenarios, jsonl, photos


def historical(today: date, reused_photo: bytes) -> tuple[bytes, bytes]:
    """Historical claims for anomaly baselines, reuse search, claim history and the shared-account signal."""
    lines, zbuf = [], io.BytesIO()
    with zipfile.ZipFile(zbuf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("H-2026-0420/front_left.jpg", reused_photo)
        lines.append({"claim_number": "H-2026-0420", "policy_number": "MV-2025-777001", "claim_type": "MOTOR_OD",
                      "incident_date": (today - timedelta(days=210)).isoformat(), "reported_date": (today - timedelta(days=208)).isoformat(),
                      "outcome": "PAID", "amount_paid": 6_400_000, "region": "DKI JAKARTA", "workshop": "BENGKEL CEPAT JAYA",
                      "vehicle": {"make": "DAIHATSU", "model": "XENIA 1.3 R MT", "year": 2020, "plate": "B 2468 ZZA", "chassis_number": "MHKV1BA2JLK999001"},
                      "claimant": {"name": "RUDI HARTONO", "nik": "3175021011800009", "phone": "081299990001", "bank_account": "8830456712"},
                      "photos": ["H-2026-0420/front_left.jpg"], "data_class": "SYNTHETIC"})
        rng_amounts = [3_100_000, 4_200_000, 5_000_000, 2_800_000, 6_300_000, 3_900_000, 4_700_000, 5_600_000, 3_300_000, 2_600_000,
                       4_100_000, 7_200_000, 3_700_000, 4_900_000, 5_200_000, 3_500_000, 6_000_000, 4_400_000]
        for i, amount in enumerate(rng_amounts):
            lines.append({"claim_number": f"H-2026-{1000 + i}", "policy_number": f"MV-2025-{880000 + i}", "claim_type": "MOTOR_OD",
                          "incident_date": (today - timedelta(days=30 + 17 * i)).isoformat(), "outcome": "PAID", "amount_paid": amount,
                          "region": "DKI JAKARTA", "workshop": "BENGKEL MAJU JAYA MOTOR",
                          "vehicle": {"make": "TOYOTA", "model": "AVANZA 1.3 G MT", "year": 2019 + i % 4},
                          "claimant": {"name": f"NASABAH HISTORIS {i + 1}", "nik": f"31740{i:02d}10108800{i % 10}{(i + 3) % 10}"[:16].ljust(16, "1")},
                          "data_class": "SYNTHETIC"})
    return "\n".join(json.dumps(line) for line in lines).encode(), zbuf.getvalue()
