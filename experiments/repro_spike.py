"""M1b reproducibility spike.

Question: if a station declares "resize/crop + JPEG quality q", does a verifier on a different
machine or library version re-apply it and get the same pixels?

Usage:
  python experiments/repro_spike.py generate OUT_DIR [--images DIR] [--n 20]
      Apply the transform grid in THIS environment. Writes OUT_DIR/manifest.json and the outputs.
      Run it once per environment (other OS, other Pillow version) and keep each OUT_DIR.
  python experiments/repro_spike.py compare REF_DIR OTHER_DIR [OTHER_DIR ...] --csv results.csv
      Compare each environment's decoded pixels with the reference environment's.
  python experiments/repro_spike.py nearby OUT_DIR --csv nearby.csv
      Within this environment, how different are outputs for JPEG quality q and q+-1, q+-2?
      This is the spread a calibrated test must tolerate.
"""
import argparse, csv, hashlib, io, json, platform, sys
from pathlib import Path

import numpy as np
from PIL import Image, features
import PIL

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.similarity import residual, ssim_rgb
from evidence_provenance.transforms import apply_transform, render_to_file

# Residual threshold used by the verifier (Thresholds.pix).
PIX = 40


def grid():
    """(case_id, transform name, params). Sizes are relative to a 640x480 source."""
    cases = []
    for rs in ("nearest", "bilinear", "bicubic", "lanczos"):
        cases.append((f"resize-{rs}-png", "resize", {"width": 320, "height": 240, "resample": rs}))
        for q in (50, 75, 90, 95):
            cases.append((f"resize-{rs}-jpeg{q}", "resize",
                          {"width": 320, "height": 240, "resample": rs, "output_format": "JPEG", "jpeg_quality": q}))
    crop = {"left": 100, "top": 80, "right": 500, "bottom": 400}
    cases.append(("crop-png", "crop", dict(crop)))
    for q in (50, 75, 90, 95):
        cases.append((f"crop-jpeg{q}", "crop", {**crop, "output_format": "JPEG", "jpeg_quality": q}))
    return cases


def sources(images_dir, n):
    if images_dir:
        paths = sorted(p for p in Path(images_dir).iterdir() if p.suffix.lower() in (".jpg", ".jpeg", ".png"))[:n]
        out = []
        for p in paths:
            im = Image.open(p).convert("RGB")
            out.append((p.stem, im.resize((640, 480), Image.LANCZOS)))  # fixed source size for the grid
        return out
    return [(f"scene{i:03d}", make_scene(i)) for i in range(n)]


def env_info():
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "pillow": PIL.__version__,
        "libjpeg": features.version("jpg"),
        "zlib": features.version("zlib"),
        "numpy": np.__version__,
    }


def generate(a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for sid, img in sources(a.images, a.n):
        for cid, name, params in grid():
            fn = f"{sid}__{cid}.bin"
            render_to_file(img, name, params, out / fn)
            data = (out / fn).read_bytes()
            px = np.asarray(apply_transform(img, name, params).convert("RGB"))
            rows.append({"source": sid, "case": cid, "file": fn,
                         "file_sha256": hashlib.sha256(data).hexdigest(),
                         "pixel_sha256": hashlib.sha256(px.tobytes()).hexdigest()})
    (out / "manifest.json").write_text(json.dumps({"env": env_info(), "rows": rows}, indent=1))
    print(f"wrote {len(rows)} outputs to {out}")
    print(json.dumps(env_info(), indent=1))


def decode(path):
    im = Image.open(path)
    im.load()
    return im.convert("RGB")


def compare(a):
    ref_dir = Path(a.ref)
    ref = json.loads((ref_dir / "manifest.json").read_text())
    out_rows = []
    for other in a.others:
        od = Path(other)
        man = json.loads((od / "manifest.json").read_text())
        by_key = {(r["source"], r["case"]): r for r in man["rows"]}
        label = f'{man["env"]["platform"]} | Pillow {man["env"]["pillow"]} | libjpeg {man["env"]["libjpeg"]}'
        for r in ref["rows"]:
            o = by_key.get((r["source"], r["case"]))
            if o is None:
                continue
            ia, ib = decode(ref_dir / r["file"]), decode(od / o["file"])
            pa, pb = np.asarray(ia, dtype=np.int16), np.asarray(ib, dtype=np.int16)
            d = np.abs(pa - pb)
            frac, _ = residual(ia, ib, PIX)
            out_rows.append({
                "env": label, "source": r["source"], "case": r["case"],
                "file_identical": r["file_sha256"] == o["file_sha256"],
                "pixels_identical": bool((d == 0).all()),
                "max_abs_diff": int(d.max()), "mean_abs_diff": round(float(d.mean()), 5),
                "residual_frac_pix40": round(frac, 6), "ssim": round(ssim_rgb(ia, ib), 6),
            })
    write_csv(a.csv, out_rows)
    summarise(out_rows, ["env"])


def nearby(a):
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    crop = {"left": 100, "top": 80, "right": 500, "bottom": 400}
    for sid, img in sources(a.images, a.n):
        for tname, base in (("resize", {"width": 320, "height": 240, "resample": "lanczos"}), ("crop", crop)):
            for q in (50, 75, 90, 95):
                declared = apply_transform(img, tname, {**base, "output_format": "JPEG", "jpeg_quality": q})
                for dq in (-2, -1, 1, 2):
                    if not 1 <= q + dq <= 100:
                        continue
                    other = apply_transform(img, tname, {**base, "output_format": "JPEG", "jpeg_quality": q + dq})
                    frac, _ = residual(declared, other, PIX)
                    d = np.abs(np.asarray(declared, dtype=np.int16) - np.asarray(other, dtype=np.int16))
                    rows.append({"source": sid, "transform": tname, "declared_q": q, "actual_q": q + dq,
                                 "residual_frac_pix40": round(frac, 6), "max_abs_diff": int(d.max()),
                                 "ssim": round(ssim_rgb(declared, other), 6)})
    write_csv(a.csv, rows)
    summarise(rows, ["transform", "declared_q"], "residual_frac_pix40")


def write_csv(path, rows):
    if not rows:
        print("no rows")
        return
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {len(rows)} rows to {path}")


def summarise(rows, keys, col="residual_frac_pix40"):
    groups = {}
    for r in rows:
        groups.setdefault(tuple(r[k] for k in keys), []).append(r)
    for k, rs in sorted(groups.items(), key=str):
        v = np.array([r[col] for r in rs])
        extra = ""
        if "pixels_identical" in rs[0]:
            extra = f" pixels identical {sum(r['pixels_identical'] for r in rs)}/{len(rs)};"
        print(f"{' | '.join(map(str, k))}: n={len(rs)};{extra} {col} mean {v.mean():.5f}, max {v.max():.5f}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate"); g.add_argument("out"); g.add_argument("--images"); g.add_argument("--n", type=int, default=20)
    c = sub.add_parser("compare"); c.add_argument("ref"); c.add_argument("others", nargs="+"); c.add_argument("--csv", default="repro_compare.csv")
    n = sub.add_parser("nearby"); n.add_argument("out"); n.add_argument("--images"); n.add_argument("--n", type=int, default=20); n.add_argument("--csv", default="repro_nearby.csv")
    a = p.parse_args()
    {"generate": generate, "compare": compare, "nearby": nearby}[a.cmd](a)
