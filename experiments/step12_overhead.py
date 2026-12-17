"""Step 12 part C: overhead. See docs/PREREGISTRATION_STEP12.md. Run on an otherwise idle machine.

  python experiments/step12_overhead.py
"""
import json, os, platform, statistics, sys, time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import step2_calibrated as s2
import step11_benchmark as b
from evidence_provenance import merkle
from evidence_provenance.crypto import KeyPair
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.log import Log, verify_entries, verify_head
from evidence_provenance.sync import audit_against_witnessed, verify_fork_proof
from evidence_provenance.timewin import anchor_body, make_receipt, time_windows

FZ2 = json.loads((Path(__file__).resolve().parent / "step2_frozen.json").read_text())


def med(f, reps):
    ts = []
    for _ in range(reps):
        t = time.perf_counter(); f(); ts.append(time.perf_counter() - t)
    return statistics.median(ts) * 1000


def main():
    import PIL
    print(f"machine: {platform.processor() or platform.machine()}, {os.cpu_count()} cores, Python {platform.python_version()}, Pillow {PIL.__version__}, numpy {np.__version__}")
    kp, peer, wit = KeyPair.generate(), KeyPair.generate(), KeyPair.generate()
    log = Log()
    print("\nLOG (milliseconds, median)")
    body = {"item": "a" * 64, "size": 123456, "collector": "Officer", "method": "camera", "notes": ""}
    print(f"  append and sign one entry: {med(lambda: log.append(kp, 'COLLECT', body, 1_700_000_000 + len(log.entries)), 300):.3f}")
    for n in (1_000, 10_000):
        while len(log.entries) < n:
            log.append(kp, "COLLECT", body, 1_700_000_000 + len(log.entries))
        head = log.signed_head(kp, 1_800_000_000)
        leaves = log.leaf_hashes()
        print(f"  n = {n}:")
        print(f"    verify all signatures and the hash chain: {med(lambda: verify_entries(log.entries, kp.public_hex), 3):.0f}")
        print(f"    verify the signed head (rebuild the Merkle root): {med(lambda: verify_head(log.entries, head, kp.public_hex), 3):.0f}")
        proof = merkle.inclusion_proof(n // 2, leaves)
        print(f"    build an inclusion proof: {med(lambda: merkle.inclusion_proof(n // 2, leaves), 5):.1f}   verify it: {med(lambda: merkle.verify_inclusion(leaves[n // 2], n // 2, n, proof, bytes.fromhex(head['root'])), 200):.3f}   proof size: {len(proof)} hashes ({32 * len(proof)} bytes)")
        old = Log(log.entries[: n // 2]).signed_head(kp, 1_750_000_000)
        cp = merkle.consistency_proof(n // 2, leaves)
        print(f"    build a consistency proof: {med(lambda: merkle.consistency_proof(n // 2, leaves), 5):.1f}   verify it: {med(lambda: merkle.verify_consistency(n // 2, n, bytes.fromhex(old['root']), bytes.fromhex(head['root']), cp), 200):.3f}   proof size: {len(cp)} hashes")
        print(f"    audit against a witnessed head (full log): {med(lambda: audit_against_witnessed(old, head, log.entries, kp.public_hex), 3):.0f}")
        rec = [make_receipt(wit, head, 1_900_000_000)]
        print(f"    time windows with one receipt: {med(lambda: time_windows(log.entries, kp.public_hex, rec, {wit.key_id: wit.public_hex}, {}), 3):.0f}")
    a = Log(); [a.append(kp, "COLLECT", {"item": str(i)}, 1) for i in range(100)]
    c = Log(); [c.append(kp, "COLLECT", {"item": str(i) if i != 5 else "X"}, 1) for i in range(100)]
    _, proof = audit_against_witnessed(a.signed_head(kp, 1), c.signed_head(kp, 1), c.entries, kp.public_hex)
    print(f"  verify an equivocation fork proof: {med(lambda: verify_fork_proof(proof, kp.public_hex), 200):.3f}")

    print("\nPER-CLAIM CONTENT VERIFICATION, 640x480 parent (milliseconds, median over 40 claims)")
    rng = np.random.default_rng(12)
    t = {k: [] for k in ("ensemble build (R4b only)", "R3", "R4a", "R4b score", "R4b total")}
    for i in range(20):
        img = make_scene(4000 + i)
        for _ in range(2):
            cfg = s2.make_config(rng)
            kid = s2.enc_dec(s2.geo(img, cfg), cfg["q"])
            t0 = time.perf_counter(); P = s2.enc_dec(s2.geo(img, cfg), cfg["q"]); s2.d0(kid, P); t["R4a"].append(time.perf_counter() - t0)
            t0 = time.perf_counter(); b.r3_score(kid, img); t["R3"].append(time.perf_counter() - t0)
            t0 = time.perf_counter(); M = s2.ensemble(img, cfg); e = s2.Ens(M, FZ2["block"]); t1 = time.perf_counter()
            e.score(kid, FZ2["floor"]); t2 = time.perf_counter()
            t["ensemble build (R4b only)"].append(t1 - t0); t["R4b score"].append(t2 - t1); t["R4b total"].append(t2 - t0)
    for k, v in t.items():
        print(f"  {k}: {statistics.median(v) * 1000:.1f}")
    print("  R1 per claim: one SHA-256 of the stored file plus one signature check (see the log rows above)")


if __name__ == "__main__":
    main()
