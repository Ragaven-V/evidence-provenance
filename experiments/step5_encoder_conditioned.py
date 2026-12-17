"""Step 5: encoder-conditioned ensemble (D3b) vs D3. See docs/PREREGISTRATION_STEP5.md.

  python experiments/step5_encoder_conditioned.py tune
  python experiments/step5_encoder_conditioned.py run --seeds 5 [--photos DIR] --out step5_synth
  python experiments/step5_encoder_conditioned.py attack --scores step5_synth --seeds 3
"""
import argparse, csv, io, json, sys
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageFilter, JpegImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
import step3_adaptive as s3
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.transforms import RESAMPLE

HERE = Path(__file__).resolve().parent
FZ = json.loads((HERE / "step2_frozen.json").read_text())  # D3 constants (block 8, floor 1.0)
FLOORS = [0.25, 0.5, 1.0, 2.0, 4.0]
PHOTOS = []


def enc_b(img, q, sub=2):
    buf = io.BytesIO(); img.save(buf, "JPEG", quality=int(q), subsampling=sub)
    b = buf.getvalue(); o = Image.open(io.BytesIO(b)); o.load()
    return np.asarray(o.convert("RGB")), b


_REF = {}
def estimate(b):
    """Quality (nearest standard table) and chroma subsampling read from the JPEG bytes."""
    if not _REF:
        for q in range(1, 101):
            im = Image.open(io.BytesIO(enc_b(Image.new("RGB", (16, 16)), q)[1]))
            _REF[q] = np.concatenate([np.array(im.quantization[k]) for k in sorted(im.quantization)[:2]])
    im = Image.open(io.BytesIO(b))
    t = np.concatenate([np.array(im.quantization[k]) for k in sorted(im.quantization)[:2]])
    qh = min(_REF, key=lambda q: np.abs(_REF[q] - t).sum())
    sh = 2 if JpegImagePlugin.get_sampling(im) == 2 else 0
    return qh, sh


def ens_b(img, cfg, qh, sh):
    rs = [cfg["p"]["resample"]] + [r for r in ("lanczos", "bicubic", "bilinear") if r != cfg["p"]["resample"]] if cfg["name"] == "resize" else [None]
    return np.stack([enc_b(s2.geo(img, cfg, r), qh, sh)[0] for r in rs]).astype(np.int16)


def honest_b(img, cfg, rng):
    q, g, out = cfg["q"], s2.geo(img, cfg), []
    out.append(("L0",) + enc_b(g, q))
    if cfg["name"] == "resize":
        other = str(rng.choice([r for r in RESAMPLE if r != cfg["p"]["resample"]]))
        out.append(("L1",) + enc_b(s2.geo(img, cfg, other), q))
    out.append(("L2",) + enc_b(g, min(98, max(30, q + int(rng.choice([-5, -4, -3, -2, -1, 1, 2, 3, 4, 5]))))))
    out.append(("L3",) + enc_b(g, q, 0))
    a = np.asarray(img.convert("RGB"))
    if cfg["name"] == "resize":
        s = cv2.resize(a, (cfg["p"]["width"], cfg["p"]["height"]), interpolation=int(rng.choice([cv2.INTER_LINEAR, cv2.INTER_CUBIC, cv2.INTER_AREA])))
    else:
        p = cfg["p"]; s = a[p["top"]:p["bottom"], p["left"]:p["right"]]
    ok, buf = cv2.imencode(".jpg", cv2.cvtColor(np.ascontiguousarray(s), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, q])
    out.append(("L4", cv2.cvtColor(cv2.imdecode(buf, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB), buf.tobytes()))
    return out


def edit_b(P, kind, area, q, rng):
    H, W, _ = P.shape
    s = max(3, int(round(np.sqrt(area * H * W))))
    y, x = int(rng.integers(0, H - s)), int(rng.integers(0, W - s))
    E = P.copy()
    if kind == "noise":
        E[y:y+s, x:x+s] = rng.integers(0, 256, (s, s, 3), dtype=np.uint8)
    elif kind == "brightness":
        E[y:y+s, x:x+s] = np.clip(E[y:y+s, x:x+s].astype(np.int16) + int(rng.choice([-25, 25])), 0, 255).astype(np.uint8)
    elif kind == "blur":
        E[y:y+s, x:x+s] = np.asarray(Image.fromarray(E[y:y+s, x:x+s]).filter(ImageFilter.GaussianBlur(2)))
    elif kind == "copymove":
        for _ in range(30):
            y2, x2 = int(rng.integers(0, H - s)), int(rng.integers(0, W - s))
            if abs(y2 - y) >= s or abs(x2 - x) >= s:
                break
        E[y:y+s, x:x+s] = P[y2:y2+s, x2:x2+s]
    return enc_b(Image.fromarray(E), q)


def process(args):
    seed, i, floors, dev_only = args
    rng = np.random.default_rng([seed, i, 5])
    img = s2.load_photo(PHOTOS[i]) if PHOTOS else make_scene(seed * 10000 + i)
    dev = False if PHOTOS else i < int(s2.N_SRC * s2.DEV_FRAC)
    edits = s2.DEV_EDITS if dev else s2.ALL_EDITS
    recs = []
    for c in range(s2.CONFIGS_PER_SRC):
        cfg = s2.make_config(rng)
        M = s2.ensemble(img, cfg); P = M[0].astype(np.uint8)
        e3 = s2.Ens(M, FZ["block"])
        cache = {}
        kids = [("neg", t, 0.0, a, b) for t, a, b in honest_b(img, cfg, rng)]
        for e in range(s2.EDITS_PER_CFG):
            kind, area = edits[e % len(edits)], s2.AREAS[(e // len(edits) + 2 * c) % len(s2.AREAS)]
            a, b = edit_b(P, kind, area, cfg["q"], rng)
            kids.append(("pos", kind, area, a, b))
        for label, sub, area, arr, b in kids:
            qh, sh = estimate(b)
            if (qh, sh) not in cache:
                cache[(qh, sh)] = s2.Ens(ens_b(img, cfg, qh, sh), 8)
            rec = {"seed": seed, "src": i, "split": "dev" if dev else "test", "cfg": f"{cfg['name']}-q{cfg['q']}-{c}",
                   "label": label, "subtype": sub, "area": area, "qh": qh, "q_decl": cfg["q"],
                   "D0": s2.d0(arr, P), "D3": e3.score(arr, FZ["floor"])}
            for f in floors:
                rec[f"D3b_{f}"] = cache[(qh, sh)].score(arr, f)
            recs.append(rec)
    return recs


def build(seeds, floors, dev_only=False):
    n = len(PHOTOS) if PHOTOS else s2.N_SRC
    tasks = [(s, i, floors, dev_only) for s in seeds for i in range(n) if (PHOTOS or not dev_only or i < int(s2.N_SRC * s2.DEV_FRAC))]
    with Pool(2) as p:
        return [r for rs in p.map(process, tasks, chunksize=4) for r in rs]


def tune():
    rows = [r for r in build([100], FLOORS, True) if r["split"] == "dev" and r["subtype"] != "L4"]
    best, res = None, {}
    for c in ["D3"] + [f"D3b_{f}" for f in FLOORS]:
        neg = np.array([r[c] for r in rows if r["label"] == "neg"]); pos = np.array([r[c] for r in rows if r["label"] == "pos"])
        res[c] = s2.tpr_at_fpr(neg, pos)[0]; print(f"{c:10s} dev TPR@1%FPR = {res[c]:.3f}")
    best = max((c for c in res if c.startswith("D3b")), key=lambda c: res[c])
    (HERE / "step5_frozen.json").write_text(json.dumps({"floor": float(best.split("_")[1]), "dev_tpr": res[best], "tuned_on": "seed 100 dev only"}))
    print("frozen:", best)


def run(nseeds, out):
    fl = json.loads((HERE / "step5_frozen.json").read_text())["floor"]
    rows = build(list(range(nseeds)), [fl])
    for r in rows:
        r["D3b"] = r.pop(f"D3b_{fl}")
    with open(HERE / f"{out}_scores.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    report(rows, nseeds)


def report(rows, nseeds):
    dets = ["D0", "D3", "D3b"]
    test = [r for r in rows if r["split"] == "test"]
    rng = np.random.default_rng(0)
    def tp(rs, d):
        return s2.tpr_at_fpr(np.array([r[d] for r in rs if r["label"] == "neg"]), np.array([r[d] for r in rs if r["label"] == "pos"]))[0]
    per = {d: [tp([r for r in test if r["seed"] == s], d) for s in range(nseeds)] for d in dets}
    print("PRIMARY TPR@1%FPR (test, mean over seeds):")
    for d in dets:
        print(f"  {d}: {np.mean(per[d]):.3f}  (per seed {np.round(per[d], 3).tolist()})")
    groups = []
    for s in range(nseeds):
        rs = [r for r in test if r["seed"] == s]; srcs = sorted({r["src"] for r in rs})
        groups.append((srcs, {k: [r for r in rs if r["src"] == k] for k in srcs}))
    diffs = []
    for _ in range(500):
        a, b = [], []
        for srcs, g in groups:
            rs = [r for k in rng.choice(srcs, len(srcs)) for r in g[k]]
            a.append(tp(rs, "D3b")); b.append(tp(rs, "D3"))
        diffs.append(np.mean(a) - np.mean(b))
    m = np.mean(per["D3b"]) - np.mean(per["D3"]); ci = np.percentile(diffs, [2.5, 97.5])
    print(f"  D3b - D3: {m:+.3f}  95% CI [{ci[0]:+.3f}, {ci[1]:+.3f}]")
    thr = {d: np.quantile([r[d] for r in test if r["label"] == "neg"], 0.99) for d in dets}
    print("Per edit type (pooled oracle thresholds):")
    for k in s2.ALL_EDITS:
        ps = [r for r in test if r["label"] == "pos" and r["subtype"] == k]
        print(f"  {k:10s}" + "  ".join(f"{d}={np.mean([r[d] > thr[d] for r in ps]):.2f}" for d in dets))
    print("Honest classes above threshold:")
    for L in ("L0", "L1", "L2", "L3", "L4"):
        ng = [r for r in test if r["label"] == "neg" and r["subtype"] == L]
        print(f"  {L} n={len(ng)}  " + "  ".join(f"{d}={np.mean([r[d] > thr[d] for r in ng]):.3f}" for d in dets))
    ok = [r for r in test if r["label"] == "neg" and r["subtype"] in ("L0", "L1", "L3", "L4")]
    print(f"Quality read from file equals declared (L0, L1, L3, L4): {np.mean([r['qh'] == r['q_decl'] for r in ok]):.3f}")


def atk(args):
    seed, i, thr, fl = args
    rng = np.random.default_rng([seed, i, 3])
    img = make_scene(seed * 10000 + i)
    out = []
    for c in range(2):
        cfg = s2.make_config(rng)
        M = s2.ensemble(img, cfg); P = M[0].astype(np.uint8)
        e3 = s2.Ens(M, FZ["block"]); eb = s2.Ens(ens_b(img, cfg, cfg["q"], 2), 8)
        H, W, _ = P.shape
        det = {"D3": lambda k: e3.score(k, FZ["floor"]), "D3b": lambda k: eb.score(k, fl)}
        for kind in ("brightness", "texture"):
            for area in s3.AREAS3:
                for place in ("random", "hide"):
                    y, x, s = s3.region(H, W, area, rng, e3, place == "hide")
                    noise = rng.uniform(-1, 1, (s, s, 3))
                    for d, f in det.items():
                        lo, hi = 0, s3.CAP
                        if f(s3.apply(P, kind, hi, y, x, s, noise, cfg["q"])) <= thr[d]:
                            best = s3.CAP
                        else:
                            for _ in range(s3.STEPS):
                                mid = (lo + hi) / 2
                                lo, hi = (mid, hi) if f(s3.apply(P, kind, mid, y, x, s, noise, cfg["q"])) <= thr[d] else (lo, mid)
                            best = lo
                        out.append({"seed": seed, "kind": kind, "area": area, "placement": place, "detector": d, "evaded_amp": best})
    return out


def attack(scores, nseeds):
    fl = json.loads((HERE / "step5_frozen.json").read_text())["floor"]
    rows = list(csv.DictReader(open(HERE / f"{scores}_scores.csv")))
    out = []
    for seed in range(nseeds):
        thr = {d: float(np.quantile([float(r[d]) for r in rows if r["seed"] == str(seed) and r["split"] == "test" and r["label"] == "neg"], 0.99)) for d in ("D3", "D3b")}
        srcs = list(range(int(s2.N_SRC * s2.DEV_FRAC), s2.N_SRC))[:40]
        with Pool(2) as p:
            for rs in p.map(atk, [(seed, i, thr, fl) for i in srcs], chunksize=2):
                out += rs
    print("MEDIAN UNDETECTED AMPLITUDE (lower is better):")
    wins = 0
    for kind in ("brightness", "texture"):
        for place in ("random", "hide"):
            for area in s3.AREAS3:
                m = {d: np.median([r["evaded_amp"] for r in out if r["kind"] == kind and r["placement"] == place and r["area"] == area and r["detector"] == d]) for d in ("D3", "D3b")}
                w = m["D3b"] <= 0.75 * m["D3"]; wins += w
                print(f"  {kind:10s} {place:6s} {area*100:5.2f}%  D3={m['D3']:5.1f}  D3b={m['D3b']:5.1f}  {'win' if w else ''}")
    print(f"cells where D3b <= 0.75 x D3: {wins} of 12 (rule (b) needs 8)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["tune", "run", "attack"]); ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--photos"); ap.add_argument("--out", default="step5_synth"); ap.add_argument("--scores", default="step5_synth")
    a = ap.parse_args()
    if a.photos:
        PHOTOS = sorted(str(q) for q in Path(a.photos).iterdir() if q.suffix.lower() in (".jpg", ".jpeg", ".png"))
    {"tune": tune, "run": lambda: run(a.seeds, a.out), "attack": lambda: attack(a.scores, a.seeds)}[a.cmd]()
