"""Step 16: the probe as a challenge issued by the log. See docs/PREREGISTRATION_STEP16.md.

  python experiments/step16_binding.py partA      # does the response answer the challenge?
  python experiments/step16_binding.py partB      # is a free seed worth anything to an attacker?
  python experiments/step16_binding.py report

`answers(probe, response_path)` is the content check that evidence_provenance.probe.check_probe_bindings accepts.
It needs jpeglib and, like steps 13 to 15, handles 640x480 inputs resized to 320x240 only.
"""
import argparse, csv, hashlib, json, sys, tempfile
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step13_probe as P
import step14_attack_probe as A14
import step15_probe_v2 as V
from evidence_provenance import probe as pr
from evidence_provenance.crypto import KeyPair
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.log import Log

HERE = Path(__file__).resolve().parent
SHARE_MIN = 0.50                 # fixed in the preregistration
K = 16                           # probes per scene in part B; probe 0 is the bound one
A_SEEDS, B_SCENES = range(40), range(150, 190)
EDITS = [("brightness", 2), ("brightness", 4), ("texture", 6), ("texture", 12)]
ROOM_AREA = 0.005
FZ = json.loads(V.FROZEN.read_text())
STAT, THR = FZ["stat"], FZ["thr"]["DP2"]
T0 = 1_800_000_000


# ---- content check ------------------------------------------------------------------------------
def share_explained(probe, response_path):
    """Share of the response's non-zero luma coefficients that the fitted tool model puts inside their bin."""
    model = V.fit2(probe, str(response_path))
    Cq, q = P.read_luma(str(response_path))
    d = V.outside(P.dct_blocks(P.predict(model, probe)), Cq, q, model["b"])
    nz = Cq != 0
    return float((d[nz] == 0).mean()) if nz.any() else 0.0


def answers(probe, response_path):
    try:
        if probe.shape != (P.H_IN, P.W_IN, 3):
            return False, 0.0
        with Image.open(response_path) as im:
            if im.size != (P.W_OUT, P.H_OUT):
                return False, 0.0
        s = share_explained(probe, response_path)
    except Exception:  # noqa: BLE001 - a response that cannot be read or fitted does not answer the challenge
        return False, 0.0
    return s >= SHARE_MIN, s


def _settings(rng, tool):
    q = int(rng.choice([50, 75, 90, 95]))
    variant = str(rng.choice(P.VARIANTS[tool])) if tool in P.VARIANTS else ""
    return q, variant


# ---- part A --------------------------------------------------------------------------------------
def a_case(i):
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        scene = np.asarray(make_scene(V.SEED * 10000 + 200 + i))
        for t, tool in enumerate(P.TOOLS):
            q, variant = _settings(np.random.default_rng([V.SEED, i, 16, t]), tool)
            run = lambda arr, name: P.t_encode(tool, P.t_resize(tool, arr, variant, tmp), q, tmp, name)
            probe = pr.make_probe(16_000_000 + i * 10 + t)
            other = pr.make_probe(17_000_000 + i * 10 + t)
            for kind, path in (("honest", run(probe, "h.jpg")), ("other_seed", run(other, "o.jpg")), ("scene", run(scene, "s.jpg"))):
                ok, share = answers(probe, path)
                rows.append({"i": i, "tool": tool, "variant": variant, "q": q, "kind": kind, "share": share, "accepted": int(ok)})
    return rows


# ---- part B --------------------------------------------------------------------------------------
def _key(label):
    return KeyPair(Ed25519PrivateKey.from_private_bytes(hashlib.sha256(label.encode()).digest()))


def bound_seed(i, parent_rgb, params):
    """The seed exactly as a station would get it: a log, its head, a witness challenge for that head."""
    author, witness = _key(f"step16 author {i}"), _key("step16 witness")
    parent_hash = hashlib.sha256(parent_rgb.tobytes()).hexdigest()
    log = Log(); log.append(author, "COLLECT", {"item": parent_hash}, T0 + i)
    receipt = pr.make_challenge(witness, log.signed_head(author, T0 + i), T0 + i + 1)
    return pr.challenge_seed(pr.receipt_challenge(receipt), parent_hash, "resize", params)


def b_case(args):
    i, k = args
    rng = np.random.default_rng([V.SEED, i, 161])
    tool = P.TOOLS[k % len(P.TOOLS)]
    q, variant = _settings(rng, tool)
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        parent = np.asarray(make_scene(V.SEED * 10000 + i))
        mid = P.t_resize(tool, parent, variant, tmp)
        enc = lambda arr, name: P.t_encode(tool, arr, q, tmp, name)
        fixed = {"honest": enc(mid, "c_honest.jpg")}
        for kind, amp in EDITS:
            arr = P.apply_edit(mid, "brightness", 0.01, rng, amp=amp) if kind == "brightness" else V.apply_texture(mid, 0.02, amp, rng)
            fixed[f"{kind}{amp}"] = enc(arr, f"c_{kind}{amp}.jpg")
        s = max(3, int(round(np.sqrt(ROOM_AREA * P.H_OUT * P.W_OUT))))
        noise = rng.uniform(-1, 1, (s, s, 3)).astype(np.float32)
        y, x = int(rng.integers(0, P.H_OUT - s)), int(rng.integers(0, P.W_OUT - s))
        seeds = [bound_seed(i, parent, {"width": P.W_OUT, "height": P.H_OUT, "resample": variant or tool, "quality": q})]
        seeds += [16_500_000 + 100 * i + j for j in range(1, K)]
        for j, seed in enumerate(seeds):
            probe = pr.make_probe(seed)
            resp = enc(P.t_resize(tool, probe, variant, tmp), "p.jpg")
            model = V.fit2(probe, resp)
            D = P.dct_blocks(P.predict(model, parent))
            score = lambda path: V.stats2(model, D, path)[STAT]
            row = {"src": i, "tool": tool, "variant": variant, "q": q, "j": j, "seed": seed, "share": share_explained(probe, resp)}
            for name, path in fixed.items():
                row[name] = score(path)
            for kind in ("brightness", "texture"):
                f = lambda m: score(enc(A14.apply_k(mid, kind, m, y, x, s, noise), "a.jpg"))
                if row["honest"] > THR:
                    room = 0.0
                elif f(A14.CAP) <= THR:
                    room = A14.CAP
                else:
                    lo, hi = 0.0, A14.CAP
                    for _ in range(A14.STEPS):
                        m = (lo + hi) / 2
                        lo, hi = (m, hi) if f(m) <= THR else (lo, m)
                    room = lo
                row[f"room_{kind}"] = room
            rows.append(row)
    return rows


def _write(name, rows):
    with open(HERE / name, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)


def part_a():
    with Pool(2) as p:
        rows = [r for rs in p.imap(a_case, list(A_SEEDS), chunksize=1) for r in rs]
    _write("step16_partA.csv", rows); print("part A rows", len(rows))


def part_b(limit=None):
    tasks = [(i, k) for k, i in enumerate(B_SCENES)][:limit]
    with Pool(2) as p:
        rows = [r for rs in p.imap(b_case, tasks, chunksize=1) for r in rs]
    _write("step16_partB.csv", rows); print("part B rows", len(rows))


# ---- report --------------------------------------------------------------------------------------
def report():
    cp = V.cp_upper
    A = list(csv.DictReader(open(HERE / "step16_partA.csv")))
    print(f"PART A. Response accepted when at least {SHARE_MIN:.0%} of its non-zero coefficients are explained. {len({(r['i'], r['tool']) for r in A})} cases.")
    res = {}
    for kind, want in (("honest", 1), ("other_seed", 0), ("scene", 0)):
        R = [r for r in A if r["kind"] == kind]
        sh = [float(r["share"]) for r in R]
        wrong = sum(int(r["accepted"]) != want for r in R)
        res[kind] = cp(wrong, len(R))
        what = "rejected" if want else "accepted"
        print(f"  {kind:10s} {what} {wrong}/{len(R)} (CP 95% upper {res[kind]:.2%})   share min {min(sh):.3f} median {np.median(sh):.3f} max {max(sh):.3f}")
    a1, a2 = res["honest"] <= 0.03, res["other_seed"] <= 0.03 and res["scene"] <= 0.03
    print(f"  A1 (honest rejected, upper <= 3%): {'ok' if a1 else 'FAIL'}    A2 (wrong accepted, upper <= 3% each): {'ok' if a2 else 'FAIL'}")
    print(f"PART A: {'SUPPORTED' if a1 and a2 else 'NOT SUPPORTED'}")

    B = list(csv.DictReader(open(HERE / "step16_partB.csv")))
    names = [f"{k}{a}" for k, a in EDITS]
    srcs = sorted({int(r["src"]) for r in B})
    S = {i: sorted([r for r in B if int(r["src"]) == i], key=lambda r: int(r["j"])) for i in srcs}
    det = {i: np.array([[float(r[n]) > THR for n in names] for r in S[i]]) for i in srcs}     # [seed, edit]

    def rates(ids, k):
        bound = np.mean([det[i][0] for i in ids])
        grind = np.mean([det[i][:k].all(axis=0) for i in ids])
        return bound, grind

    print(f"\nPART B. DP2 as frozen in step 15 (statistic {STAT}, threshold {THR:.3f}). {len(srcs)} scenes, {len(names)} fixed edits each = {len(srcs) * len(names)} pairs, {K} probes per scene.")
    rng = np.random.default_rng(16)
    out = {}
    for k in (2, 4, 8, 16):
        b, g = rates(srcs, k)
        boot = []
        for _ in range(500):
            ids = rng.choice(srcs, len(srcs))
            bb, gg = rates(ids, k); boot.append(bb - gg)
        lo, hi = np.percentile(boot, [2.5, 97.5])
        out[k] = (b - g, lo, hi)
        print(f"  attacker may pick among {k:2d} seeds: detected with bound seed {b:.3f}, with chosen seed {g:.3f}, drop {b - g:+.3f}  95% CI [{lo:+.3f}, {hi:+.3f}]")
    print("  detection by a single seed, averaged over all 16: %.3f   (bound seed: %.3f)" % (np.mean([det[i].mean() for i in srcs]), rates(srcs, 1)[0]))
    for e, n in enumerate(names):
        print(f"    {n:13s} bound {np.mean([det[i][0, e] for i in srcs]):.2f}   all 16 detect {np.mean([det[i][:, e].all() for i in srcs]):.2f}   any of 16 detects {np.mean([det[i][:, e].any() for i in srcs]):.2f}")
    for kind in ("brightness", "texture"):
        r0 = np.array([float(S[i][0][f"room_{kind}"]) for i in srcs]); rb = np.array([max(float(r[f"room_{kind}"]) for r in S[i]) for i in srcs])
        ok = r0 > 0
        print(f"  room, {kind} on {ROOM_AREA:.1%}: median with bound seed {np.median(r0):.1f}, with best of {K} {np.median(rb):.1f}; median ratio {np.median(rb[ok] / r0[ok]):.2f} (n={int(ok.sum())}); best seed gives at least 1.25x room in {np.mean(rb[ok] >= 1.25 * r0[ok]):.0%} of scenes")
    hon = {i: np.array([float(r["honest"]) > THR for r in S[i]]) for i in srcs}
    print(f"  honest copy flagged: bound seed {sum(hon[i][0] for i in srcs)}/{len(srcs)}; under at least one of {K} seeds {sum(hon[i].any() for i in srcs)}/{len(srcs)}; all seed-copy pairs {sum(hon[i].sum() for i in srcs)}/{len(srcs) * K}")
    sh = [float(r["share"]) for r in B]
    print(f"  share of the response explained, all {len(sh)} honest fits: min {min(sh):.3f} median {np.median(sh):.3f}")
    d, lo, hi = out[16]
    # The rule is checked on whole counts. (Checked as a difference of two floating-point rates, 8/160 came out as 0.04999... and
    # failed ">= 0.05"; that was an arithmetic slip in this script, found on the first report, not a change of the rule.)
    n_pairs = len(srcs) * len(names)
    k_bound = int(sum(det[i][0].sum() for i in srcs)); k_grind = int(sum(det[i].all(axis=0).sum() for i in srcs))
    okb = (k_bound - k_grind) * 100 >= 5 * n_pairs and lo > 0
    print(f"  counts: detected with bound seed {k_bound}/{n_pairs}, with chosen seed {k_grind}/{n_pairs}, difference {k_bound - k_grind} pairs (the rule needs at least {-(-5 * n_pairs // 100)})")
    print(f"  STATEMENT B (drop with 16 seeds >= 0.05 and CI excludes 0): {d:+.3f} [{lo:+.3f}, {hi:+.3f}] -> {'SUPPORTED' if okb else 'NOT SUPPORTED'}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["partA", "partB", "report"]); ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    {"partA": part_a, "partB": lambda: part_b(a.limit), "report": report}[a.cmd]()
