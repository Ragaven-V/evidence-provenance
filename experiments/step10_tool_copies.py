"""Step 10: honest copies from real tools. See docs/PREREGISTRATION_STEP10.md.

  python experiments/step10_tool_copies.py DIR     # DIR holds X.jpg and X_<tool>.jpg
"""
import csv, json, sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
import step6_blur as s6
from evidence_provenance.transforms import estimate_jpeg_quality

HERE = Path(__file__).resolve().parent
FZ2 = json.loads((HERE / "step2_frozen.json").read_text())
FZ8 = json.loads((HERE / "step8_photos_frozen.json").read_text())
T0, T3, T4 = 0.002, FZ8["t3"], FZ8["t4"]["C99.8"]


def main(folder):
    rows = []
    for k, p in enumerate(sorted(Path(folder).glob("*_*_*_*.jpg"))):
        tool = p.stem.rsplit("_", 1)[1]
        parent = ImageOps.exif_transpose(Image.open(p.with_name(p.stem.rsplit("_", 1)[0] + ".jpg"))).convert("RGB")
        f = Image.open(p); q = int(estimate_jpeg_quality(f)); sub = f.info.get("subsampling", "?")
        copy = np.asarray(ImageOps.exif_transpose(f).convert("RGB"))
        cfg = {"name": "resize", "q": q, "p": {"width": copy.shape[1], "height": copy.shape[0], "resample": "bicubic"}}
        M = s2.ensemble(parent, cfg); P = M[0].astype(np.uint8)
        e3, br = s2.Ens(M, FZ2["block"]), s6.BlurRef(M)
        d0best = min(s2.d0(copy, s2.enc_dec(s2.geo(parent, cfg, r), q)) for r in ("lanczos", "bicubic", "bilinear"))
        rng = np.random.default_rng([10, k])
        H, W, _ = copy.shape; s = int(round(np.sqrt(0.01 * H * W)))
        y, x = int(rng.integers(0, H - s)), int(rng.integers(0, W - s))
        E = copy.astype(np.int16); E[y:y + s, x:x + s] += int(rng.choice([-25, 25]))
        kids = {"honest": copy, "resaved": s2.enc_dec(Image.fromarray(copy), q),
                "edited": s2.enc_dec(Image.fromarray(np.clip(E, 0, 255).astype(np.uint8)), q)}
        for label, kid in kids.items():
            rows.append({"photo": p.stem.rsplit("_", 1)[0][13:], "tool": tool, "q_file": q, "label": label,
                         "D0": s2.d0(kid, P), "D0_best": d0best if label == "honest" else "",
                         "D1": s2.d1(kid, P), "D3": e3.score(kid, FZ2["floor"]), "D4": br.score(kid),
                         "mean_abs_diff": float(np.abs(kid.astype(np.int16) - P.astype(np.int16)).mean())})
    with open(HERE / "step10_scores.csv", "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    n = {}
    for label in ("honest", "resaved", "edited"):
        rs = [r for r in rows if r["label"] == label]
        print(f"\n{label.upper()} ({len(rs)} copies)   thresholds: D0 {T0}, D3 {T3:.2f}, D4 {T4:.2f}")
        for r in rs:
            extra = f"  D0-best-resampler {r['D0_best']:.4f}{'*' if r['D0_best'] > T0 else ' '}" if label == "honest" else ""
            print(f"  {r['photo']} {r['tool']:9s} q={r['q_file']:3d}  D0 {r['D0']:.4f}{'*' if r['D0'] > T0 else ' '}  D3 {r['D3']:7.2f}{'*' if r['D3'] > T3 else ' '}"
                  f"  D4 {r['D4']:6.2f}{'*' if r['D4'] > T4 else ' '}  differing pixels {r['D1']*100:5.1f}%  mean diff {r['mean_abs_diff']:.2f}{extra}")
        n[label] = {d: sum(r[d] > t for r in rs) for d, t in (("D0", T0), ("D3", T3), ("D4", T4))}
        print(f"  flagged: D0 {n[label]['D0']}/{len(rs)}   D3 {n[label]['D3']}/{len(rs)}   D4 advisory {n[label]['D4']}/{len(rs)}")
    h, e = n["honest"], n["edited"]
    print("\nPREREGISTERED STATEMENTS")
    print(f"  D3 tolerates real-tool honest copies (<= 1 of 10 flagged): {h['D3']} flagged -> {'YES' if h['D3'] <= 1 else 'NO: the ensemble does not cover real tools'}")
    print(f"  D3 better than shipped rule (D0 flags >= 2 more): D0 {h['D0']} vs D3 {h['D3']} -> {'YES' if h['D3'] <= 1 and h['D0'] - h['D3'] >= 2 else 'NO'}")
    print(f"  Tolerance is not blindness (D3 flags >= 8 of 10 edited): {e['D3']} -> {'YES' if e['D3'] >= 8 else 'NO'}")


if __name__ == "__main__":
    main(sys.argv[1])
