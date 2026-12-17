"""Step 12 part A: white-box attacker against R3, R4a, R4b. See docs/PREREGISTRATION_STEP12.md.

  python experiments/step12_attack.py --photos DIR1,DIR2
"""
import argparse, csv, json, sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
import step3_adaptive as s3
import step7_attack_d5 as s7
import step11_benchmark as b

HERE = Path(__file__).resolve().parent
FZ2 = json.loads((HERE / "step2_frozen.json").read_text())
CAP = 120
THR = {}


def task(args):
    domain, seed, i = args
    rng = np.random.default_rng([seed, i, 12, 0 if domain == "syn" else 1])
    img = b.source(domain, seed, i)
    thr = THR[domain]
    out = []
    for c in range(2):
        cfg = s2.make_config(rng)
        M = s2.ensemble(img, cfg); P = M[0].astype(np.uint8)
        e3 = s2.Ens(M, FZ2["block"])
        H, W, _ = P.shape
        det = {"R3": lambda k: b.r3_score(k, img), "R4a": lambda k: s2.d0(k, P), "R4b": lambda k: e3.score(k, FZ2["floor"])}
        for kind in ("brightness", "texture", "blur"):
            for area in s3.AREAS3:
                for place in ("random", "hide"):
                    y, x, s = s7.pick_region(H, W, area, rng, e3, P, kind, place == "hide")
                    noise = rng.uniform(-1, 1, (s, s, 3))
                    for d, f in det.items():
                        lo, hi = 0, CAP
                        if f(s7.apply_k(P, kind, hi, y, x, s, noise, cfg["q"])) <= thr[d]:
                            best = CAP
                        else:
                            for _ in range(s3.STEPS):
                                mid = (lo + hi) / 2
                                lo, hi = (mid, hi) if f(s7.apply_k(P, kind, mid, y, x, s, noise, cfg["q"])) <= thr[d] else (lo, mid)
                            best = lo
                        out.append({"domain": domain, "seed": seed, "src": i, "kind": kind, "area": area, "placement": place, "detector": d, "evaded_amp": best})
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--photos", default=""); a = ap.parse_args()
    for d in [x for x in a.photos.split(",") if x]:
        b.PHOTOS += sorted(str(q) for q in Path(d).iterdir() if q.suffix.lower() in (".jpg", ".jpeg", ".png"))
    b.PHOTOS.sort(key=lambda p: Path(p).name)
    claims = list(csv.DictReader(open(HERE / "step11_claims.csv")))
    for dom in ("syn", "photo"):
        THR[dom] = {k: float(np.quantile([float(r[k]) for r in claims if r["domain"] == dom and r["split"] == "dev" and r["label"] == "neg"], 0.99)) for k in ("R3", "R4a", "R4b")}
    print("thresholds", THR)
    tasks = [("syn", s, i) for s in b.SEEDS for i in range(60, 100)] + [("photo", s, i) for s in b.SEEDS for i in range(b.DEV_PHOTO, len(b.PHOTOS))]
    with Pool(2) as p:
        out = [r for rs in p.map(task, tasks, chunksize=2) for r in rs]
    with open(HERE / "step12_evaded.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
    for dom in ("syn", "photo"):
        rs = [r for r in out if r["domain"] == dom]
        n = len([r for r in rs if r["detector"] == "R3" and r["kind"] == "blur" and r["area"] == s3.AREAS3[0] and r["placement"] == "random"])
        print(f"\n{dom.upper()}: MEDIAN UNDETECTED AMPLITUDE (cap {CAP}, {n} attacks per cell; blur sigma = amp/20)")
        ok = 0
        for kind in ("brightness", "texture", "blur"):
            for place in ("random", "hide"):
                for area in s3.AREAS3:
                    m = {d: float(np.median([r["evaded_amp"] for r in rs if r["kind"] == kind and r["placement"] == place and r["area"] == area and r["detector"] == d])) for d in ("R3", "R4a", "R4b")}
                    best = m["R4b"] <= m["R3"] and m["R4b"] <= m["R4a"]
                    ok += best and kind != "blur"
                    print(f"  {kind:10s} {place:6s} {area*100:5.2f}%  R3={m['R3']:6.1f}  R4a={m['R4a']:6.1f}  R4b={m['R4b']:6.1f}  {'R4b lowest' if best else ''}")
        print(f"  STATEMENT ({dom}): R4b lowest in {ok} of 12 brightness/texture cells (need 10) -> {'YES' if ok >= 10 else 'NO'}")
