import json

import pytest

from evidence_provenance.crypto import KeyPair
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.log import Log
from evidence_provenance.station import Station
from evidence_provenance.sync import (
    ForkProof, WitnessStore, audit_against_witnessed, check_consistency, head_is_valid, verify_fork_proof,
)

T = 1_700_000_000


def build(kp, bodies):
    log = Log()
    for i, b in enumerate(bodies):
        log.append(kp, "COLLECT", {"item": b}, T + i)
    return log


def codes(findings):
    return {f.code for f in findings}


@pytest.fixture
def kp():
    return KeyPair.generate()


def test_valid_head_accepted_and_tampered_head_rejected(kp):
    head = build(kp, ["a", "b"]).signed_head(kp, T)
    assert head_is_valid(head, kp.public_hex)
    assert not head_is_valid(dict(head, size=3), kp.public_hex)
    assert not head_is_valid(head, KeyPair.generate().public_hex)
    assert not head_is_valid({"junk": 1}, kp.public_hex)


def test_honest_growth_passes_both_checks(kp):
    log = build(kp, ["a", "b", "c"])
    old = log.signed_head(kp, T)
    for x in ("d", "e"):
        log.append(kp, "COLLECT", {"item": x}, T + 9)
    new = log.signed_head(kp, T + 9)
    assert check_consistency(old, new, log.consistency_proof(3), kp.public_hex) == []
    findings, proof = audit_against_witnessed(old, new, log.entries, kp.public_hex)
    assert findings == [] and proof is None


def test_equivocation_gives_a_verifiable_proof(kp):
    a = build(kp, ["a", "b", "c"]).signed_head(kp, T)
    b = build(kp, ["a", "X", "c"]).signed_head(kp, T)
    findings, proof = audit_against_witnessed(a, b, [], kp.public_hex)
    assert codes(findings) == {"FORK_EQUIVOCATION"}
    assert verify_fork_proof(proof, kp.public_hex)
    assert verify_fork_proof(ForkProof.from_dict(json.loads(json.dumps(proof.to_dict()))), kp.public_hex)


def test_rewrite_after_witnessing_gives_a_verifiable_proof(kp):
    old = build(kp, ["a", "b", "c"]).signed_head(kp, T)
    rewritten = build(kp, ["a", "CHANGED", "c", "d"])  # insider re-signs a new history with the valid key
    new = rewritten.signed_head(kp, T + 9)
    findings, proof = audit_against_witnessed(old, new, rewritten.entries, kp.public_hex)
    assert codes(findings) == {"FORK_REWRITE"}
    assert proof.kind == "REWRITE" and verify_fork_proof(proof, kp.public_hex)
    # the light check also refuses it: no valid consistency proof exists
    assert codes(check_consistency(old, new, rewritten.consistency_proof(3), kp.public_hex)) == {"CONSISTENCY_PROOF_FAILED"}


def test_fork_proof_cannot_be_forged_against_an_honest_station(kp):
    log = build(kp, ["a", "b", "c", "d"])
    old, new = build(kp, ["a", "b"]).signed_head(kp, T), log.signed_head(kp, T + 9)
    entries = [e.to_dict() for e in log.entries]
    assert not verify_fork_proof(ForkProof("REWRITE", old, new, entries), kp.public_hex)      # honest growth
    assert not verify_fork_proof(ForkProof("EQUIVOCATION", new, new), kp.public_hex)          # same head twice
    other = KeyPair.generate()
    fake = build(other, ["a", "Z", "c", "d"]).signed_head(other, T)
    assert not verify_fork_proof(ForkProof("EQUIVOCATION", new, fake), kp.public_hex)         # head signed by someone else
    bad = [dict(e) for e in entries]; bad[0] = dict(bad[0], body={"item": "Q"})
    assert not verify_fork_proof(ForkProof("REWRITE", old, new, bad), kp.public_hex)          # entries do not match head_b
    assert not verify_fork_proof(ForkProof("NONSENSE", old, new), kp.public_hex)


def test_rollback_is_reported_without_a_proof(kp):
    log = build(kp, ["a", "b", "c"])
    small, big = build(kp, ["a", "b"]).signed_head(kp, T), log.signed_head(kp, T)
    findings, proof = audit_against_witnessed(big, small, [], kp.public_hex)
    assert codes(findings) == {"HEAD_ROLLBACK"} and proof is None


def test_entries_not_matching_new_head_are_reported(kp):
    log = build(kp, ["a", "b", "c"])
    old, new = build(kp, ["a"]).signed_head(kp, T), log.signed_head(kp, T)
    findings, proof = audit_against_witnessed(old, new, log.entries[:2], kp.public_hex)
    assert codes(findings) == {"HEAD_ROOT_MISMATCH"} and proof is None


def test_witness_store_records_heads_and_flags_equal_size_conflict(kp, tmp_path):
    store = WitnessStore(tmp_path / "peers")
    a = build(kp, ["a", "b"]).signed_head(kp, T)
    assert store.witness(a, kp.public_hex) == []
    assert store.witness(a, kp.public_hex) == [] and len(store.heads(kp.key_id)) == 1   # no duplicates
    bigger = build(kp, ["a", "b", "c"]).signed_head(kp, T + 1)
    assert store.witness(bigger, kp.public_hex) == []
    assert store.latest(kp.key_id)["size"] == 3
    assert codes(store.witness(build(kp, ["a", "X"]).signed_head(kp, T), kp.public_hex)) == {"FORK_EQUIVOCATION"}
    assert codes(store.witness(dict(a, size=9), kp.public_hex)) == {"BAD_HEAD_SIGNATURE"}


def test_two_real_stations_catch_a_rewritten_log(tmp_path):
    """End to end: station B witnesses A's head; A's log is later rewritten with A's own key."""
    a = Station.init(tmp_path / "A", "station-A")
    for i in range(3):
        make_scene(i + 20, (64, 64)).save(tmp_path / f"f{i}.png")
        a.collect(tmp_path / f"f{i}.png", "Officer", "test", now=T + i)
    pub = a.keypair.public_hex
    store = WitnessStore(tmp_path / "B_peers")
    assert store.witness(json.loads((a.path / "head.json").read_text()), pub) == []

    forged = Log()
    for e in a.log.entries:
        body = dict(e.body, collector="Someone Else") if e.seq == 1 else e.body
        forged.append(a.keypair, e.type, body, e.claimed_time)
    forged.append(a.keypair, "COLLECT", {"item": "new"}, T + 50)
    new_head = forged.signed_head(a.keypair, T + 50)

    findings, proof = audit_against_witnessed(store.latest(a.keypair.key_id), new_head, forged.entries, pub)
    assert codes(findings) == {"FORK_REWRITE"} and verify_fork_proof(proof, pub)


def test_cli_witness_audit_and_check_proof(tmp_path, capsys):
    from evidence_provenance.cli import main as cli_main
    from evidence_provenance.demo_scenario import resigned_rewrite_bundle
    from evidence_provenance.sync import audit_bundle
    from evidence_provenance.verifier import verify_bundle

    a = Station.init(tmp_path / "A", "station-A")
    for i in range(3):
        make_scene(i + 30, (64, 64)).save(tmp_path / f"g{i}.png")
        a.collect(tmp_path / f"g{i}.png", "Officer", "test", now=T + i)
    store, honest = str(tmp_path / "peers"), a.export_bundle(tmp_path / "honest")
    assert cli_main(["audit-peer", store, str(honest)]) == 2          # nothing witnessed yet
    assert cli_main(["witness", store, str(honest)]) == 0
    assert cli_main(["audit-peer", store, str(honest)]) == 0

    make_scene(40, (64, 64)).save(tmp_path / "g3.png")
    a.collect(tmp_path / "g3.png", "Officer", "test", now=T + 9)
    assert cli_main(["audit-peer", store, str(a.export_bundle(tmp_path / "grown"))]) == 0   # honest growth

    forged = resigned_rewrite_bundle(a, tmp_path / "forged", 1, "collector", "Someone Else")
    assert verify_bundle(forged).integrity_ok                         # signatures alone see nothing wrong
    proof_file = tmp_path / "proof.json"
    assert cli_main(["audit-peer", store, str(forged), "--proof", str(proof_file)]) == 3
    assert cli_main(["check-proof", str(proof_file), str(honest)]) == 0
    assert audit_bundle(WitnessStore(store), forged)[1].kind == "REWRITE"

    b = Station.init(tmp_path / "B", "station-B")                    # a proof against A is not a proof against B
    assert cli_main(["check-proof", str(proof_file), str(b.export_bundle(tmp_path / "b_bundle"))]) == 2
