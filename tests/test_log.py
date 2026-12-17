import json

import pytest

from evidence_provenance import merkle
from evidence_provenance.crypto import KeyPair
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.log import Entry, Log, verify_entries, verify_head
from evidence_provenance.station import Station

T = 1_700_000_000


@pytest.fixture
def station(tmp_path):
    s = Station.init(tmp_path / "st", "test-station")
    for i in range(4):
        make_scene(i + 10, (64, 64)).save(tmp_path / f"f{i}.png")
        s.collect(tmp_path / f"f{i}.png", "Officer", "test", now=T + i)
    return s


def codes(findings):
    return {f.code for f in findings}


def test_valid_log_verifies(station):
    pub = station.keypair.public_hex
    head = json.loads((station.path / "head.json").read_text())
    assert verify_entries(station.log.entries, pub) == []
    assert verify_head(station.log.entries, head, pub) == []


def test_changed_entry_is_detected(station):
    pub = station.keypair.public_hex
    head = json.loads((station.path / "head.json").read_text())
    entries = [Entry.from_dict(e.to_dict()) for e in station.log.entries]
    entries[1].body = dict(entries[1].body, collector="Someone Else")
    found = codes(verify_entries(entries, pub)) | codes(verify_head(entries, head, pub))
    assert {"BAD_SIGNATURE", "BAD_PREV_HASH", "HEAD_ROOT_MISMATCH"} <= found


def test_removed_entry_is_detected(station):
    pub = station.keypair.public_hex
    head = json.loads((station.path / "head.json").read_text())
    entries = [Entry.from_dict(e.to_dict()) for e in station.log.entries]
    del entries[1]
    found = codes(verify_entries(entries, pub)) | codes(verify_head(entries, head, pub))
    assert "BAD_SEQ" in found and "BAD_PREV_HASH" in found and "HEAD_SIZE_MISMATCH" in found


def test_reordered_entries_are_detected(station):
    pub = station.keypair.public_hex
    entries = [Entry.from_dict(e.to_dict()) for e in station.log.entries]
    entries[1], entries[2] = entries[2], entries[1]
    assert {"BAD_SEQ", "BAD_PREV_HASH"} <= codes(verify_entries(entries, pub))


def test_entry_signed_by_another_key_is_detected(station):
    pub = station.keypair.public_hex
    entries = [Entry.from_dict(e.to_dict()) for e in station.log.entries]
    attacker = KeyPair.generate()
    entries[2].body = dict(entries[2].body, collector="Attacker")
    entries[2].sig = attacker.sign(entries[2].signing_bytes())
    assert "BAD_SIGNATURE" in codes(verify_entries(entries, pub))


def test_rewrite_with_the_station_key_fails_against_the_old_head(station):
    """An insider who holds the key can re-sign a rewritten log, but not the head already published."""
    pub = station.keypair.public_hex
    old_head = json.loads((station.path / "head.json").read_text())
    rewritten = Log()
    for i, e in enumerate(station.log.entries):
        body = dict(e.body, collector="Forged") if i == 1 else e.body
        rewritten.append(station.keypair, e.type, body, e.claimed_time)
    assert verify_entries(rewritten.entries, pub) == []  # internally consistent
    assert "HEAD_ROOT_MISMATCH" in codes(verify_head(rewritten.entries, old_head, pub))


def test_known_limit_full_rewrite_with_a_fresh_head_passes_a_single_station_check(station):
    """Documented limit: one station cannot prove it has not rewritten everything.

    Catching this needs another station that holds an earlier signed head
    (milestone M2: peer heads and consistency proofs).
    """
    pub = station.keypair.public_hex
    rewritten = Log()
    for i, e in enumerate(station.log.entries):
        body = dict(e.body, collector="Forged") if i == 1 else e.body
        rewritten.append(station.keypair, e.type, body, e.claimed_time)
    new_head = rewritten.signed_head(station.keypair, T + 99)
    assert verify_entries(rewritten.entries, pub) == []
    assert verify_head(rewritten.entries, new_head, pub) == []


def test_head_consistency_across_growth(station):
    old = station.log.entries[:3]
    old_root = merkle.root([merkle.leaf_hash(e.leaf_bytes()) for e in old])
    proof = station.log.consistency_proof(3)
    new_root = merkle.root(station.log.leaf_hashes())
    assert merkle.verify_consistency(3, 4, old_root, new_root, proof)


def test_floats_are_rejected_in_records(tmp_path):
    s = Station.init(tmp_path / "st2", "x")
    with pytest.raises(TypeError):
        s.log.append(s.keypair, "COLLECT", {"item": "a", "size": 1.5}, T)
