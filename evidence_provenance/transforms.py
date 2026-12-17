"""Declared image transforms that the verifier can re-apply deterministically.

Every transform converts to RGB first, so the result depends only on the pixels,
the parameters and the pinned Pillow version recorded with the derivation.

The declared parameters may also name the output encoder ("output_format": "JPEG",
"jpeg_quality": 90). The verifier then re-applies the encoder as well. This matters:
JPEG noise alone can look like a small edit, so a check that ignores the encoder
cannot separate recompression from a localised change (see README, finding 1).
"""

import io
from pathlib import Path
from typing import Any, Dict

from PIL import Image

RESAMPLE = {
    "nearest": Image.NEAREST,
    "bilinear": Image.BILINEAR,
    "bicubic": Image.BICUBIC,
    "lanczos": Image.LANCZOS,
}
SUPPORTED = ("resize", "crop")


class UnknownTransform(ValueError):
    pass


def _geometry(img: Image.Image, name: str, params: Dict[str, Any]) -> Image.Image:
    img = img.convert("RGB")
    if name == "resize":
        size = (int(params["width"]), int(params["height"]))
        if size[0] < 1 or size[1] < 1:
            raise ValueError("resize dimensions must be positive")
        return img.resize(size, RESAMPLE[params.get("resample", "lanczos")])
    if name == "crop":
        left, top = int(params["left"]), int(params["top"])
        right, bottom = int(params["right"]), int(params["bottom"])
        w, h = img.size
        if not (0 <= left < right <= w and 0 <= top < bottom <= h):
            raise ValueError("crop box is outside the image")
        return img.crop((left, top, right, bottom))
    raise UnknownTransform(name)


def _encode(img: Image.Image, params: Dict[str, Any]) -> bytes:
    fmt = str(params.get("output_format", "PNG")).upper()
    buf = io.BytesIO()
    if fmt == "JPEG":
        quality = int(params.get("jpeg_quality", 75))
        if not 1 <= quality <= 100:
            raise ValueError("jpeg_quality must be between 1 and 100")
        img.save(buf, "JPEG", quality=quality)
    elif fmt == "PNG":
        img.save(buf, "PNG")
    else:
        raise ValueError(f"unsupported output_format {fmt!r}")
    return buf.getvalue()


def apply_transform(img: Image.Image, name: str, params: Dict[str, Any]) -> Image.Image:
    """The pixels the declared pipeline (geometry, then encoder) should produce."""
    out = _geometry(img, name, params)
    if str(params.get("output_format", "PNG")).upper() == "PNG":
        return out
    decoded = Image.open(io.BytesIO(_encode(out, params)))
    decoded.load()
    return decoded.convert("RGB")


def render_to_file(img: Image.Image, name: str, params: Dict[str, Any], path) -> None:
    """Write the derivative exactly as the declared pipeline produces it."""
    Path(path).write_bytes(_encode(_geometry(img, name, params), params))


# ---- encoder declaration check ------------------------------------------------
# A JPEG stores its own quantisation tables, so the quality it was really saved at can be read
# from the file and compared with the quality the signed record declares. Pillow and OpenCV
# (libjpeg) both derive their tables from the standard tables scaled by the quality, so an exact
# match is expected for honest records.
_QREF: Dict[int, Dict[int, list]] = {}


def _quality_reference() -> Dict[int, Dict[int, list]]:
    if not _QREF:
        for q in range(1, 101):
            buf = io.BytesIO()
            Image.new("RGB", (16, 16)).save(buf, "JPEG", quality=q)
            tables = Image.open(io.BytesIO(buf.getvalue())).quantization
            _QREF[q] = {k: list(v) for k, v in tables.items()}
    return _QREF


def estimate_jpeg_quality(img: Image.Image):
    """JPEG quality (1-100) whose standard tables are closest to the file's own; None if not a JPEG file."""
    if getattr(img, "format", None) != "JPEG" or not getattr(img, "quantization", None):
        return None
    ref = _quality_reference()
    tables = {k: list(v) for k, v in img.quantization.items()}

    def dist(q: int) -> int:
        return sum(abs(a - b) for k, t in tables.items() if k in ref[q] for a, b in zip(t, ref[q][k]))

    return min(ref, key=dist)


def check_encoder(child: Image.Image, params: Dict[str, Any]):
    """Return a message when the file's real encoder differs from the declared one, else None.

    Images that were not opened from a file (format unknown) are not checked.
    """
    fmt = getattr(child, "format", None)
    if fmt is None:
        return None
    declared = str(params.get("output_format", "PNG")).upper()
    if declared == "JPEG":
        if fmt != "JPEG":
            return f"declared JPEG but the stored file is {fmt}"
        want = int(params.get("jpeg_quality", 75))
        have = estimate_jpeg_quality(child)
        if have is not None and have != want:
            return f"declared JPEG quality {want} but the file's own tables say quality {have}"
    elif declared == "PNG" and fmt == "JPEG":
        return "declared PNG but the stored file is JPEG"
    return None
