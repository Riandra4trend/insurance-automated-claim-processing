"""Synthetic Indonesian claim documents and vehicle photos.

* Digital PDFs (policy schedule, claim form, estimate/invoice, kwitansi) carry a text layer.
* "Scanned" PDFs (STNK, police report) are image-only, exercising OCR.
* KTP / SIM / bank book are camera-style JPEGs.
* Vehicle photos are drawn procedurally; damage ground truth is embedded in the JPEG comment so the development
  damage backend can stand in for the RF-DETR-Seg model (claims marked SYNTHETIC only).
All names, NIKs, plates and numbers are fictitious.
"""
from __future__ import annotations

import io
import json
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import cv2
import numpy as np
import pymupdf
from PIL import Image, ImageFilter

from app.damage.detector import DEMO_KEY
from app.normalize.money import format_idr

ID_MONTHS = ["Januari", "Februari", "Maret", "April", "Mei", "Juni", "Juli", "Agustus", "September", "Oktober", "November", "Desember"]


def dmy(d: date) -> str:
    return d.strftime("%d-%m-%Y")


def long_id(d: date) -> str:
    return f"{d.day:02d} {ID_MONTHS[d.month - 1]} {d.year}"


def rupiah(v: int) -> str:
    return format_idr(v, "id").replace("Rp", "Rp ")


# ============================================================================================ PDF layout
class Sheet:
    def __init__(self, width: float = 595, height: float = 842, top: float = 60):
        self.doc = pymupdf.open()
        self.page = self.doc.new_page(width=width, height=height)
        self.y = top
        self.width = width

    def text(self, s: str, x: float = 50, size: float = 10.5, bold: bool = False, advance: bool = True, color=(0, 0, 0)) -> None:
        self.page.insert_text((x, self.y), s, fontsize=size, fontname="hebo" if bold else "helv", color=color)
        if advance:
            self.y += size * 1.65

    def center(self, s: str, size: float = 12, bold: bool = True) -> None:
        w = pymupdf.get_text_length(s, fontname="hebo" if bold else "helv", fontsize=size)
        self.text(s, x=(self.width - w) / 2, size=size, bold=bold)

    def kv(self, label: str, value: str, x: float = 50, size: float = 10.5) -> None:
        self.text(f"{label} : {value}", x=x, size=size)

    def row(self, cells: list[tuple[float, str]], size: float = 10, bold: bool = False) -> None:
        for x, s in cells:
            self.page.insert_text((x, self.y), s, fontsize=size, fontname="hebo" if bold else "helv")
        self.y += size * 1.7

    def rule(self) -> None:
        self.page.draw_line((50, self.y - 8), (self.width - 50, self.y - 8), color=(0.4, 0.4, 0.4), width=0.6)
        self.y += 4

    def gap(self, h: float) -> None:
        self.y += h

    def frame(self) -> None:
        self.page.draw_rect(pymupdf.Rect(20, 20, self.width - 20, self.page.rect.height - 20), color=(0.3, 0.3, 0.5), width=1.2)

    def pdf(self) -> bytes:
        return self.doc.tobytes(garbage=3, deflate=True)

    def image(self, dpi: int = 170) -> Image.Image:
        pix = self.page.get_pixmap(dpi=dpi, alpha=False)
        return Image.frombytes("RGB", (pix.width, pix.height), pix.samples)


def _noise(img: Image.Image, amount: float = 6.0, seed: int = 0) -> Image.Image:
    rng = np.random.default_rng(seed)
    arr = np.asarray(img).astype(np.float32)
    arr += rng.normal(0, amount, arr.shape)
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))


def scanned_pdf(sheet: Sheet, seed: int = 0, dpi: int = 170) -> bytes:
    """Image-only PDF (no text layer), like a phone scan."""
    img = _noise(sheet.image(dpi), 4.0, seed).rotate(0.3, fillcolor=(255, 255, 255), resample=Image.Resampling.BICUBIC)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    doc = pymupdf.open()
    page = doc.new_page(width=sheet.page.rect.width, height=sheet.page.rect.height)
    page.insert_image(page.rect, stream=buf.getvalue())
    return doc.tobytes(deflate=True)


def card_photo(sheet: Sheet, seed: int = 0, background=(120, 95, 70), blur: float = 0.0) -> bytes:
    """Photo of a card lying on a table (margins all round, so nothing is cropped)."""
    card = sheet.image(dpi=200)
    w, h = card.size
    canvas = Image.new("RGB", (int(w * 1.25), int(h * 1.35)), background)
    canvas = _noise(canvas, 10, seed)
    canvas.paste(card, (int(w * 0.125), int(h * 0.175)))
    img = _noise(canvas, 3.5, seed + 1)
    if blur:
        img = img.filter(ImageFilter.GaussianBlur(blur))
    return _jpeg(img, exif=_exif(datetime.now() - timedelta(minutes=30)))


def _jpeg(img: Image.Image, exif: Image.Exif | None = None, comment: dict | None = None, quality: int = 90) -> bytes:
    buf = io.BytesIO()
    kwargs: dict[str, Any] = {"quality": quality}
    if exif is not None:
        kwargs["exif"] = exif
    if comment is not None:
        kwargs["comment"] = json.dumps({DEMO_KEY: comment}).encode()
    img.save(buf, "JPEG", **kwargs)
    return buf.getvalue()


def _exif(taken: datetime | None, gps: tuple[float, float] | None = None, software: str | None = "A546EXXU4BXA1",
          make: str = "samsung", model: str = "SM-A546E") -> Image.Exif | None:
    if taken is None:
        return None
    exif = Image.Exif()
    exif[0x010F], exif[0x0110] = make, model
    if software:
        exif[0x0131] = software
    ifd = exif.get_ifd(0x8769)
    ifd[0x9003] = taken.strftime("%Y:%m:%d %H:%M:%S")
    ifd[0x9011] = "+07:00"
    if gps:
        lat, lon = gps
        g = exif.get_ifd(0x8825)

        def dms(v: float) -> tuple[float, float, float]:
            v = abs(v)
            d = int(v)
            m = int((v - d) * 60)
            return float(d), float(m), round((v - d - m / 60) * 3600, 2)

        g[1], g[2], g[3], g[4] = ("S" if lat < 0 else "N"), dms(lat), ("W" if lon < 0 else "E"), dms(lon)
    return exif


# ============================================================================================ people / vehicles
@dataclass
class Person:
    name: str
    nik: str
    birth_place: str
    birth_date: date
    gender: str  # LAKI-LAKI | PEREMPUAN
    address: str
    rt_rw: str
    village: str
    district: str
    city: str
    province: str
    phone: str
    bank_name: str = "BCA"
    bank_account: str = "5270000000"
    sim_number: str = "9001-2345-678901"
    sim_class: str = "A"
    sim_expiry: date = date(2029, 8, 17)


@dataclass
class Car:
    plate: str
    make: str
    model: str
    year: int
    cc: int
    chassis: str
    engine: str
    color_name: str  # as printed on STNK
    color_key: str  # drawing colour
    kind: str = "MB. PENUMPANG"
    body: str = "MINIBUS"


# ============================================================================================ documents
def ktp(p: Person, seed: int = 1, blur: float = 0.0) -> bytes:
    s = Sheet(600, 380, top=40)
    s.center(f"PROVINSI {p.province}", 13)
    s.center(p.city, 12)
    s.gap(6)
    s.kv("NIK", p.nik, size=12)
    s.kv("Nama", p.name)
    s.kv("Tempat/Tgl Lahir", f"{p.birth_place}, {dmy(p.birth_date)}")
    s.kv("Jenis Kelamin", f"{p.gender}")
    s.kv("Alamat", p.address)
    s.kv("RT/RW", p.rt_rw, x=70)
    s.kv("Kel/Desa", p.village, x=70)
    s.kv("Kecamatan", p.district, x=70)
    s.kv("Agama", "ISLAM")
    s.kv("Status Perkawinan", "KAWIN")
    s.kv("Kewarganegaraan", "WNI")
    s.kv("Berlaku Hingga", "SEUMUR HIDUP")
    s.page.draw_rect(pymupdf.Rect(470, 70, 570, 190), color=(0.5, 0.5, 0.6), fill=(0.85, 0.88, 0.95))
    return card_photo(s, seed, blur=blur)


def sim(p: Person, seed: int = 2, expiry: date | None = None, sim_class: str | None = None) -> bytes:
    s = Sheet(600, 360, top=40)
    s.center("SURAT IZIN MENGEMUDI", 14)
    s.center(f"INDONESIA - SIM {sim_class or p.sim_class}", 12)
    s.gap(6)
    s.kv("No. SIM", p.sim_number, size=12)
    s.kv("Nama", p.name)
    s.kv("Tempat/Tgl Lahir", f"{p.birth_place}, {dmy(p.birth_date)}")
    s.kv("Alamat", f"{p.address} {p.city}")
    s.kv("Golongan", f"SIM {sim_class or p.sim_class}")
    s.kv("Berlaku s/d", dmy(expiry or p.sim_expiry))
    return card_photo(s, seed, background=(70, 80, 95))


def stnk(c: Car, owner: Person, valid_until: date, seed: int = 3) -> bytes:
    s = Sheet(595, 520, top=50)
    s.center("SURAT TANDA NOMOR KENDARAAN BERMOTOR", 13)
    s.center("KEPOLISIAN NEGARA REPUBLIK INDONESIA", 10, bold=False)
    s.gap(8)
    for label, value in [("Nomor Registrasi", c.plate), ("Nama Pemilik", owner.name), ("Alamat", f"{owner.address} {owner.city}"),
                         ("Merk", c.make), ("Type", c.model), ("Jenis", c.kind), ("Model", c.body), ("Tahun Pembuatan", str(c.year)),
                         ("Isi Silinder", f"{c.cc} CC"), ("Nomor Rangka", c.chassis), ("Nomor Mesin", c.engine), ("Warna", c.color_name),
                         ("Bahan Bakar", "BENSIN"), ("Warna TNKB", "PUTIH"), ("Berlaku Sampai", dmy(valid_until))]:
        s.kv(label, value)
    s.frame()
    return scanned_pdf(s, seed)


def policy_schedule(number: str, insured: str, start: date, end: date, coverage: str, sum_insured: int, deductible: int,
                    extensions: list[str], c: Car) -> bytes:
    s = Sheet()
    s.center("PT ASURANSI CONTOH INDONESIA", 13)
    s.center("IKHTISAR POLIS ASURANSI KENDARAAN BERMOTOR", 12)
    s.gap(10)
    s.kv("Nomor Polis", number)
    s.kv("Nama Tertanggung", insured)
    s.kv("Periode Pertanggungan", f"{dmy(start)} s/d {dmy(end)}")
    s.kv("Jenis Pertanggungan", "COMPREHENSIVE (ALL RISK)" if coverage == "COMPREHENSIVE" else "TOTAL LOSS ONLY (TLO)")
    s.kv("Harga Pertanggungan", rupiah(sum_insured))
    s.kv("Risiko Sendiri", f"{rupiah(deductible)} per kejadian")
    names = {"FLOOD": "Banjir, angin topan", "RSMDCC": "Huru-hara (RSMDCC)", "TPL": "Tanggung Jawab Hukum Pihak Ketiga", "EQVET": "Gempa bumi (EQVET)", "TS": "Terorisme"}
    s.kv("Perluasan Jaminan", "; ".join(names.get(e, e) for e in extensions) or "-")
    s.gap(6)
    s.kv("Nomor Polisi", c.plate)
    s.kv("Nomor Rangka", c.chassis)
    s.kv("Merk/Type", f"{c.make} {c.model} ({c.year})")
    s.gap(20)
    s.text("Polis ini tunduk pada Polis Standar Asuransi Kendaraan Bermotor Indonesia.", size=9)
    s.text("Halaman 1 dari 1", x=480, size=8)
    return s.pdf()


def claim_form(policy_number: str, claimant: Person, plate: str, incident: date, time_: str, location: str, driver: str,
               narrative: list[str]) -> bytes:
    s = Sheet()
    s.center("FORMULIR KLAIM KENDARAAN BERMOTOR", 13)
    s.gap(10)
    s.kv("Nomor Polis", policy_number)
    s.kv("Nama Pelapor", claimant.name)
    s.kv("No. HP", claimant.phone)
    s.kv("Nomor Polisi", plate)
    s.kv("Tanggal Kejadian", dmy(incident))
    s.kv("Jam Kejadian", time_)
    s.kv("Lokasi Kejadian", location)
    s.kv("Nama Pengemudi", driver)
    s.gap(6)
    s.text("Kronologi Kejadian :", bold=True)
    for line in narrative:
        s.text(line, x=60, size=10)
    s.gap(30)
    s.text("Tanda tangan pelapor", x=380, size=9)
    s.text(claimant.name, x=380, size=10)
    return s.pdf()


def police_report(number: str, reporter: Person, incident: date, time_: str, location: str, what: list[str], report_date: date,
                  city: str = "Jakarta", seed: int = 4) -> bytes:
    s = Sheet()
    s.center("KEPOLISIAN NEGARA REPUBLIK INDONESIA", 12)
    s.center("RESOR JAKARTA SELATAN", 11, bold=False)
    s.gap(6)
    s.center("SURAT TANDA PENERIMAAN LAPORAN", 13)
    s.center(f"Nomor : {number}", 10.5, bold=False)
    s.gap(10)
    s.kv("Nama Pelapor", reporter.name)
    s.kv("Waktu Kejadian", f"{dmy(incident)} pukul {time_} WIB")
    s.kv("Tempat Kejadian", location)
    s.text("Apa yang terjadi :", bold=True)
    for line in what:
        s.text(line, x=60, size=10)
    s.gap(24)
    s.text(f"{city}, {long_id(report_date)}", x=360)
    s.text("KEPALA SPKT", x=360, size=9)
    return scanned_pdf(s, seed)


@dataclass
class Item:
    description: str
    qty: int
    unit_price: int

    @property
    def total(self) -> int:
        return self.qty * self.unit_price


def workshop_doc(kind: str, number: str, doc_date: date, plate: str, items: list[Item], workshop: str = "BENGKEL MAJU JAYA MOTOR",
                 tax_rate: float = 0.11, wrong_total: int | None = None) -> bytes:
    s = Sheet()
    s.center(workshop, 14)
    s.center("Jl. Raya Fatmawati No. 88, Jakarta Selatan", 9, bold=False)
    s.gap(6)
    title = "ESTIMASI BIAYA PERBAIKAN" if kind == "ESTIMATE" else "INVOICE"
    s.center(title, 13)
    s.gap(6)
    s.kv("No. Estimasi" if kind == "ESTIMATE" else "No. Invoice", number)
    s.kv("Tanggal", dmy(doc_date))
    s.kv("No. Polisi", plate)
    s.gap(6)
    cols = [50, 80, 330, 380, 470]
    s.row(list(zip(cols, ["No", "Uraian", "Qty", "Harga Satuan", "Jumlah"])), bold=True)
    s.rule()
    for i, it in enumerate(items, start=1):
        s.row(list(zip(cols, [str(i), it.description, str(it.qty), f"{it.unit_price:,}".replace(",", "."), f"{it.total:,}".replace(",", ".")])))
    s.rule()
    subtotal = sum(it.total for it in items)
    tax = round(subtotal * tax_rate)
    total = wrong_total if wrong_total is not None else subtotal + tax
    s.row([(330, "Subtotal :"), (470, f"{subtotal:,}".replace(",", "."))])
    s.row([(330, f"PPN {int(tax_rate * 100)}% :"), (470, f"{tax:,}".replace(",", "."))])
    s.row([(330, "Grand Total :"), (470, f"{total:,}".replace(",", "."))], bold=True)
    s.gap(20)
    s.text("Hormat kami,", x=380, size=9)
    return s.pdf()


def _terbilang(n: int) -> str:
    units = ["", "satu", "dua", "tiga", "empat", "lima", "enam", "tujuh", "delapan", "sembilan", "sepuluh", "sebelas"]

    def words(x: int) -> str:
        if x < 12:
            return units[x]
        if x < 20:
            return words(x - 10) + " belas"
        if x < 100:
            return (words(x // 10) + " puluh " + words(x % 10)).strip()
        if x < 200:
            return ("seratus " + words(x - 100)).strip()
        if x < 1000:
            return (words(x // 100) + " ratus " + words(x % 100)).strip()
        if x < 2000:
            return ("seribu " + words(x - 1000)).strip()
        if x < 1_000_000:
            return (words(x // 1000) + " ribu " + words(x % 1000)).strip()
        if x < 1_000_000_000:
            return (words(x // 1_000_000) + " juta " + words(x % 1_000_000)).strip()
        return (words(x // 1_000_000_000) + " miliar " + words(x % 1_000_000_000)).strip()

    return " ".join(words(n).split()).capitalize() + " rupiah"


def kwitansi(number: str, received_from: str, amount: int, purpose: str, doc_date: date, words_amount: int | None = None) -> bytes:
    s = Sheet(595, 420, top=50)
    s.center("KWITANSI", 16)
    s.gap(6)
    s.kv("No.", number)
    s.kv("Telah terima dari", received_from)
    s.kv("Uang sejumlah", _terbilang(words_amount if words_amount is not None else amount))
    s.kv("Untuk pembayaran", purpose)
    s.gap(10)
    s.text(f"Rp {amount:,}".replace(",", ".") + ",-", size=14, bold=True)
    s.gap(10)
    s.text(f"Jakarta, {long_id(doc_date)}", x=360)
    return s.pdf()


def bank_book(p: Person, seed: int = 5) -> bytes:
    s = Sheet(600, 340, top=50)
    s.center({"BCA": "BANK CENTRAL ASIA", "BRI": "BANK RAKYAT INDONESIA", "MANDIRI": "BANK MANDIRI"}.get(p.bank_name, p.bank_name), 14)
    s.center("BUKU TABUNGAN", 12)
    s.gap(10)
    s.kv("Nama Nasabah", p.name)
    s.kv("No. Rekening", p.bank_account)
    s.kv("Cabang", "KCP KEBAYORAN BARU")
    return card_photo(s, seed, background=(200, 200, 205))


# ============================================================================================ vehicle photos
COLORS_BGR = {"SILVER": (196, 194, 190), "WHITE": (238, 238, 236), "BLACK": (38, 36, 34), "RED": (40, 36, 178),
              "YELLOW": (40, 200, 235), "GRAY": (125, 122, 120), "BLUE": (150, 80, 30)}

# Part regions (normalised) for a FRONT_LEFT corner view; other corners are derived by mirroring / renaming.
FRONT_LEFT_PARTS: dict[str, list[float]] = {
    "FRONT_BUMPER": [0.12, 0.64, 0.36, 0.74], "GRILLE": [0.15, 0.55, 0.33, 0.62], "HOOD": [0.14, 0.46, 0.40, 0.54],
    "LEFT_HEADLAMP": [0.30, 0.54, 0.37, 0.60], "RIGHT_HEADLAMP": [0.12, 0.54, 0.18, 0.60], "WINDSHIELD": [0.30, 0.33, 0.46, 0.45],
    "FRONT_LEFT_FENDER": [0.37, 0.50, 0.47, 0.70], "FRONT_LEFT_DOOR": [0.47, 0.47, 0.63, 0.71], "REAR_LEFT_DOOR": [0.63, 0.47, 0.77, 0.71],
    "LEFT_MIRROR": [0.45, 0.43, 0.49, 0.48], "REAR_LEFT_QUARTER": [0.77, 0.48, 0.88, 0.70],
}
_TO_REAR = {"FRONT_BUMPER": "REAR_BUMPER", "GRILLE": None, "HOOD": "TRUNK", "LEFT_HEADLAMP": "LEFT_TAIL_LAMP", "RIGHT_HEADLAMP": "RIGHT_TAIL_LAMP",
            "WINDSHIELD": "REAR_WINDSHIELD", "FRONT_LEFT_FENDER": "REAR_LEFT_QUARTER", "FRONT_LEFT_DOOR": "REAR_LEFT_DOOR",
            "REAR_LEFT_DOOR": "FRONT_LEFT_DOOR", "LEFT_MIRROR": "LEFT_MIRROR", "REAR_LEFT_QUARTER": "FRONT_LEFT_FENDER"}


def view_parts(view: str) -> dict[str, list[float]]:
    parts = dict(FRONT_LEFT_PARTS)
    if view.startswith("REAR"):
        parts = {_TO_REAR[k]: v for k, v in parts.items() if _TO_REAR[k]}
    if view.endswith("RIGHT"):
        def mirror_name(n: str) -> str:
            return n.replace("LEFT", "§").replace("RIGHT", "LEFT").replace("§", "RIGHT")
        parts = {mirror_name(k): [1 - v[2], v[1], 1 - v[0], v[3]] for k, v in parts.items()}
    return parts


@dataclass
class Damage:
    part: str
    damage_type: str  # DENT | SCRATCH | CRACK | SHATTERED_GLASS | BROKEN_LAMP | TEAR
    area_ratio: float = 0.12
    confidence: float = 0.9


@dataclass
class Layout:
    """Per-photo framing: where the car sits, how big, what is behind it (photos of different cars never align)."""

    dx: float
    dy: float
    scale: float
    horizon: float
    sky: tuple[int, int, int]
    ground: tuple[int, int, int]
    buildings: list[tuple[float, float, float, float, int]]
    lane_y: float

    @classmethod
    def make(cls, seed: int) -> "Layout":
        rng = np.random.default_rng(seed)
        buildings = [(float(rng.uniform(0, 0.9)), float(rng.uniform(0.08, 0.3)), float(rng.uniform(0.08, 0.25)), float(rng.uniform(0.15, 0.4)),
                      int(rng.integers(90, 200))) for _ in range(int(rng.integers(2, 6)))]
        return cls(dx=float(rng.uniform(-0.06, 0.06)), dy=float(rng.uniform(-0.04, 0.04)), scale=float(rng.uniform(0.82, 1.04)),
                   horizon=float(rng.uniform(0.44, 0.58)), sky=(int(rng.integers(190, 245)), int(rng.integers(180, 235)), int(rng.integers(150, 215))),
                   ground=(int(rng.integers(70, 120)),) * 3, buildings=buildings, lane_y=float(rng.uniform(0.86, 0.95)))

    def x(self, v: float) -> float:
        return 0.5 + (v - 0.5) * self.scale + self.dx

    def y(self, v: float) -> float:
        return 0.5 + (v - 0.5) * self.scale + self.dy

    def box(self, b: list[float]) -> list[float]:
        return [self.x(b[0]), self.y(b[1]), self.x(b[2]), self.y(b[3])]


def _bg(h: int, w: int, rng: np.random.Generator, layout: Layout) -> np.ndarray:
    img = np.zeros((h, w, 3), np.float32)
    horizon = int(h * layout.horizon)
    for y in range(horizon):
        t = y / max(1, horizon)
        img[y, :] = (layout.sky[0] - 40 * t, layout.sky[1] - 30 * t, layout.sky[2] - 25 * t)
    img[horizon:, :] = layout.ground
    for bx, bw, bh, _offset, tone in layout.buildings:
        x0, x1 = int(bx * w), int(min(1.0, bx + bw) * w)
        y0 = int(max(0.0, layout.horizon - bh) * h)
        img[y0:horizon, x0:x1] = (tone, tone - 5, tone - 10)
    lane = int(layout.lane_y * h)
    for x in range(0, w, 160):
        img[lane:lane + 8, x:x + 80] = (235, 235, 235)
    img += rng.normal(0, 7, img.shape)
    return np.clip(img, 0, 255).astype(np.uint8)


def _draw_car(img: np.ndarray, view: str, color: tuple[int, int, int], plate: str, layout: Layout) -> None:
    h, w = img.shape[:2]
    rear = view.startswith("REAR")
    mirrored = view.endswith("RIGHT")
    X = lambda x: int(layout.x(1 - x if mirrored else x) * w)  # noqa: E731
    Y = lambda y: int(layout.y(y) * h)  # noqa: E731
    body = np.array([[X(0.12), Y(0.74)], [X(0.12), Y(0.55)], [X(0.20), Y(0.47)], [X(0.88), Y(0.47)], [X(0.90), Y(0.55)], [X(0.90), Y(0.74)]])
    cv2.fillPoly(img, [body], color)
    cabin = np.array([[X(0.30), Y(0.47)], [X(0.38), Y(0.32)], [X(0.80), Y(0.32)], [X(0.86), Y(0.47)]])
    cv2.fillPoly(img, [cabin], tuple(int(c * 0.92) for c in color))
    glass = (70, 62, 55)
    cv2.fillPoly(img, [np.array([[X(0.31), Y(0.46)], [X(0.38), Y(0.335)], [X(0.46), Y(0.335)], [X(0.46), Y(0.46)]])], glass)
    cv2.fillPoly(img, [np.array([[X(0.48), Y(0.46)], [X(0.48), Y(0.335)], [X(0.63), Y(0.335)], [X(0.63), Y(0.46)]])], glass)
    cv2.fillPoly(img, [np.array([[X(0.65), Y(0.46)], [X(0.65), Y(0.335)], [X(0.79), Y(0.335)], [X(0.84), Y(0.46)]])], glass)
    radius = int(0.075 * w * layout.scale)
    for cx in (0.27, 0.78):
        cv2.circle(img, (X(cx), Y(0.75)), radius, (25, 25, 25), -1)
        cv2.circle(img, (X(cx), Y(0.75)), int(radius * 0.53), (150, 150, 150), -1)
    for x0 in (0.47, 0.63):
        cv2.line(img, (X(x0), Y(0.48)), (X(x0), Y(0.70)), tuple(int(c * 0.7) for c in color), 2)
    lamp = (60, 60, 215) if rear else (215, 235, 245)
    for x0, x1 in ((0.12, 0.18), (0.30, 0.37)):
        cv2.rectangle(img, (X(x0), Y(0.54)), (X(x1), Y(0.60)), lamp, -1)
    if not rear:
        cv2.rectangle(img, (X(0.19), Y(0.555)), (X(0.29), Y(0.615)), (40, 40, 40), -1)  # grille
    px0, px1 = (0.17, 0.31)
    left, right = min(X(px0), X(px1)), max(X(px0), X(px1))
    cv2.rectangle(img, (left, Y(0.655)), (right, Y(0.715)), (250, 250, 250), -1)
    cv2.rectangle(img, (left, Y(0.655)), (right, Y(0.715)), (20, 20, 20), 2)
    font = 1.05 * layout.scale
    cv2.putText(img, plate, (left + 10, Y(0.703)), cv2.FONT_HERSHEY_SIMPLEX, font, (15, 15, 15), 3, cv2.LINE_AA)


def _draw_damage(img: np.ndarray, region: list[float], dmg: Damage, color: tuple[int, int, int], rng: np.random.Generator) -> list[float]:
    h, w = img.shape[:2]
    x0, y0, x1, y1 = region
    scale = min(1.0, max(0.25, dmg.area_ratio ** 0.5 * 1.3))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hw, hh = (x1 - x0) / 2 * scale, (y1 - y0) / 2 * scale
    bx0, by0, bx1, by1 = cx - hw, cy - hh, cx + hw, cy + hh
    P = lambda x, y: (int(x * w), int(y * h))  # noqa: E731
    if dmg.damage_type == "DENT":
        overlay = img.copy()
        cv2.ellipse(overlay, P(cx, cy), (int(hw * w), int(hh * h)), 0, 0, 360, tuple(int(c * 0.55) for c in color), -1)
        img[:] = cv2.addWeighted(overlay, 0.75, img, 0.25, 0)
        cv2.ellipse(img, P(cx - hw * 0.3, cy - hh * 0.3), (int(hw * w * 0.5), int(hh * h * 0.4)), 0, 200, 340, (230, 230, 230), 2)
    elif dmg.damage_type == "SCRATCH":
        for _ in range(8):
            a = (bx0 + rng.random() * (bx1 - bx0), by0 + rng.random() * (by1 - by0))
            b = (min(bx1, a[0] + 0.05 + rng.random() * 0.08), min(by1, a[1] + rng.random() * 0.02))
            cv2.line(img, P(*a), P(*b), (225, 225, 225), 2, cv2.LINE_AA)
    elif dmg.damage_type in ("CRACK", "TEAR"):
        pts = [P(bx0 + (bx1 - bx0) * t, cy + (rng.random() - 0.5) * (by1 - by0)) for t in np.linspace(0, 1, 9)]
        cv2.polylines(img, [np.array(pts)], False, (20, 20, 20), 4 if dmg.damage_type == "TEAR" else 2, cv2.LINE_AA)
    elif dmg.damage_type in ("SHATTERED_GLASS", "BROKEN_LAMP"):
        cpt = P(cx, cy)
        for ang in np.linspace(0, 2 * np.pi, 14, endpoint=False):
            r = max(hw * w, hh * h) * (0.6 + rng.random() * 0.5)
            cv2.line(img, cpt, (int(cpt[0] + r * np.cos(ang)), int(cpt[1] + r * np.sin(ang))), (235, 235, 235) if dmg.damage_type == "SHATTERED_GLASS" else (30, 30, 30), 2, cv2.LINE_AA)
        cv2.circle(img, cpt, int(min(hw * w, hh * h) * 0.35), (30, 30, 30), -1)
    return [round(bx0, 4), round(by0, 4), round(bx1, 4), round(by1, 4)]


def vehicle_photo(view: str, car: Car, damages: list[Damage], taken: datetime | None, gps: tuple[float, float] | None = None,
                  seed: int = 0, blur: float = 0.0, dark: bool = False, size: tuple[int, int] = (1280, 960), software: str | None = "A546EXXU4BXA1",
                  embed_annotations: bool = True) -> bytes:
    """Corner (FRONT_LEFT/FRONT_RIGHT/REAR_LEFT/REAR_RIGHT) or CLOSE_UP photo."""
    rng = np.random.default_rng(seed)
    w, h = size
    color = COLORS_BGR[car.color_key]
    ann: dict[str, Any] = {"vehicle_detected": True, "viewpoint": view, "viewpoint_confidence": 0.92, "damages": []}
    if view == "CLOSE_UP":
        img = np.zeros((h, w, 3), np.uint8)
        img[:] = color
        img = np.clip(img.astype(np.float32) + rng.normal(0, 5, img.shape), 0, 255).astype(np.uint8)
        cv2.line(img, (0, int(h * 0.15)), (w, int(h * 0.18)), tuple(int(c * 0.75) for c in color), 3)
        for d in damages:
            bbox = _draw_damage(img, [0.2, 0.25, 0.8, 0.8], d, color, rng)
            ann["damages"].append({"part": d.part, "damage_type": d.damage_type, "area_ratio": d.area_ratio, "confidence": d.confidence,
                                   "bbox": bbox, "polygon": [[bbox[0], bbox[1]], [bbox[2], bbox[1]], [bbox[2], bbox[3]], [bbox[0], bbox[3]]]})
        ann["vehicle_bbox"] = [0, 0, 1, 1]
        ann["visible_parts"] = [d.part for d in damages]
    else:
        import zlib

        layout = Layout.make(zlib.crc32(f"{car.plate}|{view}|{seed}".encode()))
        img = _bg(h, w, rng, layout)
        _draw_car(img, view, color, car.plate, layout)
        parts = {k: layout.box(v) for k, v in view_parts(view).items()}
        for d in damages:
            region = parts.get(d.part)
            if region is None:
                continue  # not visible from this corner
            bbox = _draw_damage(img, region, d, color, rng)
            ann["damages"].append({"part": d.part, "damage_type": d.damage_type, "area_ratio": d.area_ratio, "confidence": d.confidence,
                                   "bbox": bbox, "polygon": [[bbox[0], bbox[1]], [bbox[2], bbox[1]], [bbox[2], bbox[3]], [bbox[0], bbox[3]]]})
        vb = layout.box([0.1, 0.3, 0.92, 0.84])
        ann["vehicle_bbox"] = [round(max(0.0, v), 4) for v in (vb if not view.endswith("RIGHT") else [1 - vb[2], vb[1], 1 - vb[0], vb[3]])]
        ann["visible_parts"] = sorted(parts)
    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    if blur:
        pil = pil.filter(ImageFilter.GaussianBlur(blur))
    if dark:
        pil = Image.fromarray((np.asarray(pil).astype(np.float32) * 0.14).astype(np.uint8))
    return _jpeg(pil, exif=_exif(taken, gps, software=software), comment=ann if embed_annotations else None)


def plate_photo(car: Car, taken: datetime | None, seed: int = 0) -> bytes:
    rng = np.random.default_rng(seed)
    img = np.full((720, 1080, 3), COLORS_BGR[car.color_key], np.uint8)
    img = np.clip(img.astype(np.float32) + rng.normal(0, 5, img.shape), 0, 255).astype(np.uint8)
    cv2.rectangle(img, (190, 250), (890, 470), (250, 250, 250), -1)
    cv2.rectangle(img, (190, 250), (890, 470), (15, 15, 15), 5)
    cv2.putText(img, car.plate, (230, 395), cv2.FONT_HERSHEY_SIMPLEX, 3.0, (15, 15, 15), 9, cv2.LINE_AA)
    cv2.putText(img, "09.29", (480, 450), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (15, 15, 15), 2, cv2.LINE_AA)
    ann = {"vehicle_detected": True, "viewpoint": "CLOSE_UP", "viewpoint_confidence": 0.95, "damages": [], "vehicle_bbox": [0, 0, 1, 1], "visible_parts": []}
    return _jpeg(Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)), exif=_exif(taken), comment=ann)


def odometer_photo(km: int, taken: datetime | None, seed: int = 0) -> bytes:
    rng = np.random.default_rng(seed)
    img = np.clip(np.full((720, 1080, 3), 28, np.float32) + rng.normal(0, 6, (720, 1080, 3)), 0, 255).astype(np.uint8)
    cv2.circle(img, (540, 360), 300, (60, 60, 60), 6)
    cv2.putText(img, f"ODO {km:06d} km", (285, 520), cv2.FONT_HERSHEY_SIMPLEX, 1.8, (90, 230, 240), 4, cv2.LINE_AA)
    cv2.putText(img, "km/h", (480, 300), cv2.FONT_HERSHEY_SIMPLEX, 1.2, (220, 220, 220), 2, cv2.LINE_AA)
    ann = {"vehicle_detected": True, "viewpoint": "INTERIOR", "viewpoint_confidence": 0.9, "damages": [], "vehicle_bbox": [0, 0, 1, 1], "visible_parts": []}
    return _jpeg(Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)), exif=_exif(taken), comment=ann)


def chassis_photo(chassis: str, taken: datetime | None, seed: int = 0) -> bytes:
    rng = np.random.default_rng(seed)
    img = np.clip(np.full((720, 1280, 3), 150, np.float32) + rng.normal(0, 10, (720, 1280, 3)), 0, 255).astype(np.uint8)
    cv2.putText(img, chassis, (70, 400), cv2.FONT_HERSHEY_SIMPLEX, 2.2, (40, 40, 40), 6, cv2.LINE_AA)
    ann = {"vehicle_detected": True, "viewpoint": "CLOSE_UP", "viewpoint_confidence": 0.9, "damages": [], "vehicle_bbox": [0, 0, 1, 1], "visible_parts": []}
    return _jpeg(Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)), exif=_exif(taken), comment=ann)


def reencode(data: bytes, taken: datetime | None, crop: float = 0.03, gps: tuple[float, float] | None = None) -> bytes:
    """Same photo re-saved with a slight crop and new metadata (how reused photos usually arrive)."""
    img = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = img.size
    img = img.crop((int(w * crop), int(h * crop), int(w * (1 - crop)), int(h * (1 - crop)))).resize((w, h))
    comment = Image.open(io.BytesIO(data)).info.get("comment")
    ann = json.loads(comment)[DEMO_KEY] if comment else None
    return _jpeg(img, exif=_exif(taken, gps), comment=ann, quality=85)


@dataclass
class Bundle:
    """Files for one claim: (filename, bytes, declared_type, declared_slot)."""

    files: list[tuple[str, bytes, str | None, str | None]] = field(default_factory=list)

    def add(self, name: str, data: bytes, declared_type: str | None = None, slot: str | None = None) -> None:
        self.files.append((name, data, declared_type, slot))

