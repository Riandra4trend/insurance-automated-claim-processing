from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class OcrLine:
    id: str
    text: str
    conf: float
    bbox: list[float]  # normalised [x0, y0, x1, y1] in 0..1 of the rendered page image

    def to_dict(self) -> dict[str, Any]:
        return {"id": self.id, "text": self.text, "conf": round(float(self.conf), 4), "bbox": [round(float(v), 5) for v in self.bbox]}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> "OcrLine":
        return cls(id=d["id"], text=d["text"], conf=float(d.get("conf", 1.0)), bbox=list(d["bbox"]))

    @property
    def cy(self) -> float:
        return (self.bbox[1] + self.bbox[3]) / 2

    @property
    def height(self) -> float:
        return max(1e-6, self.bbox[3] - self.bbox[1])


@dataclass
class OcrResult:
    engine: str
    lines: list[OcrLine] = field(default_factory=list)
    markdown: str | None = None

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)

    @property
    def mean_conf(self) -> float | None:
        if not self.lines:
            return None
        total = sum(len(l.text) for l in self.lines) or 1
        return sum(l.conf * len(l.text) for l in self.lines) / total


def sort_reading_order(lines: list[OcrLine]) -> list[OcrLine]:
    """Group boxes into rows by vertical overlap, then left-to-right; renumber ids L0..Ln."""
    if not lines:
        return []
    remaining = sorted(lines, key=lambda l: l.cy)
    rows: list[list[OcrLine]] = []
    for line in remaining:
        placed = False
        for row in rows[-3:]:
            ref = row[0]
            if abs(line.cy - ref.cy) < 0.5 * min(line.height, ref.height):
                row.append(line)
                placed = True
                break
        if not placed:
            rows.append([line])
    ordered: list[OcrLine] = []
    for row in rows:
        ordered.extend(sorted(row, key=lambda l: l.bbox[0]))
    for i, line in enumerate(ordered):
        line.id = f"L{i}"
    return ordered


def union_bbox(boxes: list[list[float]]) -> list[float] | None:
    boxes = [b for b in boxes if b]
    if not boxes:
        return None
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]
