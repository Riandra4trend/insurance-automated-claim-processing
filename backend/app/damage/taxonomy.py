"""Vehicle parts: group (for labour norms and severity rules), zone (for narrative / viewpoint logic), whether
the part is a painted panel, whether it is normally hidden (not expected to be visible in photos), labels and the
words workshops use for it on estimates and invoices."""
from __future__ import annotations

import re
from typing import Any

PARTS: dict[str, dict[str, Any]] = {
    "FRONT_BUMPER": {"group": "BUMPER", "zone": "FRONT", "panel": True, "label": ("Bumper depan", "Front bumper"),
                     "words": ["BUMPER DEPAN", "BEMPER DEPAN", "BUMPER DPN", "FRONT BUMPER", "BUMPER FR"]},
    "REAR_BUMPER": {"group": "BUMPER", "zone": "REAR", "panel": True, "label": ("Bumper belakang", "Rear bumper"),
                    "words": ["BUMPER BELAKANG", "BEMPER BELAKANG", "BUMPER BLK", "REAR BUMPER", "BUMPER RR"]},
    "HOOD": {"group": "PANEL", "zone": "FRONT", "panel": True, "label": ("Kap mesin", "Hood"), "words": ["KAP MESIN", "KAP DEPAN", "HOOD", "BONNET", "CAP MESIN"]},
    "TRUNK": {"group": "PANEL", "zone": "REAR", "panel": True, "label": ("Pintu bagasi", "Trunk / tailgate"),
              "words": ["PINTU BAGASI", "BAGASI", "TAILGATE", "TRUNK", "BACK DOOR", "PINTU BELAKANG BAGASI"]},
    "ROOF": {"group": "PANEL", "zone": "TOP", "panel": True, "label": ("Atap", "Roof"), "words": ["ATAP", "ROOF"]},
    "FRONT_LEFT_DOOR": {"group": "PANEL", "zone": "LEFT", "panel": True, "label": ("Pintu depan kiri", "Front-left door"),
                        "words": ["PINTU DEPAN KIRI", "PINTU DPN KIRI", "PINTU DEPAN KR", "FRONT LEFT DOOR", "DOOR FR LH"]},
    "FRONT_RIGHT_DOOR": {"group": "PANEL", "zone": "RIGHT", "panel": True, "label": ("Pintu depan kanan", "Front-right door"),
                         "words": ["PINTU DEPAN KANAN", "PINTU DPN KANAN", "PINTU DEPAN KN", "FRONT RIGHT DOOR", "DOOR FR RH"]},
    "REAR_LEFT_DOOR": {"group": "PANEL", "zone": "LEFT", "panel": True, "label": ("Pintu belakang kiri", "Rear-left door"),
                       "words": ["PINTU BELAKANG KIRI", "PINTU BLK KIRI", "REAR LEFT DOOR", "DOOR RR LH"]},
    "REAR_RIGHT_DOOR": {"group": "PANEL", "zone": "RIGHT", "panel": True, "label": ("Pintu belakang kanan", "Rear-right door"),
                        "words": ["PINTU BELAKANG KANAN", "PINTU BLK KANAN", "REAR RIGHT DOOR", "DOOR RR RH"]},
    "FRONT_LEFT_FENDER": {"group": "PANEL", "zone": "LEFT", "panel": True, "label": ("Fender depan kiri", "Front-left fender"),
                          "words": ["FENDER DEPAN KIRI", "SPAKBOR DEPAN KIRI", "FENDER KIRI", "FRONT LEFT FENDER", "FENDER FR LH"]},
    "FRONT_RIGHT_FENDER": {"group": "PANEL", "zone": "RIGHT", "panel": True, "label": ("Fender depan kanan", "Front-right fender"),
                           "words": ["FENDER DEPAN KANAN", "SPAKBOR DEPAN KANAN", "FENDER KANAN", "FRONT RIGHT FENDER", "FENDER FR RH"]},
    "REAR_LEFT_QUARTER": {"group": "PANEL", "zone": "LEFT", "panel": True, "label": ("Quarter belakang kiri", "Rear-left quarter"),
                          "words": ["QUARTER BELAKANG KIRI", "QUARTER PANEL KIRI", "SPAKBOR BELAKANG KIRI", "REAR LEFT QUARTER", "QUARTER LH"]},
    "REAR_RIGHT_QUARTER": {"group": "PANEL", "zone": "RIGHT", "panel": True, "label": ("Quarter belakang kanan", "Rear-right quarter"),
                           "words": ["QUARTER BELAKANG KANAN", "QUARTER PANEL KANAN", "SPAKBOR BELAKANG KANAN", "REAR RIGHT QUARTER", "QUARTER RH"]},
    "LEFT_HEADLAMP": {"group": "LAMP", "zone": "FRONT", "panel": False, "label": ("Lampu depan kiri", "Left headlamp"),
                      "words": ["LAMPU DEPAN KIRI", "HEADLAMP KIRI", "HEAD LAMP KIRI", "HEADLAMP LH", "HEADLIGHT LEFT", "LAMPU UTAMA KIRI"]},
    "RIGHT_HEADLAMP": {"group": "LAMP", "zone": "FRONT", "panel": False, "label": ("Lampu depan kanan", "Right headlamp"),
                       "words": ["LAMPU DEPAN KANAN", "HEADLAMP KANAN", "HEAD LAMP KANAN", "HEADLAMP RH", "HEADLIGHT RIGHT", "LAMPU UTAMA KANAN"]},
    "LEFT_TAIL_LAMP": {"group": "LAMP", "zone": "REAR", "panel": False, "label": ("Lampu belakang kiri", "Left tail lamp"),
                       "words": ["LAMPU BELAKANG KIRI", "STOP LAMP KIRI", "STOPLAMP KIRI", "TAIL LAMP KIRI", "TAILLAMP LH", "LAMPU STOP KIRI"]},
    "RIGHT_TAIL_LAMP": {"group": "LAMP", "zone": "REAR", "panel": False, "label": ("Lampu belakang kanan", "Right tail lamp"),
                        "words": ["LAMPU BELAKANG KANAN", "STOP LAMP KANAN", "STOPLAMP KANAN", "TAIL LAMP KANAN", "TAILLAMP RH", "LAMPU STOP KANAN"]},
    "WINDSHIELD": {"group": "GLASS", "zone": "FRONT", "panel": False, "label": ("Kaca depan", "Windshield"), "words": ["KACA DEPAN", "WINDSHIELD", "WINDSCREEN"]},
    "REAR_WINDSHIELD": {"group": "GLASS", "zone": "REAR", "panel": False, "label": ("Kaca belakang", "Rear windshield"), "words": ["KACA BELAKANG", "REAR WINDSHIELD", "REAR GLASS"]},
    "LEFT_MIRROR": {"group": "MIRROR", "zone": "LEFT", "panel": False, "label": ("Spion kiri", "Left mirror"), "words": ["SPION KIRI", "MIRROR KIRI", "SIDE MIRROR LH", "KACA SPION KIRI"]},
    "RIGHT_MIRROR": {"group": "MIRROR", "zone": "RIGHT", "panel": False, "label": ("Spion kanan", "Right mirror"), "words": ["SPION KANAN", "MIRROR KANAN", "SIDE MIRROR RH", "KACA SPION KANAN"]},
    "GRILLE": {"group": "BUMPER", "zone": "FRONT", "panel": False, "label": ("Gril", "Grille"), "words": ["GRILL", "GRILLE", "GRIL DEPAN", "RADIATOR GRILL"]},
    "WHEEL": {"group": "WHEEL", "zone": "ANY", "panel": False, "label": ("Velg/roda", "Wheel"), "words": ["VELG", "RODA", "WHEEL", "RIM", "BAN"]},
    "RADIATOR": {"group": "MECHANICAL", "zone": "FRONT", "panel": False, "hidden": True, "label": ("Radiator", "Radiator"), "words": ["RADIATOR", "KONDENSOR", "CONDENSER"]},
    "FRONT_REINFORCEMENT": {"group": "MECHANICAL", "zone": "FRONT", "panel": False, "hidden": True, "label": ("Penguat bumper depan", "Front reinforcement"),
                            "words": ["REINFORCEMENT DEPAN", "TULANG BUMPER DEPAN", "BRACKET BUMPER DEPAN", "BRAKET BUMPER DEPAN"]},
    "REAR_REINFORCEMENT": {"group": "MECHANICAL", "zone": "REAR", "panel": False, "hidden": True, "label": ("Penguat bumper belakang", "Rear reinforcement"),
                           "words": ["REINFORCEMENT BELAKANG", "TULANG BUMPER BELAKANG", "BRACKET BUMPER BELAKANG", "BRAKET BUMPER BELAKANG"]},
}

DAMAGE_TYPE_LABELS = {
    "DENT": ("Penyok", "Dent"), "SCRATCH": ("Baret", "Scratch"), "CRACK": ("Retak", "Crack"),
    "SHATTERED_GLASS": ("Kaca pecah", "Shattered glass"), "BROKEN_LAMP": ("Lampu pecah", "Broken lamp"), "TEAR": ("Sobek", "Tear"),
}

# Which zones a photo viewpoint shows (used to decide whether a billed part could have been seen).
VIEWPOINT_ZONES: dict[str, set[str]] = {
    "FRONT": {"FRONT"}, "REAR": {"REAR"}, "LEFT": {"LEFT"}, "RIGHT": {"RIGHT"},
    "FRONT_LEFT": {"FRONT", "LEFT"}, "FRONT_RIGHT": {"FRONT", "RIGHT"},
    "REAR_LEFT": {"REAR", "LEFT"}, "REAR_RIGHT": {"REAR", "RIGHT"},
}

_GENERIC_SIDE = re.compile(r"\b(KIRI|KANAN|LH|RH|LEFT|RIGHT)\b")


def part_label(part: str, locale: str = "en") -> str:
    info = PARTS.get(part)
    if not info:
        return part
    return info["label"][0 if locale == "id" else 1]


def part_from_text(description: str) -> str | None:
    """Map an estimate/invoice line description to a part code (longest keyword wins)."""
    up = " " + re.sub(r"[^A-Z0-9 ]", " ", (description or "").upper()) + " "
    up = re.sub(r"\s+", " ", up)
    best: tuple[str, int] | None = None
    for code, info in PARTS.items():
        for word in info["words"]:
            if f" {word} " in up or up.strip().startswith(word):
                if best is None or len(word) > best[1]:
                    best = (code, len(word))
    return best[0] if best else None


def part_zone(part: str) -> str | None:
    return PARTS.get(part, {}).get("zone")


def is_hidden(part: str) -> bool:
    return bool(PARTS.get(part, {}).get("hidden"))
