"""Step 11, log-level classes: replace, reorder, fork, backdate, forged EXIF dates.
See docs/PREREGISTRATION_STEP11.md. These validate mechanisms; they are not measured detection rates.

  python experiments/step11_benchmark.py integrity
"""
import json, shutil, tempfile
from pathlib import Path

from PIL import Image

from evidence_provenance.crypto import KeyPair
from evidence_provenance.demo_scenario import make_scene, resigned_rewrite_bundle
from evidence_provenance.log import Entry, Log
from evidence_provenance.station import Station
from evidence_provenance.sync import WitnessStore, audit_bundle, load_bundle
from evidence_provenance.timewin import make_receipt, time_windows
from evidence_provenance.transforms import render_to_file
from evidence_provenance.verifier import verify_bundle

T, N = 1_700_000_000, 40
RP = {"width": 80, "height": 60, "resample": "lanczos", "output_format": "JPEG", "jpeg_quality": 90}
FILE_CODES = {"FILE_MISSING", "FILE_HASH_MISMATCH", "UNREADABLE_IMAGE"}


def build(work, k, anchor=True, exif=None, t0=T):
    """Honest station: collect, (anchor a peer head), derive, collect. Returns station, peer key."""
    a = Station.init(work / "A", f"A{k}")
    peer = KeyPair.generate()
    plog = Log(); plog.append(peer, "COLLECT", {"item": "p"}, t0 + 5)
    o1 = make_scene(5000 + k, (160, 120))
    o1.save(work / "o1.png") if exif is None else o1.save(work / "o1.jpg", "JPEG", quality=95, exif=exif[0])
    e = a.collect(work / ("o1.png" if exif is None else "o1.jpg"), "Officer", "camera", now=t0 + 1)
    if anchor:
        a.anchor(plog.signed_head(peer, t0 + 5), now=t0 + 6)
    render_to_file(o1, "resize", RP, work / "d1.jpg")
    if exif is not None:
        im = Image.open(work / "d1.jpg"); im.save(work / "d1.jpg", "JPEG", quality="keep", exif=exif[1])
    a.declare_derivative(e.body["item"], work / "d1.jpg", "resize", RP, now=t0 + 10)
    make_scene(9000 + k, (160, 120)).save(work / "o2.png")
    a.collect(work / "o2.png", "Officer", "camera", now=t0 + 20)
    return a, peer


def rungs(bundle, store, receipts, wit, peer):
    r = verify_bundle(bundle)
    r1 = (not r.integrity_ok) or any(i.verdict in FILE_CODES for i in r.items)
    r4 = r1 or bool(r.flags)
    pub, _, entries = load_bundle(bundle)
    fork = audit_bundle(store, bundle)[1] is not None
    _, tf = time_windows(entries, pub, receipts, {wit.key_id: wit.public_hex}, {peer.key_id: peer.public_hex})
    timeflag = any(f.code.startswith("CLAIMED_TIME") for f in tf)
    return {"R1": r1, "R4": r4, "R5": r4 or fork or timeflag}


def main(_photos=None):
    out = {}
    def add(name, res):
        d = out.setdefault(name, {"n": 0, "R1": 0, "R4": 0, "R5": 0}); d["n"] += 1
        for k in ("R1", "R4", "R5"): d[k] += res[k]

    for k in range(N):
        work = Path(tempfile.mkdtemp(prefix="s11_"))
        try:
            wit = KeyPair.generate()
            a, peer = build(work, k)
            honest = a.export_bundle(work / "honest")
            pub, head, _ = load_bundle(honest)
            store, empty = WitnessStore(work / "w"), WitnessStore(work / "w_empty")
            store.witness(head, pub)
            rec = [make_receipt(wit, head, T + 30)]
            add("honest (control)", rungs(honest, store, rec, wit, peer))

            b = work / "replace"; shutil.copytree(honest, b)
            child = [json.loads(x) for x in (b / "log.jsonl").read_text().splitlines()][2]["body"]["child"]
            make_scene(7000 + k, (80, 60)).save(b / "evidence" / child, "JPEG")
            add("2 replace", rungs(b, store, rec, wit, peer))

            b = work / "reorder"; shutil.copytree(honest, b)
            lines = (b / "log.jsonl").read_text().splitlines(); lines[2], lines[3] = lines[3], lines[2]
            (b / "log.jsonl").write_text("\n".join(lines) + "\n")
            add("4 reorder", rungs(b, store, rec, wit, peer))

            forged = resigned_rewrite_bundle(a, work / "fork", 0, "collector", "Someone Else")
            half = k < N // 2
            add("5 fork, head witnessed before" if half else "5 fork, never witnessed",
                rungs(forged, store if half else empty, rec if half else [], wit, peer))

            if half:   # entry added later but claiming a time before the anchored peer head
                make_scene(8000 + k, (160, 120)).save(work / "late.png")
                a.collect(work / "late.png", "Officer", "camera", now=T + 2)
                b = a.export_bundle(work / "backdate")
                add("6 backdate, after an anchor", rungs(b, WitnessStore(work / "w2"), [], wit, peer))
            else:      # whole log written later with early times, no anchor at all
                w2 = work / "nb"; w2.mkdir()
                a2, peer2 = build(w2, k, anchor=False, t0=T - 10_000)
                add("6 backdate, no anchor", rungs(a2.export_bundle(w2 / "bundle"), WitnessStore(w2 / "w"), [], wit, peer2))

            for forged_exif in (False, True):   # class 9
                w3 = work / f"exif{int(forged_exif)}"; w3.mkdir()
                early, late = Image.Exif(), Image.Exif()
                early[306], late[306] = "2026:11:01 10:00:00", "2026:11:02 10:00:00"
                a3, _ = build(w3, k, exif=(late, early) if forged_exif else (early, late))
                b3 = a3.export_bundle(w3 / "bundle")
                r = verify_bundle(b3)
                es = [json.loads(x) for x in (b3 / "log.jsonl").read_text().splitlines()]
                dp = Image.open(b3 / "evidence" / es[0]["body"]["item"]).getexif().get(306)
                dc = Image.open(b3 / "evidence" / es[2]["body"]["child"]).getexif().get(306)
                d = out.setdefault("9 forged EXIF" if forged_exif else "9 honest EXIF", {"n": 0, "exif_vote_right": 0, "system_verdict_ok": 0})
                d["n"] += 1; d["exif_vote_right"] += dp < dc
                d["system_verdict_ok"] += r.integrity_ok and [i.verdict for i in r.items] == ["OK_ORIGINAL", "LEGIT_DERIVATIVE", "OK_ORIGINAL"]
        finally:
            shutil.rmtree(work, ignore_errors=True)

    print("LOG-LEVEL CLASSES (detected / cases). R1 signed-only, R4 + content with parameters, R5 + witnesses and time windows")
    for name, d in out.items():
        if "R1" in d:
            print(f"  {name:32s} R1 {d['R1']:2d}/{d['n']}   R4 {d['R4']:2d}/{d['n']}   R5 {d['R5']:2d}/{d['n']}")
    for name, d in out.items():
        if "R1" not in d:
            print(f"  {name:32s} EXIF voting picks the right parent {d['exif_vote_right']:2d}/{d['n']}   system verdicts unchanged and correct {d['system_verdict_ok']:2d}/{d['n']}")
