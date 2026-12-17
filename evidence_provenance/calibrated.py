"""Calibrated per-block test (called D3 in docs/RESULTS.md) and the advisory smoothing statistic (D4).

The shipped rule compares the child with ONE prediction. Honest tools differ a little (another
resampling filter, a JPEG quality off by one or two, another chroma setting), so that rule must be
loose. Here the verifier builds a small set of plausible honest pipelines around the declared one and
asks, for every 8x8 block: how far is the child from the best-fitting pipeline, relative to how much
the pipelines disagree with each other there? The largest block score is the result.

Member 0 of the set is exactly the declared pipeline. Constants (block 8, floor 1.0) were frozen in
experiments/step2_frozen.json. The default threshold 5.0 is the step 11 photo development value;
thresholds depend on the kind of images and should be re-set on honest copies of the deployment's own data.
Known limits: blur is mostly missed, honest ffmpeg copies are sometimes flagged (steps 11 and 12).
"""

import io
from typing import Any, Dict, Optional, Tuple

import numpy as np
from PIL import Image

from .transforms import _geometry

BLOCK, FLOOR = 8, 1.0
D4_OFFSET, D4_FLOOR = 1.0, 0.1


def _enc_dec(img: Image.Image, quality: int, subsampling: int) -> np.ndarray:
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=int(quality), subsampling=subsampling)
    out = Image.open(io.BytesIO(buf.getvalue()))
    out.load()
    return np.asarray(out.convert("RGB"))


def ensemble(parent: Image.Image, transform: str, params: Dict[str, Any]) -> np.ndarray:
    """Plausible honest outputs, shape (members, height, width, 3). Member 0 is the declared pipeline."""
    jpeg = str(params.get("output_format", "PNG")).upper() == "JPEG"
    q = int(params.get("jpeg_quality", 75))
    if transform == "resize":
        declared = params.get("resample", "lanczos")
        resamplers = [declared] + [r for r in ("lanczos", "bicubic", "bilinear") if r != declared]
        qualities = [q] + [x for x in (q - 2, q + 2) if 1 <= x <= 100]
    else:
        resamplers = [None]
        qualities = [q] + [x for x in range(q - 3, q + 4) if x != q and 1 <= x <= 100]
    members = []
    for r in resamplers:
        p = dict(params) if r is None else dict(params, resample=r)
        g = _geometry(parent, transform, p)
        if not jpeg:
            members.append(np.asarray(g))
            continue
        for qq in qualities:
            for sub in (2, 0):          # 4:2:0 (Pillow's default at these qualities) first, then 4:4:4
                members.append(_enc_dec(g, qq, sub))
    return np.stack(members).astype(np.int16)


def _blockmean(a: np.ndarray, bl: int) -> np.ndarray:
    hb, wb = a.shape[-2] // bl, a.shape[-1] // bl
    return a[..., : hb * bl, : wb * bl].reshape(*a.shape[:-2], hb, bl, wb, bl).mean(axis=(-3, -1))


def _high_freq(rgb: np.ndarray) -> np.ndarray:
    """|grey - 3x3 box blur|, the detail a blur removes."""
    g = np.rint(rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], dtype=np.float32))
    p = np.pad(g, 1, mode="reflect")
    box = sum(p[i : i + g.shape[0], j : j + g.shape[1]] for i in range(3) for j in range(3)) / 9.0
    return np.abs(g - box)


def calibrated_scores(
    parent: Image.Image, child: Image.Image, transform: str, params: Dict[str, Any]
) -> Tuple[float, float, Optional[Tuple[int, int, int, int]]]:
    """Return (D3 score, D4 smoothing score, pixel box of the highest-scoring block)."""
    M = ensemble(parent, transform, params)
    c = np.asarray(child.convert("RGB")).astype(np.int16)
    if c.shape != M.shape[1:]:
        raise ValueError("child size differs from the declared output size")
    spread = _blockmean(np.abs(M - M[0]).max(axis=3).astype(np.float32), BLOCK).mean(axis=0)
    resid = _blockmean(np.abs(M - c).max(axis=3).astype(np.float32), BLOCK).min(axis=0)
    smap = resid / (spread + FLOOR)
    by, bx = np.unravel_index(int(smap.argmax()), smap.shape)
    box = (int(bx * BLOCK), int(by * BLOCK), int((bx + 1) * BLOCK), int((by + 1) * BLOCK))
    L = np.log(np.stack([_blockmean(_high_freq(m), BLOCK) for m in M]) + D4_OFFSET)
    e = np.log(_blockmean(_high_freq(c), BLOCK) + D4_OFFSET)
    d4 = float((np.maximum(0, np.median(L, axis=0) - e) / (L.std(axis=0) + D4_FLOOR)).max())
    return float(smap.max()), d4, box
