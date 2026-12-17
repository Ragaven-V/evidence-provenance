"""Step 6: blur-aware statistic D4 and fused D5. See docs/PREREGISTRATION_STEP6.md.

  python experiments/step6_blur.py pilot                       # dev honest copies only -> step6_frozen.json
  python experiments/step6_blur.py run --seeds 5 --out step6_synth [--photos DIR]
"""
import argparse, csv, json, sys
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
from evidence_provenance.demo_scenario import make_scene

HERE = Path(__file__).resolve().parent
FZ2 = json.loads((HERE / "step2_frozen.json").read_text())
BLOCK, OFFSET, FLOOR = 8, 1.0, 0.1
PHOTOS = []


def hf(a):
    g = cv2.cvtColor(a.astype(np.uint8), cv2.COLOR_RGB2GRAY).astype(np.float32)
    return np.abs(g - cv2.blur(g, (3, 3)))


class BlurRef:
    def __init__(self, M):
        L = np.log(np.stack([s2.blockmean(hf(m), BLOCK) for m in M]) + OFFSET)
        self.med, self.sd = np.median(L, axis=0), L.std(axis=0)

    def score(self, child):
        e = np.log(s2.blockmean(hf(child), BLOCK) + OFFSET)
        return float((np.maximum(0, self.med - e) / (self.sd + FLOOR)).max())


def process(args):
    seed, i = args
    rng = np.random.default_rng([seed, i])  # same stream as step 2 => identical children
    img = s2.load_photo(PHOTOS[i]) if PHOTOS else make_scene(seed * 10000 + i)
    dev = False if PHOTOS else i < int(s2.N_SRC * s2.DEV_FRAC)
    edits = s2.DEV_EDITS if dev else s2.ALL_EDITS
    recs = []
    for c in range(s2.CONFIGS_PER_SRC):
        cfg = s2.make_config(rng)
        M = s2.ensemble(img, cfg); P = M[0].astype(np.uint8)
        e3, br = s2.Ens(M, FZ2["block"]), BlurRef(M)
        kids = [("neg", t, 0.0, a) for t, a in s2.honest(img, cfg, rng)]
        for e in range(s2.EDITS_PER_CFG):
            kind, area = edits[e % len(edits)], s2.AREAS[(e // len(edits) + 2 * c) % len(s2.AREAS)]
            kids.append(("pos", kind, area, s2.edit(P, kind, area, cfg["q"], rng)))
        for label, sub, area, kid in kids:
            recs.append({"seed": seed, "src": i, "split": "dev" if dev else "test", "cfg": f"{cfg['name']}-q{cfg['q']}-{c}",
                         "label": label, "subtype": sub, "area": area,
                         "D3": e3.score(kid, FZ2["floor"]), "D4": br.score(kid)})
    return recs


def build(seeds, dev_only=False):
    n = len(PHOTOS) if PHOTOS else s2.N_SRC
    tasks = [(s, i) for s in seeds for i in range(n) if PHOTOS or not dev_only or i < int(s2.N_SRC * s2.DEV_FRAC)]
    with Pool(2) as p:
        return [r for rs in p.map(process, tasks, chunksize=4) for r in rs]


def pilot():
    rows = [r for r in build([100], True) if r["split"] == "dev" and r["label"] == "neg" and r["subtype"] != "L4"]
    fz = {"t3": float(np.quantile([r["D3"] for r in rows], 0.99)), "t4": float(np.quantile([r["D4"] for r in rows], 0.99)),
          "block": BLOCK, "offset": OFFSET, "floor": FLOOR, "from": "seed 100 dev honest L0-L3 only", "n": len(rows)}
    (HERE / "step6_frozen.json").write_text(json.dumps(fz))
    print(fz)


def tp(rs, d):
    return s2.tpr_at_fpr(np.array([r[d] for r in rs if r["label"] == "neg"]), np.array([r[d] for r in rs if r["label"] == "pos"]))[0]


def tp_type(rs, d, kind):
    neg = np.array([r[d] for r in rs if r["label"] == "neg"])
    t = np.quantile(neg, 0.99)
    ps = [r[d] for r in rs if r["label"] == "pos" and r["subtype"] == kind]
    return float(np.mean(np.array(ps) > t))


def run(nseeds, out):
    fz = json.loads((HERE / "step6_frozen.json").read_text())
    rows = build(list(range(nseeds)))
    for r in rows:
        r["D5"] = max(r["D3"] / fz["t3"], r["D4"] / fz["t4"])
    with open(HERE / f"{out}_scores.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    test = [r for r in rows if r["split"] == "test"]
    rng = np.random.default_rng(0)
    dets = ["D3", "D4", "D5"]
    per = {d: [tp([r for r in test if r["seed"] == s], d) for s in range(nseeds)] for d in dets}
    print("POOLED TPR@1%FPR (test, mean over seeds):", "  ".join(f"{d}={np.mean(per[d]):.3f}" for d in dets))
    print("Per edit type (pooled over seeds):")
    for k in s2.ALL_EDITS:
        print(f"  {k:10s}" + "  ".join(f"{d}={np.mean([tp_type([r for r in test if r['seed'] == s], d, k) for s in range(nseeds)]):.2f}" for d in dets))
    groups = []
    for s in range(nseeds):
        rs = [r for r in test if r["seed"] == s]; srcs = sorted({r["src"] for r in rs})
        groups.append((srcs, {k: [r for r in rs if r["src"] == k] for k in srcs}))
    diffs = []
    for _ in range(500):
        a = []
        for srcs, g in groups:
            rs = [r for k in rng.choice(srcs, len(srcs)) for r in g[k]]
            a.append(tp_type(rs, "D5", "blur") - tp_type(rs, "D3", "blur"))
        diffs.append(np.mean(a))
    md = np.mean([tp_type([r for r in test if r["seed"] == s], "D5", "blur") - tp_type([r for r in test if r["seed"] == s], "D3", "blur") for s in range(nseeds)])
    ci = np.percentile(diffs, [2.5, 97.5])
    print(f"BLUR TPR D5 - D3: {md:+.3f}  95% CI [{ci[0]:+.3f}, {ci[1]:+.3f}]")
    print(f"POOLED D5 - D3: {np.mean(per['D5']) - np.mean(per['D3']):+.3f}")
    thr = {d: np.quantile([r[d] for r in test if r["label"] == "neg"], 0.99) for d in dets}
    print("Honest classes above threshold:")
    for L in ("L0", "L1", "L2", "L3", "L4"):
        ng = [r for r in test if r["label"] == "neg" and r["subtype"] == L]
        print(f"  {L} n={len(ng)}  " + "  ".join(f"{d}={np.mean([r[d] > thr[d] for r in ng]):.3f}" for d in dets))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["pilot", "run"]); ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--photos"); ap.add_argument("--out", default="step6_synth")
    a = ap.parse_args()
    if a.photos:
        PHOTOS = sorted(str(q) for q in Path(a.photos).iterdir() if q.suffix.lower() in (".jpg", ".jpeg", ".png"))
    pilot() if a.cmd == "pilot" else run(a.seeds, a.out)
