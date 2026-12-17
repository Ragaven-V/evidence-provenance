"""Step 9: hand-made edits. See docs/PREREGISTRATION_STEP9.md.

  python experiments/step9_hand_edits.py DIR      # DIR holds X.jpg with X_edit.jpg or X_saved.jpg
"""
import csv, json, sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
import step6_blur as s6

HERE = Path(__file__).resolve().parent
FZ2 = json.loads((HERE / "step2_frozen.json").read_text())
FZ8 = json.loads((HERE / "step8_photos_frozen.json").read_text())
T0, T3, T4 = 0.002, FZ8["t3"], FZ8["t4"]["C99.8"]
SIZE, OUT = (480, 640), (240, 320)
CONFIGS = [{"name": "resize", "q": q, "p": {"width": OUT[0], "height": OUT[1], "resample": r}}
           for r in ("lanczos", "bicubic", "bilinear") for q in (50, 75, 90, 95)]


def load(path):
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")


def truth_blocks(orig, changed, block):
    """Blocks of the child (240x320) where the file really changed, widened by one block."""
    d = np.abs(np.asarray(orig, np.int16) - np.asarray(changed, np.int16)).max(axis=2)
    dense = (cv2.blur((d > 40).astype(np.float32), (31, 31)) > 0.3).astype(np.float32)
    small = cv2.resize(dense, OUT, interpolation=cv2.INTER_AREA)
    return cv2.dilate((s2.blockmean(small, block) > 0.02).astype(np.uint8), np.ones((3, 3), np.uint8)) > 0


def main(folder):
    rows = []
    for p in sorted(Path(folder).glob("*_*_*_*.jpg")):
        kind = p.stem.rsplit("_", 1)[1]
        o_full, c_full = load(p.with_name(p.stem.rsplit("_", 1)[0] + ".jpg")), load(p)
        parent, changed = o_full.resize(SIZE, Image.LANCZOS), c_full.resize(SIZE, Image.LANCZOS)
        truth = truth_blocks(o_full, c_full, FZ2["block"]) if kind == "edit" else None
        for cfg in CONFIGS:
            M = s2.ensemble(parent, cfg); P = M[0].astype(np.uint8)
            e3, br = s2.Ens(M, FZ2["block"]), s6.BlurRef(M)
            kids = {"exact": P, kind: s2.enc_dec(s2.geo(changed, cfg), cfg["q"])}
            for label, kid in kids.items():
                d = np.abs(e3.M - kid.astype(np.int16)).max(axis=3).astype(np.float32)
                smap = s2.blockmean(d, e3.block).min(axis=0) / (e3.s + FZ2["floor"])
                by, bx = np.unravel_index(int(smap.argmax()), smap.shape)
                rows.append({"photo": p.stem.rsplit("_", 1)[0][13:], "label": label, "cfg": f"{cfg['p']['resample']}-q{cfg['q']}",
                             "D0": s2.d0(kid, P), "D3": float(smap.max()), "D4": br.score(kid),
                             "loc_hit": int(bool(truth[by, bx])) if label == "edit" else ""})
    with open(HERE / "step9_scores.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)

    def summary(label):
        rs = [r for r in rows if r["label"] == label]
        photos = sorted({r["photo"] for r in rs})
        print(f"\n{label.upper()}: {len(photos)} photos, {len(rs)} copies")
        print(f"  per copy flagged: D0 {np.mean([r['D0'] > T0 for r in rs]):.2f}   D3 {np.mean([r['D3'] > T3 for r in rs]):.2f}   D4 advisory {np.mean([r['D4'] > T4 for r in rs]):.2f}")
        det = {"D0": 0, "D3": 0}
        for ph in photos:
            pr = [r for r in rs if r["photo"] == ph]
            n0, n3, n4 = sum(r["D0"] > T0 for r in pr), sum(r["D3"] > T3 for r in pr), sum(r["D4"] > T4 for r in pr)
            det["D0"] += n0 >= 7; det["D3"] += n3 >= 7
            extra = f"  D3 location hits {sum(r['loc_hit'] for r in pr if r['D3'] > T3)}/{n3}" if label == "edit" else ""
            print(f"    {ph}: D0 {n0:2d}/12  D3 {n3:2d}/12 (median score {np.median([r['D3'] for r in pr]):6.1f})  D4 {n4:2d}/12{extra}")
        print(f"  per photo (>= 7 of 12): D0 {det['D0']}/{len(photos)}   D3 {det['D3']}/{len(photos)}")
        return det, len(photos)

    e, ne = summary("edit"); s, ns = summary("saved"); summary("exact")
    ok = e["D3"] >= 8 and s["D3"] <= 1
    print(f"\nPREREGISTERED STATEMENT: D3 detects {e['D3']}/{ne} edited photos (need 8), flags {s['D3']}/{ns} saved photos (allowed 1) -> {'SUPPORTED' if ok else 'NOT SUPPORTED'}")


if __name__ == "__main__":
    main(sys.argv[1])
