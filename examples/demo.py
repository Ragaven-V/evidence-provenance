"""Five-minute demo: build the scenario, verify it, tamper with the log, show a second station catching a re-signed log, then catch a backdated entry.

Run from the project root:  python examples/demo.py
"""

import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evidence_provenance.demo_scenario import build_demo, resigned_rewrite_bundle, tamper_log_field  # noqa: E402
from evidence_provenance.station import Station  # noqa: E402
from evidence_provenance.timewin import time_windows  # noqa: E402
from evidence_provenance.sync import WitnessStore, audit_bundle, load_bundle, verify_fork_proof  # noqa: E402
from evidence_provenance.verifier import render_text, verify_bundle  # noqa: E402


def main() -> None:
    work = Path(tempfile.mkdtemp(prefix="evidence_demo_"))
    try:
        info = build_demo(work)
        bundle = info["bundle"]
        # Station B witnesses the honest head now, before anything is tampered with.
        store = WitnessStore(work / "stationB_witnessed")
        public_hex, honest_head, _ = load_bundle(bundle)
        store.witness(honest_head, public_hex)

        print("=" * 72)
        print("1. Verify the exported bundle")
        print("=" * 72)
        print(render_text(verify_bundle(bundle)))

        print()
        print("=" * 72)
        print("2. Tamper with the log (change the collector on entry 0) and verify again")
        print("=" * 72)
        tamper_log_field(bundle, 0, "collector", "Someone Else")
        print(render_text(verify_bundle(bundle)))

        print()
        print("=" * 72)
        print("3. Insider re-signs a changed log with the real key; station B had witnessed the old head")
        print("=" * 72)
        forged = resigned_rewrite_bundle(info["station"], work / "forged_bundle", 0, "collector", "Someone Else")
        r = verify_bundle(forged)
        print(f"Verifier alone: LOG INTEGRITY {'OK' if r.integrity_ok else 'FAILED'}  <- signatures cannot catch this")
        findings, proof = audit_bundle(store, forged)
        for f in findings:
            print(f"Station B audit: {f.code}: {f.message}")
        if proof is not None:
            print(f"Fork proof ({proof.kind}) checks with the public key alone: {verify_fork_proof(proof, public_hex)}")

        print()
        print("=" * 72)
        print("4. Insider backdates an entry; the log had anchored station B's head")
        print("=" * 72)
        t = 1_700_000_000
        a, b = Station.init(work / "A4", "station-A"), Station.init(work / "B4", "station-B")
        src = next(p for p in sorted((work / "bundle" / "evidence").iterdir()))
        b.collect(src, "Officer B", "camera", now=t + 100)                    # B's log reaches time t+100
        _, b_head, _ = load_bundle(b.export_bundle(work / "B4_bundle"))
        a.collect(src, "Officer A", "camera", now=t + 50)
        a.anchor(b_head, now=t + 101)                                           # A embeds B's head
        a.collect(src, "Officer A", "camera", now=t + 60)                     # made later, claims an earlier time
        bundle4 = a.export_bundle(work / "A4_bundle")
        r4 = verify_bundle(bundle4)
        print(f"Verifier alone: LOG INTEGRITY {'OK' if r4.integrity_ok else 'FAILED'}  <- the signed time is only a claim")
        pub4, _, entries4 = load_bundle(bundle4)
        windows, findings4 = time_windows(entries4, pub4, [], {}, {b.keypair.key_id: b.keypair.public_hex})
        for e, (lo, _hi) in zip(entries4, windows):
            print(f"  entry {e.seq} {e.type:<7} claims t+{e.claimed_time - t:<4} not before: {'t+' + str(lo - t) if lo is not None else '-'}")
        for f in findings4:
            print(f"Time check: {f.code} at entry {f.seq}: {f.message}")
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
