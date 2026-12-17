"""Step 7: white-box attacker against D3 and D5. See docs/PREREGISTRATION_STEP7.md."""
import csv, json, sys
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
import step3_adaptive as s3
import step6_blur as s6
from evidence_provenance.demo_scenario import make_scene

HERE = Path(__file__).resolve().parent
FZ2 = json.loads((HERE / "step2_frozen.json").read_text())
FZ6 = json.loads((HERE / "step6_frozen.json").read_text())


def apply_k(P, kind, amp, y, x, s, noise, q):
    if kind != "blur":
        return s3.apply(P, kind, amp, y, x, s, noise, q)
    E = P.copy()
    if amp > 0:
        E[y:y + s, x:x + s] = np.asarray(Image.fromarray(E[y:y + s, x:x + s]).filter(ImageFilter.GaussianBlur(amp / 20.0)))
    return s2.enc_dec(Image.fromarray(E), q)


def pick_region(H, W, area, rng, ens, P, kind, hide):
    if kind != "blur" or not hide:
        return s3.region(H, W, area, rng, ens, hide)
    s = max(3, int(round(np.sqrt(area * H * W))))
    h = s6.hf(P)
    cands = [(int(rng.integers(0, H - s)), int(rng.integers(0, W - s))) for _ in range(12)]
    cands.sort(key=lambda yx: h[yx[0]:yx[0] + s, yx[1]:yx[1] + s].mean())
    return cands[0] + (s,)


def task(args):
    seed, i, thr = args
    rng = np.random.default_rng([seed, i, 7])
    img = make_scene(seed * 10000 + i)
    out = []
    for c in range(2):
        cfg = s2.make_config(rng)
        M = s2.ensemble(img, cfg); P = M[0].astype(np.uint8)
        e3, br = s2.Ens(M, FZ2["block"]), s6.BlurRef(M)
        H, W, _ = P.shape
        d3 = lambda k: e3.score(k, FZ2["floor"])
        det = {"D3": d3, "D5": lambda k: max(d3(k) / FZ6["t3"], br.score(k) / FZ6["t4"])}
        for kind in ("brightness", "texture", "blur"):
            for area in s3.AREAS3:
                for place in ("random", "hide"):
                    y, x, s = pick_region(H, W, area, rng, e3, P, kind, place == "hide")
                    noise = rng.uniform(-1, 1, (s, s, 3))
                    for d, f in det.items():
                        lo, hi = 0, s3.CAP
                        if f(apply_k(P, kind, hi, y, x, s, noise, cfg["q"])) <= thr[d]:
                            best = s3.CAP
                        else:
                            for _ in range(s3.STEPS):
                                mid = (lo + hi) / 2
                                lo, hi = (mid, hi) if f(apply_k(P, kind, mid, y, x, s, noise, cfg["q"])) <= thr[d] else (lo, mid)
                            best = lo
                        out.append({"seed": seed, "kind": kind, "area": area, "placement": place, "detector": d, "evaded_amp": best})
    return out


def main(nseeds=3):
    rows = list(csv.DictReader(open(HERE / "step6_synth_scores.csv")))
    out = []
    for seed in range(nseeds):
        thr = {d: float(np.quantile([float(r[d]) for r in rows if r["seed"] == str(seed) and r["split"] == "test" and r["label"] == "neg"], 0.99)) for d in ("D3", "D5")}
        srcs = list(range(int(s2.N_SRC * s2.DEV_FRAC), s2.N_SRC))[:40]
        with Pool(2) as p:
            for rs in p.map(task, [(seed, i, thr) for i in srcs], chunksize=2):
                out += rs
    with open(HERE / "step7_evaded.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
    print("MEDIAN UNDETECTED AMPLITUDE (blur: sigma = amp/20; lower is better for the defender)")
    ok1 = ok2 = 0
    for kind in ("brightness", "texture", "blur"):
        for place in ("random", "hide"):
            for area in s3.AREAS3:
                m = {d: np.median([r["evaded_amp"] for r in out if r["kind"] == kind and r["placement"] == place and r["area"] == area and r["detector"] == d]) for d in ("D3", "D5")}
                if kind == "blur":
                    good = m["D5"] <= m["D3"]; ok2 += good
                else:
                    good = m["D5"] <= 1.25 * m["D3"]; ok1 += good
                print(f"  {kind:10s} {place:6s} {area*100:5.2f}%  D3={m['D3']:5.1f}  D5={m['D5']:5.1f}  {'ok' if good else 'worse'}")
    print(f"rule (1): {ok1} of 12 cells within 1.25x (need 10) -> {'MET' if ok1 >= 10 else 'NOT MET'}")
    print(f"rule (2): {ok2} of 6 blur cells D5 <= D3 (need 4) -> {'MET' if ok2 >= 4 else 'NOT MET'}")


if __name__ == "__main__":
    main()
