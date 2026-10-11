"""Image embeddings for similarity search (reused photos, same-vehicle checks) and zero-shot classification.

* SigLIP 2 (transformers) when installed — the PRD's choice, self-hosted, no personal data leaves.
* Classic fallback: 384-d HSV colour histogram + 384-d spatial luminance layout (768-d, L2-normalised). Weak
  semantically but robust for near-identical re-uploads; pHash remains the primary reuse signal.
Vectors from different models are never compared (Page.embedding_model is stored alongside).
"""
from __future__ import annotations

import logging
import threading
from typing import Protocol

import cv2
import numpy as np
from PIL import Image

from app.config import get_settings

log = logging.getLogger(__name__)


class Embedder(Protocol):
    name: str

    def embed(self, img: Image.Image) -> list[float]: ...


class ClassicEmbedder:
    name = "classic-hsv-layout-768"

    def __init__(self, dim: int = 768):
        if dim != 768:
            raise ValueError("classic embedder produces 768-d vectors; set EMBEDDING_DIM=768")

    def embed(self, img: Image.Image) -> list[float]:
        rgb = np.asarray(img.convert("RGB").resize((128, 128)))
        hsv = cv2.cvtColor(rgb, cv2.COLOR_RGB2HSV)
        hist = cv2.calcHist([hsv], [0, 1, 2], None, [8, 6, 8], [0, 180, 0, 256, 0, 256]).flatten()
        hist = np.sqrt(hist / max(hist.sum(), 1))
        hist /= np.linalg.norm(hist) + 1e-9
        gray = np.asarray(img.convert("L").resize((24, 16)), dtype=np.float32).flatten()
        gray = gray - gray.mean()
        gray /= np.linalg.norm(gray) + 1e-9
        vec = np.concatenate([hist, gray]) / np.sqrt(2)
        return vec.astype(np.float32).tolist()


class SiglipModel:
    """Lazy SigLIP 2 wrapper shared by the embedder, the page classifier and the viewpoint classifier."""

    def __init__(self, model_id: str):
        import torch
        from transformers import AutoModel, AutoProcessor

        self.torch = torch
        self.device = "cuda" if torch.cuda.is_available() else "cpu"
        self.model = AutoModel.from_pretrained(model_id).to(self.device).eval()
        self.processor = AutoProcessor.from_pretrained(model_id)
        self.model_id = model_id
        self._lock = threading.Lock()
        self._text_cache: dict[tuple[str, ...], np.ndarray] = {}

    def image_features(self, img: Image.Image) -> np.ndarray:
        with self._lock, self.torch.no_grad():
            inputs = self.processor(images=img.convert("RGB"), return_tensors="pt").to(self.device)
            feats = self.model.get_image_features(**inputs)
            feats = feats / feats.norm(dim=-1, keepdim=True)
            return feats[0].float().cpu().numpy()

    def text_features(self, prompts: list[str]) -> np.ndarray:
        key = tuple(prompts)
        if key not in self._text_cache:
            with self._lock, self.torch.no_grad():
                inputs = self.processor(text=prompts, padding="max_length", return_tensors="pt").to(self.device)
                feats = self.model.get_text_features(**inputs)
                feats = feats / feats.norm(dim=-1, keepdim=True)
                self._text_cache[key] = feats.float().cpu().numpy()
        return self._text_cache[key]

    def zero_shot(self, img: Image.Image, prompts: list[str]) -> np.ndarray:
        """Softmax-normalised similarities (SigLIP logits are sigmoid-calibrated; softmax gives a ranking)."""
        img_f = self.image_features(img)
        txt_f = self.text_features(prompts)
        scale = float(self.model.logit_scale.exp().item()) if hasattr(self.model, "logit_scale") else 100.0
        logits = scale * txt_f @ img_f
        logits = logits - logits.max()
        probs = np.exp(logits)
        return probs / probs.sum()


class SiglipEmbedder:
    def __init__(self, model: SiglipModel, dim: int):
        self.model = model
        self.name = model.model_id
        probe = model.image_features(Image.new("RGB", (32, 32)))
        if probe.shape[0] != dim:
            raise ValueError(f"{model.model_id} produces {probe.shape[0]}-d vectors but EMBEDDING_DIM={dim}")

    def embed(self, img: Image.Image) -> list[float]:
        return self.model.image_features(img).astype(np.float32).tolist()


_lock = threading.Lock()
_siglip: SiglipModel | None = None
_siglip_failed = False
_embedder: Embedder | None = None


def get_siglip() -> SiglipModel | None:
    """Load SigLIP 2 once if the backend allows it and the libraries are installed; None otherwise."""
    global _siglip, _siglip_failed
    s = get_settings()
    if _siglip is not None or _siglip_failed:
        return _siglip
    wants = s.embedding_backend in ("auto", "siglip") or s.classifier_backend in ("auto", "siglip")
    if not wants:
        return None
    with _lock:
        if _siglip is None and not _siglip_failed:
            try:
                _siglip = SiglipModel(s.siglip_model_id)
                log.info("SigLIP 2 loaded: %s on %s", s.siglip_model_id, _siglip.device)
            except Exception as exc:  # noqa: BLE001
                _siglip_failed = True
                level = logging.WARNING if "siglip" in (s.embedding_backend, s.classifier_backend) else logging.INFO
                log.log(level, "SigLIP 2 unavailable (%s); using classic CV fallbacks", exc.__class__.__name__)
    return _siglip


def get_embedder() -> Embedder:
    global _embedder
    if _embedder is not None:
        return _embedder
    s = get_settings()
    embedder: Embedder | None = None
    if s.embedding_backend in ("auto", "siglip"):
        model = get_siglip()
        if model is not None:
            try:
                embedder = SiglipEmbedder(model, s.embedding_dim)
            except Exception as exc:  # noqa: BLE001
                log.warning("SigLIP embedder disabled: %s", exc)
    _embedder = embedder or ClassicEmbedder(s.embedding_dim)
    return _embedder


def cosine(a: list[float] | np.ndarray, b: list[float] | np.ndarray) -> float:
    va, vb = np.asarray(a, dtype=np.float32), np.asarray(b, dtype=np.float32)
    return float(va @ vb / ((np.linalg.norm(va) * np.linalg.norm(vb)) + 1e-9))
