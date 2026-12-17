"""Metadata and cases (collections of records).

    python examples/case_demo.py

A phone photo with EXIF is collected, a smaller copy is declared, both go into a case, and the verifier
prints what it knows. Then a second derivative that names a different camera is added to show a record flag.
"""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from PIL import Image

from evidence_provenance.demo_scenario import make_scene
from evidence_provenance.station import Station
from evidence_provenance.transforms import render_to_file
from evidence_provenance.verifier import render_text, verify_bundle

T = 1_763_000_000
PARAMS = {"width": 320, "height": 240, "resample": "bicubic", "output_format": "JPEG", "quality": 90}


def phone_photo(path, make, model, taken, seed):
    img = make_scene(seed)
    ex = Image.Exif()
    ex[271], ex[272], ex[305] = make, model, "camera app 1.0"
    ex[0x8769] = {36867: taken, 36881: "+05:30"}
    ex[0x8825] = {1: "N", 2: (13.0, 4.0, 57.36), 3: "E", 4: (80.0, 16.0, 14.52)}
    img.save(path, "JPEG", quality=95, exif=ex.tobytes())
    return img


def main():
    tmp = Path(tempfile.mkdtemp())
    st = Station.init(tmp / "station", "Station A")
    img = phone_photo(tmp / "scene.jpg", "Google", "Pixel 8", "2025:11:12 18:30:00", 3)
    original = st.collect(tmp / "scene.jpg", "Officer R", "phone camera", now=T).body["item"]
    render_to_file(img, "resize", PARAMS, tmp / "small.jpg")
    small = st.declare_derivative(original, tmp / "small.jpg", "resize", PARAMS, now=T + 60).body["child"]
    st.open_case("FIR-112/2025", "Market Road incident", [original, small], now=T + 120)

    print("=== 1. Honest record: photo, smaller copy, both in one case ===")
    print(render_text(verify_bundle(st.export_bundle(tmp / "bundle1"))))

    print("\n=== 2. A 'copy' that names another camera and another day is declared and added to the case ===")
    phone_photo(tmp / "other.jpg", "Apple", "iPhone 15", "2025:11:10 08:00:00", 3)
    other = st.declare_derivative(original, tmp / "other.jpg", "resize", PARAMS, now=T + 180).body["child"]
    st.add_to_case("FIR-112/2025", [other], now=T + 200)
    st.close_case("FIR-112/2025", now=T + 260)
    report = verify_bundle(st.export_bundle(tmp / "bundle2"))
    text = render_text(report)
    print(text[text.index("METADATA"):])


if __name__ == "__main__":
    main()
