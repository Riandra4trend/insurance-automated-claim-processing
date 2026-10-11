"""Content hashes for duplicate and reused-photo detection (CL-FR-13, CL-FR-41)."""
from __future__ import annotations

import hashlib

import imagehash
import numpy as np
from PIL import Image


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def image_hashes(img: Image.Image) -> tuple[str, str, bool]:
    """(pHash hex, dHash hex, low_entropy). Low-entropy images (blank pages) collide trivially and are
    excluded from near-duplicate matching."""
    gray = np.asarray(img.convert("L").resize((64, 64)))
    low_entropy = float(gray.std()) < 8.0
    return str(imagehash.phash(img)), str(imagehash.dhash(img)), low_entropy


def hex_to_u64(hex_hash: str) -> np.uint64:
    return np.uint64(int(hex_hash, 16))


def hamming(a: str | None, b: str | None) -> int | None:
    if not a or not b:
        return None
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def hamming_many(query: str, candidates: np.ndarray) -> np.ndarray:
    """Vectorised Hamming distance between one 64-bit hash and an array of uint64 hashes."""
    x = np.bitwise_xor(candidates.astype(np.uint64), hex_to_u64(query))
    if hasattr(np, "bitwise_count"):
        return np.bitwise_count(x).astype(np.int32)
    return np.array([bin(int(v)).count("1") for v in x], dtype=np.int32)  # numpy < 2.0
