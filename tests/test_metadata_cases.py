import json
from pathlib import Path

import pytest
from PIL import Image

from evidence_provenance.cases import check_cases, manifest
from evidence_provenance.cli import main
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.metadata import capture_time, check_metadata, read_metadata
from evidence_provenance.station import Station
from evidence_provenance.sync import load_bundle
from evidence_provenance.transforms import render_to_file
from evidence_provenance.verifier import render_html, render_text, verify_bundle

T = 1_763_000_000                                   # 13 November 2025, 02:13 UTC
PARAMS = {"width": 320, "height": 240, "resample": "bicubic", "output_format": "JPEG", "quality": 90}


def codes(findings):
    return {f.code for f in findings}


def photo(path, taken="2025:11:12 18:30:00", model="Pixel 8", offset=None, gps=False, seed=3):
    """A JPEG with EXIF, as a phone would write it."""
    img = make_scene(seed)
    ex = Image.Exif()
    ex[271], ex[272], ex[305] = "Google", model, "HDR+ 1.0"
    sub = {36867: taken}
    if offset:
        sub[36881] = offset
    ex[0x8769] = sub
    if gps:
        ex[0x8825] = {1: "N", 2: (13.0, 4.0, 57.36), 3: "E", 4: (80.0, 16.0, 14.52)}
    img.save(path, "JPEG", quality=95, exif=ex.tobytes())
    return img


@pytest.fixture
def st(tmp_path):
    return Station.init(tmp_path / "st", "Station A")


def test_metadata_is_read_and_has_no_floats(tmp_path):
    photo(tmp_path / "p.jpg", gps=True)
    m = read_metadata(tmp_path / "p.jpg")
    assert m["kind"] == "image" and m["format"] == "JPEG" and (m["width"], m["height"]) == (640, 480)
    assert m["exif"] == {"make": "Google", "model": "Pixel 8", "software": "HDR+ 1.0", "datetime_original": "2025:11:12 18:30:00"}
    assert m["gps_present"] is True and "gps" not in m and len(m["exif_sha256"]) == 64
    g = read_metadata(tmp_path / "p.jpg", include_gps=True)["gps"]
    assert g == {"lat": "13.082600", "lon": "80.270700"}
    json.dumps(m)                                                     # serialisable
    (tmp_path / "x.bin").write_bytes(b"not an image")
    assert read_metadata(tmp_path / "x.bin") == {"kind": "other"}


def test_capture_time_with_and_without_offset(tmp_path):
    photo(tmp_path / "a.jpg"); photo(tmp_path / "b.jpg", offset="+05:30")
    ta, tol_a = capture_time(read_metadata(tmp_path / "a.jpg"))
    tb, tol_b = capture_time(read_metadata(tmp_path / "b.jpg"))
    assert ta - tb == 5 * 3600 + 1800 and tol_a > 14 * 3600 > tol_b


def test_honest_collect_and_derive_record_metadata_without_findings(st, tmp_path):
    img = photo(tmp_path / "p.jpg")
    parent = st.collect(tmp_path / "p.jpg", "officer", "phone", now=T).body["item"]
    render_to_file(img, "resize", PARAMS, tmp_path / "small.jpg")
    st.declare_derivative(parent, tmp_path / "small.jpg", "resize", PARAMS, now=T + 10)
    b = st.export_bundle(tmp_path / "b")
    _, _, entries = load_bundle(b)
    records, findings = check_metadata(entries, b / "evidence")
    assert findings == [] and len(records) == 2
    assert records[0]["metadata"]["exif"]["model"] == "Pixel 8"
    assert "no EXIF" in records[1]["notes"][0]                          # the resize dropped it: noted, not flagged
    r = verify_bundle(b)
    assert r.record_findings == [] and "Pixel 8" in render_text(r) and "Pixel 8" in render_html(r)


def test_logged_metadata_that_the_file_does_not_contain_is_caught(st, tmp_path):
    photo(tmp_path / "p.jpg")
    st.collect(tmp_path / "p.jpg", "officer", "phone", now=T)
    b = st.export_bundle(tmp_path / "b")
    line = json.loads((b / "log.jsonl").read_text().splitlines()[0])
    line["body"]["metadata"]["exif"]["model"] = "Pixel 9"            # the record claims another camera
    (b / "log.jsonl").write_text(json.dumps(line, sort_keys=True) + "\n")
    _, _, entries = load_bundle(b)
    assert codes(check_metadata(entries, b / "evidence")[1]) == {"METADATA_NOT_AS_LOGGED"}


def test_capture_after_collection_is_flagged_only_beyond_the_time_zone_uncertainty(st, tmp_path):
    photo(tmp_path / "late.jpg", taken="2025:11:14 12:00:00", seed=4)   # more than a day after T
    photo(tmp_path / "near.jpg", taken="2025:11:13 09:00:00", seed=5)   # 7 hours after T in UTC terms: could be a time zone
    photo(tmp_path / "zone.jpg", taken="2025:11:13 09:00:00", offset="+05:30", seed=6)   # 03:30 UTC, after 02:13 UTC: provably later
    for name in ("late", "near", "zone"):
        st.collect(tmp_path / f"{name}.jpg", "officer", "phone", now=T)
    b = st.export_bundle(tmp_path / "b")
    _, _, entries = load_bundle(b)
    findings = check_metadata(entries, b / "evidence")[1]
    assert [(f.code, f.seq) for f in findings] == [("CAPTURE_AFTER_COLLECTION", 0), ("CAPTURE_AFTER_COLLECTION", 2)]
    assert verify_bundle(b).exit_code() == 1


def test_derivative_naming_another_camera_conflicts_with_its_parent(st, tmp_path):
    photo(tmp_path / "p.jpg")
    parent = st.collect(tmp_path / "p.jpg", "officer", "phone", now=T).body["item"]
    photo(tmp_path / "d.jpg", model="iPhone 15", taken="2025:11:10 08:00:00")
    st.declare_derivative(parent, tmp_path / "d.jpg", "resize", PARAMS, now=T + 10)
    b = st.export_bundle(tmp_path / "b")
    _, _, entries = load_bundle(b)
    f = check_metadata(entries, b / "evidence")[1]
    assert codes(f) == {"METADATA_CONFLICT_WITH_PARENT"} and "model" in f[0].message and "datetime_original" in f[0].message


def test_old_logs_without_metadata_still_verify(st, tmp_path):
    make_scene(1).save(tmp_path / "o.png")
    st._append("COLLECT", {"item": st._store(tmp_path / "o.png"), "size": 1, "collector": "c", "method": "m", "notes": ""}, T)
    r = verify_bundle(st.export_bundle(tmp_path / "b"))
    assert r.integrity_ok and r.metadata == [] and r.record_findings == []


def _case_station(st, tmp_path):
    img = photo(tmp_path / "p.jpg")
    a = st.collect(tmp_path / "p.jpg", "officer", "phone", now=T).body["item"]
    render_to_file(img, "resize", PARAMS, tmp_path / "small.jpg")
    d = st.declare_derivative(a, tmp_path / "small.jpg", "resize", PARAMS, now=T + 10).body["child"]
    photo(tmp_path / "q.jpg", seed=9)
    c = st.collect(tmp_path / "q.jpg", "officer", "phone", now=T + 20).body["item"]
    return a, d, c


def test_case_keeps_members_roles_and_parent_links(st, tmp_path):
    a, d, c = _case_station(st, tmp_path)
    st.open_case("FIR-112/2025", "Market Road incident", [a], now=T + 30)
    st.add_to_case("FIR-112/2025", [d, c, a], note="copy for the report", now=T + 40)      # a again: ignored
    st.close_case("FIR-112/2025", now=T + 50)
    cases, findings = check_cases(st.log.entries)
    case = cases["FIR-112/2025"]
    assert findings == [] and case["title"] == "Market Road incident" and case["closed"] == 5
    assert [(m["item"], m["role"], m["parent"], m["parent_in_case"]) for m in case["members"]] == [
        (a, "original", None, None), (d, "derived", a, True), (c, "original", None, None)]
    assert case["parents_outside"] == [] and case["manifest"] == manifest("FIR-112/2025", [c, a, d])
    r = verify_bundle(st.export_bundle(tmp_path / "b"))
    text = render_text(r)
    assert r.integrity_ok and r.exit_code() == 0 and "FIR-112/2025" in text and "closed at entry 5" in text
    assert "FIR-112/2025" in render_html(r) and r.to_dict()["cases"]["FIR-112/2025"]["manifest"] == case["manifest"]


def test_case_with_a_derivative_but_not_its_original_says_so(st, tmp_path):
    a, d, _ = _case_station(st, tmp_path)
    st.open_case("C1", members=[d], now=T + 30)
    cases, findings = check_cases(st.log.entries)
    assert findings == [] and cases["C1"]["parents_outside"] == [d]
    assert "parent NOT in this case" in render_text(verify_bundle(st.export_bundle(tmp_path / "b")))


def test_case_problems_are_found(st, tmp_path):
    a, d, c = _case_station(st, tmp_path)
    st.add_to_case("C1", [a], now=T + 30)                                  # never opened
    st.open_case("C2", members=["f" * 64], now=T + 31)                     # unknown item
    st.open_case("C2", now=T + 32)                                         # opened twice
    st.close_case("C2", now=T + 33)
    st.add_to_case("C2", [c], now=T + 34)                                  # after closing
    cases, findings = check_cases(st.log.entries)
    assert [(f.code, f.seq) for f in findings] == [
        ("CASE_NOT_OPEN", 3), ("CASE_UNKNOWN_ITEM", 4), ("CASE_ALREADY_OPEN", 5), ("CASE_NOT_OPEN", 7)]
    assert cases["C2"]["members"] == [] and "C1" not in cases
    assert verify_bundle(st.export_bundle(tmp_path / "b")).exit_code() == 1


def test_case_membership_is_covered_by_the_log_signatures(st, tmp_path):
    a, d, c = _case_station(st, tmp_path)
    st.open_case("C1", members=[a], now=T + 30)
    b = st.export_bundle(tmp_path / "b")
    lines = (b / "log.jsonl").read_text().splitlines()
    e = json.loads(lines[3]); e["body"]["members"] = [a, c]               # someone slips another item into the case
    lines[3] = json.dumps(e, sort_keys=True)
    (b / "log.jsonl").write_text("\n".join(lines) + "\n")
    r = verify_bundle(b)
    assert not r.integrity_ok and r.exit_code() == 2


def test_command_line_cases_and_gps_switch(tmp_path, capsys):
    photo(tmp_path / "p.jpg", gps=True)
    s = str(tmp_path / "st")
    assert main(["init", s, "--name", "A"]) == 0
    assert main(["collect", s, str(tmp_path / "p.jpg"), "--collector", "o", "--method", "phone"]) == 0
    item = Station(s).log.entries[0].body["item"]
    assert "gps" not in Station(s).log.entries[0].body["metadata"]
    assert main(["case-open", s, "C7", "--title", "Test", "--item", item]) == 0
    assert main(["case-close", s, "C7"]) == 0
    assert main(["export", s, str(tmp_path / "b")]) == 0
    capsys.readouterr()
    assert main(["verify", str(tmp_path / "b")]) == 0
    out = capsys.readouterr().out
    assert "C7: Test, 1 items, closed at entry 2" in out and "GPS present" in out


def test_file_names_are_logged_shown_and_not_trusted(tmp_path):
    from evidence_provenance.station import file_name
    from evidence_provenance.verifier import logged_name, render_html, render_text, verify_bundle

    assert file_name(tmp_path / "sub" / "IMG_0042.jpg") == "IMG_0042.jpg"                      # no folders in the log
    assert file_name(tmp_path / "a\x1b[31mb.jpg") == "a[31mb.jpg" and len(file_name(tmp_path / ("x" * 300))) == 120
    assert logged_name("evil\x1b[2Jname\n") == "evil[2Jname" and logged_name(5) == ""           # a hostile log cannot inject control codes

    photo(tmp_path / "IMG_0042.jpg")
    st = Station.init(tmp_path / "st", "A")
    e = st.collect(tmp_path / "IMG_0042.jpg", "o", "phone")
    assert e.body["name"] == "IMG_0042.jpg"
    r = verify_bundle(st.export_bundle(tmp_path / "b"))
    assert r.names[0] == "IMG_0042.jpg" and r.to_dict()["names"] == {"0": "IMG_0042.jpg"}
    assert '"IMG_0042.jpg"' in render_text(r) and "IMG_0042.jpg" in render_html(r)
    assert r.integrity_ok and r.exit_code() == 0                                                # the name does not change any verdict


def test_logs_written_before_names_existed_still_verify(tmp_path):
    from evidence_provenance.verifier import render_html, render_text, verify_bundle

    photo(tmp_path / "p.jpg")
    st = Station.init(tmp_path / "st", "A")
    st.collect(tmp_path / "p.jpg", "o", "phone")
    b = st.export_bundle(tmp_path / "b")
    r = verify_bundle(b)
    r.names.clear()                                                                             # as for a log with no "name" field
    assert "#0 COLLECT" in render_text(r) and "(file name not recorded)" in render_html(r)


def test_html_report_has_pictures_a_box_only_on_flagged_items_and_escapes_everything(tmp_path):
    from evidence_provenance.demo_scenario import make_scene, paste_patch
    from evidence_provenance.verifier import render_html, verify_bundle

    make_scene(3, (600, 450)).save(tmp_path / "a&b.png")
    small = make_scene(3, (600, 450)).resize((300, 225))
    small.save(tmp_path / "ok.png")
    paste_patch(small, (100, 80, 180, 150)).save(tmp_path / "bad.png")
    st = Station.init(tmp_path / "st", "A<script>")
    e0 = st.collect(tmp_path / "a&b.png", "o", "m")
    st.declare_derivative(e0.body["item"], tmp_path / "ok.png", "resize", {"width": 300, "height": 225})
    st.declare_derivative(e0.body["item"], tmp_path / "bad.png", "resize", {"width": 300, "height": 225})
    r = verify_bundle(st.export_bundle(tmp_path / "b"))
    page = render_html(r)
    assert "a&amp;b.png" in page and "a&b.png" not in page                                     # an ampersand in a name is escaped
    assert page.count("data:image/jpeg;base64,") >= 3 and page.count("class='box'") == 1       # one box: the flagged edit only
    r.names[0] = "<img src=x onerror=alert(1)>"                                                  # a hostile log can carry any name; Windows would not allow it as a file name
    page = render_html(r)
    assert "<script>" not in page and "<img src=x" not in page and "&lt;img src=x" in page                                 # nothing from the log is run as markup
    assert "data:image" not in render_html(r, images=False) and "SUSPECTED_MANIPULATION" in render_html(r, images=False)
    (tmp_path / "b" / "evidence" / e0.body["item"]).write_bytes(b"changed")                    # a changed file is not shown as evidence
    assert render_html(verify_bundle(tmp_path / "b")).count("data:image/jpeg;base64,") < 3


def test_missing_file_gives_one_line_error_not_a_traceback(tmp_path):
    import subprocess
    import sys

    st = tmp_path / "st"
    root = Path(__file__).resolve().parent.parent
    subprocess.run([sys.executable, "-m", "evidence_provenance", "init", str(st), "--name", "A"], cwd=root, capture_output=True, check=True)
    r = subprocess.run([sys.executable, "-m", "evidence_provenance", "collect", str(st), str(tmp_path / "nope.jpg"), "--collector", "o", "--method", "m"],
                       cwd=root, capture_output=True, text=True)
    assert r.returncode == 2 and "not found" in r.stderr and "Traceback" not in r.stderr
