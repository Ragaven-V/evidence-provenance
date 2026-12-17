"""Step 15: freeze, TEST report and attacker for the calibration probe version 2. See docs/PREREGISTRATION_STEP15.md."""
import csv, json, sys, tempfile
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
import step13_probe as P
import step14_attack_probe as A14
import step15_probe_v2 as V
from evidence_provenance.transforms import estimate_jpeg_quality

HERE = Path(__file__).resolve().parent


def freeze(a):
    if V.FROZEN.exists():
        sys.exit("already frozen")
    if a.stat not in V.STATS:
        sys.exit(f"--stat must be one of {V.STATS}")
    dev = [r for r in V.load("dev") if r["domain"] == "syn" and r["label"] == "neg"]
    thr = {"DP2": float(np.quantile([r[a.stat] for r in dev], 0.99)), "D3": float(np.quantile([r["D3"] for r in dev], 0.99)),
           "DP1": float(np.quantile([r["DP1"] for r in dev], 0.99))}
    V.FROZEN.write_text(json.dumps({"stat": a.stat, "thr": thr, "fit": V.FIT, "dev_honest_n": len(dev), "seed": V.SEED}, indent=1))
    print("frozen", a.stat, thr, "from", len(dev), "DEV honest copies")


def report(a):
    fz = json.loads(V.FROZEN.read_text()); st, thr = fz["stat"], fz["thr"]
    T = [r for r in V.load("test") if r["domain"] == "syn"]
    for r in T:
        r["DP2"] = r[st]
    neg, pos, lad = ([r for r in T if r["label"] == l] for l in ("neg", "pos", "ladder"))
    dets = ("DP2", "DP1", "D3")
    print(f"PART A. Statistic {st}. Thresholds from DEV honest: " + ", ".join(f"{d} {thr[d]:.3f}" for d in dets) + f".  TEST: {len({r['src'] for r in T})} scenes, honest n={len(neg)}, main-set edits n={len(pos)}")
    fp = {d: sum(r[d] > thr[d] for r in neg) for d in dets}
    for d in dets:
        print(f"  {d}: honest flagged {fp[d]}/{len(neg)} = {fp[d]/len(neg)*100:.2f}% (CP 95% upper {V.cp_upper(fp[d], len(neg))*100:.2f}%)   pooled {np.mean([r[d] > thr[d] for r in pos]):.3f}   "
              + "  ".join(f"{k} {np.mean([r[d] > thr[d] for r in pos if r['cls'] == k]):.3f}" for k in s2.ALL_EDITS))
    print("  honest flagged per tool (DP2 | D3):  " + "  ".join(f"{t} {sum(r['DP2'] > thr['DP2'] for r in neg if r['tool'] == t)}|{sum(r['D3'] > thr['D3'] for r in neg if r['tool'] == t)}" for t in P.TOOLS))
    print("  honest flagged per quality (DP2):  " + "  ".join(f"q{q} {sum(r['DP2'] > thr['DP2'] for r in neg if r['q'] == str(q))}/{sum(1 for r in neg if r['q'] == str(q))}" for q in (50, 75, 90, 95)))
    for cls, unit in (("brightness", "grey levels on 1%"), ("texture", "noise amplitude on 2%"), ("blur", "sigma on 2%")):
        vals = sorted({r["param"] for r in lad if r["cls"] == cls})
        print(f"  ladder {cls} ({unit}):  " + "   ".join(f"{v:g}: " + " ".join(f"{d} {np.mean([r[d] > thr[d] for r in lad if r['cls'] == cls and r['param'] == v]):.2f}" for d in dets) for v in vals))
    print("  brightness 2 by quality (DP2 | DP1 | D3):  " + "  ".join(
        f"q{q} " + "|".join(f"{np.mean([r[d] > thr[d] for r in lad if r['cls'] == 'brightness' and r['param'] == 2 and r['q'] == str(q)]):.2f}" for d in dets) for q in (50, 75, 90, 95)))
    rng = np.random.default_rng(0)
    srcs = sorted({r["src"] for r in pos}); by = {s: [r for r in pos if r["src"] == s] for s in srcs}
    diffs = []
    for _ in range(500):
        rs = [r for k in rng.integers(0, len(srcs), len(srcs)) for r in by[srcs[k]]]
        diffs.append(np.mean([r["DP2"] > thr["DP2"] for r in rs]) - np.mean([r["D3"] > thr["D3"] for r in rs]))
    d = np.mean([r["DP2"] > thr["DP2"] for r in pos]) - np.mean([r["D3"] > thr["D3"] for r in pos]); ci = np.percentile(diffs, [2.5, 97.5])
    ub = V.cp_upper(fp["DP2"], len(neg))
    r1, r2 = ub <= 0.03, d >= 0.05 and ci[0] > 0
    print(f"  RULE 1 (DP2 honest upper bound <= 3%): {ub*100:.2f}% -> {'ok' if r1 else 'FAIL'}")
    print(f"  RULE 2 (DP2 - D3 >= 0.05, CI excludes 0): {d:+.3f}, 95% CI [{ci[0]:+.3f}, {ci[1]:+.3f}] -> {'ok' if r2 else 'FAIL'}")
    print(f"PART A: DP2 {'PASSES' if r1 and r2 else 'DOES NOT PASS'} detection")


FZ = {}


def attack_case(args):
    i, k = args
    rng = np.random.default_rng([V.SEED, i, 152])
    tool = P.TOOLS[k % len(P.TOOLS)]
    st, thr = FZ["stat"], FZ["thr"]
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        img = V.source("syn", i); parent = np.asarray(img)
        probe = P.make_probe(V.SEED * 100000 + i + 7)
        q = int(rng.choice([50, 75, 90, 95]))
        variant = str(rng.choice(P.VARIANTS[tool])) if tool in P.VARIANTS else ""
        model = V.fit2(probe, P.t_encode(tool, P.t_resize(tool, probe, variant, tmp), q, tmp, "p.jpg"))
        mid = P.t_resize(tool, parent, variant, tmp)
        D = P.dct_blocks(P.predict(model, parent))
        f = Image.open(P.t_encode(tool, mid, q, tmp, "c.jpg")); f.load()
        qf = int(estimate_jpeg_quality(f))
        ens = s2.Ens(s2.ensemble(img, {"name": "resize", "q": qf, "p": {"width": P.W_OUT, "height": P.H_OUT, "resample": "bicubic"}}), 8)

        def dp2(arr):
            return V.stats2(model, D, P.t_encode(tool, arr, q, tmp, "a.jpg"))[st]

        def d3(arr):
            g = Image.open(P.t_encode(tool, arr, q, tmp, "a.jpg")); g.load()
            return ens.score(np.asarray(g.convert("RGB")), 1.0)

        det = {"DP2": dp2, "D3": d3}
        honest = {d: fn(mid) for d, fn in det.items()}
        for kind in A14.KINDS:
            for area in A14.AREAS:
                s = max(3, int(round(np.sqrt(area * P.H_OUT * P.W_OUT))))
                noise = rng.uniform(-1, 1, (s, s, 3)).astype(np.float32)
                best = {d: 0.0 for d in det}
                for (y, x) in A14.placements(mid, s, rng):
                    for d, fn in det.items():
                        t = thr[d]
                        if honest[d] > t:
                            continue
                        if fn(A14.apply_k(mid, kind, A14.CAP, y, x, s, noise)) <= t:
                            best[d] = A14.CAP; continue
                        lo, hi = 0.0, A14.CAP
                        for _ in range(A14.STEPS):
                            m = (lo + hi) / 2
                            lo, hi = (m, hi) if fn(A14.apply_k(mid, kind, m, y, x, s, noise)) <= t else (lo, m)
                        best[d] = max(best[d], lo)
                for d in det:
                    rows.append({"src": i, "tool": tool, "q": q, "kind": kind, "area": area, "detector": d, "evaded_amp": best[d], "honest_score": honest[d]})
    return rows


def attack(a):
    FZ.update(json.loads(V.FROZEN.read_text()))
    with Pool(2) as p:
        rows = [r for rs in p.imap(attack_case, [(i, k) for k, i in enumerate(range(60, 100))], chunksize=1) for r in rs]
    with open(HERE / "step15_evaded.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    n = len({r["src"] for r in rows}); thr = FZ["thr"]
    print(f"PART B. Median largest undetected amplitude (cap {A14.CAP:.0f}; {n} TEST scenes per cell; blur sigma = amplitude / 20). Statistic {FZ['stat']}.")
    ok = 0
    for kind in A14.KINDS:
        for area in A14.AREAS:
            m = {d: float(np.median([r["evaded_amp"] for r in rows if r["kind"] == kind and r["area"] == area and r["detector"] == d])) for d in ("DP2", "D3")}
            ok += m["DP2"] <= m["D3"]
            print(f"  {kind:10s} {area*100:4.1f}%   DP2 {m['DP2']:6.1f}   D3 {m['D3']:6.1f}   {'DP2 lower or equal' if m['DP2'] <= m['D3'] else 'D3 lower'}")
    for kind in ("brightness", "texture"):
        print(f"  {kind}, all areas, by JPEG quality (median DP2 | D3): " + "  ".join(
            f"q{q}: {np.median([r['evaded_amp'] for r in rows if r['kind']==kind and r['q']==q and r['detector']=='DP2']):.1f} | {np.median([r['evaded_amp'] for r in rows if r['kind']==kind and r['q']==q and r['detector']=='D3']):.1f} (n={len({r['src'] for r in rows if r['q']==q})})"
            for q in (50, 75, 90, 95) if any(r["q"] == q for r in rows)))
    print(f"  honest copy already flagged: DP2 {len({r['src'] for r in rows if r['detector']=='DP2' and r['honest_score'] > thr['DP2']})}, D3 {len({r['src'] for r in rows if r['detector']=='D3' and r['honest_score'] > thr['D3']})} of {n} cases")
    print(f"PART B: DP2 lower or equal in {ok} of 9 cells (need 7) -> {'YES' if ok >= 7 else 'NO'}")
