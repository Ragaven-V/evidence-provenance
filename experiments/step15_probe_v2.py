"""Step 15: calibration probe, version 2 (DP2). See docs/PREREGISTRATION_STEP15.md.

Version 1 counted how far a predicted coefficient lies outside the child's quantisation bin in quantisation STEPS, with bin edges
widened by the probe's worst misfits. At low JPEG quality that tolerates about one step per coefficient. Version 2 keeps the true
bins (they tile the line, one parameter for the quantiser's rounding point) and counts the distance outside a bin in units of the
MODEL ERROR, which is measured per frequency on the probe.

  python experiments/step15_probe_v2.py run --split dev --photos DIR
  python experiments/step15_probe_v2.py freeze --stat NAME
  python experiments/step15_probe_v2.py run --split test
  python experiments/step15_probe_v2.py report
  python experiments/step15_probe_v2.py attack
"""
import argparse, csv, json, sys, tempfile
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from scipy.fft import idctn
from scipy.stats import beta

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
import step13_probe as P
import step14_attack_probe as A14
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.transforms import estimate_jpeg_quality

HERE = Path(__file__).resolve().parent
FROZEN = HERE / "step15_frozen.json"
SEED = 500                                   # fresh synthetic scenes; steps 13 and 14 used seed 400
SPLITS = {"syn": {"dev": range(0, 60), "test": range(60, 150)}, "photo": {"dev": range(0, 24)}}   # photos: DEV only in this step
SIGMA_FLOOR, ACTIVE, MIN_ACTIVE = 0.3, 0.75, 100
FIT = {"fixed_rounds": 1, "free_rounds": 2, "relax": 1.0}      # version-2 fit schedule (chosen on DEV; see Amendment 1)
WITH_DP1 = True
STATS = ["L2", "MAX", "L2c2", "L2c3", "L2w2", "L2w3", "L2e05", "L2e1", "L2e2", "L2c2e1", "L2c2w2"]


def source(domain, i):
    return make_scene(SEED * 10000 + i) if domain == "syn" else s2.load_photo(P.PHOTOS[i])


# ---- version 2 fit ---------------------------------------------------------------------------
def rounding_point(D, Cq, q):
    """Where the tool's quantiser rounds, as a fraction of a step (0.5 = round to nearest).

    Chosen as the value b for which floor(|prediction| / step + b) agrees most often with the level stored in the file.
    (A median of the in-bin position is biased: coefficients cluster towards zero inside a bin.)
    """
    Q = np.broadcast_to(q, Cq.shape)
    m = (Q >= 4.0) & (np.abs(D) > 0.25 * Q)
    if m.sum() < 2000:
        return 0.5
    x, lev = np.abs(D[m]) / Q[m], np.abs(Cq[m]) / Q[m]
    grid = np.arange(0.30, 0.701, 0.01)
    agree = [float(np.mean(np.floor(x + b) == np.rint(lev))) for b in grid]
    best = max(agree)
    near = [b for b, a in zip(grid, agree) if a >= best - 0.002]      # flat top: take its middle
    return float(np.round((near[0] + near[-1]) / 2, 3))


def tile_bins(Cq, q, b):
    """Quantisation bins that tile the line: a positive level n covers [n - b, n + 1 - b) steps; zero covers (-(1 - b), 1 - b)."""
    lo = np.where(Cq > 0, Cq - b * q, np.where(Cq < 0, Cq - (1 - b) * q, -(1 - b) * q))
    hi = np.where(Cq > 0, Cq + (1 - b) * q, np.where(Cq < 0, Cq + b * q, (1 - b) * q))
    return lo, hi


def outside(D, Cq, q, b):
    lo, hi = tile_bins(Cq, q, b)
    return np.maximum(0.0, np.maximum(lo - D, D - hi))


def model_error(D, d, q):
    """Per-frequency scale of the prediction error, from how far probe predictions fall outside their bins.

    For a coefficient placed uniformly inside its bin, E[distance outside] = E[error^2] / q, so sigma^2 = q * mean(distance).
    Only active coefficients are used; frequencies with too few take the largest measured value.
    """
    act = np.abs(D) > ACTIVE * q
    n = act.sum(axis=(0, 1))
    s2_ = q * np.where(act, d, 0.0).sum(axis=(0, 1)) / np.maximum(n, 1)
    sig = np.sqrt(np.maximum(s2_, SIGMA_FLOOR ** 2))
    ok = n >= MIN_ACTIVE
    sig[~ok] = sig[ok].max() if ok.any() else 1.0
    return sig


def fit2(probe_rgb, probe_out_path):
    Cq, q = P.read_luma(probe_out_path)
    PY = probe_rgb.astype(np.float64) @ P.LUMA - 128.0
    T = P.from_blocks(idctn(Cq, axes=(2, 3), norm="ortho"))
    ixh, ixv = P._taps(P.W_IN, P.W_OUT, P.PRM["R"]), P._taps(P.H_IN, P.H_OUT, P.PRM["R"])
    Av = np.zeros((P.H_OUT, P.H_IN))
    for i in range(P.H_OUT):
        Av[i, i * P.H_IN // P.H_OUT:(i + 1) * P.H_IN // P.H_OUT] = P.H_OUT / P.H_IN
    b, model = 0.5, None
    for it in range(FIT["fixed_rounds"] + FIT["free_rounds"] + 1):
        Av, Ah = P._als(PY, T, Av, ixh, ixv, P.PRM["als_rounds"] if it == 0 else 1, P.PRM["lam"])
        ch = P._channels(probe_rgb, Av, Ah)
        X = np.concatenate([ch.reshape(-1, 3), np.ones((P.H_OUT * P.W_OUT, 1))], axis=1)
        g = np.linalg.lstsq(X, T.reshape(-1), rcond=None)[0]
        model = {"Av": Av, "Ah": Ah, "g": g, "q": q}
        D = P.dct_blocks(P.predict(model, probe_rgb))
        if it >= FIT["fixed_rounds"]:          # first let the fit settle with round-to-nearest bins, then measure the rounding point
            b = rounding_point(D, Cq, q)
        lo, hi = tile_bins(Cq, q, b)
        T = P.from_blocks(idctn(D + FIT.get("relax", 1.0) * (np.clip(D, lo, hi) - D), axes=(2, 3), norm="ortho"))   # move towards the bins
    model["b"] = b
    model["sigma"] = model_error(D, outside(D, Cq, q, b), q)
    return model


def _pool(B2, k):
    return float(np.sqrt(cv2.blur(B2.astype(np.float32), (k, k), borderType=cv2.BORDER_REFLECT).max()))


def stats2(model, D, child_path):
    """All candidate statistics for one child. D = block DCT of the predicted luma for the parent."""
    Cq, q = P.read_luma(child_path)
    if q.shape != model["q"].shape or not np.array_equal(q, model["q"]):
        return {k: 1e6 for k in STATS}
    d = outside(D, Cq, q, model["b"])
    z = d / model["sigma"]
    act = np.sqrt((D[..., 1:, :] ** 2).mean(axis=(2, 3)) * 0 + (D ** 2).mean(axis=(2, 3)))[..., None, None]   # block activity (RMS coefficient)
    out = {}
    B2 = (z ** 2).sum(axis=(2, 3))
    out["L2"], out["MAX"] = float(np.sqrt(B2.max())), float(z.max())
    for c in (2, 3):
        Bc = (np.maximum(0, z - c) ** 2).sum(axis=(2, 3))
        out[f"L2c{c}"] = float(np.sqrt(Bc.max()))
        if c == 2:
            out["L2c2w2"] = _pool(Bc, 2)
    out["L2w2"], out["L2w3"] = _pool(B2, 2), _pool(B2, 3)
    for name, eps in (("L2e05", 0.005), ("L2e1", 0.01), ("L2e2", 0.02)):
        ze = d / (model["sigma"] + eps * act)
        out[name] = float(np.sqrt((ze ** 2).sum(axis=(2, 3)).max()))
        if name == "L2e1":
            out["L2c2e1"] = float(np.sqrt((np.maximum(0, ze - 2) ** 2).sum(axis=(2, 3)).max()))
    return out


def apply_texture(mid, area, amp, rng):
    H, W, _ = mid.shape
    s = max(3, int(round(np.sqrt(area * H * W))))
    y, x = int(rng.integers(0, H - s)), int(rng.integers(0, W - s))
    E = mid.copy()
    E[y:y + s, x:x + s] = np.clip(np.rint(E[y:y + s, x:x + s].astype(np.float32) + amp * rng.uniform(-1, 1, (s, s, 3))), 0, 255).astype(np.uint8)
    return E


def process(args):
    domain, split, i = args
    rng = np.random.default_rng([SEED, i, 15, 0 if domain == "syn" else 1])
    img = source(domain, i); parent = np.asarray(img)
    probe = P.make_probe(SEED * 100000 + i + (0 if domain == "syn" else 50000))
    rows, ens = [], {}

    def d3(path):
        f = Image.open(path); f.load()
        qf = int(estimate_jpeg_quality(f))
        if qf not in ens:
            ens[qf] = s2.Ens(s2.ensemble(img, {"name": "resize", "q": qf, "p": {"width": P.W_OUT, "height": P.H_OUT, "resample": "bicubic"}}), 8)
        return ens[qf].score(np.asarray(f.convert("RGB")), 1.0)

    with tempfile.TemporaryDirectory() as tmp:
        for tool in P.TOOLS:
            q = int(rng.choice([50, 75, 90, 95]))
            variant = str(rng.choice(P.VARIANTS[tool])) if tool in P.VARIANTS else ""
            base = {"domain": domain, "split": split, "src": i, "tool": tool, "variant": variant, "q": q}

            def add(m2, D2, m1, path, pipeline, label, cls, param):
                rows.append(dict(base, pipeline=pipeline, label=label, cls=cls, param=param, **stats2(m2, D2, path),
                                 DP1=P.dp_score(m1, parent, path) if m1 else 0.0, D3=d3(path), b=m2["b"], sig_med=float(np.median(m2["sigma"]))))

            if tool in P.ONESHOT:
                pp = P.t_oneshot(tool, probe, q, tmp, "p1.jpg")
                m2, m1 = fit2(probe, pp), (P.fit(probe, pp) if WITH_DP1 else None)
                add(m2, P.dct_blocks(P.predict(m2, parent)), m1, P.t_oneshot(tool, parent, q, tmp, "c1.jpg"), "oneshot", "neg", "honest", 0)
            pp = P.t_encode(tool, P.t_resize(tool, probe, variant, tmp), q, tmp, "p2.jpg")
            m2, m1 = fit2(probe, pp), (P.fit(probe, pp) if WITH_DP1 else None)
            D2 = P.dct_blocks(P.predict(m2, parent))
            mid = P.t_resize(tool, parent, variant, tmp)
            enc = lambda arr: P.t_encode(tool, arr, q, tmp, "e.jpg")
            add(m2, D2, m1, P.t_encode(tool, mid, q, tmp, "c2.jpg"), "twostep", "neg", "honest", 0)
            for kind in s2.ALL_EDITS:
                area = float(rng.choice(s2.AREAS))
                add(m2, D2, m1, enc(P.apply_edit(mid, kind, area, rng)), "twostep", "pos", kind, area)
            for amp in (1, 2, 4, 8):
                add(m2, D2, m1, enc(P.apply_edit(mid, "brightness", 0.01, rng, amp=amp)), "twostep", "ladder", "brightness", amp)
            for amp in (3, 6, 12, 24):
                add(m2, D2, m1, enc(apply_texture(mid, 0.02, amp, rng)), "twostep", "ladder", "texture", amp)
            for sg in (1, 2):
                add(m2, D2, m1, enc(P.apply_edit(mid, "blur", 0.02, rng, sigma=sg)), "twostep", "ladder", "blur", sg)
    return rows


def run(split, limit=None):
    if split == "test" and not FROZEN.exists():
        sys.exit("refusing to run TEST before `freeze` (see the preregistration)")
    doms = ("syn", "photo") if split == "dev" else ("syn",)
    tasks = [(d, split, i) for d in doms for i in SPLITS[d][split]][:limit]
    with Pool(2) as p:
        rows = [r for rs in p.imap(process, tasks, chunksize=1) for r in rs]
    with open(HERE / f"step15_{split}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(split, "rows", len(rows))


def load(split):
    rows = list(csv.DictReader(open(HERE / f"step15_{split}.csv")))
    for r in rows:
        for k in STATS + ["DP1", "D3", "param", "b", "sig_med"]:
            r[k] = float(r[k])
    return rows


def cp_upper(k, n):
    return 1.0 if k == n else float(beta.ppf(0.975, k + 1, n - k))


def dev_table():
    """DEV only: every candidate statistic at its own DEV 99th-percentile threshold (optimistic for false alarms; used to choose one)."""
    rows = load("dev")
    for dom in ("syn", "photo"):
        R = [r for r in rows if r["domain"] == dom]
        neg = [r for r in R if r["label"] == "neg"]
        print(f"\n== DEV {dom}: honest n={len(neg)}")
        print(f"{'stat':8s} {'thr':>7s} {'main':>5s} {'blur':>5s} | bright 1/2/4/8      | texture 3/6/12/24   | blur s1/s2 | honest p99/p50 by q50,75,90,95")
        for st in STATS + ["DP1", "D3"]:
            t = float(np.quantile([r[st] for r in neg], 0.99))
            f = lambda sel: float(np.mean([r[st] > t for r in R if sel(r)]))
            lad = lambda c, v: f(lambda r: r["label"] == "ladder" and r["cls"] == c and r["param"] == v)
            hq = " ".join(f"{np.quantile([r[st] for r in neg if r['q'] == str(q)], 0.99):6.2f}/{np.median([r[st] for r in neg if r['q'] == str(q)]):.2f}" for q in (50, 75, 90, 95))
            print(f"{st:8s} {t:7.2f} {f(lambda r: r['label'] == 'pos'):5.2f} {f(lambda r: r['label'] == 'pos' and r['cls'] == 'blur'):5.2f} | "
                  + " ".join(f"{lad('brightness', v):.2f}" for v in (1, 2, 4, 8)) + " | " + " ".join(f"{lad('texture', v):.2f}" for v in (3, 6, 12, 24))
                  + " | " + " ".join(f"{lad('blur', v):.2f}" for v in (1, 2)) + " | " + hq)
        print("  rounding point b by tool (median): " + "  ".join(f"{t} {np.median([r['b'] for r in neg if r['tool'] == t]):.3f}" for t in P.TOOLS))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["run", "devtable", "freeze", "report", "attack"])
    ap.add_argument("--split", choices=["dev", "test"]); ap.add_argument("--photos", default="/home/claude/photos60")
    ap.add_argument("--limit", type=int); ap.add_argument("--stat"); ap.add_argument("--no-dp1", action="store_true")
    a = ap.parse_args()
    P.PHOTOS[:] = sorted((str(q) for q in Path(a.photos).iterdir() if q.suffix.lower() in (".jpg", ".jpeg", ".png")), key=lambda p: Path(p).name)
    if a.no_dp1:
        WITH_DP1 = False
    if a.cmd == "run":
        run(a.split, a.limit)
    elif a.cmd == "devtable":
        dev_table()
    else:
        import step15_final
        getattr(step15_final, a.cmd)(a)
