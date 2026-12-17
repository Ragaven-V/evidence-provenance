"""Perceptual hash, structural similarity and residual maps (numpy only, plus scikit-image SSIM)."""

from typing import Optional, Tuple

import numpy as np
from PIL import Image
from skimage.metrics import structural_similarity


def _dct_matrix(n: int) -> np.ndarray:
    k = np.arange(n)[:, None]
    i = np.arange(n)[None, :]
    m = np.sqrt(2.0 / n) * np.cos(np.pi * (2 * i + 1) * k / (2 * n))
    m[0, :] = np.sqrt(1.0 / n)
    return m


_DCT = _dct_matrix(32)


def phash(img: Image.Image) -> int:
    """64-bit DCT perceptual hash: low-frequency 8x8 block compared with its median."""
    g = np.asarray(img.convert("L").resize((32, 32), Image.LANCZOS), dtype=np.float64)
    low = (_DCT @ g @ _DCT.T)[:8, :8].flatten()
    bits = low > np.median(low)
    return int("".join("1" if b else "0" for b in bits), 2)


def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def ssim_rgb(a: Image.Image, b: Image.Image) -> float:
    """Structural similarity of two same-size images (greyscale)."""
    ga = np.asarray(a.convert("L"))
    gb = np.asarray(b.convert("L"))
    win = min(7, min(ga.shape) // 2 * 2 - 1)
    return float(structural_similarity(ga, gb, data_range=255, win_size=max(win, 3)))


def residual(
    a: Image.Image, b: Image.Image, threshold: int
) -> Tuple[float, Optional[Tuple[int, int, int, int]]]:
    """Fraction of pixels differing by more than `threshold`, and their bounding box."""
    pa = np.asarray(a.convert("RGB"), dtype=np.int16)
    pb = np.asarray(b.convert("RGB"), dtype=np.int16)
    mask = np.abs(pa - pb).max(axis=2) > threshold
    frac = float(mask.mean())
    if not mask.any():
        return frac, None
    rows = np.where(mask.any(axis=1))[0]
    cols = np.where(mask.any(axis=0))[0]
    return frac, (int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1)
