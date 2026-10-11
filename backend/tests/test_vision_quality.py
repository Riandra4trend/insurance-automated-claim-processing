import io
from datetime import datetime

import numpy as np
from PIL import Image

from app.demo import synthetic as S
from app.demo.scenarios import _cars, _people
from app.vision.hashing import hamming, image_hashes
from app.vision.imageio import UnsupportedFile, open_image, sniff_kind
from app.vision.metadata import extract_metadata
from app.vision.quality import assess_quality


def _codes(report):
    return {(i.code, i.severity) for i in report.issues}


def test_sharp_car_photo_passes():
    img = open_image(S.vehicle_photo("FRONT_LEFT", _cars()["avanza"], [], datetime.now(), seed=3))
    assert not assess_quality(img, "photo").needs_retake


def test_blur_dark_and_low_resolution_are_retakes():
    car = _cars()["avanza"]
    blurry = open_image(S.vehicle_photo("CLOSE_UP", car, [S.Damage("REAR_BUMPER", "DENT", 0.12)], datetime.now(), seed=4, blur=7.5))
    assert ("QUALITY_BLURRY", "fail") in _codes(assess_quality(blurry, "photo"))
    dark = open_image(S.vehicle_photo("FRONT_LEFT", car, [], datetime.now(), seed=5, dark=True))
    assert ("QUALITY_TOO_DARK", "fail") in _codes(assess_quality(dark, "photo"))
    tiny = Image.new("RGB", (400, 300), (120, 120, 120))
    assert ("QUALITY_LOW_RESOLUTION", "fail") in _codes(assess_quality(tiny, "photo"))


def test_red_panel_and_white_card_are_not_false_positives():
    red = open_image(S.vehicle_photo("CLOSE_UP", _cars()["xenia"], [S.Damage("FRONT_BUMPER", "DENT", 0.3)], datetime.now(), seed=6))
    assert not assess_quality(red, "photo").needs_retake  # dark in luminance, well exposed in HSV value
    card = open_image(S.ktp(_people()["siti"], seed=7))
    assert not assess_quality(card, "document").needs_retake  # white card on a table is not glare


def test_glare_on_document_detected():
    arr = np.full((1200, 1600, 3), 205, np.uint8)  # bright paper, not clipped
    rng = np.random.default_rng(0)
    for y in range(80, 1100, 40):
        arr[y:y + 6, 100:1500] = 40  # text lines
    arr = np.clip(arr.astype(int) + rng.normal(0, 3, arr.shape), 0, 255).astype(np.uint8)
    arr[400:700, 600:1000] = 255  # specular highlight
    report = assess_quality(Image.fromarray(arr), "document")
    assert ("QUALITY_GLARE", "fail") in _codes(report)


def test_sniff_and_corrupt_files():
    assert sniff_kind(b"%PDF-1.7 ...") == "pdf"
    assert sniff_kind(b"\xff\xd8\xff\xe0") == "jpeg"
    assert sniff_kind(b"\x89PNG\r\n\x1a\n....") == "png"
    assert sniff_kind(b"\x00\x00\x00\x18ftypheic....") == "heic"
    assert sniff_kind(b"GIF89a") is None
    try:
        open_image(b"\xff\xd8\xff\xe0 not really a jpeg")
        raise AssertionError("expected UnsupportedFile")
    except UnsupportedFile as exc:
        assert exc.code == "CORRUPT_IMAGE"


def test_exif_metadata_and_editing_software():
    taken = datetime(2026, 9, 28, 17, 30)
    data = S.vehicle_photo("REAR_LEFT", _cars()["avanza"], [], taken, gps=(-6.2297, 106.8261), seed=8, software="Adobe Photoshop 25.0")
    meta = extract_metadata(data, Image.open(io.BytesIO(data)), "jpeg")
    assert meta["present"] and meta["datetime_original"].startswith("2026-09-28T17:30")
    assert abs(meta["gps"]["lat"] + 6.2297) < 0.001 and abs(meta["gps"]["lon"] - 106.8261) < 0.001
    assert meta["edited"] and "Photoshop" in meta["editing_tool"]
    phone = S.vehicle_photo("REAR_LEFT", _cars()["avanza"], [], taken, seed=8)
    assert not extract_metadata(phone, Image.open(io.BytesIO(phone)), "jpeg")["edited"]  # camera firmware is not editing
    stripped = S.vehicle_photo("REAR_LEFT", _cars()["avanza"], [], None, seed=8)
    assert extract_metadata(stripped, Image.open(io.BytesIO(stripped)), "jpeg")["present"] is False


def test_reused_photo_hashes_survive_reencoding_but_different_photos_differ():
    car = _cars()["xenia"]
    original = S.vehicle_photo("FRONT_LEFT", car, [], datetime.now(), seed=777)
    reused = S.reencode(original, datetime.now())
    other = S.vehicle_photo("FRONT_LEFT", _cars()["avanza"], [], datetime.now(), seed=1)
    ho, hr, hx = (image_hashes(open_image(b)) for b in (original, reused, other))
    assert hamming(ho[0], hr[0]) <= 8 and hamming(ho[1], hr[1]) <= 12
    assert hamming(ho[0], hx[0]) > 8 or hamming(ho[1], hx[1]) > 12
    blank = image_hashes(Image.new("RGB", (800, 600), (255, 255, 255)))
    assert blank[2] is True  # low entropy pages are excluded from near-duplicate matching
