"""The calibration probe as a challenge issued by a witness (step 16).

    python examples/probe_challenge_demo.py

Shows: an honest derivation with a witness-issued probe, what the verifier reads from it, and three
things an insider might try. The content check ("does the response really answer the challenge?")
needs the research tools (jpeglib and the experiments folder); it is skipped when they are missing.
"""
import json
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from evidence_provenance import probe as pr
from evidence_provenance.crypto import KeyPair
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.station import Station
from evidence_provenance.sync import load_bundle
from evidence_provenance.timewin import make_receipt
from evidence_provenance.transforms import render_to_file

T = 1_800_000_000
PARAMS = {"width": 320, "height": 240, "resample": "bicubic", "output_format": "JPEG", "quality": 90}


def content_check():
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "experiments"))
        import step16_binding
        return step16_binding.answers
    except Exception:  # noqa: BLE001
        return None


def main():
    tmp = Path(tempfile.mkdtemp())
    head = lambda st: json.loads((st.path / "head.json").read_text())
    st = Station.init(tmp / "station", "Station A")
    wkey = KeyPair.generate()
    witness = pr.ChallengeWitness(wkey, tmp / "witness")
    keys = {wkey.key_id: wkey.public_hex}
    photo = make_scene(11); photo.save(tmp / "photo.png")
    parent = st.collect(tmp / "photo.png", "Officer R", "phone camera", now=T).body["item"]
    render_to_file(photo, "resize", PARAMS, tmp / "small.jpg")

    print("1. Honest derivation with a witness-issued probe")
    head_before = head(st)
    challenge, _ = witness.issue(head_before, st.keypair.public_hex, T + 60)
    print(f"   witness issues a challenge for log position {challenge['head']['size']} at time +60 s")
    entry = st.declare_derivative_with_probe(parent, tmp / "small.jpg", "resize", PARAMS, pr.receipt_challenge(challenge), now=T + 90)
    later = make_receipt(wkey, head(st), T + 120)
    pub, _, entries = load_bundle(st.export_bundle(tmp / "bundle"))
    check = content_check()
    records, findings = pr.check_probe_bindings(entries, pub, tmp / "bundle" / "evidence", keys, [later], check)
    r = records[0]
    print(f"   probe seed (nobody could know it before the challenge): {r['seed']}")
    print(f"   response made between +{r['not_before'] - T} s and +{r['not_after'] - T} s")
    print("   response answers the challenge: " + (f"yes, {r['share']:.0%} explained" if r["share"] is not None else "not checked (research tools missing)"))
    print(f"   findings: {[f.code for f in findings] or 'none'}")

    print("\n2. The insider asks again for the same log position, hoping for a different probe")
    again, _ = witness.issue(head_before, st.keypair.public_hex, T + 500)
    print(f"   the witness returns the receipt it already issued for that position: same seed = {again == challenge}")

    print("\n3. The insider discards two probes by adding filler entries and asking each time")
    st2 = Station.init(tmp / "station2", "Station B")
    p2 = st2.collect(tmp / "photo.png", "Officer R", "phone camera", now=T).body["item"]
    for k in range(2):
        witness.issue(head(st2), st2.keypair.public_hex, T + 10 + k)
        st2.anchor(head(st2), now=T + 10 + k)
    c, _ = witness.issue(head(st2), st2.keypair.public_hex, T + 20)
    st2.declare_derivative_with_probe(p2, tmp / "small.jpg", "resize", PARAMS, pr.receipt_challenge(c), now=T + 21)
    unused = pr.unused_challenges(st2.log.entries, witness.issued(st2.keypair.key_id))
    print(f"   the witness holds {len(unused)} challenges that were never used, for positions {[u['head']['size'] for u in unused]}")

    print("\n4. The insider issues the challenge himself (no witness)")
    st3 = Station.init(tmp / "station3", "Station C")
    p3 = st3.collect(tmp / "photo.png", "Officer R", "phone camera", now=T).body["item"]
    st3.declare_derivative_with_probe(p3, tmp / "small.jpg", "resize", PARAMS, now=T + 5)
    pub3, _, e3 = load_bundle(st3.export_bundle(tmp / "bundle3"))
    _, f3 = pr.check_probe_bindings(e3, pub3, tmp / "bundle3" / "evidence", keys)
    print(f"   findings: {[f.code for f in f3]}")


if __name__ == "__main__":
    main()
