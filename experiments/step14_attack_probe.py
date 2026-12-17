"""Step 14: attacking the calibration probe. See docs/PREREGISTRATION_STEP14.md.

  python experiments/step14_attack_probe.py attack --photos DIR
  python experiments/step14_attack_probe.py global --photos DIR
"""
import argparse, csv, sys, tempfile
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageFilter
from scipy.stats import beta

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
import step13_probe as P
from evidence_provenance.transforms import estimate_jpeg_quality

HERE = Path(__file__).resolve().parent
CAP, STEPS, AREAS = 120.0, 7, (0.001, 0.005, 0.02)
KINDS = ("brightness", "texture", "blur")
THR = {}


def thresholds():
    dev = list(csv.DictReader(open(HERE / "step13_dev.csv")))
    for dom in ("syn", "photo"):
        THR[dom] = {d: float(np.quantile([float(r[d]) for r in dev if r["domain"] == dom and r["label"] == "neg"], 0.99)) for d in ("DP", "D3")}


def setup(domain, i, tool, rng, tmp):
    """Honest two-step pipeline for one case: fitted model, the tool's PNG pixels, and both detectors as functions of an edited PNG."""
    img = P.source(domain, i); parent = np.asarray(img)
    probe = P.make_probe(P.SEED * 100000 + i + (0 if domain == "syn" else 50000) + 7)
    q = int(rng.choice([50, 75, 90, 95]))
    variant = str(rng.choice(P.VARIANTS[tool])) if tool in P.VARIANTS else ""
    model = P.fit(probe, P.t_encode(tool, P.t_resize(tool, probe, variant, tmp), q, tmp, "p.jpg"))
    mid = P.t_resize(tool, parent, variant, tmp)
    D = P.dct_blocks(P.predict(model, parent))
    f = Image.open(P.t_encode(tool, mid, q, tmp, "c.jpg")); f.load()
    qf = int(estimate_jpeg_quality(f))
    ens = s2.Ens(s2.ensemble(img, {"name": "resize", "q": qf, "p": {"width": P.W_OUT, "height": P.H_OUT, "resample": "bicubic"}}), 8)

    def dp(arr):
        Cq, qt = P.read_luma(P.t_encode(tool, arr, q, tmp, "a.jpg"))
        return float(P._excess(D, Cq, qt, model["edges"]).max())

    def d3(arr):
        g = Image.open(P.t_encode(tool, arr, q, tmp, "a.jpg")); g.load()
        return ens.score(np.asarray(g.convert("RGB")), 1.0)

    return model, mid, q, variant, {"DP": dp, "D3": d3}


def apply_k(mid, kind, amp, y, x, s, noise):
    E = mid.copy(); reg = E[y:y + s, x:x + s].astype(np.float32)
    if kind == "brightness":
        reg = reg + (amp if reg.mean() < 128 else -amp)
    elif kind == "texture":
        reg = reg + amp * noise
    else:
        if amp <= 0:
            return E
        reg = np.asarray(Image.fromarray(E[y:y + s, x:x + s]).filter(ImageFilter.GaussianBlur(amp / 20.0))).astype(np.float32)
    E[y:y + s, x:x + s] = np.clip(np.rint(reg), 0, 255).astype(np.uint8)
    return E


def placements(mid, s, rng):
    H, W, _ = mid.shape
    g = mid.astype(np.float32) @ np.float32(P.LUMA)
    sd = np.sqrt(np.maximum(0, cv2.blur(g * g, (s, s)) - cv2.blur(g, (s, s)) ** 2))[s // 2:H - s + s // 2 + 1, s // 2:W - s + s // 2 + 1]
    out = [(int(rng.integers(0, H - s)), int(rng.integers(0, W - s)))]
    for idx in (sd.argmin(), sd.argmax()):
        y, x = np.unravel_index(int(idx), sd.shape)
        out.append((int(min(y, H - s)), int(min(x, W - s))))
    return out


def attack_case(args):
    domain, i, k = args
    rng = np.random.default_rng([P.SEED, i, 14, 0 if domain == "syn" else 1])
    tool = P.TOOLS[k % len(P.TOOLS)]
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        model, mid, q, variant, det = setup(domain, i, tool, rng, tmp)
        honest = {d: f(mid) for d, f in det.items()}
        for kind in KINDS:
            for area in AREAS:
                s = max(3, int(round(np.sqrt(area * P.H_OUT * P.W_OUT))))
                noise = rng.uniform(-1, 1, (s, s, 3)).astype(np.float32)
                best = {d: 0.0 for d in det}
                for (y, x) in placements(mid, s, rng):
                    for d, f in det.items():
                        t = THR[domain][d]
                        if honest[d] > t:
                            continue
                        if f(apply_k(mid, kind, CAP, y, x, s, noise)) <= t:
                            best[d] = CAP; continue
                        lo, hi = 0.0, CAP
                        for _ in range(STEPS):
                            m = (lo + hi) / 2
                            lo, hi = (m, hi) if f(apply_k(mid, kind, m, y, x, s, noise)) <= t else (lo, m)
                        best[d] = max(best[d], lo)
                for d in det:
                    rows.append({"domain": domain, "src": i, "tool": tool, "q": q, "kind": kind, "area": area, "detector": d,
                                 "evaded_amp": best[d], "honest_score": honest[d]})
    return rows


def attack():
    tasks = [("syn", i, k) for k, i in enumerate(range(30, 60))] + [("photo", i, k) for k, i in enumerate(range(24, 60))]
    with Pool(2) as p:
        rows = [r for rs in p.imap(attack_case, tasks, chunksize=1) for r in rs]
    with open(HERE / "step14_evaded.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    verdict = {}
    for dom in ("syn", "photo"):
        rs = [r for r in rows if r["domain"] == dom]
        n = len({r["src"] for r in rs})
        print(f"\n{dom.upper()}: median largest undetected amplitude (cap {CAP:.0f}; {n} cases per cell; blur sigma = amplitude / 20). Thresholds {THR[dom]}")
        ok = 0
        for kind in KINDS:
            for area in AREAS:
                m = {d: float(np.median([r["evaded_amp"] for r in rs if r["kind"] == kind and r["area"] == area and r["detector"] == d])) for d in ("DP", "D3")}
                ok += m["DP"] <= m["D3"]
                print(f"  {kind:10s} {area*100:4.1f}%   DP {m['DP']:6.1f}   D3 {m['D3']:6.1f}   {'DP lower or equal' if m['DP'] <= m['D3'] else 'D3 lower'}")
        print("  brightness, all areas, by JPEG quality (median DP | D3): " + "  ".join(
            f"q{q}: {np.median([r['evaded_amp'] for r in rs if r['kind']=='brightness' and r['q']==q and r['detector']=='DP']):.1f} | {np.median([r['evaded_amp'] for r in rs if r['kind']=='brightness' and r['q']==q and r['detector']=='D3']):.1f} (n={len({r['src'] for r in rs if r['q']==q})})"
            for q in (50, 75, 90, 95) if any(r["q"] == q for r in rs)))
        print(f"  honest copy already flagged: DP {len({r['src'] for r in rs if r['detector']=='DP' and r['honest_score'] > THR[dom]['DP']})}, D3 {len({r['src'] for r in rs if r['detector']=='D3' and r['honest_score'] > THR[dom]['D3']})} of {n} cases")
        verdict[dom] = ok >= 7
        print(f"  STATEMENT ({dom}): DP lower or equal in {ok} of 9 cells (need 7) -> {'YES' if verdict[dom] else 'NO'}")
    print(f"\nPART A OVERALL: {'SUPPORTED in both domains' if all(verdict.values()) else 'NOT SUPPORTED'}")


# ---- Part B ---------------------------------------------------------------------------------
OPS = ["blur0.7", "blur1.5", "bright+8", "contrast1.08", "gamma0.9"]


def global_op(arr, op):
    if op.startswith("blur"):
        return np.asarray(Image.fromarray(arr).filter(ImageFilter.GaussianBlur(float(op[4:]))))
    a = arr.astype(np.float32)
    if op == "bright+8":
        a = a + 8
    elif op == "contrast1.08":
        a = 128 + 1.08 * (a - 128)
    else:
        a = 255 * (a / 255) ** 0.9
    return np.clip(np.rint(a), 0, 255).astype(np.uint8)


def features(model):
    """Measured pipeline parameters: overall gain, offset at mid-grey, kernel response at 0.125 cycles per input pixel."""
    out = {}
    resp = []
    for name, A, n_in, n_out in (("h", model["Ah"], P.W_IN, P.W_OUT), ("v", model["Av"], P.H_IN, P.H_OUT)):
        j = n_out // 2
        w = A[j]; x = np.arange(n_in)
        out["sum_" + name] = float(w.sum())
        resp.append(abs(np.sum(w * np.exp(-2j * np.pi * 0.125 * x))) / abs(w.sum()))
    gain = out["sum_h"] * out["sum_v"] * float(model["g"][:3].sum())
    return {"gain": gain, "offset": float(model["g"][3]), "mtf": float(np.sqrt(resp[0] * resp[1]))}


def global_case(args):
    domain, split, i = args
    rng = np.random.default_rng([P.SEED, i, 142, 0 if domain == "syn" else 1])
    parent = np.asarray(P.source(domain, i))
    probe = P.make_probe(P.SEED * 100000 + i + (0 if domain == "syn" else 50000) + 9)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for tool in P.TOOLS:
            q = int(rng.choice([50, 75, 90, 95]))
            variant = str(rng.choice(P.VARIANTS[tool])) if tool in P.VARIANTS else ""
            pmid, mid = P.t_resize(tool, probe, variant, tmp), P.t_resize(tool, parent, variant, tmp)
            m0 = P.fit(probe, P.t_encode(tool, pmid, q, tmp, "p.jpg"))
            base = {"domain": domain, "split": split, "src": i, "tool": tool, "q": q}
            rows.append(dict(base, op="honest", DP_absorbed=P.dp_score(m0, parent, P.t_encode(tool, mid, q, tmp, "c.jpg")), DP_honest_probe="",
                             probe_resid=m0["probe_resid"], **features(m0)))
            if split == "dev":
                continue
            for op in OPS:
                child = P.t_encode(tool, global_op(mid, op), q, tmp, "g.jpg")
                not_absorbed = P.dp_score(m0, parent, child)                       # insider left the probe honest
                m1 = P.fit(probe, P.t_encode(tool, global_op(pmid, op), q, tmp, "pg.jpg"))
                rows.append(dict(base, op=op, DP_absorbed=P.dp_score(m1, parent, child), DP_honest_probe=not_absorbed,
                                 probe_resid=m1["probe_resid"], **features(m1)))
    return rows


def cp_upper(k, n):
    return 1.0 if k == n else float(beta.ppf(0.975, k + 1, n - k))


def global_test():
    tasks = [(d, "dev", i) for d in ("syn", "photo") for i in P.SPLITS[d]["dev"]]
    tasks += [("syn", "test", i) for i in range(30, 50)] + [("photo", "test", i) for i in range(24, 44)]
    with Pool(2) as p:
        rows = [r for rs in p.imap(global_case, tasks, chunksize=1) for r in rs]
    with open(HERE / "step14_global.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    dev = [r for r in rows if r["split"] == "dev"]
    rng_ = {k: (min(r[k] for r in dev), max(r[k] for r in dev)) for k in ("gain", "offset", "mtf")}
    print(f"Honest DEV fits: {len(dev)}. Honest ranges: " + "  ".join(f"{k} [{a:.4f}, {b:.4f}]" for k, (a, b) in rng_.items()))
    odd = lambda r: any(not (rng_[k][0] <= r[k] <= rng_[k][1]) for k in rng_)
    test = [r for r in rows if r["split"] == "test"]
    hon = [r for r in test if r["op"] == "honest"]
    k = sum(odd(r) for r in hon)
    print(f"Honest TEST fits implausible: {k}/{len(hon)} = {k/len(hon)*100:.1f}% (CP 95% upper {cp_upper(k, len(hon))*100:.1f}%)")
    ok = cp_upper(k, len(hon)) <= 0.05
    for op in OPS:
        rs = [r for r in test if r["op"] == op]
        dp_abs = np.array([r["DP_absorbed"] > THR[r["domain"]]["DP"] for r in rs])
        dp_hon = np.array([r["DP_honest_probe"] > THR[r["domain"]]["DP"] for r in rs])
        imp = np.array([odd(r) for r in rs]); either = dp_abs | imp
        which = "  ".join(f"{kk} {np.mean([not (rng_[kk][0] <= r[kk] <= rng_[kk][1]) for r in rs]):.2f}" for kk in rng_)
        print(f"  {op:13s} n={len(rs)}  flagged by DP if the probe is left honest {dp_hon.mean():.2f} | probe co-edited: flagged by DP {dp_abs.mean():.2f}, implausible fit {imp.mean():.2f} ({which}), either {either.mean():.2f}"
              f"   medians: gain {np.median([r['gain'] for r in rs]):.3f} offset {np.median([r['offset'] for r in rs]):+.2f} mtf {np.median([r['mtf'] for r in rs]):.3f}")
        if op != "gamma0.9":
            ok = ok and either.mean() >= 0.90
    print(f"\nPART B STATEMENT: absorbed whole-image edits are exposed -> {'YES' if ok else 'NO: a limit of DP'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["attack", "global"]); ap.add_argument("--photos", default="")
    a = ap.parse_args()
    P.PHOTOS[:] = sorted((str(q) for q in Path(a.photos).iterdir() if q.suffix.lower() in (".jpg", ".jpeg", ".png")), key=lambda p: Path(p).name)
    thresholds()
    attack() if a.cmd == "attack" else global_test()
