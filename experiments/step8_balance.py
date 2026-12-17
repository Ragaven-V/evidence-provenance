"""Step 8: balance D3 and D4 on NEW photos. See docs/PREREGISTRATION_STEP8.md (and Amendment 1).

  python experiments/step8_balance.py scores --photos DIR --out step8_photos      # dev + test scores
  python experiments/step8_balance.py report --out step8_photos                   # thresholds from dev, results on test
"""
import argparse, csv, json, sys
from pathlib import Path

import numpy as np
from scipy.stats import beta

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
import step6_blur as s6

HERE = Path(__file__).resolve().parent
SEEDS = list(range(200, 206))
QS = [99.5, 99.8, 99.9]


def scores(photos, out):
    paths = sorted(str(q) for q in Path(photos).iterdir() if q.suffix.lower() in (".jpg", ".jpeg", ".png"))
    s6.PHOTOS = paths
    s2.PHOTOS = paths
    rows = s6.build(SEEDS)
    for r in rows:
        r["split"] = "dev" if r["src"] % 2 == 0 else "test"
        r["photo"] = Path(paths[r["src"]]).name
    with open(HERE / f"{out}_scores.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    print("rows", len(rows), "photos", len(paths))


def cp_upper(k, n, a=0.05):
    return 1.0 if k == n else float(beta.ppf(1 - a / 2, k + 1, n - k))


def report(out):
    rows = list(csv.DictReader(open(HERE / f"{out}_scores.csv")))
    for r in rows:
        r["D3"], r["D4"] = float(r["D3"]), float(r["D4"])
    dev_neg = [r for r in rows if r["split"] == "dev" and r["label"] == "neg" and r["subtype"] != "L4"]
    test = [r for r in rows if r["split"] == "test"]
    tneg = [r for r in test if r["label"] == "neg"]
    n4 = len(dev_neg)
    t3 = float(np.quantile([r["D3"] for r in dev_neg], 0.99))
    print(f"DEV honest (L0-L3) n={n4}; t3 (99th) = {t3:.4f}")
    dets = {"D3": lambda r: r["D3"] > t3}
    t99 = float(np.quantile([r["D4"] for r in dev_neg], 0.99))
    dets["D5photo"] = lambda r, t=t99: r["D3"] > t3 or r["D4"] > t
    thr = {"D5photo": t99}
    for q in QS:
        if n4 < 1000 and q >= 99.8:
            print(f"Q={q}: NOT ESTIMABLE (dev honest scores {n4} < 1000)")
            continue
        t = float(np.quantile([r["D4"] for r in dev_neg], q / 100))
        thr[f"C{q}"] = t
        dets[f"C{q}"] = lambda r, t=t: r["D3"] > t3 or r["D4"] > t
    print("t4:", {k: round(v, 3) for k, v in thr.items()})
    kinds = s2.ALL_EDITS
    pos = [r for r in test if r["label"] == "pos"]
    print(f"TEST photos: {len({r['src'] for r in test})}, honest n={len(tneg)}, edits n={len(pos)}")
    tab = {}
    for d, f in dets.items():
        k = sum(f(r) for r in tneg)
        tab[d] = {"fpr": k / len(tneg), "ub": cp_upper(k, len(tneg)),
                  "pooled": float(np.mean([f(r) for r in pos])),
                  **{kk: float(np.mean([f(r) for r in pos if r["subtype"] == kk])) for kk in kinds}}
    print(f"{'det':9s} FPR   CP95ub  pooled " + " ".join(f"{k:>9s}" for k in kinds))
    for d, v in tab.items():
        print(f"{d:9s} {v['fpr']*100:4.2f}%  {v['ub']*100:5.2f}%  {v['pooled']:.3f}  " + " ".join(f"{v[k]:9.3f}" for k in kinds))
    gain = tab["D5photo"]["blur"] - tab["D3"]["blur"]
    print(f"\nD5photo blur gain over D3 = {gain:+.3f}")
    for d in [k for k in tab if k.startswith("C")]:
        v, b = tab[d], tab["D3"]
        r1 = abs(v["pooled"] - b["pooled"]) <= 0.02 and all(abs(v[k] - b[k]) <= 0.02 for k in kinds if k != "blur")
        r3 = (v["blur"] - b["blur"]) >= 0.5 * gain
        r4 = v["ub"] <= 0.012
        print(f"{d}: rule1 {'ok' if r1 else 'FAIL'} (non-blur types and pooled within 2 pts)  "
              f"rule3 {'ok' if r3 else 'FAIL'} (blur gain {v['blur']-b['blur']:+.3f} vs half {0.5*gain:+.3f})  rule4 {'ok' if r4 else 'FAIL'}")
    print("\nTest-oracle (99th pct of TEST honest) TPR, for continuity only:")
    for d in ("D3", "D4"):
        t = np.quantile([r[d] for r in tneg], 0.99)
        print(f"  {d}: pooled {np.mean([r[d] > t for r in pos]):.3f}  blur {np.mean([r[d] > t for r in pos if r['subtype']=='blur']):.3f}")
    json.dump({"t3": t3, "t4": thr}, open(HERE / f"{out}_frozen.json", "w"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd", choices=["scores", "report"])
    ap.add_argument("--photos"); ap.add_argument("--out", default="step8_photos")
    a = ap.parse_args()
    scores(a.photos, a.out) if a.cmd == "scores" else report(a.out)
