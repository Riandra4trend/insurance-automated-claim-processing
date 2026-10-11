"""File sniffing, decoding (JPEG/PNG/HEIC), orientation, PDF rendering."""
from __future__ import annotations

import io
import logging
from dataclasses import dataclass

import numpy as np
import pymupdf
from PIL import Image, ImageOps

log = logging.getLogger(__name__)

try:  # HEIC/HEIF support (iPhone photos)
    from pillow_heif import register_heif_opener

    register_heif_opener()
    HEIF_SUPPORTED = True
except Exception:  # noqa: BLE001
    HEIF_SUPPORTED = False

# Decompression-bomb guard: ~120 MP is far above any phone camera.
Image.MAX_IMAGE_PIXELS = 120_000_000

HEIF_BRANDS = {b"heic", b"heix", b"hevc", b"hevx", b"heim", b"heis", b"mif1", b"msf1"}
CONTENT_TYPES = {"pdf": "application/pdf", "jpeg": "image/jpeg", "png": "image/png", "heic": "image/heic"}


class UnsupportedFile(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def sniff_kind(data: bytes) -> str | None:
    """Identify the file by magic bytes — never trust the extension or the client content type."""
    if not data:
        return None
    if b"%PDF-" in data[:1024]:
        return "pdf"
    if data[:3] == b"\xff\xd8\xff":
        return "jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if len(data) >= 12 and data[4:8] == b"ftyp" and data[8:12] in HEIF_BRANDS:
        return "heic"
    return None


def open_image(data: bytes) -> Image.Image:
    """Decode to an upright RGB image (EXIF orientation applied)."""
    try:
        img = Image.open(io.BytesIO(data))
        img.seek(0)  # first frame of multi-image containers
        img.load()
    except Image.DecompressionBombError as exc:
        raise UnsupportedFile("IMAGE_TOO_LARGE", "Image resolution is too large") from exc
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedFile("CORRUPT_IMAGE", "The image could not be read") from exc
    try:
        img = ImageOps.exif_transpose(img)
    except Exception:  # noqa: BLE001 - broken orientation tags should not reject the photo
        pass
    if img.mode != "RGB":
        background = Image.new("RGB", img.size, (255, 255, 255))
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            img = img.convert("RGBA")
            background.paste(img, mask=img.split()[-1])
            img = background
        else:
            img = img.convert("RGB")
    return img


def downscale(img: Image.Image, max_side: int) -> Image.Image:
    w, h = img.size
    scale = max_side / max(w, h)
    if scale >= 1:
        return img
    return img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)


def to_bgr(img: Image.Image) -> np.ndarray:
    return np.asarray(img.convert("RGB"))[:, :, ::-1].copy()


def png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=False, compress_level=6)
    return buf.getvalue()


def jpeg_bytes(img: Image.Image, quality: int = 88) -> bytes:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


@dataclass
class PdfInfo:
    page_count: int
    encrypted: bool


def open_pdf(data: bytes) -> pymupdf.Document:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise UnsupportedFile("CORRUPT_PDF", "The PDF could not be opened") from exc
    if doc.needs_pass:
        doc.close()
        raise UnsupportedFile("PDF_PASSWORD", "The PDF is password protected; please upload an unlocked copy")
    if doc.page_count == 0:
        doc.close()
        raise UnsupportedFile("PDF_EMPTY", "The PDF has no pages")
    return doc


def pdf_info(data: bytes) -> PdfInfo:
    doc = open_pdf(data)
    try:
        return PdfInfo(page_count=doc.page_count, encrypted=doc.is_encrypted)
    finally:
        doc.close()


def render_pdf_page(page: pymupdf.Page, dpi: int, max_side: int) -> Image.Image:
    rect = page.rect
    longest_pt = max(rect.width, rect.height) or 1
    # cap DPI so the longest side stays within max_side pixels
    eff_dpi = min(dpi, int(max_side * 72 / longest_pt)) or dpi
    pix = page.get_pixmap(dpi=max(36, eff_dpi), alpha=False)
    mode = "RGB" if pix.n >= 3 else "L"
    img = Image.frombytes(mode, (pix.width, pix.height), pix.samples)
    return img.convert("RGB")
