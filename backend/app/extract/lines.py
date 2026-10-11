"""OCR lines of a (multi-page) document and tolerant label -> value lookup."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from rapidfuzz import fuzz

from app.ocr.types import union_bbox


@dataclass
class Line:
    uid: str  # "p{page_ordinal}:L{n}" - stable id used in LLM prompts
    page_id: str
    page_ord: int
    text: str
    conf: float
    bbox: list[float]

    @property
    def upper(self) -> str:
        return re.sub(r"\s+", " ", self.text.upper()).strip()

    @property
    def cy(self) -> float:
        return (self.bbox[1] + self.bbox[3]) / 2

    @property
    def height(self) -> float:
        return max(1e-6, self.bbox[3] - self.bbox[1])


@dataclass
class Candidate:
    value: Any
    conf: float
    lines: list[Line] = field(default_factory=list)
    method: str = "label"

    @property
    def page_id(self) -> str | None:
        return self.lines[0].page_id if self.lines else None

    @property
    def bbox(self) -> list[float] | None:
        if not self.lines:
            return None
        pid = self.lines[0].page_id
        return union_bbox([l.bbox for l in self.lines if l.page_id == pid])

    @property
    def raw_text(self) -> str:
        return " ".join(l.text for l in self.lines)


class DocText:
    def __init__(self, pages: list[tuple[str, list[dict[str, Any]]]]):
        """pages: [(page_id, ocr_lines as dicts)] in document order."""
        self.lines: list[Line] = []
        for ordinal, (page_id, raw_lines) in enumerate(pages):
            for raw in raw_lines or []:
                text = str(raw.get("text") or "").strip()
                if text:
                    self.lines.append(Line(f"p{ordinal}:{raw['id']}", page_id, ordinal, text, float(raw.get("conf", 1.0)), list(raw["bbox"])))
        self.by_uid = {l.uid: l for l in self.lines}

    @property
    def text(self) -> str:
        return "\n".join(l.text for l in self.lines)

    @property
    def upper(self) -> str:
        return "\n".join(l.upper for l in self.lines)

    # ------------------------------------------------------------------ geometry helpers
    def right_of(self, line: Line) -> Line | None:
        best, best_dx = None, 9.9
        for other in self.lines:
            if other is line or other.page_id != line.page_id:
                continue
            overlap = min(line.bbox[3], other.bbox[3]) - max(line.bbox[1], other.bbox[1])
            if overlap < 0.5 * min(line.height, other.height):
                continue
            dx = other.bbox[0] - line.bbox[2]
            if -0.02 <= dx < best_dx:
                best, best_dx = other, dx
        return best

    def below(self, line: Line, max_gap: float = 2.5) -> Line | None:
        best, best_dy = None, 9.9
        for other in self.lines:
            if other is line or other.page_id != line.page_id:
                continue
            dy = other.bbox[1] - line.bbox[3]
            x_overlap = min(line.bbox[2], other.bbox[2]) - max(line.bbox[0], other.bbox[0])
            if 0 <= dy < best_dy and dy <= max_gap * line.height and (x_overlap > 0 or abs(other.bbox[0] - line.bbox[0]) < 0.05):
                best, best_dy = other, dy
        return best

    def following(self, line: Line) -> list[Line]:
        idx = self.lines.index(line)
        return [l for l in self.lines[idx + 1 :] if l.page_id == line.page_id]


_SQUASH = re.compile(r"[^A-Z0-9]")


def _squash(s: str) -> str:
    return _SQUASH.sub("", s.upper())


def label_end(text: str, label: str, threshold: int = 88) -> int | None:
    """If `text` starts with `label` (ignoring spaces/punctuation, tolerating OCR noise) return the index in
    `text` where the value starts; otherwise None."""
    target = _squash(label)
    if not target:
        return None
    built, idx = "", 0
    upper = text.upper()
    while idx < len(upper) and len(built) < len(target):
        ch = upper[idx]
        if ch.isalnum():
            built += ch
        idx += 1
    if len(built) < len(target):
        return None
    if built != target and (len(target) < 4 or fuzz.ratio(built, target) < threshold):
        return None
    # do not accept when the label continues as a longer word ("NAMA" must not match "NAMAKU")
    if idx < len(upper) and upper[idx].isalpha() and upper[idx - 1].isalpha():
        return None
    return idx


_LEADING_SEP = re.compile(r"^[\s:=;\-–—.%)]+")  # "%" / ")" end labels such as "PPN 11%" or "(Rp)"


def strip_value(value: str) -> str:
    return _LEADING_SEP.sub("", value).strip()


def cut_at_labels(value: str, other_labels: list[str]) -> str:
    """'PEREMPUAN GOL. DARAH : O' -> 'PEREMPUAN' when 'GOL. DARAH' is another known label."""
    upper = value.upper()
    cut = len(value)
    for label in other_labels:
        pattern = r"\s*".join(re.escape(part) for part in re.split(r"\s+", label.upper()) if part)
        m = re.search(r"(?<![A-Z])" + pattern + r"(?![A-Z])", upper)
        if m and 0 < m.start() < cut:
            cut = m.start()
    return value[:cut].strip(" :;,")


def find_labeled(
    doc: DocText,
    labels: list[str],
    *,
    all_labels: list[str] | None = None,
    allow_right: bool = True,
    allow_below: bool = False,
    exclude_prefixes: tuple[str, ...] = (),
    prefer_last: bool = False,
) -> Candidate | None:
    hits: list[Candidate] = []
    ordered_labels = sorted(labels, key=lambda l: len(_squash(l)), reverse=True)  # most specific label first
    for line in doc.lines:
        if exclude_prefixes and any(line.upper.startswith(p) for p in exclude_prefixes):
            continue
        for label in ordered_labels:
            end = label_end(line.text, label)
            if end is None:
                continue
            exact = _squash(line.text[:end]) == _squash(label)
            value = strip_value(line.text[end:])
            others = [l for l in (all_labels or []) if _squash(l) != _squash(label)]
            if value:
                value = cut_at_labels(value, others)
            used = [line]
            if not value and allow_right:
                right = doc.right_of(line)
                if right is not None and label_end(right.text, label) is None:
                    value = cut_at_labels(strip_value(right.text), others)
                    used = [line, right]
            if not value and allow_below:
                below = doc.below(line)
                if below is not None:
                    value = cut_at_labels(strip_value(below.text), others)
                    used = [line, below]
            if value:
                conf = min(l.conf for l in used) * (1.0 if exact else 0.85)
                hits.append(Candidate(value, conf, used, "label"))
            break
    if not hits:
        return None
    return hits[-1] if prefer_last else hits[0]


def find_pattern(doc: DocText, pattern: str, flags: int = re.IGNORECASE, group: int = 0) -> Candidate | None:
    rx = re.compile(pattern, flags)
    for line in doc.lines:
        m = rx.search(line.text)
        if m:
            return Candidate(m.group(group), line.conf * 0.9, [line], "pattern")
    return None
