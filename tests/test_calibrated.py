import io
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageFilter

from evidence_provenance.calibrated import calibrated_scores, ensemble
from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.detect import Thresholds, verify_derivation
from evidence_provenance.transforms import _geometry, apply_transform

P = {"width": 320, "height": 240, "resample": "lanczos", "output_format": "JPEG", "jpeg_quality": 90}
CAL, SHIPPED = Thresholds(calibrated=True), Thresholds()


def jpeg(img, q, sub=2):
    buf = io.BytesIO(); img.save(buf, "JPEG", quality=q, subsampling=sub)
    out = Image.open(io.BytesIO(buf.getvalue())); out.load()
    return out.convert("RGB")


@pytest.fixture(scope="module")
def scene():
    return make_scene(21)


def test_member_zero_is_the_declared_pipeline_and_scores_zero(scene):
    exact = apply_transform(scene, "resize", P)
    assert np.array_equal(ensemble(scene, "resize", P)[0], np.asarray(exact))
    d3, _, _ = calibrated_scores(scene, exact, "resize", P)
    assert d3 == 0.0
    assert verify_derivation(scene, exact, "resize", P, CAL).verdict == "LEGIT_DERIVATIVE"


def test_matches_the_experiment_code(scene):
    """The packaged test must give the same score as experiments/step2_calibrated.py (D3)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "experiments"))
    s2 = pytest.importorskip("step2_calibrated")
    cfg = {"name": "resize", "q": 90, "p": {"width": 320, "height": 240, "resample": "lanczos"}}
    kid = np.asarray(jpeg(_geometry(scene, "resize", dict(P, resample="bicubic")), 88))
    ours, _, _ = calibrated_scores(scene, Image.fromarray(kid), "resize", P)
    assert ours == pytest.approx(s2.Ens(s2.ensemble(scene, cfg), 8).score(kid, 1.0), rel=1e-6)


def test_honest_copies_from_other_settings_are_accepted(scene):
    for child in (jpeg(_geometry(scene, "resize", dict(P, resample="bicubic")), 90),      # another resampler
                  jpeg(_geometry(scene, "resize", P), 88),                                # quality off by two
                  jpeg(_geometry(scene, "resize", P), 90, sub=0)):                        # 4:4:4 chroma
        r = verify_derivation(scene, child, "resize", P, CAL)
        assert r.verdict == "LEGIT_DERIVATIVE", r.reason


def test_subtle_edit_is_caught_by_the_calibrated_test_but_not_by_the_simple_rule(scene):
    a = np.asarray(_geometry(scene, "resize", P)).astype(np.int16)
    a[100:124, 150:182] += 25                                   # 1% of the image, 25 grey levels
    child = jpeg(Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)), 90)
    assert verify_derivation(scene, child, "resize", P, SHIPPED).verdict == "LEGIT_DERIVATIVE"
    r = verify_derivation(scene, child, "resize", P, CAL)
    assert r.verdict == "SUSPECTED_MANIPULATION" and r.calibrated_score > CAL.t3
    l, t, rgt, b = r.bbox
    assert 150 - 8 <= l and rgt <= 182 + 8 and 100 - 8 <= t and b <= 124 + 8      # points at the edit


def test_png_output_and_crop_are_supported(scene):
    png = {"width": 320, "height": 240, "resample": "lanczos"}
    assert verify_derivation(scene, apply_transform(scene, "resize", png), "resize", png, CAL).verdict == "LEGIT_DERIVATIVE"
    crop = {"left": 100, "top": 80, "right": 500, "bottom": 400, "output_format": "JPEG", "jpeg_quality": 75}
    assert verify_derivation(scene, apply_transform(scene, "crop", crop), "crop", crop, CAL).verdict == "LEGIT_DERIVATIVE"
    assert verify_derivation(scene, jpeg(_geometry(scene, "crop", crop), 77), "crop", crop, CAL).verdict == "LEGIT_DERIVATIVE"


def test_smoothing_note_is_advisory_only(scene):
    g = _geometry(scene, "resize", P)
    region = g.crop((40, 40, 200, 160)).filter(ImageFilter.GaussianBlur(3))
    g.paste(region, (40, 40))
    r = verify_derivation(scene, jpeg(g, 90), "resize", P, Thresholds(calibrated=True, t3=1e9))
    assert r.verdict == "LEGIT_DERIVATIVE"                       # t3 set out of reach: the note alone must not flag
    assert r.smoothing_note and "advisory" in r.reason


def test_cli_verify_calibrated(tmp_path, capsys):
    from evidence_provenance.cli import main as cli_main
    from evidence_provenance.station import Station

    scene = make_scene(22)
    st = Station.init(tmp_path / "st", "s")
    scene.save(tmp_path / "o.png")
    e = st.collect(tmp_path / "o.png", "A", "t")
    a = np.asarray(_geometry(scene, "resize", P)).astype(np.int16); a[100:124, 150:182] += 25
    Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).save(tmp_path / "d.jpg", "JPEG", quality=90)
    st.declare_derivative(e.body["item"], tmp_path / "d.jpg", "resize", P)
    b = st.export_bundle(tmp_path / "b")
    assert cli_main(["verify", str(b)]) == 0                      # simple rule: not flagged
    assert cli_main(["verify", str(b), "--calibrated"]) == 1      # calibrated test: flagged
    assert "calibrated block score" in capsys.readouterr().out
