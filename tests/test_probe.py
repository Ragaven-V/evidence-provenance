import json
import shutil

import numpy as np
import pytest

from evidence_provenance import probe as pr
from evidence_provenance.crypto import KeyPair, sha256_file
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.station import Station
from evidence_provenance.sync import load_bundle
from evidence_provenance.timewin import make_receipt
from evidence_provenance.transforms import render_to_file
from evidence_provenance.verifier import verify_bundle

T = 1_700_000_000
PARAMS = {"width": 320, "height": 240, "resample": "bicubic", "output_format": "JPEG", "quality": 90}


def codes(findings):
    return {f.code for f in findings}


def head_of(st):
    return json.loads((st.path / "head.json").read_text())


@pytest.fixture
def setup(tmp_path):
    """A station with one collected photo, a challenge witness, and the honest derivative on disk."""
    st = Station.init(tmp_path / "st", "Station A")
    img = make_scene(7)
    src = tmp_path / "orig.png"; img.save(src)
    parent = st.collect(src, "officer", "camera", now=T).body["item"]
    child = tmp_path / "child.jpg"
    render_to_file(img, "resize", PARAMS, child)
    wkey = KeyPair.generate()
    wit = pr.ChallengeWitness(wkey, tmp_path / "witness")
    return st, parent, child, wit, wkey, tmp_path


def check(st, tmp_path, wkey, name="bundle", receipts=None, content_check=None):
    b = st.export_bundle(tmp_path / name)
    pub, _, entries = load_bundle(b)
    return pr.check_probe_bindings(entries, pub, b / "evidence", {wkey.key_id: wkey.public_hex}, receipts, content_check), b


def test_probe_is_deterministic_and_seed_dependent():
    a, b, c = pr.make_probe(1), pr.make_probe(1), pr.make_probe(2)
    assert a.shape == (480, 640, 3) and a.dtype == np.uint8
    assert np.array_equal(a, b) and not np.array_equal(a, c)
    assert a.min() >= 16 and a.max() <= 240
    assert pr.make_probe(1, 100, 60).shape == (100, 60, 3)


def test_seed_depends_on_every_input(setup):
    st, parent, _, wit, _, _ = setup
    r, _ = wit.issue(head_of(st), st.keypair.public_hex, T + 1)
    ch = pr.receipt_challenge(r)
    base = pr.challenge_seed(ch, parent, "resize", PARAMS)
    assert base == pr.challenge_seed(ch, parent, "resize", dict(PARAMS))
    assert base != pr.challenge_seed(ch, "0" * 64, "resize", PARAMS)
    assert base != pr.challenge_seed(ch, parent, "crop", PARAMS)
    assert base != pr.challenge_seed(ch, parent, "resize", dict(PARAMS, quality=91))
    assert base != pr.challenge_seed(pr.head_challenge(st.log.entries), parent, "resize", PARAMS)
    other = pr.make_challenge(KeyPair.generate(), head_of(st), T + 1)       # another witness: another seed
    assert base != pr.challenge_seed(pr.receipt_challenge(other), parent, "resize", PARAMS)


def test_honest_receipt_mode_verifies_and_gets_a_window(setup):
    st, parent, child, wit, wkey, tmp = setup
    r, f = wit.issue(head_of(st), st.keypair.public_hex, T + 10)
    assert f == [] and r["purpose"] == pr.PURPOSE
    e = st.declare_derivative_with_probe(parent, child, "resize", PARAMS, pr.receipt_challenge(r), now=T + 20)
    later = make_receipt(wkey, head_of(st), T + 30)
    (records, findings), b = check(st, tmp, wkey, receipts=[later])
    assert findings == []
    assert records == [{"seq": e.seq, "source": "receipt", "seed": records[0]["seed"], "bound": True, "not_before": T + 10, "not_after": T + 30, "share": None}]
    assert sha256_file(b / "evidence" / e.body["probe"]["response"]) == e.body["probe"]["response"]
    report = verify_bundle(b)                                                # the ordinary verifier is not disturbed by the probe field
    assert report.integrity_ok and [v.verdict for v in report.items][-1] == "LEGIT_DERIVATIVE"


def test_response_is_the_probe_after_the_declared_tool(setup):
    st, parent, child, wit, wkey, tmp = setup
    r, _ = wit.issue(head_of(st), st.keypair.public_hex, T + 10)
    e = st.declare_derivative_with_probe(parent, child, "resize", PARAMS, pr.receipt_challenge(r), now=T + 20)
    seed = pr.challenge_seed(pr.receipt_challenge(r), parent, "resize", PARAMS)
    from PIL import Image
    want = tmp / "want.jpg"
    render_to_file(Image.fromarray(pr.make_probe(seed)), "resize", PARAMS, want)
    assert sha256_file(want) == e.body["probe"]["response"]


def test_head_mode_is_bound_but_reported_as_self_issued(setup):
    st, parent, child, _, wkey, tmp = setup
    st.declare_derivative_with_probe(parent, child, "resize", PARAMS, now=T + 20)
    (records, findings), _ = check(st, tmp, wkey)
    assert codes(findings) == {"PROBE_CHALLENGE_SELF_ISSUED"}
    assert records[0]["bound"] and records[0]["not_before"] is None


def test_station_refuses_a_challenge_for_another_log_state(setup):
    st, parent, child, wit, _, tmp = setup
    r, _ = wit.issue(head_of(st), st.keypair.public_hex, T + 10)
    st.collect(tmp / "orig.png", "officer", "camera", now=T + 11)            # the log moved on
    with pytest.raises(ValueError):
        st.declare_derivative_with_probe(parent, child, "resize", PARAMS, pr.receipt_challenge(r), now=T + 20)


def _rewrite(bundle, seq, change):
    """An insider edits one entry of an exported bundle and re-signs nothing: only the probe checks are exercised."""
    lines = (bundle / "log.jsonl").read_text().splitlines()
    d = json.loads(lines[seq]); change(d["body"]); lines[seq] = json.dumps(d, sort_keys=True)
    (bundle / "log.jsonl").write_text("\n".join(lines) + "\n")


def test_stale_challenge_is_caught(setup):
    st, parent, child, wit, wkey, tmp = setup
    old, _ = wit.issue(head_of(st), st.keypair.public_hex, T + 10)           # challenge for position 1
    st.collect(tmp / "orig.png", "officer", "camera", now=T + 11)
    new, _ = wit.issue(head_of(st), st.keypair.public_hex, T + 12)           # challenge for position 2
    st.declare_derivative_with_probe(parent, child, "resize", PARAMS, pr.receipt_challenge(new), now=T + 20)
    b = st.export_bundle(tmp / "b")
    _rewrite(b, 2, lambda body: body["probe"].__setitem__("challenge", pr.receipt_challenge(old)))
    pub, _, entries = load_bundle(b)
    _, findings = pr.check_probe_bindings(entries, pub, b / "evidence", {wkey.key_id: wkey.public_hex})
    assert "PROBE_CHALLENGE_NOT_ADJACENT" in codes(findings)


def test_challenge_from_another_history_is_caught(setup):
    st, parent, child, wit, wkey, tmp = setup
    other = Station.init(tmp / "other", "Other")
    other.collect(tmp / "orig.png", "x", "y", now=T)
    r, _ = wit.issue(head_of(st), st.keypair.public_hex, T + 10)
    st.declare_derivative_with_probe(parent, child, "resize", PARAMS, pr.receipt_challenge(r), now=T + 20)
    b = st.export_bundle(tmp / "b")
    fake = pr.head_challenge(other.log.entries)                              # same position, different history
    _rewrite(b, 1, lambda body: body["probe"].__setitem__("challenge", fake))
    pub, _, entries = load_bundle(b)
    _, findings = pr.check_probe_bindings(entries, pub, b / "evidence", {wkey.key_id: wkey.public_hex})
    assert "PROBE_CHALLENGE_NOT_THIS_LOG" in codes(findings)


def test_receipt_from_unknown_witness_or_plain_receipt_is_rejected(setup):
    st, parent, child, wit, wkey, tmp = setup
    stranger = KeyPair.generate()
    r = pr.make_challenge(stranger, head_of(st), T + 10)
    st.declare_derivative_with_probe(parent, child, "resize", PARAMS, pr.receipt_challenge(r), now=T + 20)
    (_, findings), _ = check(st, tmp, wkey)
    assert codes(findings) == {"PROBE_CHALLENGE_BAD_RECEIPT"}

    st2 = Station.init(tmp / "st2", "B"); p2 = st2.collect(tmp / "orig.png", "o", "c", now=T).body["item"]
    plain = make_receipt(wkey, head_of(st2), T + 10)                         # an ordinary receipt is not a challenge
    st2.declare_derivative_with_probe(p2, child, "resize", PARAMS, pr.receipt_challenge(plain), now=T + 20)
    (_, findings), _ = check(st2, tmp, wkey, name="b2")
    assert codes(findings) == {"PROBE_CHALLENGE_BAD_RECEIPT"}


def test_missing_or_altered_response_is_caught(setup):
    st, parent, child, wit, wkey, tmp = setup
    r, _ = wit.issue(head_of(st), st.keypair.public_hex, T + 10)
    e = st.declare_derivative_with_probe(parent, child, "resize", PARAMS, pr.receipt_challenge(r), now=T + 20)
    b = st.export_bundle(tmp / "b")
    resp = b / "evidence" / e.body["probe"]["response"]
    pub, _, entries = load_bundle(b)
    keys = {wkey.key_id: wkey.public_hex}
    shutil.copyfile(child, resp)                                             # swapped for another file
    assert "PROBE_RESPONSE_MISSING" in codes(pr.check_probe_bindings(entries, pub, b / "evidence", keys)[1])
    resp.unlink()
    assert "PROBE_RESPONSE_MISSING" in codes(pr.check_probe_bindings(entries, pub, b / "evidence", keys)[1])


def test_witness_answers_once_per_position_and_refuses_a_second_history(setup):
    st, parent, child, wit, wkey, tmp = setup
    h = head_of(st)
    r1, _ = wit.issue(h, st.keypair.public_hex, T + 10)
    r2, _ = wit.issue(h, st.keypair.public_hex, T + 99)                      # asking again: same receipt, same seed
    assert r1 == r2
    forged = st.log.signed_head(st.keypair, T + 5)
    forged["root"] = "ab" * 32
    forged.pop("sig"); from evidence_provenance.canonical import canonical_bytes
    forged["sig"] = st.keypair.sign(canonical_bytes(forged))                 # a second signed head at the same position
    r3, findings = wit.issue(forged, st.keypair.public_hex, T + 11)
    assert r3 is None and codes(findings) == {"FORK_EQUIVOCATION"}


def test_seed_choosing_leaves_unused_challenges_on_record(setup):
    st, parent, child, wit, wkey, tmp = setup
    tries = []
    for k in range(3):                                                       # the insider dislikes the first three probes
        r, _ = wit.issue(head_of(st), st.keypair.public_hex, T + 10 + k)
        tries.append(r)
        st.anchor(head_of(st), now=T + 10 + k)                               # a filler entry moves the log to a new position
    r, _ = wit.issue(head_of(st), st.keypair.public_hex, T + 20)
    st.declare_derivative_with_probe(parent, child, "resize", PARAMS, pr.receipt_challenge(r), now=T + 21)
    seeds = {pr.challenge_seed(pr.receipt_challenge(x), parent, "resize", PARAMS) for x in tries + [r]}
    assert len(seeds) == 4                                                   # every try did give a new seed ...
    unused = pr.unused_challenges(st.log.entries, wit.issued(st.keypair.key_id))
    assert [u["head"]["size"] for u in unused] == [1, 2, 3]                  # ... and every discarded try is on the witness's record


def test_content_check_hook_is_applied(setup):
    st, parent, child, wit, wkey, tmp = setup
    r, _ = wit.issue(head_of(st), st.keypair.public_hex, T + 10)
    st.declare_derivative_with_probe(parent, child, "resize", PARAMS, pr.receipt_challenge(r), now=T + 20)
    seen = {}

    def reject(probe, path):
        seen["shape"] = probe.shape
        return False, 0.01

    (records, findings), _ = check(st, tmp, wkey, content_check=reject)
    assert seen["shape"] == (480, 640, 3)
    assert codes(findings) == {"PROBE_RESPONSE_NOT_THIS_CHALLENGE"} and records[0]["share"] == 0.01


def test_real_content_check_accepts_the_answer_and_rejects_a_replayed_one(setup):
    pytest.importorskip("jpeglib"); pytest.importorskip("cv2")
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "experiments"))
    try:
        import step16_binding as s16
    except Exception as exc:  # noqa: BLE001 - the research tools (libvips, ...) are optional
        pytest.skip(f"experiment code not importable: {exc}")
    st, parent, child, wit, wkey, tmp = setup
    r, _ = wit.issue(head_of(st), st.keypair.public_hex, T + 10)
    e = st.declare_derivative_with_probe(parent, child, "resize", PARAMS, pr.receipt_challenge(r), now=T + 20)
    (records, findings), b = check(st, tmp, wkey, content_check=s16.answers)
    assert findings == [] and records[0]["share"] > 0.7
    # replay: the response to a different probe, re-labelled (an insider who also fixes the hash in the entry)
    from PIL import Image
    other = tmp / "other.jpg"
    render_to_file(Image.fromarray(pr.make_probe(123456)), "resize", PARAMS, other)
    ok, share = s16.answers(pr.make_probe(records[0]["seed"]), other)
    assert not ok and share < 0.2
    ok, share = s16.answers(pr.make_probe(records[0]["seed"]), child)        # the derivative itself handed in as the response
    assert not ok
