"""Detectors: declared-transform check, duplicates and lineage verdicts.

The decision table follows Section 7.5 of the documentation:

  identical hash                                      -> EXACT_DUPLICATE
  near-duplicate, no declared edge                    -> DUPLICATE_SUBMISSION
  declared edge explained by the transform            -> LEGIT_DERIVATIVE
  declared edge, content related, not explained       -> SUSPECTED_MANIPULATION
  declared edge, content unrelated to the prediction  -> FALSE_LINEAGE_CLAIM
  pixels explained, but declared encoder differs from the file's own JPEG tables -> ENCODER_DECLARATION_MISMATCH

Thresholds are initial values, to be tuned on a development split at a fixed
false-positive rate (Section 9 of the documentation).
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from PIL import Image

from .crypto import sha256_file
from .log import Entry
from .similarity import hamming, phash, residual, ssim_rgb
from .transforms import UnknownTransform, apply_transform, check_encoder

OK_VERDICTS = ("OK_ORIGINAL", "LEGIT_DERIVATIVE")


@dataclass
class Thresholds:
    tau: int = 10          # near-duplicate: Hamming distance on 64-bit pHash
    theta: float = 0.95    # transform explains the child: SSIM at least theta
    rho: float = 0.002     # ... and at most rho of pixels differ strongly (placeholder, tuned in the M1b spike)
    pix: int = 40          # a pixel "differs strongly" above this channel difference
    related_tau: int = 14  # child still looks like the prediction: pHash distance
    calibrated: bool = False  # use the calibrated per-block test (calibrated.py) instead of theta/rho
    t3: float = 5.0        # calibrated test: largest block score allowed (step 11 photo development value)
    t4: float = 5.79       # advisory only: "possible smoothing" above this; never changes a verdict


@dataclass
class DerivationResult:
    verdict: str
    explained: bool
    ssim: Optional[float]
    residual_fraction: Optional[float]
    bbox: Optional[Tuple[int, int, int, int]]
    distance_to_prediction: Optional[int]
    reason: str
    encoder_check: Optional[str] = None
    calibrated_score: Optional[float] = None
    smoothing_note: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "verdict": self.verdict,
            "explained": self.explained,
            "ssim": self.ssim,
            "residual_fraction": self.residual_fraction,
            "unexplained_bbox": list(self.bbox) if self.bbox else None,
            "distance_to_prediction": self.distance_to_prediction,
            "reason": self.reason,
            "encoder_check": self.encoder_check,
            "calibrated_score": self.calibrated_score,
            "smoothing_note": self.smoothing_note,
        }


def verify_derivation(
    parent: Image.Image,
    child: Image.Image,
    transform: str,
    params: Dict[str, Any],
    th: Thresholds = Thresholds(),
) -> DerivationResult:
    """Re-apply the declared transform to the parent and check it explains the child."""
    try:
        predicted = apply_transform(parent, transform, params)
    except UnknownTransform:
        return DerivationResult("UNSUPPORTED_TRANSFORM", False, None, None, None, None,
                                f"transform {transform!r} is not in the library")
    except (KeyError, ValueError, TypeError) as exc:
        return DerivationResult("INVALID_DECLARATION", False, None, None, None, None,
                                f"declared parameters cannot be applied: {exc}")
    enc_msg = check_encoder(child, params)  # reads the file's own JPEG tables (None for in-memory images)
    cal_score = smoothing = None
    child = child.convert("RGB")
    dist = hamming(phash(child), phash(predicted))
    if predicted.size != child.size:
        ssim = frac = bbox = None
        explained = False
        reason = f"declared output size {predicted.size} differs from stored file {child.size}"
    else:
        ssim = ssim_rgb(predicted, child)
        frac, bbox = residual(predicted, child, th.pix)
        explained = ssim >= th.theta and frac <= th.rho
        reason = (
            f"SSIM {ssim:.3f} (need >= {th.theta}), "
            f"{frac * 100:.2f}% of pixels differ strongly (allowed {th.rho * 100:.2f}%)"
        )
        if th.calibrated:
            from .calibrated import calibrated_scores

            cal_score, d4, top = calibrated_scores(parent, child, transform, params)
            explained = cal_score <= th.t3
            reason = f"calibrated block score {cal_score:.2f} (allowed {th.t3:.2f}); " + reason
            if not explained:
                bbox = top
            if d4 > th.t4:
                smoothing = f"possible smoothing (score {d4:.2f} above {th.t4:.2f}); advisory, does not change the verdict"
    if explained:
        verdict = "LEGIT_DERIVATIVE"
    elif dist <= th.related_tau:
        verdict = "SUSPECTED_MANIPULATION"
    else:
        verdict = "FALSE_LINEAGE_CLAIM"
    if enc_msg:
        if verdict == "LEGIT_DERIVATIVE":
            verdict = "ENCODER_DECLARATION_MISMATCH"  # the pixels pass, but the signed record states the encoder wrongly
        reason += f"; encoder: {enc_msg}"
    if smoothing:
        reason += f"; {smoothing}"
    return DerivationResult(verdict, explained, ssim, frac, bbox, dist, reason, enc_msg, cal_score, smoothing)


@dataclass
class ItemVerdict:
    seq: int
    entry_type: str
    item: str
    verdict: str
    reasons: List[str] = field(default_factory=list)
    details: Dict[str, Any] = field(default_factory=dict)

    @property
    def flagged(self) -> bool:
        return self.verdict not in OK_VERDICTS

    def to_dict(self) -> Dict[str, Any]:
        return {
            "seq": self.seq,
            "type": self.entry_type,
            "item": self.item,
            "verdict": self.verdict,
            "flagged": self.flagged,
            "reasons": self.reasons,
            "details": self.details,
        }


def _load(evidence: Path, h: str) -> Tuple[Optional[Image.Image], Optional[str]]:
    """Load a stored file, checking that it still matches its hash."""
    path = evidence / h
    if not path.exists():
        return None, "FILE_MISSING"
    if sha256_file(path) != h:
        return None, "FILE_HASH_MISMATCH"
    try:
        img = Image.open(path)
        img.load()
        return img, None
    except Exception:  # noqa: BLE001 - any decoder failure means the file is not a usable image
        return None, "UNREADABLE_IMAGE"


def analyze_entries(entries: List[Entry], evidence: Path, th: Thresholds = Thresholds()) -> List[ItemVerdict]:
    """Produce one verdict per COLLECT or DERIVE entry, in log order."""
    known: Dict[str, Dict[str, Any]] = {}  # item hash -> {"phash": int, "seq": int, "image": Image}
    verdicts: List[ItemVerdict] = []

    for e in entries:
        if e.type in ("COLLECT", "RECEIVE"):  # a received item enters this log like a collected one
            item = e.body["item"]
            img, err = _load(evidence, item)
            if err:
                verdicts.append(ItemVerdict(e.seq, e.type, item, err, [f"stored file problem: {err}"]))
                continue
            ph = phash(img)
            if item in known:
                verdicts.append(ItemVerdict(
                    e.seq, e.type, item, "EXACT_DUPLICATE",
                    [f"identical file already recorded at entry {known[item]['seq']}"],
                    {"duplicate_of": item, "of_seq": known[item]["seq"]},
                ))
                continue
            nearest, dist = None, None
            for other, info in known.items():
                d = hamming(ph, info["phash"])
                if dist is None or d < dist:
                    nearest, dist = other, d
            if nearest is not None and dist <= th.tau:
                verdicts.append(ItemVerdict(
                    e.seq, e.type, item, "DUPLICATE_SUBMISSION",
                    [f"near-duplicate of {nearest[:12]} (Hamming distance {dist}) with no declared derivation"],
                    {"near_duplicate_of": nearest, "hamming": dist},
                ))
            else:
                verdicts.append(ItemVerdict(e.seq, e.type, item, "OK_ORIGINAL"))
            known[item] = {"phash": ph, "seq": e.seq}

        elif e.type == "DERIVE":
            child = e.body["child"]
            parents = e.body.get("parents", [])
            if len(parents) != 1:
                verdicts.append(ItemVerdict(e.seq, e.type, child, "INVALID_DECLARATION",
                                            ["the slice supports exactly one parent per derivation"]))
                continue
            parent = parents[0]
            if parent not in known:
                verdicts.append(ItemVerdict(e.seq, e.type, child, "MISSING_PARENT",
                                            [f"parent {parent[:12]} is not an earlier item in this log"]))
                continue
            child_img, err = _load(evidence, child)
            if err:
                verdicts.append(ItemVerdict(e.seq, e.type, child, err, [f"stored file problem: {err}"]))
                continue
            parent_img, err = _load(evidence, parent)
            if err:
                verdicts.append(ItemVerdict(e.seq, e.type, child, err, [f"parent file problem: {err}"]))
                continue
            res = verify_derivation(parent_img, child_img, e.body["transform"], e.body.get("params", {}), th)
            verdicts.append(ItemVerdict(e.seq, e.type, child, res.verdict, [res.reason], res.to_dict()))
            known.setdefault(child, {"phash": phash(child_img), "seq": e.seq})
    return verdicts
