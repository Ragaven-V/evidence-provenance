"""Step 12 part B: honest copies from more tools. See docs/PREREGISTRATION_STEP12.md.

  python experiments/step12_tools.py --photos DIR1,DIR2
"""
import argparse, csv, json, subprocess, sys, tempfile
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.stats import beta

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
import step11_benchmark as b
from evidence_provenance.transforms import estimate_jpeg_quality

HERE = Path(__file__).resolve().parent
FZ2 = json.loads((HERE / "step2_frozen.json").read_text())
TOOLS = ["T1-imagemagick", "T2-ffmpeg", "T3-libvips", "T4-skimage"]


def run(cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def tool_copy(tool, img, cfg, tmp):
    """Return (pixels, declared_quality). The tool does the geometry and the JPEG encoding itself where it can."""
    src, dst = str(Path(tmp) / "in.png"), str(Path(tmp) / "out.jpg")
    img.save(src)
    p, q = cfg["p"], cfg["q"]
    if tool == "T1-imagemagick":
        geo = ["-resize", f"{p['width']}x{p['height']}!"] if cfg["name"] == "resize" else ["-crop", f"{p['right']-p['left']}x{p['bottom']-p['top']}+{p['left']}+{p['top']}", "+repage"]
        run(["convert", src] + geo + ["-quality", str(q), dst])
    elif tool == "T2-ffmpeg":
        vf = f"scale={p['width']}:{p['height']}:flags=bicubic" if cfg["name"] == "resize" else f"crop={p['right']-p['left']}:{p['bottom']-p['top']}:{p['left']}:{p['top']}"
        qv = {50: 12, 75: 6, 90: 3, 95: 2}[q]
        run(["ffmpeg", "-y", "-i", src, "-vf", vf, "-q:v", str(qv), "-frames:v", "1", dst])
    elif tool == "T3-libvips":
        import pyvips
        im = pyvips.Image.new_from_file(src)
        im = im.resize(p["width"] / im.width, vscale=p["height"] / im.height) if cfg["name"] == "resize" else im.crop(p["left"], p["top"], p["right"] - p["left"], p["bottom"] - p["top"])
        im.jpegsave(dst, Q=q)
    else:
        from skimage.transform import resize
        a = np.asarray(img)
        if cfg["name"] == "resize":
            a = np.clip(np.rint(resize(a, (p["height"], p["width"]), anti_aliasing=True, preserve_range=True)), 0, 255).astype(np.uint8)
        else:
            a = a[p["top"]:p["bottom"], p["left"]:p["right"]]
        Image.fromarray(a).save(dst, "JPEG", quality=q)
    f = Image.open(dst); f.load()
    return np.asarray(f.convert("RGB")), int(estimate_jpeg_quality(f))


def task(args):
    domain, i = args
    seed = 300
    rng = np.random.default_rng([seed, i, 122, 0 if domain == "syn" else 1])
    img = b.source(domain, seed, i)
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for c in range(2):
            cfg = s2.make_config(rng)
            for tool in TOOLS:
                kid, qfile = tool_copy(tool, img, cfg, tmp)
                dcfg = dict(cfg, q=qfile)           # the honest record declares the quality the file really has
                M = s2.ensemble(img, dcfg); P = M[0].astype(np.uint8)
                out.append({"domain": domain, "src": i, "tool": tool, "cfg": f"{cfg['name']}-q{cfg['q']}", "q_file": qfile,
                            "R3": b.r3_score(kid, img), "R4a": s2.d0(kid, P), "R4b": s2.Ens(M, FZ2["block"]).score(kid, FZ2["floor"]),
                            "D1": s2.d1(kid, P)})
    return out


def cp_upper(k, n):
    return 1.0 if k == n else float(beta.ppf(0.975, k + 1, n - k))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--photos", default=""); a = ap.parse_args()
    for d in [x for x in a.photos.split(",") if x]:
        b.PHOTOS += sorted(str(q) for q in Path(d).iterdir() if q.suffix.lower() in (".jpg", ".jpeg", ".png"))
    b.PHOTOS.sort(key=lambda p: Path(p).name)
    claims = list(csv.DictReader(open(HERE / "step11_claims.csv")))
    thr = {dom: {k: float(np.quantile([float(r[k]) for r in claims if r["domain"] == dom and r["split"] == "dev" and r["label"] == "neg"], 0.99)) for k in ("R3", "R4a", "R4b")} for dom in ("syn", "photo")}
    tasks = [("syn", i) for i in range(b.DEV_SYN, b.N_SYN)] + [("photo", i) for i in range(b.DEV_PHOTO, len(b.PHOTOS))]
    with Pool(2) as p:
        rows = [r for rs in p.map(task, tasks, chunksize=2) for r in rs]
    with open(HERE / "step12_tools_scores.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    for dom in ("syn", "photo"):
        print(f"\n{dom.upper()}: honest copies flagged (count, Clopper-Pearson 95% upper bound); thresholds", {k: round(v, 3) for k, v in thr[dom].items()})
        for tool in TOOLS:
            for kind in ("resize", "crop"):
                rs = [r for r in rows if r["domain"] == dom and r["tool"] == tool and r["cfg"].startswith(kind)]
                line = f"  {tool:15s} {kind:6s} n={len(rs):3d} "
                for k in ("R3", "R4a", "R4b"):
                    fp = sum(r[k] > thr[dom][k] for r in rs)
                    line += f" {k} {fp:3d} ({cp_upper(fp, len(rs))*100:5.1f}%)"
                print(line + f"   exact pixels differ: median {np.median([r['D1'] for r in rs])*100:.0f}%   median R4b score {np.median([r['R4b'] for r in rs]):.2f}")
            rs = [r for r in rows if r["domain"] == dom and r["tool"] == tool]
            fp = sum(r["R4b"] > thr[dom]["R4b"] for r in rs)
            print(f"  -> R4b tolerates {tool}: {fp}/{len(rs)} flagged, upper bound {cp_upper(fp, len(rs))*100:.1f}% -> {'YES' if cp_upper(fp, len(rs)) <= 0.03 else 'NO'}")
