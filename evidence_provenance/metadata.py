"""File metadata recorded with an item, and the checks a verifier can make on it.

What is recorded at COLLECT and DERIVE: file kind, image format and size, a short list of EXIF fields
(camera make and model, software, capture time, orientation), whether GPS data is present, and the
SHA-256 of the raw EXIF block. The hash binds the complete metadata without copying it into the log.
GPS coordinates are copied only when asked for (`include_gps=True`): a signed log is hard to redact.

What this is and is not: EXIF is written by the device and can be edited by anyone before the file
reaches the station. Recording it proves what the file said when it was logged; it does not prove the
file told the truth. Credit: EXIF 2.3 (JEITA CP-3451); reading by Pillow.
"""

import calendar
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from .crypto import sha256_file, sha256_hex
from .log import Entry, Finding

BASE_TAGS = {271: "make", 272: "model", 305: "software", 306: "datetime", 274: "orientation"}
EXIF_TAGS = {36867: "datetime_original", 36868: "datetime_digitized", 36881: "offset_time_original"}
EXIF_IFD, GPS_IFD = 0x8769, 0x8825
MAX_UTC_OFFSET = 14 * 3600            # a capture time without a time zone can be this far from UTC
SLACK = 300
COMPARED_WITH_PARENT = ("make", "model", "datetime_original")


def _clean(v: Any) -> Any:
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, int):
        return v
    if isinstance(v, bytes):
        v = v.decode("latin-1", "replace")
    return str(v).replace("\x00", "").strip()[:120]


def _dms(v: Any, ref: Any) -> Optional[str]:
    try:
        d, m, s = (float(x) for x in v)
        x = d + m / 60 + s / 3600
        return f"{-x if str(ref).upper().startswith(('S', 'W')) else x:.6f}"
    except Exception:  # noqa: BLE001
        return None


def read_metadata(path, include_gps: bool = False) -> Dict[str, Any]:
    """Metadata of one file as it goes into the log (no floats: canonical JSON rejects them)."""
    try:
        with Image.open(path) as im:
            out: Dict[str, Any] = {"kind": "image", "format": str(im.format), "width": int(im.width), "height": int(im.height)}
            raw = im.info.get("exif")
            exif = im.getexif()
            fields = {name: _clean(exif[tag]) for tag, name in BASE_TAGS.items() if tag in exif}
            sub = exif.get_ifd(EXIF_IFD)
            fields.update({name: _clean(sub[tag]) for tag, name in EXIF_TAGS.items() if tag in sub})
            gps = exif.get_ifd(GPS_IFD)
            if fields:
                out["exif"] = fields
            if raw:
                out["exif_sha256"] = sha256_hex(raw)
            out["gps_present"] = bool(gps)
            if include_gps and gps:
                lat, lon = _dms(gps.get(2), gps.get(1)), _dms(gps.get(4), gps.get(3))
                if lat is not None and lon is not None:
                    out["gps"] = {"lat": lat, "lon": lon}
            return out
    except Exception:  # noqa: BLE001 - not an image Pillow can read
        return {"kind": "other"}


def capture_time(meta: Dict[str, Any]) -> Tuple[Optional[int], int]:
    """(capture time as a UTC timestamp, uncertainty in seconds) from the EXIF fields, or (None, 0)."""
    ex = meta.get("exif", {})
    s = ex.get("datetime_original")
    if not isinstance(s, str):
        return None, 0
    try:
        t = calendar.timegm(time.strptime(s[:19], "%Y:%m:%d %H:%M:%S"))
    except ValueError:
        return None, 0
    off = ex.get("offset_time_original")
    if isinstance(off, str) and len(off) >= 6 and off[0] in "+-":
        try:
            sec = int(off[1:3]) * 3600 + int(off[4:6]) * 60
            return t - (sec if off[0] == "+" else -sec), SLACK
        except ValueError:
            pass
    return t, MAX_UTC_OFFSET + SLACK


def check_metadata(entries: List[Entry], evidence_dir) -> Tuple[List[Dict[str, Any]], List[Finding]]:
    """One record per item that carries metadata, and findings.

    METADATA_NOT_AS_LOGGED        the log says something about the file that the stored file does not say
    CAPTURE_AFTER_COLLECTION      the file's own capture time is later than the time the station claims it logged the file
    METADATA_CONFLICT_WITH_PARENT a derivative names another camera or capture time than its parent
    A derivative that simply lost its EXIF (resizing usually strips it) is noted in the record, not flagged.
    """
    evidence_dir = Path(evidence_dir)
    records: List[Dict[str, Any]] = []
    findings: List[Finding] = []
    logged: Dict[str, Dict[str, Any]] = {}
    for e in entries:
        if e.type == "COLLECT":
            item, meta = e.body.get("item"), e.body.get("metadata")
        elif e.type == "DERIVE":
            item, meta = e.body.get("child"), e.body.get("child_metadata")
        else:
            continue
        if not isinstance(meta, dict) or not isinstance(item, str):
            continue
        rec: Dict[str, Any] = {"seq": e.seq, "item": item, "metadata": meta, "notes": []}
        records.append(rec)
        f = evidence_dir / item
        if f.exists() and sha256_file(f) == item:
            if read_metadata(f, include_gps="gps" in meta) != meta:
                findings.append(Finding("METADATA_NOT_AS_LOGGED", "the metadata written in the log is not what the stored file contains", e.seq))
        t, tol = capture_time(meta)
        if t is not None:
            rec["capture_time"] = t
            if t - tol > e.claimed_time:
                findings.append(Finding("CAPTURE_AFTER_COLLECTION", "the file says it was captured after the station claims to have logged it", e.seq))
        if e.type == "DERIVE":
            parent = logged.get((e.body.get("parents") or [None])[0])
            if parent is not None:
                pe, ce = parent.get("exif", {}), meta.get("exif", {})
                diff = [k for k in COMPARED_WITH_PARENT if k in pe and k in ce and pe[k] != ce[k]]
                if diff:
                    findings.append(Finding("METADATA_CONFLICT_WITH_PARENT", "the derivative's metadata disagrees with its parent on: " + ", ".join(diff), e.seq))
                if pe and not ce:
                    rec["notes"].append("the derivative carries no EXIF; its parent does (usual after resizing or re-saving)")
        logged.setdefault(item, meta)
    return records, findings
