"""Step 3: white-box adaptive attacker. See docs/PREREGISTRATION_STEP3.md. Run after step 2 has written step2_scores.csv.

  python experiments/step3_adaptive.py --seeds 3
"""
import argparse, csv, json, sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
from evidence_provenance.demo_scenario import make_scene

HERE = Path(__file__).resolve().parent
CAP, STEPS = 60, 8
AREAS3 = [0.001, 0.005, 0.02]


def region(H, W, area, rng, ens=None, hide=False):
    s = max(3, int(round(np.sqrt(area * H * W))))
    cands = [(int(rng.integers(0, H - s)), int(rng.integers(0, W - s))) for _ in range(12 if hide else 1)]
    if hide:  # white-box: most tolerant place = largest ensemble disagreement under the region
        sm = np.kron(ens.s, np.ones((ens.block, ens.block)))
        sm = np.pad(sm, ((0, H - sm.shape[0]), (0, W - sm.shape[1])), mode="edge")
        cands.sort(key=lambda yx: -sm[yx[0]:yx[0] + s, yx[1]:yx[1] + s].mean())
    return cands[0] + (s,)


def apply(P, kind, amp, y, x, s, noise, q):
    E = P.astype(np.int16)
    if kind == "brightness":
        E[y:y + s, x:x + s] += int(amp)
    else:
        E[y:y + s, x:x + s] += np.rint(noise[:s, :s] * amp).astype(np.int16)
    return s2.enc_dec(Image.fromarray(np.clip(E, 0, 255).astype(np.uint8)), q)


def task(args):
    seed, i, thr, fz = args
    rng = np.random.default_rng([seed, i, 3])
    img = make_scene(seed * 10000 + i)
    out = []
    for c in range(2):
        cfg = s2.make_config(rng)
        M = s2.ensemble(img, cfg)
        P = M[0].astype(np.uint8)
        ens = s2.Ens(M, fz["block"])
        H, W, _ = P.shape
        det = {"D0": lambda k: s2.d0(k, P), "D1": lambda k: s2.d1(k, P),
               "D3": lambda k: ens.score(k, fz["floor"])}
        for kind in ("brightness", "texture"):
            for area in AREAS3:
                for place in ("random", "hide"):
                    y, x, s = region(H, W, area, rng, ens, place == "hide")
                    noise = rng.uniform(-1, 1, (s, s, 3))
                    for d, f in det.items():
                        lo, hi = 0, CAP  # largest amplitude with score <= threshold
                        if f(apply(P, kind, hi, y, x, s, noise, cfg["q"])) <= thr[d]:
                            best = CAP
                        else:
                            for _ in range(STEPS):
                                mid = (lo + hi) / 2
                                if f(apply(P, kind, mid, y, x, s, noise, cfg["q"])) <= thr[d]:
                                    lo = mid
                                else:
                                    hi = mid
                            best = lo
                        out.append({"seed": seed, "src": i, "cfg": c, "kind": kind, "area": area, "placement": place,
                                    "detector": d, "evaded_amp": round(best, 2)})
    return out


def main(nseeds):
    fz = json.loads((HERE / "step2_frozen.json").read_text())
    rows = list(csv.DictReader(open(HERE / "step2_scores.csv")))
    out = []
    for seed in range(nseeds):
        thr = {}
        for d in ("D0", "D1", "D3"):
            neg = [float(r[d]) for r in rows if r["seed"] == str(seed) and r["split"] == "test" and r["label"] == "neg"]
            thr[d] = float(np.quantile(neg, 0.99))
        srcs = list(range(int(s2.N_SRC * s2.DEV_FRAC), s2.N_SRC))[:40]
        with Pool(2) as p:
            for rs in p.map(task, [(seed, i, thr, fz) for i in srcs], chunksize=2):
                out += rs
    with open(HERE / "step3_evaded.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
    print("MEDIAN EVADED AMPLITUDE (grey levels; 60 = no limit found; lower is better for the defender)")
    ok = True
    for kind in ("brightness", "texture"):
        for place in ("random", "hide"):
            for area in AREAS3:
                m = {d: np.median([r["evaded_amp"] for r in out if r["kind"] == kind and r["placement"] == place
                                   and r["area"] == area and r["detector"] == d]) for d in ("D0", "D1", "D3")}
                flag = ""
                if area >= 0.005:
                    good = m["D3"] <= m["D0"] / 2
                    ok &= good
                    flag = "  ok" if good else "  FAILS half-of-D0 rule"
                print(f"  {kind:10s} {place:6s} {area*100:5.2f}%  D0={m['D0']:5.1f}  D1={m['D1']:5.1f}  D3={m['D3']:5.1f}{flag}")
    print("PREREGISTERED RULE:", "MET" if ok else "NOT MET")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--seeds", type=int, default=3)
    main(ap.parse_args().seeds)
