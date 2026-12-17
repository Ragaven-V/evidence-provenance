"""The calibration probe as a challenge issued by the log.

A probe is a pseudo-random image that the station passes through the SAME tool and settings as the
evidence. From (probe, response) a verifier learns how that tool really behaves and judges the
derivative against it (experiments, steps 13 to 15). This module makes the probe something the
station cannot pick:

    seed = SHA-256(rule, challenge, parent hash, transform, parameters)

  head mode     challenge = size and Merkle root of the station's own log directly before the DERIVE entry.
  receipt mode  challenge = a witness receipt for that head. The witness signature enters the seed, so the
                station cannot know the probe before it asks, and an honest witness answers once per log
                position: a second, different head at the same position is equivocation (see sync.py).

The DERIVE entry carries the challenge and the hash of the response, so both are signed and chained.

Limits, stated plainly:
  * Head mode does not prevent choosing the seed: an unwitnessed log tail can be rewritten for free.
  * Receipt mode makes every extra try cost one witnessed log position. That is visible, not impossible.
  * Binding the seed does not stop an insider who runs the honest tool on the probe and a different path
    on the evidence (the content test does that), nor one who colludes with the witness.

Credit: challenge-response and nonce freshness are standard; so are randomness beacons and commit-then-
challenge protocols. The log construction is sync.py / timewin.py. No claim of novelty is made here.
"""

from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np

from . import merkle
from .canonical import canonical_bytes
from .crypto import KeyPair, sha256_bytes, sha256_file
from .log import Entry, Finding
from .sync import WitnessStore, head_is_valid
from .timewin import receipt_is_valid

RULE = "evprov-probe-challenge-v1"
PURPOSE = "probe-challenge"
PROBE_AMPS = (60, 50, 40, 40, 60)          # amplitudes at block sizes 1, 2, 4, 8, 16 (frozen in step 13)


# ---- the probe image ----------------------------------------------------------------------------
def make_probe(seed: int, height: int = 480, width: int = 640) -> np.ndarray:
    """Multi-scale pseudo-random RGB pattern, kept away from 0 and 255. Same pattern as the experiments."""
    rng = np.random.default_rng([int(seed), 13])
    acc = np.zeros((height, width, 3), np.float32)
    for s, amp in zip((1, 2, 4, 8, 16), PROBE_AMPS):
        g = rng.uniform(-1, 1, (height // s + 1, width // s + 1, 3)).astype(np.float32)
        acc += amp * np.kron(g, np.ones((s, s, 1), np.float32))[:height, :width]
    return np.clip(128 + acc, 16, 240).round().astype(np.uint8)


# ---- challenges ---------------------------------------------------------------------------------
def _root_of(entries: List[Entry], size: int) -> str:
    return merkle.root([merkle.leaf_hash(e.leaf_bytes()) for e in entries[:size]]).hex()


def head_challenge(entries: List[Entry]) -> Dict[str, Any]:
    """Self-issued challenge: the log state the next entry will be appended to."""
    return {"source": "head", "size": len(entries), "root": _root_of(entries, len(entries))}


def make_challenge(witness: KeyPair, head: Dict[str, Any], seen_time: int) -> Dict[str, Any]:
    """A witness receipt marked as a probe challenge. Its signature is what the station cannot predict."""
    r = {"witness": witness.key_id, "head": dict(head), "seen_time": int(seen_time), "purpose": PURPOSE}
    r["sig"] = witness.sign(canonical_bytes(r))
    return r


def receipt_challenge(receipt: Dict[str, Any]) -> Dict[str, Any]:
    return {"source": "receipt", "receipt": dict(receipt)}


def _material(challenge: Dict[str, Any]) -> Dict[str, Any]:
    if challenge.get("source") == "head":
        return {"source": "head", "size": int(challenge["size"]), "root": str(challenge["root"])}
    if challenge.get("source") == "receipt":
        r = challenge["receipt"]
        return {"source": "receipt", "size": int(r["head"]["size"]), "root": str(r["head"]["root"]),
                "witness": str(r["witness"]), "sig": str(r["sig"])}
    raise ValueError("unknown challenge source")


def challenge_position(challenge: Dict[str, Any]) -> Tuple[int, str]:
    m = _material(challenge)
    return m["size"], m["root"]


def challenge_seed(challenge: Dict[str, Any], parent_hash: str, transform: str, params: Dict[str, Any]) -> int:
    """The probe seed. Everything that goes in is signed in the DERIVE entry or recomputable from the log."""
    msg = {"rule": RULE, "material": _material(challenge), "parent": parent_hash, "transform": transform, "params": params}
    return int.from_bytes(sha256_bytes(canonical_bytes(msg))[:8], "big")


def probe_body(challenge: Dict[str, Any], response_hash: str, height: int, width: int) -> Dict[str, Any]:
    """The `probe` field of a DERIVE entry."""
    return {"rule": RULE, "challenge": challenge, "response": response_hash, "height": int(height), "width": int(width)}


# ---- witness side -------------------------------------------------------------------------------
class ChallengeWitness:
    """A witness that hands out probe challenges: one per (station, log position).

    Asking twice for the same head returns the same receipt, hence the same seed. A different head
    at a position already seen is equivocation: no challenge is issued and the finding is returned.
    Every challenge issued is kept, so tries that were never used stay on record.
    """

    def __init__(self, keypair: KeyPair, path):
        self.keypair = keypair
        self.store = WitnessStore(path)
        self._dir = Path(path)

    def _file(self, author: str) -> Path:
        return self._dir / f"{author}.challenges.jsonl"

    def issued(self, author: str) -> List[Dict[str, Any]]:
        import json

        f = self._file(author)
        return [json.loads(x) for x in f.read_text().splitlines() if x.strip()] if f.exists() else []

    def issue(self, head: Dict[str, Any], author_public_hex: str, seen_time: int) -> Tuple[Optional[Dict[str, Any]], List[Finding]]:
        import json

        findings = self.store.witness(head, author_public_hex)
        if findings:
            return None, findings
        for old in self.issued(head["author"]):
            if old["head"]["size"] == head["size"] and old["head"]["root"] == head["root"]:
                return old, []
        r = make_challenge(self.keypair, head, seen_time)
        with open(self._file(head["author"]), "a") as f:
            f.write(json.dumps(r, sort_keys=True) + "\n")
        return r, []


# ---- verifier side ------------------------------------------------------------------------------
ContentCheck = Callable[[np.ndarray, Path], Tuple[bool, float]]


def check_probe_bindings(
    entries: List[Entry],
    author_public_hex: str,
    evidence_dir,
    witness_keys: Optional[Dict[str, str]] = None,
    receipts: Optional[List[Dict[str, Any]]] = None,
    content_check: Optional[ContentCheck] = None,
) -> Tuple[List[Dict[str, Any]], List[Finding]]:
    """Check every DERIVE entry that carries a probe.

    Returns one record per such entry (seed, source, response window, share of the response explained)
    and the findings. `witness_keys` maps key id -> public key of witnesses the auditor accepts.
    `receipts` are later witness receipts; the first one covering the entry closes its response window.
    `content_check(probe, response_path)` decides whether the response really answers the challenge; it
    needs the tool-model code (experiments/step16_binding.py) and is skipped when not given.
    """
    witness_keys = witness_keys or {}
    evidence_dir = Path(evidence_dir)
    good_receipts = [
        r for r in (receipts or [])
        if r.get("witness") in witness_keys and receipt_is_valid(r, witness_keys[r["witness"]], author_public_hex)
        and r["head"]["size"] <= len(entries) and _root_of(entries, r["head"]["size"]) == r["head"]["root"]
    ]
    records: List[Dict[str, Any]] = []
    findings: List[Finding] = []

    def bad(code: str, msg: str, seq: int) -> None:
        findings.append(Finding(code, msg, seq))

    for e in entries:
        pb = e.body.get("probe") if e.type == "DERIVE" else None
        if pb is None:
            continue
        rec: Dict[str, Any] = {"seq": e.seq, "source": None, "seed": None, "bound": False, "not_before": None, "not_after": None, "share": None}
        records.append(rec)
        try:
            if pb.get("rule") != RULE:
                bad("PROBE_UNKNOWN_RULE", f"probe rule {pb.get('rule')!r} is not known to this verifier", e.seq)
                continue
            ch = pb["challenge"]
            size, root = challenge_position(ch)
            rec["source"] = ch["source"]
            if size != e.seq:
                bad("PROBE_CHALLENGE_NOT_ADJACENT", f"the challenge is for log position {size}, the entry is at {e.seq}", e.seq)
                continue
            if _root_of(entries, size) != root:
                bad("PROBE_CHALLENGE_NOT_THIS_LOG", "the challenge does not match this log directly before the entry", e.seq)
                continue
            if ch["source"] == "receipt":
                r = ch["receipt"]
                pub = witness_keys.get(r.get("witness", ""))
                if pub is None or r.get("purpose") != PURPOSE or not receipt_is_valid(r, pub, author_public_hex):
                    bad("PROBE_CHALLENGE_BAD_RECEIPT", "the challenge receipt is from an unknown witness or does not verify", e.seq)
                    continue
                rec["not_before"] = r["seen_time"]
            else:
                bad("PROBE_CHALLENGE_SELF_ISSUED", "the station issued its own challenge: the seed is bound to the log but could have been chosen", e.seq)
            later = [r["seen_time"] for r in good_receipts if r["head"]["size"] > e.seq]
            rec["not_after"] = min(later) if later else None
            if rec["not_before"] is not None and rec["not_after"] is not None and rec["not_after"] < rec["not_before"]:
                bad("PROBE_WINDOW_INCONSISTENT", "the entry was witnessed before its challenge was issued: a witness clock is wrong or dishonest", e.seq)
            parent = e.body["parents"][0]
            rec["seed"] = challenge_seed(ch, parent, e.body["transform"], e.body.get("params", {}))
            rec["bound"] = True
            response = evidence_dir / str(pb["response"])
            if not response.exists() or sha256_file(response) != pb["response"]:
                bad("PROBE_RESPONSE_MISSING", "the probe response named in the entry is not in the bundle or has been altered", e.seq)
                continue
            if content_check is not None:
                ok, share = content_check(make_probe(rec["seed"], pb["height"], pb["width"]), response)
                rec["share"] = share
                if not ok:
                    bad("PROBE_RESPONSE_NOT_THIS_CHALLENGE", f"the response does not answer this challenge (only {share:.0%} of it is explained)", e.seq)
        except (KeyError, TypeError, ValueError) as exc:
            bad("PROBE_MALFORMED", f"the probe field is malformed: {exc}", e.seq)
    return records, findings


def unused_challenges(entries: List[Entry], issued: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Challenges a witness issued for this log that no DERIVE entry used: the trace that seed choosing leaves."""
    used = set()
    for e in entries:
        pb = e.body.get("probe") if e.type == "DERIVE" else None
        if pb and pb.get("challenge", {}).get("source") == "receipt":
            used.add(pb["challenge"]["receipt"].get("sig"))
    return [r for r in issued if r.get("sig") not in used]
