"""Synthetic images and the end-to-end demo scenario used by the demo script and the tests."""

import json
from pathlib import Path
from typing import Dict, Tuple

import numpy as np
from PIL import Image, ImageDraw

from .station import Station
from .transforms import apply_transform, render_to_file


def make_scene(seed: int, size: Tuple[int, int] = (640, 480)) -> Image.Image:
    """A synthetic 'scene': gradient background, random shapes and a little noise."""
    rng = np.random.default_rng(seed)
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w]
    base = np.stack(
        [xx / w * 255 * (0.5 + rng.random()), yy / h * 255 * (0.5 + rng.random()), (xx + yy) / (w + h) * 255],
        axis=2,
    ).clip(0, 255)
    img = Image.fromarray(base.astype(np.uint8))
    d = ImageDraw.Draw(img)
    for _ in range(14):
        x0, y0 = int(rng.integers(0, max(1, w - 80))), int(rng.integers(0, max(1, h - 80)))
        x1, y1 = x0 + int(rng.integers(40, 200)), y0 + int(rng.integers(40, 160))
        color = tuple(int(c) for c in rng.integers(0, 256, 3))
        (d.ellipse if rng.random() < 0.5 else d.rectangle)([x0, y0, x1, y1], fill=color)
    arr = np.asarray(img).astype(np.int16) + rng.integers(-5, 6, size=(h, w, 3))
    return Image.fromarray(arr.clip(0, 255).astype(np.uint8))


def paste_patch(img: Image.Image, box: Tuple[int, int, int, int], seed: int = 99) -> Image.Image:
    """Overwrite a region with different content (a crude splice)."""
    out = img.convert("RGB").copy()
    rng = np.random.default_rng(seed)
    left, top, right, bottom = box
    patch = rng.integers(0, 256, size=(bottom - top, right - left, 3), dtype=np.uint8)
    out.paste(Image.fromarray(patch), (left, top))
    return out


def build_demo(work: Path) -> Dict[str, object]:
    """Create a station, record the scenario, export a bundle. Returns paths and item hashes."""
    work = Path(work)
    files = work / "files"
    files.mkdir(parents=True)
    t = 1_700_000_000  # fixed claimed times keep the demo deterministic

    station = Station.init(work / "station", "demo-station")

    o1 = make_scene(1)
    o1.save(files / "o1.png")
    e_o1 = station.collect(files / "o1.png", "Officer A", "CCTV export", "shop camera frame", now=t)
    o1_hash = e_o1.body["item"]

    # 1. Honest analyst: resize, produced exactly as declared.
    resize_p = {"width": 320, "height": 240, "resample": "lanczos"}
    render_to_file(o1, "resize", resize_p, files / "d1_resize.png")
    e_d1 = station.declare_derivative(o1_hash, files / "d1_resize.png", "resize", resize_p, now=t + 10)

    # 2. Honest analyst: crop.
    crop_p = {"left": 100, "top": 80, "right": 500, "bottom": 400}
    render_to_file(o1, "crop", crop_p, files / "d2_crop.png")
    e_d2 = station.declare_derivative(o1_hash, files / "d2_crop.png", "crop", crop_p, now=t + 20)

    # 3. Insider with a valid key: doctored file declared as a plain resize.
    doctored = paste_patch(apply_transform(o1, "resize", resize_p), (200, 120, 280, 200))
    doctored.save(files / "d3_doctored.png")
    e_d3 = station.declare_derivative(o1_hash, files / "d3_doctored.png", "resize", resize_p, now=t + 30)

    # 4. Outsider: the same picture re-encoded as JPEG, submitted as a new original.
    o1.save(files / "o1_reencoded.jpg", "JPEG", quality=70)
    e_dup = station.collect(files / "o1_reencoded.jpg", "Witness B", "messaging app copy", now=t + 40)

    # 5. Unrelated image declared as a resize of O1.
    make_scene(7).resize((320, 240)).save(files / "d4_unrelated.png")
    e_false = station.declare_derivative(o1_hash, files / "d4_unrelated.png", "resize", resize_p, now=t + 50)

    # 6. A genuinely different original.
    make_scene(3).save(files / "o2.png")
    e_o2 = station.collect(files / "o2.png", "Officer A", "phone photo", now=t + 60)

    # 7. Honest analyst: resize saved as JPEG, with the encoder settings declared.
    jpeg_p = dict(resize_p, output_format="JPEG", jpeg_quality=90)
    render_to_file(o1, "resize", jpeg_p, files / "d5_resize.jpg")
    e_d5 = station.declare_derivative(o1_hash, files / "d5_resize.jpg", "resize", jpeg_p, now=t + 70)

    # 8. Insider: a small local edit (0.8% of the area) made before JPEG encoding, same declaration.
    small_edit = paste_patch(apply_transform(o1, "resize", resize_p), (150, 100, 180, 120), seed=5)
    small_edit.save(files / "d6_small_edit.jpg", "JPEG", quality=90)
    e_d6 = station.declare_derivative(o1_hash, files / "d6_small_edit.jpg", "resize", jpeg_p, now=t + 80)

    bundle = station.export_bundle(work / "bundle")
    return {
        "station": station,
        "bundle": bundle,
        "expected": {
            e_o1.seq: "OK_ORIGINAL",
            e_d1.seq: "LEGIT_DERIVATIVE",
            e_d2.seq: "LEGIT_DERIVATIVE",
            e_d3.seq: "SUSPECTED_MANIPULATION",
            e_dup.seq: "DUPLICATE_SUBMISSION",
            e_false.seq: "FALSE_LINEAGE_CLAIM",
            e_o2.seq: "OK_ORIGINAL",
            e_d5.seq: "LEGIT_DERIVATIVE",
            e_d6.seq: "SUSPECTED_MANIPULATION",
        },
        "o1_hash": o1_hash,
    }


def tamper_log_field(bundle: Path, seq: int, field: str, value) -> None:
    """Edit one field of one log entry in an exported bundle (for the tamper demos)."""
    p = Path(bundle) / "log.jsonl"
    lines = p.read_text().splitlines()
    d = json.loads(lines[seq])
    d["body"][field] = value
    lines[seq] = json.dumps(d, sort_keys=True)
    p.write_text("\n".join(lines) + "\n")


def resigned_rewrite_bundle(station, dest: Path, seq: int, field: str, value) -> Path:
    """Insider attack for the sync demo: change one field, then RE-SIGN the whole log with the real key.

    Unlike `tamper_log_field`, the result passes every signature, hash-chain and head check.
    Only a head witnessed earlier by another station can expose it.
    """
    import shutil
    from .log import Log

    forged = Log()
    for e in station.log.entries:
        body = dict(e.body, **{field: value}) if e.seq == seq else e.body
        forged.append(station.keypair, e.type, body, e.claimed_time)
    d = Path(dest)
    d.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(station.path / "station.json", d / "station.json")
    (d / "log.jsonl").write_text("".join(json.dumps(e.to_dict(), sort_keys=True) + "\n" for e in forged.entries))
    (d / "head.json").write_text(json.dumps(forged.signed_head(station.keypair, forged.entries[-1].claimed_time + 1), indent=2))
    shutil.copytree(station.evidence, d / "evidence")
    return d
