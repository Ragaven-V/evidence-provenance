"""Step 2: calibrated per-block test (D3) against three baselines. See docs/PREREGISTRATION_STEP2.md.

  python experiments/step2_calibrated.py tune              # dev data only, writes experiments/step2_frozen.json
  python experiments/step2_calibrated.py run --seeds 5     # uses frozen constants; writes CSV + summary
"""
import argparse, io, json, sys
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.transforms import RESAMPLE, _geometry

HERE = Path(__file__).resolve().parent
FROZEN = HERE / "step2_frozen.json"
AREAS = [0.001, 0.0025, 0.005, 0.01, 0.02, 0.05]
DEV_EDITS = ["noise", "brightness"]
ALL_EDITS = ["noise", "brightness", "blur", "copymove"]
N_SRC, DEV_FRAC, CONFIGS_PER_SRC, EDITS_PER_CFG = 100, 0.4, 4, 8
PHOTOS = []   # real-photo mode (step 4): list of image paths; every photo is a TEST source, none is used for tuning
OUT = "step2"


def load_photo(path):
    from PIL import ImageOps
    im = ImageOps.exif_transpose(Image.open(path)).convert("RGB")
    return ImageOps.fit(im, (640, 480), Image.LANCZOS)


def enc_dec(img, q, sub=2):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=int(q), subsampling=sub)
    out = Image.open(io.BytesIO(buf.getvalue())); out.load()
    return np.asarray(out.convert("RGB"))


def make_config(rng):
    q = int(rng.choice([50, 75, 90, 95]))
    if rng.random() < 0.5:
        return {"name": "resize", "q": q, "p": {"width": 320, "height": 240,
                "resample": str(rng.choice(["lanczos", "bicubic", "bilinear"]))}}
    l, t = int(rng.integers(0, 120)), int(rng.integers(0, 100))
    return {"name": "crop", "q": q, "p": {"left": l, "top": t, "right": l + 400, "bottom": t + 320}}


def geo(img, cfg, resample=None):
    p = dict(cfg["p"])
    if resample and cfg["name"] == "resize":
        p["resample"] = resample
    return _geometry(img, cfg["name"], p)


def ensemble(img, cfg):
    """Plausible pipelines. Member 0 is exactly the declared one."""
    q = cfg["q"]
    if cfg["name"] == "resize":
        rs = [cfg["p"]["resample"]] + [r for r in ("lanczos", "bicubic", "bilinear") if r != cfg["p"]["resample"]]
        qs = [q] + [x for x in (q - 2, q + 2) if 1 <= x <= 100]
    else:
        rs = [None]
        qs = [q] + [x for x in range(q - 3, q + 4) if x != q and 1 <= x <= 100]
    mem = []
    for r in rs:
        g = geo(img, cfg, r)
        for qq in qs:
            for sub in (2, 0):
                mem.append(enc_dec(g, qq, sub))
    return np.stack(mem).astype(np.int16)


def honest(img, cfg, rng):
    q, out = cfg["q"], []
    g = geo(img, cfg)
    out.append(("L0", enc_dec(g, q)))
    if cfg["name"] == "resize":
        other = rng.choice([r for r in RESAMPLE if r != cfg["p"]["resample"]])
        out.append(("L1", enc_dec(geo(img, cfg, str(other)), q)))
    dq = int(rng.choice([-5, -4, -3, -2, -1, 1, 2, 3, 4, 5]))
    out.append(("L2", enc_dec(g, min(98, max(30, q + dq)))))
    out.append(("L3", enc_dec(g, q, 0)))
    a = np.asarray(img.convert("RGB"))
    if cfg["name"] == "resize":
        interp = int(rng.choice([cv2.INTER_LINEAR, cv2.INTER_CUBIC, cv2.INTER_AREA]))
        s = cv2.resize(a, (cfg["p"]["width"], cfg["p"]["height"]), interpolation=interp)
    else:
        p = cfg["p"]; s = a[p["top"]:p["bottom"], p["left"]:p["right"]]
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(np.ascontiguousarray(s), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, q])
    out.append(("L4", cv2.cvtColor(cv2.imdecode(buf, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)))
    return out


def edit(P, kind, area, q, rng):
    H, W, _ = P.shape
    s = max(3, int(round(np.sqrt(area * H * W))))
    y, x = int(rng.integers(0, H - s)), int(rng.integers(0, W - s))
    E = P.copy()
    if kind == "noise":
        E[y:y+s, x:x+s] = rng.integers(0, 256, (s, s, 3), dtype=np.uint8)
    elif kind == "brightness":
        E[y:y+s, x:x+s] = np.clip(E[y:y+s, x:x+s].astype(np.int16) + int(rng.choice([-25, 25])), 0, 255).astype(np.uint8)
    elif kind == "blur":
        reg = Image.fromarray(E[y:y+s, x:x+s]).filter(ImageFilter.GaussianBlur(2))
        E[y:y+s, x:x+s] = np.asarray(reg)
    elif kind == "copymove":
        for _ in range(30):
            y2, x2 = int(rng.integers(0, H - s)), int(rng.integers(0, W - s))
            if abs(y2 - y) >= s or abs(x2 - x) >= s:
                break
        E[y:y+s, x:x+s] = P[y2:y2+s, x2:x2+s]
    return enc_dec(Image.fromarray(E), q)  # adaptive: re-encoded at the declared quality


# ---- detectors -------------------------------------------------------------
def d0(child, P):  # shipped rule's main criterion: fraction of pixels differing by > 40
    return float((np.abs(child.astype(np.int16) - P.astype(np.int16)).max(axis=2) > 40).mean())


def d1(child, P):  # exact reproduction: fraction of pixels differing at all
    return float((child != P).any(axis=2).mean())


def d2(child, block=16):  # blind noise-level inconsistency, no parent
    g = cv2.cvtColor(child, cv2.COLOR_RGB2GRAY)
    n = g.astype(np.float32) - cv2.medianBlur(g, 3).astype(np.float32)
    hb, wb = g.shape[0] // block, g.shape[1] // block
    sd = n[:hb*block, :wb*block].reshape(hb, block, wb, block).std(axis=(1, 3))
    ls = np.log(sd + 0.05)
    mad = np.median(np.abs(ls - np.median(ls))) + 1e-3
    return float(np.abs(ls - np.median(ls)).max() / mad)


def blockmean(a, bl):
    hb, wb = a.shape[-2] // bl, a.shape[-1] // bl
    return a[..., :hb*bl, :wb*bl].reshape(*a.shape[:-2], hb, bl, wb, bl).mean(axis=(-3, -1))


class Ens:
    def __init__(self, M, block):
        self.M, self.block = M, block
        self.s = blockmean(np.abs(M - M[0]).max(axis=3).astype(np.float32), block).mean(axis=0)

    def score(self, child, floor):
        d = np.abs(self.M - child.astype(np.int16)).max(axis=3).astype(np.float32)
        r = blockmean(d, self.block).min(axis=0)
        return float((r / (self.s + floor)).max())


# ---- dataset ----------------------------------------------------------------
def process(args):
    seed, i, grid = args  # grid: list of (block, floor) to score for D3
    rng = np.random.default_rng([seed, i])
    img = load_photo(PHOTOS[i]) if PHOTOS else make_scene(seed * 10000 + i)
    dev = False if PHOTOS else i < int(N_SRC * DEV_FRAC)
    edits = DEV_EDITS if dev else ALL_EDITS
    recs = []
    for c in range(CONFIGS_PER_SRC):
        cfg = make_config(rng)
        M = ensemble(img, cfg)
        P = M[0].astype(np.uint8)
        ens = {b: Ens(M, b) for b in sorted({g[0] for g in grid})}
        kids = [("neg", t, 0.0, a) for t, a in honest(img, cfg, rng)]
        for e in range(EDITS_PER_CFG):
            kind, area = edits[e % len(edits)], AREAS[(e // len(edits) + 2 * c) % len(AREAS)]
            kids.append(("pos", kind, area, edit(P, kind, area, cfg["q"], rng)))
        for label, sub, area, kid in kids:
            rec = {"seed": seed, "src": i, "split": "dev" if dev else "test", "cfg": f"{cfg['name']}-q{cfg['q']}-{c}",
                   "label": label, "subtype": sub, "area": area, "D0": d0(kid, P), "D1": d1(kid, P), "D2": d2(kid)}
            for (b, f) in grid:
                rec[f"D3_{b}_{f}"] = ens[b].score(kid, f)
            recs.append(rec)
    return recs


def build(seeds, grid, only_dev=False):
    tasks = [(s, i, grid) for s in seeds for i in range(N_SRC) if (i < int(N_SRC * DEV_FRAC) or not only_dev)]
    with Pool(2) as p:
        res = p.map(process, tasks, chunksize=4)
    return [r for rs in res for r in rs]


def tpr_at_fpr(neg, pos, fpr=0.01):
    thr = np.quantile(neg, 1 - fpr)
    return float((pos > thr).mean()), float(thr)


def summarise(rows, split, cols):
    import collections
    out = {}
    for c in cols:
        neg = np.array([r[c] for r in rows if r["split"] == split and r["label"] == "neg"])
        pos = np.array([r[c] for r in rows if r["split"] == split and r["label"] == "pos"])
        out[c] = tpr_at_fpr(neg, pos)[0]
    return out


def tune():
    grid = [(b, f) for b in (8, 16) for f in (0.25, 0.5, 1.0, 2.0)]
    rows = build([100], grid, only_dev=True)
    # tuning data uses honest L0-L3 only (L4 is held out of every tuning step)
    rows = [r for r in rows if r["subtype"] != "L4"]
    cols = ["D0", "D1", "D2"] + [f"D3_{b}_{f}" for b, f in grid]
    res = summarise(rows, "dev", cols)
    for c in cols:
        print(f"{c:12s} dev TPR@1%FPR = {res[c]:.3f}")
    best = max((c for c in cols if c.startswith("D3")), key=lambda c: res[c])
    _, b, f = best.split("_")
    FROZEN.write_text(json.dumps({"block": int(b), "floor": float(f), "dev_tpr": res[best], "tuned_on": "seed 100 dev only"}))
    print("frozen:", best)


def run(nseeds):
    fz = json.loads(FROZEN.read_text())
    key = f"D3_{fz['block']}_{fz['floor']}"
    rows = build(list(range(nseeds)), [(fz["block"], fz["floor"])])
    for r in rows:
        r["D3"] = r.pop(key)
    import csv
    with open(HERE / f"{OUT}_scores.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    report(rows, nseeds)


def report(rows, nseeds):
    dets = ["D0", "D1", "D2", "D3"]
    test = [r for r in rows if r["split"] == "test"]
    rng = np.random.default_rng(0)
    # primary: oracle-threshold TPR at 1% FPR on test negatives, per seed, mean over seeds
    per = {d: [] for d in dets}
    for s in range(nseeds):
        rs = [r for r in test if r["seed"] == s]
        for d in dets:
            neg = np.array([r[d] for r in rs if r["label"] == "neg"]); pos = np.array([r[d] for r in rs if r["label"] == "pos"])
            per[d].append(tpr_at_fpr(neg, pos)[0])
    print("PRIMARY  TPR@1%FPR (test, mean over seeds):")
    for d in dets:
        print(f"  {d}: {np.mean(per[d]):.3f}  (per seed {np.round(per[d], 3).tolist()})")
    # cluster bootstrap over source images, within each seed
    by_seed = []
    for s in range(nseeds):
        rs = [r for r in test if r["seed"] == s]
        srcs = sorted({r["src"] for r in rs})
        by_seed.append((srcs, {k: [r for r in rs if r["src"] == k] for k in srcs}))
    def boot_diff(a, b):
        diffs = []
        for _ in range(500):
            ta, tb = [], []
            for srcs, grp in by_seed:
                pick = rng.choice(srcs, len(srcs))
                rs = [r for k in pick for r in grp[k]]
                for d, store in ((a, ta), (b, tb)):
                    neg = np.array([r[d] for r in rs if r["label"] == "neg"]); pos = np.array([r[d] for r in rs if r["label"] == "pos"])
                    store.append(tpr_at_fpr(neg, pos)[0])
            diffs.append(np.mean(ta) - np.mean(tb))
        return np.mean(per[a]) - np.mean(per[b]), np.percentile(diffs, [2.5, 97.5])
    for b in ("D0", "D1"):
        m, ci = boot_diff("D3", b)
        print(f"  D3 - {b}: {m:+.3f}  95% CI [{ci[0]:+.3f}, {ci[1]:+.3f}]")
    m0, ci0 = boot_diff("D3", "D0")
    m1, _ = boot_diff("D3", "D1")
    go = m0 >= 0.05 and ci0[0] > 0 and m1 >= -0.02
    print("GO" if go else "NO-GO", "(rule from docs/PREREGISTRATION_STEP2.md)")
    print("\nPer edit area (pooled over seeds, oracle thresholds):")
    neg_thr = {d: np.quantile([r[d] for r in test if r["label"] == "neg"], 0.99) for d in dets}
    for a in AREAS:
        pos = [r for r in test if r["label"] == "pos" and r["area"] == a]
        print(f"  {a*100:5.2f}%  " + "  ".join(f"{d}={np.mean([r[d] > neg_thr[d] for r in pos]):.2f}" for d in dets))
    print("\nPer edit type:")
    for k in ALL_EDITS:
        pos = [r for r in test if r["label"] == "pos" and r["subtype"] == k]
        print(f"  {k:10s}" + "  ".join(f"{d}={np.mean([r[d] > neg_thr[d] for r in pos]):.2f}" for d in dets))
    print("\nNegatives: share above the oracle threshold, by honest class (should be ~1% overall):")
    for L in ("L0", "L1", "L2", "L3", "L4"):
        ng = [r for r in test if r["label"] == "neg" and r["subtype"] == L]
        print(f"  {L}  n={len(ng)}  " + "  ".join(f"{d}={np.mean([r[d] > neg_thr[d] for r in ng]):.3f}" for d in dets))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["tune", "run"]); ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--photos"); ap.add_argument("--out", default="step2")
    a = ap.parse_args()
    OUT = a.out
    if a.photos:
        PHOTOS = sorted(str(q) for q in Path(a.photos).iterdir() if q.suffix.lower() in (".jpg", ".jpeg", ".png"))
        N_SRC = len(PHOTOS)
    tune() if a.cmd == "tune" else run(a.seeds)
