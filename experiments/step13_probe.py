"""Step 13: log-seeded calibration probe (DP) against the calibrated test D3.
See docs/PREREGISTRATION_STEP13.md. Needs: jpeglib, pyvips, scikit-image, ImageMagick (convert), ffmpeg.

  python experiments/step13_probe.py run --split dev  --photos DIR     # DEV sources only
  python experiments/step13_probe.py freeze                            # write step13_frozen.json (after DEV work)
  python experiments/step13_probe.py run --split test --photos DIR     # refuses to run before freeze
  python experiments/step13_probe.py report
"""
import argparse, csv, json, subprocess, sys, tempfile
from multiprocessing import Pool
from pathlib import Path

import cv2
import jpeglib
import numpy as np
from PIL import Image, ImageFilter
from scipy.fft import dctn, idctn
from scipy.stats import beta

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.transforms import estimate_jpeg_quality

HERE = Path(__file__).resolve().parent
FROZEN = HERE / "step13_frozen.json"
W_IN, H_IN, W_OUT, H_OUT = 640, 480, 320, 240
TOOLS = ["pillow", "opencv", "imagemagick", "ffmpeg", "libvips", "skimage"]
ONESHOT = ["imagemagick", "ffmpeg", "libvips"]
VARIANTS = {"pillow": ["lanczos", "bicubic", "bilinear"], "opencv": ["linear", "cubic", "area"]}
FFQ = {50: 12, 75: 6, 90: 3, 95: 2}
LUMA = np.array([0.299, 0.587, 0.114])
SEED = 400
SPLITS = {"syn": {"dev": range(0, 30), "test": range(30, 90)}, "photo": {"dev": range(0, 24), "test": range(24, 60)}}
# DP internals: defaults used while working on DEV; the frozen file overrides them.
PRM = {"R": 8, "als_rounds": 3, "proj_rounds": 3, "lam": 1e-4, "slack": 0.0, "probe_amps": [60, 50, 40, 40, 60], "stat": "steps", "pool": "norm", "edge_pct": 0.5}
if FROZEN.exists():
    PRM = json.loads(FROZEN.read_text())
PHOTOS = []


# ---- probe ---------------------------------------------------------------------------------
def make_probe(seed):
    """Multi-scale pseudo-random pattern, kept away from 0 and 255 so that clipping stays rare."""
    rng = np.random.default_rng([int(seed), 13])
    acc = np.zeros((H_IN, W_IN, 3), np.float32)
    for s, amp in zip((1, 2, 4, 8, 16), PRM["probe_amps"]):
        g = rng.uniform(-1, 1, (H_IN // s + 1, W_IN // s + 1, 3)).astype(np.float32)
        acc += amp * np.kron(g, np.ones((s, s, 1), np.float32))[:H_IN, :W_IN]
    return np.clip(128 + acc, 16, 240).round().astype(np.uint8)     # the probe is a known input, so clipping it is harmless


# ---- tools ---------------------------------------------------------------------------------
def _run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _vips(arr):
    """An in-memory libvips image. Loading by file name is avoided: libvips caches by name and can return a stale image."""
    import pyvips
    return pyvips.Image.new_from_array(np.ascontiguousarray(arr)).copy(interpretation="srgb")


def t_resize(tool, arr, variant, tmp):
    """The tool's own resize, returned as pixels (what it would write to a PNG)."""
    if tool == "pillow":
        f = {"lanczos": Image.LANCZOS, "bicubic": Image.BICUBIC, "bilinear": Image.BILINEAR}[variant]
        return np.asarray(Image.fromarray(arr).resize((W_OUT, H_OUT), f))
    if tool == "opencv":
        f = {"linear": cv2.INTER_LINEAR, "cubic": cv2.INTER_CUBIC, "area": cv2.INTER_AREA}[variant]
        return cv2.resize(arr, (W_OUT, H_OUT), interpolation=f)
    if tool == "skimage":
        from skimage.transform import resize
        return np.clip(np.rint(resize(arr, (H_OUT, W_OUT), anti_aliasing=True, preserve_range=True)), 0, 255).astype(np.uint8)
    src, mid = str(Path(tmp) / "rin.png"), str(Path(tmp) / "rmid.png")
    Image.fromarray(arr).save(src)
    if tool == "imagemagick":
        _run(["convert", src, "-resize", f"{W_OUT}x{H_OUT}!", mid])
    elif tool == "ffmpeg":
        _run(["ffmpeg", "-y", "-i", src, "-vf", f"scale={W_OUT}:{H_OUT}:flags=bicubic", "-pix_fmt", "rgb24", "-frames:v", "1", mid])
    else:
        im = _vips(arr)
        return np.ascontiguousarray(im.resize(W_OUT / im.width, vscale=H_OUT / im.height).numpy()[..., :3]).astype(np.uint8)
    return np.asarray(Image.open(mid).convert("RGB"))


def t_encode(tool, arr, q, tmp, name):
    """The tool's own JPEG encoder on given pixels. Returns the file path."""
    dst = str(Path(tmp) / name)
    if tool in ("pillow", "skimage"):
        Image.fromarray(arr).save(dst, "JPEG", quality=q)
        return dst
    if tool == "opencv":
        cv2.imwrite(dst, cv2.cvtColor(np.ascontiguousarray(arr), cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, q])
        return dst
    png = str(Path(tmp) / "ein.png")
    Image.fromarray(arr).save(png)
    if tool == "imagemagick":
        _run(["convert", png, "-quality", str(q), dst])
    elif tool == "ffmpeg":
        _run(["ffmpeg", "-y", "-i", png, "-q:v", str(FFQ[q]), "-frames:v", "1", dst])
    else:
        _vips(arr).jpegsave(dst, Q=q)
    return dst


def t_oneshot(tool, arr, q, tmp, name):
    """Resize and encode in one call (ImageMagick, ffmpeg, libvips)."""
    src, dst = str(Path(tmp) / "oin.png"), str(Path(tmp) / name)
    Image.fromarray(arr).save(src)
    if tool == "imagemagick":
        _run(["convert", src, "-resize", f"{W_OUT}x{H_OUT}!", "-quality", str(q), dst])
    elif tool == "ffmpeg":
        _run(["ffmpeg", "-y", "-i", src, "-vf", f"scale={W_OUT}:{H_OUT}:flags=bicubic", "-q:v", str(FFQ[q]), "-frames:v", "1", dst])
    else:
        im = _vips(arr)
        im.resize(W_OUT / im.width, vscale=H_OUT / im.height).jpegsave(dst, Q=q)
    return dst


# ---- JPEG luma coefficients ------------------------------------------------------------------
def read_luma(path):
    """Quantised luma coefficients times their steps (blocks_y, blocks_x, 8, 8) and the luma table."""
    j = jpeglib.read_dct(str(path))
    q = np.asarray(j.qt[0], np.float64)
    return np.asarray(j.Y, np.float64) * q, q


def to_blocks(a):
    h, w = a.shape
    return a.reshape(h // 8, 8, w // 8, 8).transpose(0, 2, 1, 3)


def from_blocks(b):
    nby, nbx = b.shape[:2]
    return b.transpose(0, 2, 1, 3).reshape(nby * 8, nbx * 8)


def dct_blocks(y):
    return dctn(to_blocks(y), axes=(2, 3), norm="ortho")


# ---- fitting the pipeline from the probe -------------------------------------------------------
def _taps(n_in, n_out, R):
    """Input positions used by each output position, the resampling phase of each, and which ones touch the border."""
    c = (np.arange(n_out) + 0.5) * n_in / n_out - 0.5
    raw = np.floor(c).astype(int) - R + 1
    lo = np.clip(raw, 0, n_in - 2 * R)
    edge_n = int(np.ceil(R * n_out / n_in)) + 1
    edge = (lo != raw) | (np.arange(n_out) < edge_n) | (np.arange(n_out) >= n_out - edge_n)
    return lo[:, None] + np.arange(2 * R), np.round(c - np.floor(c), 6), edge


def _solve_rows(U, T, taps, lam):
    """Weights a_j on columns ix[j] of U with U[:, ix[j]] a_j ~ T[:, j].

    A resizer is shift invariant, so all interior outputs with the same phase share one set of weights;
    outputs near the border get their own, because tools treat borders differently.
    """
    ix, phase, edge = taps
    G, B = U.T @ U, U.T @ T
    Gs = G[ix[:, :, None], ix[:, None, :]]
    Bs = B[ix, np.arange(ix.shape[0])[:, None]]
    ridge = lam * (np.trace(G) / G.shape[0]) * np.eye(ix.shape[1])
    Wt = np.zeros(ix.shape)
    for ph in np.unique(phase):
        sel = (phase == ph) & ~edge
        if sel.any():
            Wt[sel] = np.linalg.solve(Gs[sel].sum(axis=0) + sel.sum() * ridge, Bs[sel].sum(axis=0))
    if edge.any():
        Wt[edge] = np.linalg.solve(Gs[edge] + ridge, Bs[edge][..., None])[..., 0]
    A = np.zeros((ix.shape[0], U.shape[1]))
    np.put_along_axis(A, ix, Wt, axis=1)
    return A


def _als(PY, T, Av, ixh, ixv, rounds, lam):
    for _ in range(rounds):
        Ah = _solve_rows(Av @ PY, T, ixh, lam)
        Av = _solve_rows((PY @ Ah.T).T, T.T, ixv, lam)
    return Av, Ah


def _channels(rgb, Av, Ah):
    c = np.stack([Av @ (rgb[..., k].astype(np.float64) - 128.0) @ Ah.T for k in range(3)], axis=-1)
    return np.clip(c, -128.0, 127.0)        # the tool stores 8-bit pixels


def predict(model, rgb):
    """Predicted luma minus 128 for an input image, under the fitted pipeline."""
    return _channels(rgb, model["Av"], model["Ah"]) @ model["g"][:3] + model["g"][3]


def _bins(Cq, q, edges):
    b_lo, b_hi, z = edges
    lo = np.where(Cq > 0, Cq - b_lo * q, np.where(Cq < 0, Cq - b_hi * q, -z * q))
    hi = np.where(Cq > 0, Cq + b_hi * q, np.where(Cq < 0, Cq + b_lo * q, z * q))
    return lo, hi


def _edges(D, Cq, q):
    """Where the tool's quantiser puts its bin edges, in units of the step (0.5 = round to nearest)."""
    big = np.broadcast_to(q >= 4.0, Cq.shape)
    u = (D - Cq) / q
    nz, zr = big & (Cq != 0), big & (Cq == 0)
    pct = PRM["edge_pct"]
    if nz.sum() < 200 or zr.sum() < 200:
        return (0.5, 0.5, 0.5)
    v = np.sign(Cq[nz]) * u[nz]
    e = (-np.percentile(v, pct), np.percentile(v, 100 - pct), np.percentile(np.abs(u[zr]), 100 - pct))
    return tuple(float(np.clip(x, 0.3, 1.0)) for x in e)


def _excess(D, Cq, q, edges):
    lo, hi = _bins(Cq, q, edges)
    E = np.maximum(lo - D, D - hi)
    if PRM["stat"] == "steps":                                   # excess counted in quantisation steps
        E = E / q
    E = np.maximum(0.0, E - PRM["slack"])
    if PRM.get("pool") == "max":
        return E.max(axis=(2, 3))
    return np.sqrt((E ** 2).sum(axis=(2, 3))) / 8.0          # per block


def fit(probe_rgb, probe_out_path):
    Cq, q = read_luma(probe_out_path)
    PY = probe_rgb.astype(np.float64) @ LUMA - 128.0
    T = from_blocks(idctn(Cq, axes=(2, 3), norm="ortho"))
    ixh, ixv = _taps(W_IN, W_OUT, PRM["R"]), _taps(H_IN, H_OUT, PRM["R"])
    Av = np.zeros((H_OUT, H_IN))
    for i in range(H_OUT):
        Av[i, i * H_IN // H_OUT:(i + 1) * H_IN // H_OUT] = H_OUT / H_IN
    edges, model = (0.5, 0.5, 0.5), None
    for it in range(PRM["proj_rounds"] + 1):
        Av, Ah = _als(PY, T, Av, ixh, ixv, PRM["als_rounds"] if it == 0 else 1, PRM["lam"])
        ch = _channels(probe_rgb, Av, Ah)
        X = np.concatenate([ch.reshape(-1, 3), np.ones((H_OUT * W_OUT, 1))], axis=1)
        g = np.linalg.lstsq(X, T.reshape(-1), rcond=None)[0]
        model = {"Av": Av, "Ah": Ah, "g": g, "q": q}
        D = dct_blocks(predict(model, probe_rgb))
        if it >= 1:
            edges = _edges(D, Cq, q)
        lo, hi = _bins(Cq, q, edges)
        T = from_blocks(idctn(np.clip(D, lo, hi), axes=(2, 3), norm="ortho"))   # stay inside the probe's bins
    model["edges"] = edges
    model["probe_resid"] = float(_excess(D, Cq, q, edges).max())    # how well one linear pipeline explains the probe
    return model


def dp_score(model, parent_rgb, child_path):
    Cq, q = read_luma(child_path)
    if q.shape != model["q"].shape or not np.array_equal(q, model["q"]):
        return 1e6                                               # child and probe were not encoded with the same table
    return float(_excess(dct_blocks(predict(model, parent_rgb)), Cq, q, model["edges"]).max())


# ---- edits (made on the tool's PNG, before the tool's encoder) -----------------------------------
def apply_edit(P, kind, area, rng, amp=25, sigma=2.0):
    H, W, _ = P.shape
    s = max(3, int(round(np.sqrt(area * H * W))))
    y, x = int(rng.integers(0, H - s)), int(rng.integers(0, W - s))
    E = P.copy()
    if kind == "noise":
        E[y:y + s, x:x + s] = rng.integers(0, 256, (s, s, 3), dtype=np.uint8)
    elif kind == "brightness":
        E[y:y + s, x:x + s] = np.clip(E[y:y + s, x:x + s].astype(np.int16) + int(rng.choice([-1, 1])) * amp, 0, 255).astype(np.uint8)
    elif kind == "blur":
        E[y:y + s, x:x + s] = np.asarray(Image.fromarray(E[y:y + s, x:x + s]).filter(ImageFilter.GaussianBlur(sigma)))
    elif kind == "copymove":
        for _ in range(30):
            y2, x2 = int(rng.integers(0, H - s)), int(rng.integers(0, W - s))
            if abs(y2 - y) >= s or abs(x2 - x) >= s:
                break
        E[y:y + s, x:x + s] = P[y2:y2 + s, x2:x2 + s]
    return E


def source(domain, i):
    return make_scene(SEED * 10000 + i) if domain == "syn" else s2.load_photo(PHOTOS[i])


def process(args):
    domain, split, i = args
    rng = np.random.default_rng([SEED, i, 13, 0 if domain == "syn" else 1])
    img = source(domain, i)
    parent = np.asarray(img)
    probe = make_probe(SEED * 100000 + i + (0 if domain == "syn" else 50000))
    rows, ens = [], {}

    def d3(path):
        f = Image.open(path); f.load()
        qf = int(estimate_jpeg_quality(f))
        if qf not in ens:
            cfg = {"name": "resize", "q": qf, "p": {"width": W_OUT, "height": H_OUT, "resample": "bicubic"}}
            ens[qf] = s2.Ens(s2.ensemble(img, cfg), 8)
        return ens[qf].score(np.asarray(f.convert("RGB")), 1.0)

    with tempfile.TemporaryDirectory() as tmp:
        for tool in TOOLS:
            q = int(rng.choice([50, 75, 90, 95]))
            variant = str(rng.choice(VARIANTS[tool])) if tool in VARIANTS else ""
            base = {"domain": domain, "split": split, "src": i, "tool": tool, "variant": variant, "q": q}

            def add(model, path, pipeline, label, cls, param):
                rows.append(dict(base, pipeline=pipeline, label=label, cls=cls, param=param,
                                 DP=dp_score(model, parent, path), D3=d3(path), probe_resid=model["probe_resid"],
                                 b_lo=model["edges"][0], b_hi=model["edges"][1], b_zero=model["edges"][2]))

            if tool in ONESHOT:
                m1 = fit(probe, t_oneshot(tool, probe, q, tmp, "p1.jpg"))
                add(m1, t_oneshot(tool, parent, q, tmp, "c1.jpg"), "oneshot", "neg", "honest", 0)
            m2 = fit(probe, t_encode(tool, t_resize(tool, probe, variant, tmp), q, tmp, "p2.jpg"))
            mid = t_resize(tool, parent, variant, tmp)
            add(m2, t_encode(tool, mid, q, tmp, "c2.jpg"), "twostep", "neg", "honest", 0)
            for kind in s2.ALL_EDITS:
                area = float(rng.choice(s2.AREAS))
                add(m2, t_encode(tool, apply_edit(mid, kind, area, rng), q, tmp, "e.jpg"), "twostep", "pos", kind, area)
            for amp in (2, 4, 8, 16):
                add(m2, t_encode(tool, apply_edit(mid, "brightness", 0.01, rng, amp=amp), q, tmp, "e.jpg"), "twostep", "ladder", "brightness", amp)
            for sg in (1, 2, 3):
                add(m2, t_encode(tool, apply_edit(mid, "blur", 0.02, rng, sigma=sg), q, tmp, "e.jpg"), "twostep", "ladder", "blur", sg)
    return rows


def run(split, nproc=2, limit=None):
    if split == "test" and not FROZEN.exists():
        sys.exit("refusing to run TEST before `freeze` (see the preregistration)")
    tasks = [(d, split, i) for d in ("syn", "photo") for i in SPLITS[d][split]][:limit]
    with Pool(nproc) as p:
        rows = [r for rs in p.imap(process, tasks, chunksize=1) for r in rs]
    with open(HERE / f"step13_{split}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print(split, "rows", len(rows))


def _load(split):
    rows = list(csv.DictReader(open(HERE / f"step13_{split}.csv")))
    for r in rows:
        for k in ("DP", "D3", "probe_resid", "param"):
            r[k] = float(r[k])
    return rows


def cp_upper(k, n):
    return 1.0 if k == n else float(beta.ppf(0.975, k + 1, n - k))


def report():
    dev, test = _load("dev"), _load("test")
    rng = np.random.default_rng(0)
    verdict = {}
    for dom in ("syn", "photo"):
        thr = {d: float(np.quantile([r[d] for r in dev if r["domain"] == dom and r["label"] == "neg"], 0.99)) for d in ("DP", "D3")}
        T = [r for r in test if r["domain"] == dom]
        neg, pos, lad = ([r for r in T if r["label"] == l] for l in ("neg", "pos", "ladder"))
        print(f"\n===== {dom.upper()}   thresholds from DEV honest: DP {thr['DP']:.3f}, D3 {thr['D3']:.3f}   TEST honest n={len(neg)}, main-set attacks n={len(pos)}")
        fp = {d: sum(r[d] > thr[d] for r in neg) for d in thr}
        for d in thr:
            print(f"  {d}: honest flagged {fp[d]}/{len(neg)} = {fp[d]/len(neg)*100:.2f}% (CP 95% upper {cp_upper(fp[d], len(neg))*100:.2f}%)   pooled TPR {np.mean([r[d] > thr[d] for r in pos]):.3f}   "
                  + "  ".join(f"{k} {np.mean([r[d] > thr[d] for r in pos if r['cls'] == k]):.3f}" for k in s2.ALL_EDITS))
        print("  honest flagged per tool/pipeline (DP | D3):  " + "  ".join(
            f"{t}/{pl[:3]} {sum(r['DP'] > thr['DP'] for r in neg if r['tool'] == t and r['pipeline'] == pl)}|{sum(r['D3'] > thr['D3'] for r in neg if r['tool'] == t and r['pipeline'] == pl)}"
            for t in TOOLS for pl in ("oneshot", "twostep") if any(r["tool"] == t and r["pipeline"] == pl for r in neg)))
        print("  TPR per tool (DP | D3):  " + "  ".join(f"{t} {np.mean([r['DP'] > thr['DP'] for r in pos if r['tool'] == t]):.2f}|{np.mean([r['D3'] > thr['D3'] for r in pos if r['tool'] == t]):.2f}" for t in TOOLS))
        for cls, unit in (("brightness", "grey levels, 1% area"), ("blur", "sigma, 2% area")):
            vals = sorted({r["param"] for r in lad if r["cls"] == cls})
            print(f"  ladder {cls} ({unit}):  " + "  ".join(
                f"{v:g}: DP {np.mean([r['DP'] > thr['DP'] for r in lad if r['cls'] == cls and r['param'] == v]):.2f} D3 {np.mean([r['D3'] > thr['D3'] for r in lad if r['cls'] == cls and r['param'] == v]):.2f}" for v in vals))
        srcs = sorted({r["src"] for r in pos}); by = {s: [r for r in pos if r["src"] == s] for s in srcs}
        diffs = []
        for _ in range(500):
            rs = [r for k in rng.integers(0, len(srcs), len(srcs)) for r in by[srcs[k]]]
            diffs.append(np.mean([r["DP"] > thr["DP"] for r in rs]) - np.mean([r["D3"] > thr["D3"] for r in rs]))
        d = np.mean([r["DP"] > thr["DP"] for r in pos]) - np.mean([r["D3"] > thr["D3"] for r in pos]); ci = np.percentile(diffs, [2.5, 97.5])
        ub = cp_upper(fp["DP"], len(neg))
        r1, r2 = ub <= 0.03, d >= 0.05 and ci[0] > 0
        verdict[dom] = r1 and r2
        print(f"  RULE 1 (DP honest upper bound <= 3%): {ub*100:.2f}% -> {'ok' if r1 else 'FAIL'}")
        print(f"  RULE 2 (DP - D3 >= 0.05, CI excludes 0): {d:+.3f}, 95% CI [{ci[0]:+.3f}, {ci[1]:+.3f}] -> {'ok' if r2 else 'FAIL'}")
        print(f"  -> DP is {'PROMISING' if verdict[dom] else 'NOT SUPPORTED'} on {dom}")
    print(f"\nOVERALL: {'PROMISING in both domains' if all(verdict.values()) else 'NOT SUPPORTED overall'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["run", "freeze", "report"])
    ap.add_argument("--split", choices=["dev", "test"]); ap.add_argument("--photos", default=""); ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    if a.photos:
        PHOTOS[:] = sorted((str(q) for q in Path(a.photos).iterdir() if q.suffix.lower() in (".jpg", ".jpeg", ".png")), key=lambda p: Path(p).name)
    if a.cmd == "run":
        run(a.split, limit=a.limit)
    elif a.cmd == "freeze":
        if FROZEN.exists():
            sys.exit("already frozen")
        FROZEN.write_text(json.dumps(PRM, indent=1)); print("frozen", PRM)
    else:
        report()
