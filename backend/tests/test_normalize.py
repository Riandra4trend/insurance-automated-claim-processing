from datetime import date

import pytest

from app.normalize.dates import parse_date, parse_time
from app.normalize.money import format_idr, format_idr_short, parse_idr
from app.normalize.names import is_company, name_match_level, name_similarity
from app.normalize.nik import compare_nik_birthdate, compare_nik_gender, parse_nik
from app.normalize.plates import normalize_plate, plates_similar
from app.normalize.terbilang import parse_terbilang
from app.normalize.text import location_similarity, working_days_between
from app.normalize.vehicle import canonical_color, chassis_format, chassis_match, colors_compatible, vehicle_category


@pytest.mark.parametrize("text,expected", [
    ("28-09-2026", date(2026, 9, 28)), ("28/09/26", date(2026, 9, 28)), ("2026-09-28", date(2026, 9, 28)),
    ("28 September 2026", date(2026, 9, 28)), ("Senin, 28 SEPT 2026", date(2026, 9, 28)), ("12-OKT-2026", date(2026, 10, 12)),
    ("28-O9-2O26", date(2026, 9, 28)), ("JAKARTA, 17-08-1990", date(1990, 8, 17)), ("September 28, 2026", date(2026, 9, 28)),
    ("17 Agustus 1945", date(1945, 8, 17)), ("20260928", date(2026, 9, 28)),
    ("31-02-2026", None), ("13/25/2026", None), ("SEUMUR HIDUP", None), ("", None), (None, None),
])
def test_parse_date(text, expected):
    assert parse_date(text) == expected


def test_birth_year_pivot_and_time():
    assert parse_date("17-08-90", birth=True, today=date(2026, 10, 5)) == date(1990, 8, 17)
    assert parse_date("17-08-05", birth=True, today=date(2026, 10, 5)) == date(2005, 8, 17)
    assert parse_time("pukul 14.30 WIB") == "14:30"
    assert parse_time("2.30 PM") == "14:30"
    assert parse_time("25:10") is None


@pytest.mark.parametrize("text,expected", [
    ("Rp18.500.000", 18_500_000), ("Rp 18.500.000,00", 18_500_000), ("IDR 18,500,000", 18_500_000), ("18.500.000,-", 18_500_000),
    ("(1.500.000)", -1_500_000), ("Rp 18,5 juta", 18_500_000), ("18.5jt", 18_500_000), ("2 M", 2_000_000_000), ("500 rb", 500_000),
    ("18 500 000", 18_500_000), ("1.500 juta", 1_500_000_000), ("1,234,567.89", 1_234_568), ("Rp. 750.000", 750_000),
    ("Total", None), ("", None), (None, None), (12345, 12345),
])
def test_parse_idr(text, expected):
    assert parse_idr(text) == expected


def test_format_idr():
    assert format_idr(18_500_000, "id") == "Rp18.500.000"
    assert format_idr(18_500_000, "en") == "Rp18,500,000"
    assert format_idr_short(18_500_000, "id") == "Rp18,5 jt"
    assert format_idr_short(18_500_000, "en") == "Rp18.5M"


@pytest.mark.parametrize("text,expected", [
    ("B 1234 XYZ", "B 1234 XYZ"), ("B1234XYZ", "B 1234 XYZ"), ("8 1234 XYZ", "B 1234 XYZ"), ("b-1234-xyz", "B 1234 XYZ"),
    ("B 1234 XY 09.27", "B 1234 XY"), ("AB 1O23 CD", "AB 1023 CD"), ("D 12 AB", "D 12 AB"), ("XYZ", None), ("", None),
])
def test_plates(text, expected):
    assert normalize_plate(text) == expected


def test_plates_similar_tolerates_one_ocr_slip():
    assert plates_similar("D 1789 ABC", "D 1789 ABO") is True
    assert plates_similar("D 1789 ABC", "B 9999 XYZ") is False
    assert plates_similar("D 1789 ABC", None) is None


def test_nik_structure_and_encoded_birth_date():
    info = parse_nik("3174055708900003", today=date(2026, 10, 5))
    assert info.valid and info.gender == "F" and info.birth_date == date(1990, 8, 17) and info.province == "DKI JAKARTA"
    assert compare_nik_birthdate(info, date(1990, 8, 17)) is True
    assert compare_nik_birthdate(info, date(1990, 8, 18)) is False
    assert compare_nik_gender(info, "PEREMPUAN") is True
    assert compare_nik_gender(info, "LAKI-LAKI") is False
    assert parse_nik("3174051708900003").gender == "M"
    bad = parse_nik("9974055708900000")
    assert not bad.valid and "PROVINCE" in bad.errors and "SERIAL" in bad.errors
    assert parse_nik("123").errors == ["LENGTH"]
    assert parse_nik("31740557089O0003").valid  # OCR letter O repaired


def test_names():
    assert name_similarity("SITI RAHAYU", "Hj. Siti Rahayu, S.E.") == 100
    assert name_similarity("M. RIZKY PRATAMA", "MUHAMMAD RIZKY PRATAMA") >= 85
    assert name_similarity("Moch. Rizki", "Muhammad Rizky") >= 85
    assert name_similarity("BUDI SANTOSO", "B. SANTOSO") >= 85
    assert name_match_level(name_similarity("BUDI SANTOSO", "ANDI WIJAYA")) == "MISMATCH"
    assert name_similarity(None, "X") is None
    assert is_company("PT MAJU BERSAMA LOGISTIK") and not is_company("SITI RAHAYU")


@pytest.mark.parametrize("text,expected", [
    ("delapan belas juta lima ratus ribu rupiah", 18_500_000), ("Seratus dua puluh lima ribu rupiah", 125_000),
    ("sebelas juta seribu", 11_001_000), ("delapon belas juta", 18_000_000), ("satu miliar dua ratus juta", 1_200_000_000),
    ("tidak ada angka", None),
])
def test_terbilang(text, expected):
    assert parse_terbilang(text) == expected


def test_vehicle_helpers():
    assert chassis_format("MHKA1BA3JMK123456") == "VIN"
    assert chassis_format("NHP10-1234567") == "NON_STANDARD"
    assert chassis_match("MHKA1BA3JMK123456", "MHKA1BA3JMK123457") == "NEAR"
    assert chassis_match("MHKA1BA3JMK123456", "MHKA1BA3JMKI23456") == "MATCH"  # I -> 1 inside a VIN
    assert canonical_color("ABU-ABU METALIK") in ("GRAY", "SILVER")
    assert colors_compatible("SILVER", "PUTIH") is True and colors_compatible("RED", "PUTIH") is False
    assert vehicle_category("SEPEDA MOTOR", "SOLO") == "MOTORCYCLE"
    assert vehicle_category("MB. PENUMPANG", "MINIBUS") == "CAR"


def test_working_days_and_location():
    holidays = {date(2026, 8, 17)}
    assert working_days_between(date(2026, 8, 14), date(2026, 8, 18), holidays) == 1  # Sat, Sun, holiday Mon, Tue
    assert working_days_between(date(2026, 8, 18), date(2026, 8, 14)) == 0
    assert location_similarity("Jl. Jend. Sudirman, Jakarta Selatan", "JALAN JEND SUDIRMAN JAKARTA SELATAN") >= 85
