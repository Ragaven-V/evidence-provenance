import json
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from evidence_provenance import net
from evidence_provenance.cli import main
from evidence_provenance.crypto import KeyPair
from evidence_provenance.demo_scenario import make_scene, resigned_rewrite_bundle
from evidence_provenance.station import Station
from evidence_provenance.sync import load_bundle
from evidence_provenance.timewin import receipt_is_valid
from evidence_provenance.verifier import verify_bundle

T = 1_700_000_000


def head_of(st):
    return json.loads((st.path / "head.json").read_text())


@pytest.fixture
def alice(tmp_path):
    st = Station.init(tmp_path / "alice", "Alice")
    make_scene(1).save(tmp_path / "a.png")
    make_scene(2).save(tmp_path / "b.png")
    st.collect(tmp_path / "a.png", "officer", "camera", now=T)
    st.collect(tmp_path / "b.png", "officer", "camera", now=T + 1)
    return st


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=5) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def test_fetch_gives_a_bundle_that_verifies_like_a_local_export(alice, tmp_path):
    srv, url = net.serve_in_thread(station_dir=alice.path)
    try:
        got = net.fetch_bundle(url, tmp_path / "got")
    finally:
        srv.shutdown()
    local = alice.export_bundle(tmp_path / "local")
    for name in ("station.json", "head.json", "log.jsonl"):
        assert (got / name).read_bytes() == (local / name).read_bytes()
    assert sorted(p.name for p in (got / "evidence").iterdir()) == sorted(p.name for p in (local / "evidence").iterdir())
    r = verify_bundle(got)
    assert r.integrity_ok and r.exit_code() == 0 and r.entries == 2


def test_private_key_and_other_paths_are_never_served(alice, tmp_path):
    assert (alice.path / "key.pem").exists()
    srv, url = net.serve_in_thread(station_dir=alice.path)
    try:
        for path in ("/key.pem", "/evidence/../key.pem", "/evidence/..%2Fkey.pem", "/../key.pem", "/evidence/" + "a" * 63, "/evidence/" + "A" * 64, "/heads/x", "/"):
            code, body = get(url + path)
            assert code == 404 and b"PRIVATE" not in body, path
        code, _ = get(url + "/head.json")
        assert code == 200
    finally:
        srv.shutdown()


def test_a_changed_evidence_file_is_refused_on_arrival(alice, tmp_path):
    victim = next((alice.path / "evidence").iterdir())
    victim.write_bytes(victim.read_bytes() + b"x")                  # the server stores something other than the name says
    srv, url = net.serve_in_thread(station_dir=alice.path)
    try:
        with pytest.raises(net.NetError, match="does not match its hash"):
            net.fetch_bundle(url, tmp_path / "got")
    finally:
        srv.shutdown()


def test_unreachable_server_and_bad_listing_raise_net_error(tmp_path):
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    with pytest.raises(net.NetError):
        net.fetch_bundle(f"http://127.0.0.1:{port}", tmp_path / "x", timeout=2)
    assert main(["fetch", f"http://127.0.0.1:{port}", str(tmp_path / "y")]) == 2


def test_witness_records_a_head_returns_a_valid_receipt_and_pins_the_key(alice, tmp_path):
    wkey = KeyPair.generate()
    srv, url = net.serve_in_thread(witness_dir=tmp_path / "w", witness_key=wkey)
    try:
        code, ans = net.push_head(url, head_of(alice), alice.keypair.public_hex)
        assert code == 200 and ans["witnessed"] and ans["size"] == 2
        assert receipt_is_valid(ans["receipt"], wkey.public_hex, alice.keypair.public_hex)
        assert ans["receipt"]["head"]["root"] == head_of(alice)["root"]
        again = net.push_head(url, head_of(alice), alice.keypair.public_hex)                      # asking twice is fine and adds nothing
        assert again[0] == 200 and len((tmp_path / "w" / f"{alice.keypair.key_id}.jsonl").read_text().splitlines()) == 1
        heads = net.witnessed_heads(url, alice.keypair.key_id, alice.keypair.public_hex)
        assert [h["size"] for h in heads] == [2]
        assert json.loads((tmp_path / "w" / "pinned_keys.json").read_text()) == {alice.keypair.key_id: alice.keypair.public_hex}
    finally:
        srv.shutdown()


def test_bad_heads_are_refused(alice, tmp_path):
    srv, url = net.serve_in_thread(witness_dir=tmp_path / "w")
    try:
        stranger = KeyPair.generate()
        assert net.push_head(url, head_of(alice), stranger.public_hex)[0] == 400                  # head is not by the key sent
        forged = dict(head_of(alice), root="ab" * 32)                                              # signature no longer matches
        assert net.push_head(url, forged, alice.keypair.public_hex)[0] == 400
        assert net.push_head(url, {"nonsense": 1}, alice.keypair.public_hex)[0] == 400
        req = urllib.request.Request(url + "/witness", data=b"x" * 70000, method="POST")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req, timeout=5)
        assert e.value.code == 413
        assert not list((tmp_path / "w").glob("*.jsonl"))                                          # nothing was recorded
    finally:
        srv.shutdown()


def test_a_second_history_of_the_same_size_is_a_fork(alice, tmp_path):
    srv, url = net.serve_in_thread(witness_dir=tmp_path / "w")
    try:
        assert net.push_head(url, head_of(alice), alice.keypair.public_hex)[0] == 200
        other = resigned_rewrite_bundle(alice, tmp_path / "forged", 1, "collector", "someone else")
        _, forged_head, _ = load_bundle(other)
        code, ans = net.push_head(url, forged_head, alice.keypair.public_hex)
        assert code == 409 and ans["findings"][0]["code"] == "FORK_EQUIVOCATION"
    finally:
        srv.shutdown()


def test_server_without_a_role_says_so(alice, tmp_path):
    srv, url = net.serve_in_thread(station_dir=alice.path)
    try:
        assert net.push_head(url, head_of(alice), alice.keypair.public_hex)[0] == 404
    finally:
        srv.shutdown()
    srv, url = net.serve_in_thread(witness_dir=tmp_path / "w")
    try:
        assert get(url + "/head.json")[0] == 404
    finally:
        srv.shutdown()


def test_command_line_exchange_detects_a_resigned_rewrite_over_the_network(alice, tmp_path, capsys):
    wstation = Station.init(tmp_path / "witness", "Witness")
    srv_w, wurl = net.serve_in_thread(witness_dir=tmp_path / "wstore", witness_key=wstation.keypair)
    try:
        assert main(["push-head", str(alice.path), wurl, "--receipt", str(tmp_path / "r.json")]) == 0
        assert receipt_is_valid(json.loads((tmp_path / "r.json").read_text()), wstation.keypair.public_hex, alice.keypair.public_hex)
        honest = alice.export_bundle(tmp_path / "honest")
        assert main(["audit-remote", wurl, str(honest)]) == 0
        alice.collect(tmp_path / "a.png", "officer", "camera", now=T + 5)                          # the log grows honestly
        assert main(["audit-remote", wurl, str(alice.export_bundle(tmp_path / "grown"))]) == 0
        forged = resigned_rewrite_bundle(alice, tmp_path / "forged", 0, "collector", "someone else")
        assert verify_bundle(forged).integrity_ok                                                  # passes every local check ...
        capsys.readouterr()
        assert main(["audit-remote", wurl, str(forged), "--proof", str(tmp_path / "proof.json")]) == 3   # ... but the witness holds the old head
        assert "FORK PROVEN" in capsys.readouterr().out
        assert main(["check-proof", str(tmp_path / "proof.json"), str(honest)]) == 0
    finally:
        srv_w.shutdown()


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def test_separate_processes_over_real_sockets(alice, tmp_path):
    """The server runs as its own process started from the command line; this process is the other station."""
    port = free_port()
    proc = subprocess.Popen([sys.executable, "-m", "evidence_provenance", "serve", "--station", str(alice.path), "--port", str(port)],
                            cwd=Path(__file__).resolve().parent.parent, stdout=subprocess.PIPE, text=True)
    try:
        assert "serving on" in proc.stdout.readline()
        assert main(["fetch", f"http://127.0.0.1:{port}", str(tmp_path / "got")]) == 0
        assert verify_bundle(tmp_path / "got").integrity_ok
    finally:
        proc.terminate(); proc.wait(timeout=10)
