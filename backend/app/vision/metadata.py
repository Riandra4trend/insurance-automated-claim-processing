"""Photo metadata (CL-FR-40): capture time, GPS, device, editing-software traces.

Uses ExifTool when installed (richest: XMP history, maker notes) and falls back to Pillow's EXIF reader.
Missing metadata is recorded but never flagged on its own — WhatsApp and many apps strip it.
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any

from PIL import Image

from app.config import get_settings
from app.normalize.dates import parse_exif_datetime

log = logging.getLogger(__name__)

EDITING_TOOLS = [
    "photoshop", "gimp", "lightroom", "snapseed", "picsart", "canva", "pixlr", "affinity photo", "paint.net",
    "photoscape", "meitu", "facetune", "vsco", "photodirector", "polarr", "fotor", "inshot", "remini",
    "adobe firefly", "photopea", "luminar", "capture one",
]
LEGIT_SOFTWARE = ["adobe scan", "camscanner", "microsoft lens", "office lens", "google photos"]
_XMP_TOOL = re.compile(rb"(?:CreatorTool|softwareAgent)(?:>|=\")([^<\"]{2,120})")


def _dms_to_deg(dms: Any, ref: Any) -> float | None:
    try:
        d, m, s = (float(x) for x in dms)
        deg = d + m / 60.0 + s / 3600.0
        if str(ref).strip().upper() in ("S", "W"):
            deg = -deg
        return round(deg, 6)
    except Exception:  # noqa: BLE001
        return None


def _editing_tool(*values: str | None) -> str | None:
    for value in values:
        if not value:
            continue
        low = value.lower()
        if any(ok in low for ok in LEGIT_SOFTWARE):
            continue
        for tool in EDITING_TOOLS:
            if tool in low:
                return value.strip()
    return None


def _from_pillow(img: Image.Image, data: bytes) -> dict[str, Any]:
    out: dict[str, Any] = {"source": "pillow"}
    try:
        exif = img.getexif()
    except Exception:  # noqa: BLE001
        exif = None
    xmp_tools = [m.decode("utf-8", "ignore") for m in _XMP_TOOL.findall(data[:512_000])]
    if not exif and not xmp_tools:
        out["present"] = False
        return out
    out["present"] = bool(exif) or bool(xmp_tools)
    if exif:
        out["make"] = (exif.get(0x010F) or None) and str(exif.get(0x010F)).strip("\x00 ")
        out["model"] = (exif.get(0x0110) or None) and str(exif.get(0x0110)).strip("\x00 ")
        out["software"] = (exif.get(0x0131) or None) and str(exif.get(0x0131)).strip("\x00 ")
        modify = exif.get(0x0132)
        try:
            ifd = exif.get_ifd(0x8769)
        except Exception:  # noqa: BLE001
            ifd = {}
        dto = ifd.get(0x9003) or ifd.get(0x9004)
        out["offset"] = (ifd.get(0x9011) or None) and str(ifd.get(0x9011)).strip("\x00 ")
        dt = parse_exif_datetime(dto)
        out["datetime_original"] = dt.isoformat() if dt else None
        md = parse_exif_datetime(modify)
        out["modify_date"] = md.isoformat() if md else None
        try:
            gps = exif.get_ifd(0x8825)
        except Exception:  # noqa: BLE001
            gps = {}
        lat = _dms_to_deg(gps.get(2), gps.get(1)) if gps else None
        lon = _dms_to_deg(gps.get(4), gps.get(3)) if gps else None
        out["gps"] = {"lat": lat, "lon": lon} if lat is not None and lon is not None else None
    out["xmp_tools"] = xmp_tools
    return out


def _from_exiftool(data: bytes, suffix: str) -> dict[str, Any] | None:
    exe = shutil.which(get_settings().exiftool_path)
    if not exe:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / f"upload{suffix}"
        path.write_bytes(data)
        try:
            proc = subprocess.run([exe, "-j", "-n", "-G1", str(path)], capture_output=True, timeout=20, check=False)
            meta = json.loads(proc.stdout.decode("utf-8", "ignore") or "[]")[0]
        except Exception as exc:  # noqa: BLE001
            log.warning("exiftool failed: %s", exc)
            return None
    get = lambda *keys: next((meta[k] for k in keys if meta.get(k) not in (None, "")), None)  # noqa: E731
    dto = parse_exif_datetime(get("ExifIFD:DateTimeOriginal", "ExifIFD:CreateDate", "QuickTime:CreateDate"))
    md = parse_exif_datetime(get("IFD0:ModifyDate"))
    lat, lon = get("Composite:GPSLatitude", "GPS:GPSLatitude"), get("Composite:GPSLongitude", "GPS:GPSLongitude")
    xmp_tools = [str(v) for k, v in meta.items() if k.endswith(("CreatorTool", "HistorySoftwareAgent"))]
    present = any(k.startswith(("ExifIFD:", "IFD0:", "GPS:", "XMP")) for k in meta)
    return {
        "source": "exiftool",
        "present": present,
        "make": get("IFD0:Make"),
        "model": get("IFD0:Model"),
        "software": get("IFD0:Software"),
        "offset": get("ExifIFD:OffsetTimeOriginal"),
        "datetime_original": dto.isoformat() if dto else None,
        "modify_date": md.isoformat() if md else None,
        "gps": {"lat": float(lat), "lon": float(lon)} if lat is not None and lon is not None else None,
        "xmp_tools": xmp_tools,
    }


def extract_metadata(data: bytes, img: Image.Image, kind: str) -> dict[str, Any]:
    suffix = {"jpeg": ".jpg", "png": ".png", "heic": ".heic"}.get(kind, ".bin")
    meta = _from_exiftool(data, suffix) or _from_pillow(img, data)
    meta.setdefault("present", False)
    tool = _editing_tool(meta.get("software"), *(meta.get("xmp_tools") or []))
    meta["editing_tool"] = tool
    meta["edited"] = bool(tool)
    # A modify date far after capture without editing software can be a re-save; keep as information only.
    try:
        if meta.get("datetime_original") and meta.get("modify_date"):
            gap = datetime.fromisoformat(meta["modify_date"]) - datetime.fromisoformat(meta["datetime_original"])
            meta["modified_after_capture_hours"] = round(gap.total_seconds() / 3600, 1)
    except ValueError:
        pass
    return meta


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    from math import asin, cos, radians, sin, sqrt

    dlat, dlon = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 2 * 6371.0 * asin(sqrt(a))
