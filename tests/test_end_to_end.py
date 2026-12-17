import json
import shutil

from evidence_provenance.cli import main as cli_main
from evidence_provenance.demo_scenario import build_demo, tamper_log_field
from evidence_provenance.verifier import render_html, render_text, verify_bundle


def test_demo_scenario_gets_the_expected_verdicts(tmp_path):
    info = build_demo(tmp_path)
    report = verify_bundle(info["bundle"])
    assert report.integrity_ok
    got = {i.seq: i.verdict for i in report.items}
    assert got == info["expected"]
    assert report.exit_code() == 1
    assert len(report.flags) == 4
    text, page = render_text(report), render_html(report)
    assert "SUSPECTED_MANIPULATION" in text and "SUSPECTED_MANIPULATION" in page


def test_tampered_log_fails_integrity(tmp_path):
    info = build_demo(tmp_path)
    tamper_log_field(info["bundle"], 0, "collector", "Someone Else")
    report = verify_bundle(info["bundle"])
    assert not report.integrity_ok and report.exit_code() == 2
    assert {"BAD_SIGNATURE", "BAD_PREV_HASH", "HEAD_ROOT_MISMATCH"} <= {f.code for f in report.integrity_findings}


def test_replaced_evidence_file_is_detected(tmp_path):
    info = build_demo(tmp_path)
    bundle = info["bundle"]
    victim = bundle / "evidence" / info["o1_hash"]
    other = next(p for p in (bundle / "evidence").iterdir() if p.name != info["o1_hash"])
    shutil.copyfile(other, victim)
    report = verify_bundle(bundle)
    assert any(i.verdict == "FILE_HASH_MISMATCH" for i in report.items)


def test_missing_parent_is_flagged(tmp_path):
    info = build_demo(tmp_path)
    bundle = info["bundle"]
    lines = (bundle / "log.jsonl").read_text().splitlines()
    d = json.loads(lines[1])
    d["body"]["parents"] = ["0" * 64]
    lines[1] = json.dumps(d, sort_keys=True)
    (bundle / "log.jsonl").write_text("\n".join(lines) + "\n")
    report = verify_bundle(bundle)
    assert not report.integrity_ok  # the edit breaks the signature
    assert any(i.verdict == "MISSING_PARENT" for i in report.items)


def test_cli_round_trip(tmp_path, capsys):
    from evidence_provenance.demo_scenario import make_scene
    from evidence_provenance.crypto import sha256_file

    st, f = tmp_path / "st", tmp_path / "a.png"
    make_scene(4, (96, 96)).save(f)
    assert cli_main(["init", str(st), "--name", "cli-station"]) == 0
    assert cli_main(["collect", str(st), str(f), "--collector", "A", "--method", "test"]) == 0
    small = tmp_path / "small.png"
    make_scene(4, (96, 96)).resize((48, 48)).save(small)
    parent = sha256_file(f)
    assert cli_main(["derive", str(st), str(small), "--parent", parent, "--transform", "resize",
                     "--param", "width=48", "--param", "height=48", "--param", "resample=lanczos"]) == 0
    assert cli_main(["export", str(st), str(tmp_path / "bundle")]) == 0
    code = cli_main(["verify", str(tmp_path / "bundle"), "--json", str(tmp_path / "r.json"),
                     "--html", str(tmp_path / "r.html")])
    assert code == 0
    assert json.loads((tmp_path / "r.json").read_text())["integrity_ok"] is True
    assert (tmp_path / "r.html").read_text().startswith("<!doctype html>")
