import pytest

from evidence_provenance.crypto import KeyPair
from evidence_provenance.custody import check_revocation, check_transfers, make_revocation, revocation_is_valid
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.log import Log, verify_entries
from evidence_provenance.station import Station
from evidence_provenance.transforms import render_to_file
from evidence_provenance.verifier import verify_bundle

T = 1_700_000_000
RP = {"width": 48, "height": 48, "resample": "lanczos"}


def codes(findings):
    return {f.code for f in findings}


@pytest.fixture
def pair(tmp_path):
    a, b = Station.init(tmp_path / "A", "A"), Station.init(tmp_path / "B", "B")
    make_scene(70, (96, 96)).save(tmp_path / "o.png")
    item = a.collect(tmp_path / "o.png", "Officer", "camera", now=T).body["item"]
    return a, b, item, tmp_path


def test_matched_transfer_and_receive_pass_and_receiver_can_derive(pair):
    a, b, item, tmp = pair
    t = a.transfer(item, b.keypair.key_id, "lab analysis", now=T + 1)
    b.receive(tmp / "o.png", a.keypair.key_id, t.entry_hash(), now=T + 2)
    assert check_transfers(a.log.entries, b.log.entries, a.keypair.key_id, b.keypair.key_id) == []
    render_to_file(make_scene(70, (96, 96)), "resize", RP, tmp / "d.png")
    b.declare_derivative(item, tmp / "d.png", "resize", RP, now=T + 3)
    r = verify_bundle(b.export_bundle(tmp / "bundleB"))
    assert r.integrity_ok and [i.verdict for i in r.items] == ["OK_ORIGINAL", "LEGIT_DERIVATIVE"]
    assert verify_bundle(a.export_bundle(tmp / "bundleA")).integrity_ok


def test_unacknowledged_and_invented_transfers_are_reported(pair):
    a, b, item, tmp = pair
    a.transfer(item, b.keypair.key_id, now=T + 1)
    assert codes(check_transfers(a.log.entries, b.log.entries, a.keypair.key_id, b.keypair.key_id)) == {"TRANSFER_NOT_ACKNOWLEDGED"}
    b.receive(tmp / "o.png", a.keypair.key_id, "f" * 64, now=T + 2)            # cites a transfer that does not exist
    assert codes(check_transfers(a.log.entries, b.log.entries, a.keypair.key_id, b.keypair.key_id)) == {"TRANSFER_NOT_ACKNOWLEDGED", "RECEIVE_WITHOUT_TRANSFER"}


def test_wrong_item_unknown_item_and_use_after_transfer(pair):
    a, b, item, tmp = pair
    t = a.transfer(item, b.keypair.key_id, now=T + 1)
    make_scene(71, (96, 96)).save(tmp / "other.png")
    b.receive(tmp / "other.png", a.keypair.key_id, t.entry_hash(), now=T + 2)   # a different file arrives
    render_to_file(make_scene(70, (96, 96)), "resize", RP, tmp / "d.png")
    a.declare_derivative(item, tmp / "d.png", "resize", RP, now=T + 3)          # sender keeps working on it
    a.transfer("0" * 64, b.keypair.key_id, now=T + 4)                           # never held
    found = codes(check_transfers(a.log.entries, b.log.entries, a.keypair.key_id, b.keypair.key_id))
    assert {"TRANSFER_ITEM_MISMATCH", "USE_AFTER_TRANSFER", "TRANSFER_UNKNOWN_ITEM"} <= found


def test_own_key_revoke_invalidates_later_entries():
    kp = KeyPair.generate()
    log = Log()
    log.append(kp, "COLLECT", {"item": "a"}, T)
    log.append(kp, "KEY_REVOKE", {"reason": "device lost"}, T + 1)
    assert check_revocation(log.entries, kp.public_hex) == []
    log.append(kp, "COLLECT", {"item": "b"}, T + 2)                              # a thief keeps signing
    assert verify_entries(log.entries, kp.public_hex) == []                      # signatures alone see nothing wrong
    assert [(f.code, f.seq) for f in check_revocation(log.entries, kp.public_hex)] == [("ENTRY_AFTER_REVOCATION", 2)]


def test_registry_revocation_and_its_forgeries():
    kp, registry, other = KeyPair.generate(), KeyPair.generate(), KeyPair.generate()
    log = Log()
    for i in range(4):
        log.append(kp, "COLLECT", {"item": str(i)}, T + i)
    rev = make_revocation(registry, kp.key_id, 2, T + 10, "key stolen")
    assert revocation_is_valid(rev, registry.public_hex)
    assert [f.seq for f in check_revocation(log.entries, kp.public_hex, rev, registry.public_hex)] == [2, 3]
    assert codes(check_revocation(log.entries, kp.public_hex, dict(rev, first_invalid_seq=0), registry.public_hex)) == {"REVOCATION_IGNORED"}
    assert codes(check_revocation(log.entries, kp.public_hex, make_revocation(other, kp.key_id, 0, T), registry.public_hex)) == {"REVOCATION_IGNORED"}
    assert codes(check_revocation(log.entries, kp.public_hex, make_revocation(registry, other.key_id, 0, T), registry.public_hex)) == {"REVOCATION_IGNORED"}
