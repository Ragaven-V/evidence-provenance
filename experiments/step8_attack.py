"""Step 8 white-box attack on TEST photos. See docs/PREREGISTRATION_STEP8.md Amendment 1.
Run after `step8_balance.py report` has written step8_photos_frozen.json.
  python experiments/step8_attack.py --photos DIR --out step8_attack
"""
import argparse, csv, json, sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
import step3_adaptive as s3
import step6_blur as s6
import step7_attack_d5 as s7

HERE = Path(__file__).resolve().parent
FZ2 = json.loads((HERE / "step2_frozen.json").read_text())
FZ8 = json.loads((HERE / "step8_photos_frozen.json").read_text())
CAP = 120
PATHS = []


def task(args):
    seed, i = args
    rng = np.random.default_rng([seed, i, 8])
    img = s2.load_photo(PATHS[i])
    t3 = FZ8["t3"]; t4 = FZ8["t4"]
    out = []
    for c in range(2):
        cfg = s2.make_config(rng)
        M = s2.ensemble(img, cfg); P = M[0].astype(np.uint8)
        e3, br = s2.Ens(M, FZ2["block"]), s6.BlurRef(M)
        H, W, _ = P.shape
        # score = how far past the detector's own bar (<= 1.0 means undetected)
        det = {"D3": lambda k: e3.score(k, FZ2["floor"]) / t3}
        for name, t in t4.items():
            det["D5photo" if name == "D5photo" else name] = (lambda k, t=t: max(e3.score(k, FZ2["floor"]) / t3, br.score(k) / t))
        for kind in ("brightness", "texture", "blur"):
            for area in s3.AREAS3:
                for place in ("random", "hide"):
                    y, x, s = s7.pick_region(H, W, area, rng, e3, P, kind, place == "hide")
                    noise = rng.uniform(-1, 1, (s, s, 3))
                    for d, f in det.items():
                        lo, hi = 0, CAP
                        if f(s7.apply_k(P, kind, hi, y, x, s, noise, cfg["q"])) <= 1.0:
                            best = CAP
                        else:
                            for _ in range(s3.STEPS):
                                mid = (lo + hi) / 2
                                lo, hi = (mid, hi) if f(s7.apply_k(P, kind, mid, y, x, s, noise, cfg["q"])) <= 1.0 else (lo, mid)
                            best = lo
                        out.append({"seed": seed, "kind": kind, "area": area, "placement": place, "detector": d, "evaded_amp": best})
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--photos"); ap.add_argument("--out", default="step8_attack")
    a = ap.parse_args()
    PATHS[:] = sorted(str(q) for q in Path(a.photos).iterdir() if q.suffix.lower() in (".jpg", ".jpeg", ".png"))
    test_idx = [i for i in range(len(PATHS)) if i % 2 == 1]
    with Pool(2) as p:
        out = [r for rs in p.map(task, [(s, i) for s in range(200, 206) for i in test_idx], chunksize=2) for r in rs]
    with open(HERE / f"{a.out}_evaded.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
    dets = sorted({r["detector"] for r in out})
    ok = {d: 0 for d in dets if d != "D3"}
    print("MEDIAN UNDETECTED AMPLITUDE (cap %d; n per cell = %d)" % (CAP, len([r for r in out if r['detector']=='D3' and r['kind']=='brightness' and r['area']==s3.AREAS3[0] and r['placement']=='random'])))
    for kind in ("brightness", "texture", "blur"):
        for place in ("random", "hide"):
            for area in s3.AREAS3:
                m = {d: np.median([r["evaded_amp"] for r in out if r["kind"] == kind and r["placement"] == place and r["area"] == area and r["detector"] == d]) for d in dets}
                if kind != "blur":
                    for d in ok: ok[d] += m[d] <= 1.05 * m["D3"]
                print(f"  {kind:10s} {place:6s} {area*100:5.2f}%  " + "  ".join(f"{d}={m[d]:6.1f}" for d in dets))
    print("rule 2: cells (of 12 brightness/texture) within 1.05x of D3:", ok, "(need 10)")
