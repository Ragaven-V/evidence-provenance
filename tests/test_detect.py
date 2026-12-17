from PIL import Image

from evidence_provenance.demo_scenario import make_scene, paste_patch
from evidence_provenance.detect import Thresholds, verify_derivation
from evidence_provenance.similarity import hamming, phash
from evidence_provenance.transforms import apply_transform, render_to_file

TH = Thresholds()
RESIZE = {"width": 320, "height": 240, "resample": "lanczos"}
CROP = {"left": 100, "top": 80, "right": 500, "bottom": 400}


def test_exact_resize_is_explained():
    o = make_scene(1)
    r = verify_derivation(o, apply_transform(o, "resize", RESIZE), "resize", RESIZE, TH)
    assert r.verdict == "LEGIT_DERIVATIVE" and r.ssim > 0.99


JPEG90 = dict(RESIZE, output_format="JPEG", jpeg_quality=90)


def test_jpeg_derivative_with_declared_encoder_is_explained(tmp_path):
    o = make_scene(1)
    p = tmp_path / "d.jpg"
    render_to_file(o, "resize", JPEG90, p)
    r = verify_derivation(o, Image.open(p), "resize", JPEG90, TH)
    assert r.verdict == "LEGIT_DERIVATIVE", r.reason
    assert r.residual_fraction == 0.0


def test_small_edit_under_jpeg_is_caught_when_the_encoder_is_declared(tmp_path):
    o = make_scene(1)
    edited = paste_patch(apply_transform(o, "resize", RESIZE), (150, 100, 180, 120), seed=5)
    p = tmp_path / "d.jpg"
    edited.save(p, "JPEG", quality=90)
    r = verify_derivation(o, Image.open(p), "resize", JPEG90, TH)
    assert r.verdict == "SUSPECTED_MANIPULATION", r.reason


def test_recompression_noise_is_not_zero_without_the_encoder():
    """Why the encoder must be declared: JPEG noise alone leaves a measurable residual."""
    import io

    o = make_scene(5)
    pred = apply_transform(o, "resize", RESIZE)
    buf = io.BytesIO()
    pred.save(buf, "JPEG", quality=90)
    buf.seek(0)
    r = verify_derivation(o, Image.open(buf), "resize", RESIZE, TH)  # encoder not declared
    assert r.residual_fraction > 0.005


def test_exact_crop_is_explained():
    o = make_scene(1)
    r = verify_derivation(o, apply_transform(o, "crop", CROP), "crop", CROP, TH)
    assert r.verdict == "LEGIT_DERIVATIVE"


def test_crop_declared_with_wrong_box_is_not_legit():
    o = make_scene(1)
    wrong = dict(CROP, left=0, right=400)
    r = verify_derivation(o, apply_transform(o, "crop", CROP), "crop", wrong, TH)
    assert r.verdict in ("SUSPECTED_MANIPULATION", "FALSE_LINEAGE_CLAIM")


def test_spliced_patch_is_flagged_and_located():
    o = make_scene(1)
    box = (200, 120, 280, 200)
    doctored = paste_patch(apply_transform(o, "resize", RESIZE), box)
    r = verify_derivation(o, doctored, "resize", RESIZE, TH)
    assert r.verdict == "SUSPECTED_MANIPULATION"
    left, top, right, bottom = r.bbox
    assert left <= box[0] + 2 and top <= box[1] + 2 and right >= box[2] - 2 and bottom >= box[3] - 2


def test_unrelated_image_is_a_false_lineage_claim():
    o = make_scene(1)
    other = make_scene(7).resize((320, 240))
    r = verify_derivation(o, other, "resize", RESIZE, TH)
    assert r.verdict == "FALSE_LINEAGE_CLAIM"


def test_wrong_declared_size_is_flagged():
    o = make_scene(1)
    child = apply_transform(o, "resize", {"width": 300, "height": 200})
    r = verify_derivation(o, child, "resize", RESIZE, TH)
    assert r.verdict != "LEGIT_DERIVATIVE" and "size" in r.reason


def test_invalid_and_unknown_declarations():
    o = make_scene(1)
    bad_crop = {"left": 0, "top": 0, "right": 9999, "bottom": 10}
    assert verify_derivation(o, o, "crop", bad_crop, TH).verdict == "INVALID_DECLARATION"
    assert verify_derivation(o, o, "resize", {"width": 10}, TH).verdict == "INVALID_DECLARATION"
    assert verify_derivation(o, o, "sharpen", {}, TH).verdict == "UNSUPPORTED_TRANSFORM"


def test_phash_survives_reencoding_and_separates_scenes(tmp_path):
    o = make_scene(1)
    p = tmp_path / "x.jpg"
    o.save(p, "JPEG", quality=70)
    assert hamming(phash(o), phash(Image.open(p))) <= TH.tau
    distances = [hamming(phash(o), phash(make_scene(s))) for s in (2, 3, 4, 5, 6, 7)]
    assert min(distances) > TH.tau
