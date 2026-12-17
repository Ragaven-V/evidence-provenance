"""Step 11: benchmark and ablation ladder. See docs/PREREGISTRATION_STEP11.md.

  python experiments/step11_benchmark.py content --photos DIR1,DIR2   # writes step11_claims.csv, step11_items.csv
  python experiments/step11_benchmark.py report
  python experiments/step11_benchmark.py integrity --photos DIR1,DIR2
"""
import argparse, csv, json, shutil, sys, tempfile
from multiprocessing import Pool
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from scipy.stats import beta

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
from evidence_provenance.demo_scenario import make_scene, resigned_rewrite_bundle
from evidence_provenance.similarity import hamming, phash

HERE = Path(__file__).resolve().parent
FZ2 = json.loads((HERE / "step2_frozen.json").read_text())
SEEDS = [300, 301, 302]
N_SYN, DEV_SYN, DEV_PHOTO = 150, 60, 24
EDITS = ["noise", "brightness", "blur", "copymove"]
PHOTOS = []


def source(domain, seed, i):
    return make_scene(seed * 10000 + i) if domain == "syn" else s2.load_photo(PHOTOS[i])


def n_src(domain):
    return N_SYN if domain == "syn" else len(PHOTOS)


def r3_score(child, parent_img):
    """Content + declared parent, no parameters: best of 'resize' and 'located crop'."""
    h, w, _ = child.shape
    hyps = [np.asarray(parent_img.resize((w, h), Image.BICUBIC))]
    par = np.asarray(parent_img)
    if h < par.shape[0] and w < par.shape[1]:
        res = cv2.matchTemplate(cv2.cvtColor(par, cv2.COLOR_RGB2GRAY), cv2.cvtColor(child, cv2.COLOR_RGB2GRAY), cv2.TM_SQDIFF)
        _, _, loc, _ = cv2.minMaxLoc(res)
        hyps.append(par[loc[1]:loc[1] + h, loc[0]:loc[0] + w])
    return min(float(s2.blockmean(np.abs(hy.astype(np.int16) - child.astype(np.int16)).max(axis=2).astype(np.float32), 8).max()) for hy in hyps)


def splice(P, donor, area, q, rng):
    H, W, _ = P.shape
    s = max(3, int(round(np.sqrt(area * H * W))))
    y, x = int(rng.integers(0, H - s)), int(rng.integers(0, W - s))
    dy, dx = int(rng.integers(0, donor.shape[0] - s)), int(rng.integers(0, donor.shape[1] - s))
    E = P.copy(); E[y:y + s, x:x + s] = donor[dy:dy + s, dx:dx + s]
    return s2.enc_dec(Image.fromarray(E), q)


def process(args):
    domain, seed, i = args
    rng = np.random.default_rng([seed, i, 11, 0 if domain == "syn" else 1])
    n = n_src(domain)
    dev = i < (DEV_SYN if domain == "syn" else DEV_PHOTO)
    img = source(domain, seed, i)
    lo, hi = (0, DEV_SYN if domain == "syn" else DEV_PHOTO) if dev else (DEV_SYN if domain == "syn" else DEV_PHOTO, n)
    j = int(rng.choice([k for k in range(lo, hi) if k != i]))            # donor from the same split
    donor_img = source(domain, seed, j)
    base = {"domain": domain, "seed": seed, "src": i, "split": "dev" if dev else "test"}
    claims, deriv = [], None
    for c in range(2):
        cfg = s2.make_config(rng)
        M = s2.ensemble(img, cfg); P = M[0].astype(np.uint8)
        e3 = s2.Ens(M, FZ2["block"])
        donor = np.asarray(s2.geo(donor_img, cfg))
        kids = [("neg", t, 0.0, a) for t, a in s2.honest(img, cfg, rng)]
        deriv = deriv if deriv is not None else kids[0][3]
        for kind in EDITS:
            area = float(rng.choice(s2.AREAS))
            kids.append(("pos", "modify-" + kind, area, s2.edit(P, kind, area, cfg["q"], rng)))
        for area in (0.01, 0.05):
            kids.append(("pos", "splice", area, splice(P, donor, area, cfg["q"], rng)))
        for label, sub, area, kid in kids:
            claims.append(dict(base, cfg=f"{cfg['name']}-q{cfg['q']}", label=label, cls=sub, area=area, R1=0.0,
                               R2=s2.d2(kid), R3=r3_score(kid, img), R4a=s2.d0(kid, P), R4b=e3.score(kid, FZ2["floor"])))
    q = int(rng.choice([50, 70, 90]))
    items = [dict(base, label="neg", cls="original", ph=phash(img)),
             dict(base, label="pos", cls="omit-parent", ph=phash(Image.fromarray(deriv))),
             dict(base, label="pos", cls="reencoded-dup", ph=phash(Image.fromarray(s2.enc_dec(img, q))))]
    return claims, items


def content(photo_dirs):
    tasks = [("syn", s, i) for s in SEEDS for i in range(N_SYN)] + [("photo", s, i) for s in SEEDS for i in range(len(PHOTOS))]
    with Pool(2) as p:
        res = p.map(process, tasks, chunksize=4)
    claims = [r for c, _ in res for r in c]; items = [r for _, it in res for r in it]
    # nearest pHash distance to the ORIGINALS of the other sources in the same domain, seed and split (plus own original for attacks)
    groups = {}
    for r in items:
        if r["cls"] == "original":
            groups.setdefault((r["domain"], r["seed"], r["split"]), []).append((r["src"], r["ph"]))
    for r in items:
        pool = groups[(r["domain"], r["seed"], r["split"])]
        d = min(hamming(r["ph"], ph) for src, ph in pool if r["label"] == "pos" or src != r["src"])
        r["near"] = -d            # higher = more duplicate-like
        del r["ph"]
    for name, rows in (("claims", claims), ("items", items)):
        with open(HERE / f"step11_{name}.csv", "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print("claims", len(claims), "items", len(items))


def cp_upper(k, n):
    return 1.0 if k == n else float(beta.ppf(0.975, k + 1, n - k))


def report():
    claims = list(csv.DictReader(open(HERE / "step11_claims.csv")))
    items = list(csv.DictReader(open(HERE / "step11_items.csv")))
    rungs = ["R1", "R2", "R3", "R4a", "R4b"]
    for r in claims:
        for k in rungs: r[k] = float(r[k])
    for r in items: r["near"] = float(r["near"])
    rng = np.random.default_rng(0)
    for dom in ("syn", "photo"):
        C = [r for r in claims if r["domain"] == dom]
        thr = {k: float(np.quantile([r[k] for r in C if r["split"] == "dev" and r["label"] == "neg"], 0.99)) for k in rungs}
        T = [r for r in C if r["split"] == "test"]
        neg, pos = [r for r in T if r["label"] == "neg"], [r for r in T if r["label"] == "pos"]
        print(f"\n===== {dom.upper()}: derivation claims.  DEV honest n={sum(1 for r in C if r['split']=='dev' and r['label']=='neg')}, TEST honest n={len(neg)}, TEST attacks n={len(pos)}")
        classes = ["modify-noise", "modify-brightness", "modify-blur", "modify-copymove", "splice"]
        print(f"{'rung':5s} {'FPR':>6s} {'CPub':>6s} {'pooled':>7s} " + " ".join(f"{c[-10:]:>10s}" for c in classes))
        tpr = {}
        for k in rungs:
            fp = sum(r[k] > thr[k] for r in neg)
            tpr[k] = float(np.mean([r[k] > thr[k] for r in pos]))
            print(f"{k:5s} {fp/len(neg)*100:5.2f}% {cp_upper(fp, len(neg))*100:5.2f}% {tpr[k]:7.3f} " +
                  " ".join(f"{np.mean([r[k] > thr[k] for r in pos if r['cls'] == c]):10.3f}" for c in classes))
        srcs = sorted({(r["seed"], r["src"]) for r in pos}); by = {s: [r for r in pos if (r["seed"], r["src"]) == s] for s in srcs}
        best = "R2" if tpr["R2"] >= tpr["R1"] else "R1"
        diffs = []
        for _ in range(500):
            rs = [r for idx in rng.integers(0, len(srcs), len(srcs)) for r in by[srcs[idx]]]
            diffs.append(np.mean([r["R4b"] > thr["R4b"] for r in rs]) - np.mean([r[best] > thr[best] for r in rs]))
        d = tpr["R4b"] - tpr[best]; ci = np.percentile(diffs, [2.5, 97.5])
        fpb = cp_upper(sum(r["R4b"] > thr["R4b"] for r in neg), len(neg))
        ok = d >= 0.05 and ci[0] > 0 and fpb <= 0.03
        print(f"H3 ({dom}): R4b - best of R1/R2 ({best}) = {d:+.3f}, 95% CI [{ci[0]:+.3f}, {ci[1]:+.3f}], R4b FPR bound {fpb*100:.2f}% -> {'SUPPORTED' if ok else 'NOT SUPPORTED'}")
        print(f"   R4b - R3 = {tpr['R4b']-tpr['R3']:+.3f}   R4b - R4a = {tpr['R4b']-tpr['R4a']:+.3f}")
        I = [r for r in items if r["domain"] == dom]
        t = float(np.quantile([r["near"] for r in I if r["split"] == "dev" and r["label"] == "neg"], 0.99))
        TI = [r for r in I if r["split"] == "test"]; ng = [r for r in TI if r["label"] == "neg"]
        fp = sum(r["near"] > t for r in ng)
        print(f"--- submitted items (R2 and above; R1 flags none). DEV 1% threshold: Hamming distance < {-t:.0f}; shipped rule: <= 10")
        print(f"   honest originals flagged {fp}/{len(ng)} (CP upper {cp_upper(fp, len(ng))*100:.1f}%); with shipped rule {sum(r['near'] >= -10 for r in ng)}/{len(ng)}")
        for c in ("omit-parent", "reencoded-dup"):
            ps = [r for r in TI if r["cls"] == c]
            print(f"   {c:14s} detected {np.mean([r['near'] > t for r in ps]):.3f}  (shipped rule {np.mean([r['near'] >= -10 for r in ps]):.3f})  n={len(ps)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["content", "report", "integrity"]); ap.add_argument("--photos", default="")
    a = ap.parse_args()
    for d in [x for x in a.photos.split(",") if x]:
        PHOTOS += sorted(str(q) for q in Path(d).iterdir() if q.suffix.lower() in (".jpg", ".jpeg", ".png"))
    PHOTOS.sort(key=lambda p: Path(p).name)
    if a.cmd == "content": content(a.photos)
    elif a.cmd == "report": report()
    else:
        import step11_integrity; step11_integrity.main(PHOTOS)
