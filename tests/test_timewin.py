import json

import pytest

from evidence_provenance.crypto import KeyPair
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.log import Log, verify_entries, verify_head
from evidence_provenance.station import Station
from evidence_provenance.timewin import anchor_body, make_receipt, receipt_is_valid, time_windows
from evidence_provenance.verifier import verify_bundle

T = 1_700_000_000


def codes(findings):
    return {f.code for f in findings}


@pytest.fixture
def keys():
    return KeyPair.generate(), KeyPair.generate(), KeyPair.generate()  # author, peer, witness


def peer_head(peer, when):
    log = Log(); log.append(peer, "COLLECT", {"item": "p"}, when)
    return log.signed_head(peer, when)


def test_honest_log_gets_a_window_and_no_findings(keys):
    a, peer, wit = keys
    log = Log()
    log.append(a, "COLLECT", {"item": "x"}, T + 5)                  # before any anchor: no lower bound
    log.append(a, "ANCHOR", anchor_body(peer_head(peer, T + 10)), T + 11)
    log.append(a, "COLLECT", {"item": "y"}, T + 20)
    receipt = make_receipt(wit, log.signed_head(a, T + 21), T + 30)
    win, findings = time_windows(log.entries, a.public_hex, [receipt], {wit.key_id: wit.public_hex}, {peer.key_id: peer.public_hex})
    assert findings == []
    assert win == [(None, T + 30), (T + 10, T + 30), (T + 10, T + 30)]


def test_backdated_entry_after_an_anchor_is_flagged(keys):
    a, peer, wit = keys
    log = Log()
    log.append(a, "ANCHOR", anchor_body(peer_head(peer, T + 100)), T + 1)   # the anchor itself is backdated
    log.append(a, "COLLECT", {"item": "y"}, T + 2)                           # insider claims an early time
    _, findings = time_windows(log.entries, a.public_hex, [], {}, {peer.key_id: peer.public_hex})
    assert [f.seq for f in findings if f.code == "CLAIMED_TIME_TOO_EARLY"] == [0, 1]
    assert verify_entries(log.entries, a.public_hex) == []                   # signatures alone see nothing wrong


def test_postdated_entry_is_flagged_by_a_witness_receipt(keys):
    a, _, wit = keys
    log = Log(); log.append(a, "COLLECT", {"item": "x"}, T + 500)
    receipt = make_receipt(wit, log.signed_head(a, T + 500), T + 50)
    _, findings = time_windows(log.entries, a.public_hex, [receipt], {wit.key_id: wit.public_hex}, {})
    assert codes(findings) == {"CLAIMED_TIME_TOO_LATE"}


def test_receipt_and_anchor_from_untrusted_or_forged_sources_are_ignored(keys):
    a, peer, wit = keys
    log = Log()
    log.append(a, "ANCHOR", anchor_body(peer_head(peer, T + 100)), T + 1)
    head = log.signed_head(a, T + 1)
    good = make_receipt(wit, head, T + 50)
    forged = dict(good, seen_time=T - 999)                                    # altered after signing
    assert receipt_is_valid(good, wit.public_hex, a.public_hex) and not receipt_is_valid(forged, wit.public_hex, a.public_hex)
    win, findings = time_windows(log.entries, a.public_hex, [forged, make_receipt(KeyPair.generate(), head, T)], {wit.key_id: wit.public_hex}, {})
    assert win == [(None, None)]
    assert codes(findings) == {"RECEIPT_IGNORED", "ANCHOR_UNKNOWN_PEER"}
    fake_head = dict(peer_head(peer, T + 100), claimed_time=T - 5)            # peer head edited: signature breaks
    log2 = Log(); log2.append(a, "ANCHOR", anchor_body(fake_head), T + 1)
    assert codes(time_windows(log2.entries, a.public_hex, [], {}, {peer.key_id: peer.public_hex})[1]) == {"ANCHOR_BAD_HEAD"}


def test_receipt_for_another_history_and_clock_conflicts_are_reported(keys):
    a, peer, wit = keys
    other = Log(); other.append(a, "COLLECT", {"item": "other"}, T)
    log = Log()
    log.append(a, "ANCHOR", anchor_body(peer_head(peer, T + 100)), T + 101)
    log.append(a, "COLLECT", {"item": "x"}, T + 90)                           # also runs backwards
    receipts = [make_receipt(wit, other.signed_head(a, T), T + 5), make_receipt(wit, log.signed_head(a, T + 102), T + 60)]
    _, findings = time_windows(log.entries, a.public_hex, receipts, {wit.key_id: wit.public_hex}, {peer.key_id: peer.public_hex})
    assert {"RECEIPT_NOT_THIS_LOG", "WINDOW_INCONSISTENT", "CLAIMED_TIME_NOT_MONOTONIC"} <= codes(findings)


def test_station_anchor_entry_survives_export_and_verification(tmp_path):
    a, b = Station.init(tmp_path / "A", "A"), Station.init(tmp_path / "B", "B")
    make_scene(50, (64, 64)).save(tmp_path / "f.png")
    b.collect(tmp_path / "f.png", "Officer", "test", now=T)
    a.collect(tmp_path / "f.png", "Officer", "test", now=T + 1)
    e = a.anchor(json.loads((b.path / "head.json").read_text()), now=T + 2)
    assert e.type == "ANCHOR" and e.body["peer"] == b.keypair.key_id
    report = verify_bundle(a.export_bundle(tmp_path / "bundle"))
    assert report.integrity_ok and [i.verdict for i in report.items] == ["OK_ORIGINAL"]   # anchors are not evidence items
    head = json.loads((a.path / "head.json").read_text())
    assert verify_head(a.log.entries, head, a.keypair.public_hex) == []
    win, findings = time_windows(a.log.entries, a.keypair.public_hex, [], {}, {b.keypair.key_id: b.keypair.public_hex})
    assert findings == [] and win[1][0] == T


def test_cli_anchor_receipt_and_time_check(tmp_path, capsys):
    from evidence_provenance.cli import main as cli_main

    a, b, w = Station.init(tmp_path / "A", "A"), Station.init(tmp_path / "B", "B"), Station.init(tmp_path / "W", "W")
    make_scene(60, (64, 64)).save(tmp_path / "f.png")
    b.collect(tmp_path / "f.png", "Officer", "test", now=T + 100)
    b_bundle = b.export_bundle(tmp_path / "b_bundle")
    a.collect(tmp_path / "f.png", "Officer", "test", now=T + 50)
    assert cli_main(["anchor", str(tmp_path / "A"), str(b_bundle)]) == 0
    trust = ["--trust", str(tmp_path / "B" / "station.json"), "--trust", str(tmp_path / "W" / "station.json")]
    honest = Station(tmp_path / "A").export_bundle(tmp_path / "honest")
    rec = tmp_path / "r.json"
    assert cli_main(["receipt", str(tmp_path / "W"), str(honest), "--out", str(rec), "--time", "4000000000"]) == 0
    assert cli_main(["time-check", str(honest), "--receipt", str(rec)] + trust) == 0

    a2 = Station(tmp_path / "A")
    a2.collect(tmp_path / "f.png", "Officer", "test", now=T + 60)          # backdated: before B's head time
    assert cli_main(["time-check", str(a2.export_bundle(tmp_path / "backdated"))] + trust) == 4
    assert "CLAIMED_TIME_TOO_EARLY" in capsys.readouterr().out
    assert verify_bundle(tmp_path / "backdated").integrity_ok               # signatures alone see nothing wrong
