"""Idempotent seed: rule tables / checklists / settings, demo users, mock core-system policies, price list,
labour rates and norms. Users and policies are for development and demos only (never seeded in production)."""
from __future__ import annotations

import logging
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core_system.client import upsert_policy
from app.models import LaborNorm, LaborRate, Policy, PriceListItem, User
from app.security.passwords import hash_password
from app.services import config_store
from app.services.claims import upsert_party

log = logging.getLogger(__name__)
DEMO_PASSWORD = "demo1234"

DEMO_USERS = [
    # username, full name, roles, personal authority limit, party (policyholders)
    ("siti", "Siti Rahayu", ["policyholder"], None, {"name": "SITI RAHAYU", "nik": "3174055708900003", "phone": "081234567801", "email": "siti@example.com",
                                                      "bank_name": "BCA", "bank_account": "5270123456", "bank_account_holder": "SITI RAHAYU"}),
    ("budi", "Budi Santoso", ["policyholder"], None, {"name": "BUDI SANTOSO", "nik": "3273011203850007", "phone": "081234567802"}),
    ("dewi.k", "Dewi Kartika", ["policyholder"], None, {"name": "DEWI KARTIKA", "nik": "3174014506920002", "phone": "081234567804"}),
    ("officer", "Andi Pratama", ["officer"], None, None),
    ("officer2", "Dewi Lestari", ["officer"], 15_000_000, None),
    ("supervisor", "Rina Wijaya", ["supervisor"], None, None),
    ("supervisor2", "Hendra Gunawan", ["supervisor"], None, None),
    ("committee", "Komite Klaim", ["committee"], None, None),
    ("siu", "Agus Setiawan", ["siu"], None, None),
    ("surveyor", "Joko Susilo", ["surveyor"], None, None),
    ("admin", "Admin Klaim", ["admin"], None, None),
]

def demo_policies(today: date) -> list[dict]:
    """Policy periods are relative to the seeding date so the demo scenarios stay valid whenever they run."""
    d = lambda days: (today + timedelta(days=days)).isoformat()  # noqa: E731
    return [
        {"policy_number": "MV-2026-000101", "insured_name": "SITI RAHAYU", "insured_nik": "3174055708900003", "insured_phone": "081234567801",
         "coverage_type": "COMPREHENSIVE", "period_start": d(-218), "period_end": d(147), "sum_insured": 220_000_000,
         "deductible_amount": 300_000, "extensions": ["FLOOD", "RSMDCC", "TPL"], "tpl_limit": 25_000_000, "branch": "JAKARTA",
         "vehicles": [{"plate": "B 1234 XYZ", "chassis_number": "MHKA1BA3JMK123456", "engine_number": "1NRF123456", "make": "TOYOTA",
                       "model": "AVANZA 1.3 G MT", "year": 2021, "color": "SILVER", "category": "CAR", "cc": 1329, "market_value": 205_000_000}]},
        {"policy_number": "MV-2026-000102", "insured_name": "BUDI SANTOSO", "insured_nik": "3273011203850007", "coverage_type": "COMPREHENSIVE",
         "period_start": d(-263), "period_end": d(102), "sum_insured": 310_000_000, "deductible_amount": 300_000, "extensions": ["TPL"],
         "tpl_limit": 25_000_000, "branch": "BANDUNG",
         "vehicles": [{"plate": "D 1789 ABC", "chassis_number": "MHRRU1830NJ200789", "engine_number": "L15ZF1200789", "make": "HONDA",
                       "model": "HR-V 1.5 E CVT", "year": 2022, "color": "PUTIH", "category": "CAR", "cc": 1498, "market_value": 300_000_000}]},
        {"policy_number": "MV-2026-000103", "insured_name": "AHMAD FAUZI", "insured_nik": "3578021508880004", "coverage_type": "TLO",
         "period_start": d(-157), "period_end": d(208), "sum_insured": 260_000_000, "deductible_amount": None, "extensions": [], "branch": "SURABAYA",
         "vehicles": [{"plate": "L 2468 KLM", "chassis_number": "MK2NCXTARPJ024680", "engine_number": "4A91W024680", "make": "MITSUBISHI",
                       "model": "XPANDER ULTIMATE CVT", "year": 2023, "color": "HITAM", "category": "CAR", "cc": 1499, "market_value": 255_000_000}]},
        {"policy_number": "MV-2026-000104", "insured_name": "DEWI KARTIKA", "insured_nik": "3174014506920002", "insured_phone": "081234567804",
         "coverage_type": "COMPREHENSIVE", "period_start": d(-20), "period_end": d(345), "sum_insured": 180_000_000, "deductible_amount": 300_000,
         "extensions": ["TPL"], "tpl_limit": 10_000_000, "branch": "JAKARTA",
         "endorsements": [{"date": d(-15), "type": "SI_INCREASE", "from": 150_000_000, "to": 180_000_000}],
         "vehicles": [{"plate": "B 1357 PQR", "chassis_number": "MHKV1BA2JLK135790", "engine_number": "1NRF135790", "make": "DAIHATSU",
                       "model": "XENIA 1.3 R MT", "year": 2020, "color": "MERAH", "category": "CAR", "cc": 1329, "market_value": 170_000_000}]},
        {"policy_number": "MV-2025-000088", "insured_name": "HENDRA SAPUTRA", "insured_nik": "3171052009870005", "coverage_type": "COMPREHENSIVE",
         "period_start": d(-430), "period_end": d(-65), "sum_insured": 150_000_000, "deductible_amount": 300_000, "extensions": [], "branch": "JAKARTA",
         "vehicles": [{"plate": "B 9753 RST", "chassis_number": "MHRDD1730KJ975310", "engine_number": "L12B975310", "make": "HONDA",
                       "model": "BRIO SATYA E", "year": 2019, "color": "KUNING", "category": "CAR", "cc": 1199, "market_value": 125_000_000}]},
        {"policy_number": "MV-2026-000105", "insured_name": "PT MAJU BERSAMA LOGISTIK", "insured_kind": "COMPANY", "coverage_type": "COMPREHENSIVE",
         "period_start": d(-246), "period_end": d(119), "sum_insured": 240_000_000, "deductible_amount": 500_000, "extensions": ["FLOOD", "TPL"],
         "tpl_limit": 50_000_000, "branch": "JAKARTA",
         "vehicles": [{"plate": "B 8642 UVW", "chassis_number": "MHYKZE81SNJ864200", "engine_number": "K15B864200", "make": "SUZUKI",
                       "model": "ERTIGA GX AT", "year": 2022, "color": "PUTIH", "category": "CAR", "cc": 1462, "market_value": 230_000_000}]},
        {"policy_number": "MV-2026-000106", "insured_name": "RATNA SARI", "insured_nik": "3404064102910001", "coverage_type": "COMPREHENSIVE",
         "period_start": d(-34), "period_end": d(331), "original_inception_date": d(-1495), "sum_insured": 190_000_000,
         "deductible_amount": 300_000, "extensions": ["FLOOD", "EQVET"], "branch": "YOGYAKARTA",
         "vehicles": [{"plate": "AB 1122 CD", "chassis_number": "MHKA1BA3JKK112233", "engine_number": "1NRF112233", "make": "TOYOTA",
                       "model": "AVANZA 1.5 VELOZ", "year": 2019, "color": "ABU-ABU METALIK", "category": "CAR", "cc": 1496, "market_value": 175_000_000}]},
    ]

# part -> {model key: (low, high)}; "*" is the generic fallback for any make/model
PRICES: dict[str, dict[str, tuple[int, int]]] = {
    "FRONT_BUMPER": {"TOYOTA|AVANZA": (1_800_000, 2_400_000), "HONDA|HR-V": (3_000_000, 4_000_000), "MITSUBISHI|XPANDER": (2_500_000, 3_300_000),
                     "DAIHATSU|XENIA": (1_700_000, 2_300_000), "HONDA|BRIO": (1_500_000, 2_100_000), "SUZUKI|ERTIGA": (2_000_000, 2_700_000), "*|*": (1_500_000, 4_500_000)},
    "REAR_BUMPER": {"TOYOTA|AVANZA": (1_600_000, 2_200_000), "HONDA|HR-V": (2_800_000, 3_700_000), "MITSUBISHI|XPANDER": (2_300_000, 3_000_000),
                    "DAIHATSU|XENIA": (1_500_000, 2_100_000), "HONDA|BRIO": (1_400_000, 1_900_000), "SUZUKI|ERTIGA": (1_900_000, 2_500_000), "*|*": (1_400_000, 4_200_000)},
    "HOOD": {"TOYOTA|AVANZA": (3_200_000, 4_200_000), "HONDA|HR-V": (5_500_000, 7_000_000), "MITSUBISHI|XPANDER": (4_200_000, 5_500_000),
             "DAIHATSU|XENIA": (3_000_000, 4_000_000), "*|*": (3_000_000, 8_000_000)},
    "TRUNK": {"TOYOTA|AVANZA": (4_000_000, 5_200_000), "HONDA|HR-V": (6_000_000, 7_800_000), "*|*": (4_000_000, 9_000_000)},
    "ROOF": {"*|*": (5_000_000, 10_000_000)},
    "FRONT_LEFT_DOOR": {"TOYOTA|AVANZA": (4_500_000, 6_000_000), "HONDA|HR-V": (7_000_000, 9_000_000), "*|*": (4_000_000, 10_000_000)},
    "FRONT_RIGHT_DOOR": {"TOYOTA|AVANZA": (4_500_000, 6_000_000), "HONDA|HR-V": (7_000_000, 9_000_000), "*|*": (4_000_000, 10_000_000)},
    "REAR_LEFT_DOOR": {"TOYOTA|AVANZA": (4_200_000, 5_600_000), "HONDA|HR-V": (6_500_000, 8_500_000), "*|*": (4_000_000, 9_500_000)},
    "REAR_RIGHT_DOOR": {"TOYOTA|AVANZA": (4_200_000, 5_600_000), "HONDA|HR-V": (6_500_000, 8_500_000), "*|*": (4_000_000, 9_500_000)},
    "FRONT_LEFT_FENDER": {"TOYOTA|AVANZA": (1_200_000, 1_800_000), "HONDA|HR-V": (2_500_000, 3_500_000), "*|*": (1_200_000, 4_000_000)},
    "FRONT_RIGHT_FENDER": {"TOYOTA|AVANZA": (1_200_000, 1_800_000), "HONDA|HR-V": (2_500_000, 3_500_000), "*|*": (1_200_000, 4_000_000)},
    "REAR_LEFT_QUARTER": {"*|*": (3_000_000, 6_000_000)},
    "REAR_RIGHT_QUARTER": {"*|*": (3_000_000, 6_000_000)},
    "LEFT_HEADLAMP": {"TOYOTA|AVANZA": (2_200_000, 3_000_000), "HONDA|HR-V": (6_000_000, 8_500_000), "MITSUBISHI|XPANDER": (3_500_000, 4_800_000),
                      "DAIHATSU|XENIA": (1_900_000, 2_600_000), "*|*": (1_800_000, 8_500_000)},
    "RIGHT_HEADLAMP": {"TOYOTA|AVANZA": (2_200_000, 3_000_000), "HONDA|HR-V": (6_000_000, 8_500_000), "MITSUBISHI|XPANDER": (3_500_000, 4_800_000),
                       "DAIHATSU|XENIA": (1_900_000, 2_600_000), "*|*": (1_800_000, 8_500_000)},
    "LEFT_TAIL_LAMP": {"TOYOTA|AVANZA": (900_000, 1_400_000), "HONDA|HR-V": (2_500_000, 3_500_000), "*|*": (800_000, 3_500_000)},
    "RIGHT_TAIL_LAMP": {"TOYOTA|AVANZA": (900_000, 1_400_000), "HONDA|HR-V": (2_500_000, 3_500_000), "*|*": (800_000, 3_500_000)},
    "WINDSHIELD": {"TOYOTA|AVANZA": (2_200_000, 3_000_000), "HONDA|HR-V": (3_500_000, 4_500_000), "*|*": (2_000_000, 5_000_000)},
    "REAR_WINDSHIELD": {"*|*": (1_800_000, 3_500_000)},
    "LEFT_MIRROR": {"TOYOTA|AVANZA": (900_000, 1_500_000), "HONDA|HR-V": (2_000_000, 3_000_000), "*|*": (800_000, 3_000_000)},
    "RIGHT_MIRROR": {"TOYOTA|AVANZA": (900_000, 1_500_000), "HONDA|HR-V": (2_000_000, 3_000_000), "*|*": (800_000, 3_000_000)},
    "GRILLE": {"TOYOTA|AVANZA": (800_000, 1_300_000), "HONDA|HR-V": (1_500_000, 2_300_000), "*|*": (800_000, 2_500_000)},
    "WHEEL": {"*|*": (1_500_000, 3_500_000)},
    "RADIATOR": {"*|*": (1_800_000, 3_000_000)},
    "FRONT_REINFORCEMENT": {"*|*": (600_000, 1_200_000)},
    "REAR_REINFORCEMENT": {"*|*": (500_000, 1_000_000)},
}
LABOR_RATES = [("DEFAULT", 150_000, 900_000), ("DKI JAKARTA", 175_000, 1_050_000), ("JAWA BARAT", 150_000, 1_000_000),
               ("BANTEN", 160_000, 950_000), ("JAWA TENGAH", 135_000, 850_000), ("DI YOGYAKARTA", 135_000, 850_000),
               ("JAWA TIMUR", 140_000, 900_000), ("BALI", 160_000, 950_000), ("SUMATERA UTARA", 130_000, 850_000)]
LABOR_NORMS = [
    ("PANEL", "REPLACE", 3, 5), ("PANEL", "REPAIR", 4, 8), ("PANEL", "REPAINT", 1, 2),
    ("BUMPER", "REPLACE", 1.5, 2.5), ("BUMPER", "REPAIR", 2, 4), ("BUMPER", "REPAINT", 1, 1.5),
    ("GLASS", "REPLACE", 2, 3), ("GLASS", "REPAIR", 0.5, 1), ("GLASS", "REPAINT", 0, 0),
    ("LAMP", "REPLACE", 0.5, 1.5), ("LAMP", "REPAIR", 0.5, 1), ("LAMP", "REPAINT", 0, 0),
    ("MIRROR", "REPLACE", 0.5, 1), ("MIRROR", "REPAIR", 0.5, 1), ("MIRROR", "REPAINT", 0.5, 1),
    ("WHEEL", "REPLACE", 0.5, 1), ("WHEEL", "REPAIR", 1, 2), ("WHEEL", "REPAINT", 1, 2),
    ("MECHANICAL", "REPLACE", 2, 4), ("MECHANICAL", "REPAIR", 2, 4), ("MECHANICAL", "REPAINT", 0, 0),
    ("*", "REPLACE", 2, 4), ("*", "REPAIR", 2, 5), ("*", "REPAINT", 1, 2),
]


def seed_reference_data(db: Session) -> None:
    """Configuration + pricing: safe in every environment (only inserts what is missing)."""
    created = config_store.seed_defaults(db)
    if created:
        log.info("seeded %d configuration versions", created)
    if not db.scalar(select(func.count(PriceListItem.id))):
        for part, models in PRICES.items():
            for key, (low, high) in models.items():
                make, model = key.split("|")
                db.add(PriceListItem(make=make, model=model, part=part, price_low=low, price_high=high,
                                     source="GENERIC" if make == "*" else "INSURER"))
    if not db.scalar(select(func.count(LaborRate.id))):
        for region, rate, paint in LABOR_RATES:
            db.add(LaborRate(region=region, rate_per_hour=rate, paint_per_panel=paint))
    if not db.scalar(select(func.count(LaborNorm.id))):
        for group, action, lo, hi in LABOR_NORMS:
            db.add(LaborNorm(part_group=group, action=action, hours_low=lo, hours_high=hi))
    db.flush()


def seed_demo_data(db: Session) -> None:
    """Demo accounts and mock core-system policies (development / staging only)."""
    if get_settings().is_production:
        return
    if not db.scalar(select(func.count(User.id))):
        pw = hash_password(DEMO_PASSWORD, iterations=60_000)
        for username, full_name, roles, limit, party_data in DEMO_USERS:
            party_id = upsert_party(db, party_data).id if party_data else None
            db.add(User(username=username, full_name=full_name, roles=roles, authority_limit=limit, password_hash=pw,
                        email=f"{username}@claims.local", party_id=party_id, locale="id"))
        log.info("seeded demo users (password: %s)", DEMO_PASSWORD)
    if not db.scalar(select(func.count(Policy.id))):
        for p in demo_policies(date.today()):
            upsert_policy(db, p, "LOCAL")
    db.flush()


def seed_all(db: Session) -> None:
    seed_reference_data(db)
    seed_demo_data(db)

