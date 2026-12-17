"""Step 17: testing the sensitivity limit of DP2. See docs/SENSITIVITY_BOUND.md and docs/PREREGISTRATION_STEP17.md.

  python experiments/step17_bound.py run
  python experiments/step17_bound.py report

`certificate(model, D)` returns, per block, the guaranteed and the typical brightness limit; its largest guaranteed value is the
certificate of the image.
"""
import argparse, csv, json, sys, tempfile
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from scipy.fft import dctn
from scipy.stats import beta, spearmanr

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step13_probe as P
import step15_probe_v2 as V
from evidence_provenance.demo_scenario import make_scene

HERE = Path(__file__).resolve().parent
FZ = json.loads(V.FROZEN.read_text())
STAT, TAU = FZ["stat"], FZ["thr"]["DP2"]
EPS = 0.005                                   # the activity term of statistic L2e05
assert STAT == "L2e05"
SCENES, QS = range(190, 250), (50, 75, 90, 95)


def terms(model, D, corrected=False):
    """W_k (largest bin width), s_k per block, and the luma gain c.

    corrected=True adds 2|b - 0.5| steps: the width needed when the tool's real rounding point is not the fitted b but lies
    between b and 0.5 (docs/SENSITIVITY_BOUND.md, "Correction"). The first run of step 17 used corrected=False.
    """
    W = (max(1.0, 2.0 * (1.0 - model["b"])) + (2.0 * abs(model["b"] - 0.5) if corrected else 0.0)) * model["q"]
    act = np.sqrt((D ** 2).mean(axis=(2, 3)))
    s = model["sigma"] + EPS * act[..., None, None]
    return W, s, float(model["g"][:3].sum())


def certificate(model, D, corrected=False):
    W, s, c = terms(model, D, corrected)
    return (W[0, 0] + TAU * s[..., 0, 0]) / (4 * c), (W[0, 0] / 2 + TAU * s[..., 0, 0]) / (8 * c)


def edit_size(model, D, before, after, corrected=False):
    """E(delta) per block for a pixel edit made before the encoder (the theorem's left-hand side)."""
    W, s, _ = terms(model, D, corrected)
    delta = dctn(P.to_blocks((after.astype(np.float64) - before.astype(np.float64)) @ model["g"][:3]), axes=(2, 3), norm="ortho")
    return np.sqrt(((np.maximum(0.0, np.abs(delta) - 2 * W) / s) ** 2).sum(axis=(2, 3)))


def case(args):
    i, k = args
    rng = np.random.default_rng([V.SEED, i, 17])
    tool = P.TOOLS[k % 6]; q = QS[(k // 6 + k % 6) % 4]
    variant = str(rng.choice(P.VARIANTS[tool])) if tool in P.VARIANTS else ""
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        parent = np.asarray(make_scene(V.SEED * 10000 + i)); probe = P.make_probe(17_000_000 + i)
        model = V.fit2(probe, P.t_encode(tool, P.t_resize(tool, probe, variant, tmp), q, tmp, "p.jpg"))
        D = P.dct_blocks(P.predict(model, parent)); mid = P.t_resize(tool, parent, variant, tmp)
        score = lambda arr: V.stats2(model, D, P.t_encode(tool, arr, q, tmp, "a.jpg"))[STAT]
        honest = score(mid)
        AG, AT = certificate(model, D)
        AG2 = certificate(model, D, corrected=True)[0]
        both = lambda E: (float(edit_size(model, D, mid, E).max()), float(edit_size(model, D, mid, E, corrected=True).max()))
        nb = AG.shape
        picks = {"rand": (int(rng.integers(1, nb[0] - 1)), int(rng.integers(1, nb[1] - 1))),
                 "max": tuple(int(v) for v in np.unravel_index(AG.argmax(), nb)), "min": tuple(int(v) for v in np.unravel_index(AG.argmin(), nb))}
        for name, (by, bx) in picks.items():
            sl = (slice(8 * by, 8 * by + 8), slice(8 * bx, 8 * bx + 8))
            blk = mid[sl].astype(int); sign = 1 if blk.mean() < 128 else -1

            def bright(A):
                E = mid.copy(); E[sl] = np.clip(blk + sign * A, 0, 255); return E

            clips = lambda A: bool(((blk + sign * A) < 0).any() or ((blk + sign * A) > 255).any())
            ag, at = float(AG[by, bx]), float(AT[by, bx])
            row = {"src": i, "tool": tool, "variant": variant, "q": q, "block": name, "by": by, "bx": bx, "honest": honest, "b": float(model["b"]),
                   "W0": float(terms(model, D)[0][0, 0]), "s0": float(terms(model, D)[1][by, bx, 0, 0]), "c": terms(model, D)[2],
                   "A_G": ag, "A_T": at, "cert_image": float(AG.max()),
                   "A_G2": float(AG2[by, bx]), "cert_image2": float(AG2.max())}
            # typical formula: first whole number of grey levels that is flagged
            first = ""
            for A in range(1, int(np.floor(ag)) + 3):
                if clips(A):
                    break
                if score(bright(A)) > TAU:
                    first = A; break
            row["A_m"] = first
            # G1: brightness above the guaranteed limit
            for tag, A in (("g1a", int(np.floor(ag)) + 1), ("g1b", int(np.floor(ag)) + 2), ("g1c", max(int(np.floor(ag)) + 1, int(round(1.5 * ag)))),
                           ("g1d", int(np.floor(row["A_G2"])) + 1)):       # g1d: added with the correction, after the first run
                if clips(A):
                    row[tag] = "clip"
                else:
                    E = bright(A)
                    row[tag] = "%d:%.3f:%.3f:%.3f" % ((A, both(E)[0], score(E), both(E)[1]))
            # G2: texture on a 24x24 patch around the block
            y0, x0 = int(np.clip(8 * by - 8, 0, P.H_OUT - 24)), int(np.clip(8 * bx - 8, 0, P.W_OUT - 24))
            noise = rng.uniform(-1, 1, (24, 24, 3))

            def texture(a):
                E = mid.copy(); E[y0:y0 + 24, x0:x0 + 24] = np.clip(np.rint(mid[y0:y0 + 24, x0:x0 + 24] + a * noise), 0, 255); return E

            a_g = ""
            for a in np.arange(0.5, 255.01, 0.5):
                if edit_size(model, D, mid, texture(a)).max() > 2 * TAU * 1.02:
                    a_g = float(a); break
            row["tex_a_G"] = a_g
            if a_g == "":
                row["g2a"] = row["g2b"] = row["g2c"] = row["g2d"] = "unreached"; row["tex_a_m"] = row["tex_a_G2"] = ""
            else:
                a_g2 = ""
                for a in np.arange(a_g, 255.01, 0.5):
                    if both(texture(a))[1] > 2 * TAU * 1.02:
                        a_g2 = float(a); break
                row["tex_a_G2"] = a_g2
                for tag, a in (("g2a", a_g), ("g2b", min(255.0, 1.5 * a_g)), ("g2c", a_g2), ("g2d", "" if a_g2 == "" else min(255.0, 1.5 * a_g2))):
                    if a == "":
                        row[tag] = "unreached"; continue
                    E = texture(a)
                    row[tag] = "%.1f:%.3f:%.3f:%.3f" % ((a, both(E)[0], score(E), both(E)[1]))
                lo, hi = 0.0, a_g                    # first detected texture amplitude, by bisection (to 0.5)
                while hi - lo > 0.5:
                    m = (lo + hi) / 2
                    lo, hi = (lo, m) if score(texture(m)) > TAU else (m, hi)
                row["tex_a_m"] = hi
            rows.append(row)
    return rows


def run(limit=None):
    tasks = [(i, k) for k, i in enumerate(SCENES)][:limit]
    with Pool(2) as p:
        rows = [r for rs in p.imap(case, tasks, chunksize=1) for r in rs]
    with open(HERE / "step17_test.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print("rows", len(rows))


def report():
    R = list(csv.DictReader(open(HERE / "step17_test.csv")))
    n_all = len(R); n_img = len({r["src"] for r in R})
    flagged_honest = sorted({r["src"] for r in R if float(r["honest"]) > TAU})
    G = [r for r in R if float(r["honest"]) <= TAU]
    print(f"STEP 17. DP2 as frozen (statistic {STAT}, tau {TAU:.3f}). {n_img} scenes, {n_all} blocks. Honest copy flagged in {len(flagged_honest)} scenes {flagged_honest}: their {n_all - len(G)} blocks are outside the theorem.")
    miss = []
    for part, tags in (("G1 brightness above the guaranteed limit", ("g1a", "g1b", "g1c")), ("G2 texture, general form", ("g2a", "g2b"))):
        n = k = skip = 0; sizes = []
        for r in G:
            for t in tags:
                v = r[t]
                if v in ("clip", "unreached"):
                    skip += 1; continue
                amp, size, sc = v.split(":")[:3]; n += 1; sizes.append(float(size) / (2 * TAU))
                if float(sc) > TAU:
                    k += 1
                else:
                    miss.append((r["src"], r["tool"], r["q"], r["block"], t, v))
        print(f"  {part}: flagged {k}/{n}, skipped {skip}; edit size / (2 tau): min {min(sizes):.3f} median {np.median(sizes):.2f}")
    for m in miss:
        print("   MISS", m)
    print(f"  STATEMENT G as preregistered (no miss): {'SUPPORTED' if not miss else 'NOT SUPPORTED'}")
    if "A_G2" in R[0]:
        print("  Corrected theorem (bin width W' = W + 2|b - 0.5| q; found after the first run, see docs/SENSITIVITY_BOUND.md):")
        for part, tags in (("brightness", ("g1a", "g1b", "g1c", "g1d")), ("texture", ("g2a", "g2b", "g2c", "g2d"))):
            n = k = 0
            for r in G:
                for t in tags:
                    if r[t] in ("clip", "unreached"):
                        continue
                    f = r[t].split(":")
                    if float(f[3]) > 2 * TAU:
                        n += 1; k += float(f[2]) > TAU
            print(f"    {part}: edits above the corrected limit that were flagged: {k}/{n}")
        a2 = np.array([float(r["A_G2"]) for r in G]); a1 = np.array([float(r["A_G"]) for r in G])
        print(f"    corrected guaranteed limit against the first formula: median +{np.median(a2 - a1):.2f} grey levels, largest +{np.max(a2 - a1):.2f}")

    T = [r for r in G if r["A_m"] != ""]
    am = np.array([float(r["A_m"]) for r in T]); at = np.array([float(r["A_T"]) for r in T]); ag = np.array([float(r["A_G"]) for r in T])
    inband = (am >= at - 1) & (am <= at + 2)
    k, n = int(inband.sum()), len(T)
    lower = float(beta.ppf(0.025, k, n - k + 1)) if k else 0.0
    rho = float(spearmanr(at, am)[0])
    print(f"\n  Typical formula: {n} blocks with a first detected amplitude ({len(G) - n} without: clipping before detection).")
    print(f"  A_T - 1 <= A_m <= A_T + 2 in {k}/{n} = {k / n:.1%} (CP 95% lower {lower:.1%}); rank correlation {rho:.3f}; A_m - A_T: min {np.min(am - at):+.2f} median {np.median(am - at):+.2f} max {np.max(am - at):+.2f}")
    okT = k / n >= 0.90 and lower >= 0.85 and rho >= 0.90
    print(f"  STATEMENT T (>= 90%, lower bound >= 85%, correlation >= 0.90): {'SUPPORTED' if okT else 'NOT SUPPORTED'}")
    print("\n  By JPEG quality (blocks): median typical A_T | median first detected A_m | median guaranteed A_G | median A_G / A_m | image certificate median (max)")
    for q in QS:
        s = [j for j, r in enumerate(T) if int(r["q"]) == q]
        cert = [float(r["cert_image"]) for r in G if int(r["q"]) == q and r["block"] == "max"]
        extra = ""
        if "A_G2" in R[0]:
            g2 = np.array([float(r["A_G2"]) for r in T]); c2 = [float(r["cert_image2"]) for r in G if int(r["q"]) == q and r["block"] == "max"]
            extra = f"   corrected: guaranteed {np.median(g2[s]):.1f}, ratio {np.median(g2[s] / am[s]):.2f}, certificate {np.median(c2):.1f} ({max(c2):.1f})"
        print(f"    q{q}: {np.median(at[s]):5.1f} | {np.median(am[s]):5.1f} | {np.median(ag[s]):5.1f} | {np.median(ag[s] / am[s]):.2f} | {np.median(cert):.1f} ({max(cert):.1f})   n={len(s)}{extra}")
    print("  Image certificate (largest A_G), median by tool: " + "  ".join(
        f"{t} {np.median([float(r['cert_image']) for r in G if r['tool'] == t and r['block'] == 'max']):.1f}" for t in P.TOOLS))
    X = [r for r in G if r["tex_a_G"] != ""]
    tg = np.array([float(r["tex_a_G"]) for r in X]); tm = np.array([float(r["tex_a_m"]) for r in X])
    print(f"  Texture on 24x24: guaranteed amplitude reached in {len(X)}/{len(G)} blocks; median guaranteed {np.median(tg):.1f}, median first detected {np.median(tm):.1f}, median ratio {np.median(tg / tm):.2f}")
    for q in QS:
        s = [j for j, r in enumerate(X) if int(r["q"]) == q]
        if s:
            print(f"    q{q}: guaranteed {np.median(tg[s]):.1f}, first detected {np.median(tm[s]):.1f}   n={len(s)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["run", "report"]); ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    run(a.limit) if a.cmd == "run" else report()
