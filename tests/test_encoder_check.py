"""The declared encoder is checked against the file's own JPEG tables."""
from PIL import Image

from evidence_provenance.demo_scenario import make_scene, paste_patch
from evidence_provenance.detect import Thresholds, verify_derivation
from evidence_provenance.transforms import apply_transform, check_encoder, estimate_jpeg_quality, render_to_file

TH = Thresholds()
RESIZE = {"width": 320, "height": 240, "resample": "lanczos"}


def _jpeg(img, path, q, sub=2):
    img.save(path, "JPEG", quality=q, subsampling=sub)
    return Image.open(path)


def test_quality_is_read_exactly_from_the_file(tmp_path):
    img = make_scene(2)
    for q in (30, 50, 75, 90, 95):
        assert estimate_jpeg_quality(_jpeg(img, tmp_path / f"q{q}.jpg", q)) == q


def test_matching_declaration_is_not_flagged(tmp_path):
    o = make_scene(1)
    params = dict(RESIZE, output_format="JPEG", jpeg_quality=90)
    render_to_file(o, "resize", params, tmp_path / "d.jpg")
    child = Image.open(tmp_path / "d.jpg")
    assert check_encoder(child, params) is None
    assert verify_derivation(o, child, "resize", params, TH).verdict == "LEGIT_DERIVATIVE"


def test_wrong_declared_quality_is_flagged_even_when_pixels_pass(tmp_path):
    o = make_scene(1)
    declared = dict(RESIZE, output_format="JPEG", jpeg_quality=90)
    child = _jpeg(apply_transform(o, "resize", RESIZE), tmp_path / "d.jpg", 88)  # file really saved at 88
    r = verify_derivation(o, child, "resize", declared, TH)
    assert r.verdict == "ENCODER_DECLARATION_MISMATCH", r.reason
    assert "quality 88" in r.reason and r.encoder_check


def test_declared_png_but_file_is_jpeg_is_flagged(tmp_path):
    o = make_scene(1)
    child = _jpeg(apply_transform(o, "resize", RESIZE), tmp_path / "d.jpg", 95)
    r = verify_derivation(o, child, "resize", RESIZE, TH)  # no output_format => PNG declared
    assert r.verdict != "LEGIT_DERIVATIVE"  # JPEG noise already fails the pixel check (README finding 1)
    assert "declared PNG but the stored file is JPEG" in r.reason


def test_in_memory_images_are_not_checked():
    o = make_scene(1)
    params = dict(RESIZE, output_format="JPEG", jpeg_quality=90)
    assert check_encoder(apply_transform(o, "resize", params), params) is None


def test_edit_verdict_is_kept_and_the_encoder_note_is_added(tmp_path):
    o = make_scene(1)
    declared = dict(RESIZE, output_format="JPEG", jpeg_quality=90)
    edited = paste_patch(apply_transform(o, "resize", RESIZE), (100, 60, 160, 120))
    r = verify_derivation(o, _jpeg(edited, tmp_path / "e.jpg", 70), "resize", declared, TH)
    assert r.verdict == "SUSPECTED_MANIPULATION"
    assert "encoder" in r.reason
