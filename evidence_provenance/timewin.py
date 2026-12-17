"""Time windows: bound when a log entry was made, without trusting the station's own clock.

`claimed_time` in an entry is only a claim. Two things from OTHER stations bound it:

  not before: an ANCHOR entry embeds a peer's signed head. That head did not exist before the
              peer signed it, so every entry from the anchor onwards was made after the peer's head time.
  not after:  a witness signs a receipt "I saw this head at time t". Every entry the head covers
              existed by t.

A claimed time outside its window is flagged. Credit: timeline entanglement (Maniatis and Baker 2002),
linked timestamping (Haber and Stornetta 1991), RFC 3161 time-stamp tokens.

Trust: the bounds are only as good as the peer's and the witness's clocks and honesty. A single
insider cannot forge them alone; an insider colluding with the peer or the witness can. Entries
before the first anchor have no lower bound; entries after the last witnessed head have no upper bound.
"""

from typing import Any, Dict, List, Optional, Tuple

from . import merkle
from .canonical import canonical_bytes
from .crypto import KeyPair, key_id_from_public_hex, verify_signature
from .log import Entry, Finding
from .sync import head_is_valid


def anchor_body(peer_head: Dict[str, Any]) -> Dict[str, Any]:
    """Body of an ANCHOR entry: the peer's signed head, embedded whole."""
    return {"peer": peer_head["author"], "peer_head": dict(peer_head)}


def make_receipt(witness: KeyPair, head: Dict[str, Any], seen_time: int) -> Dict[str, Any]:
    """The witness states, under its own signature, that it saw this head at `seen_time`."""
    r = {"witness": witness.key_id, "head": dict(head), "seen_time": int(seen_time)}
    r["sig"] = witness.sign(canonical_bytes(r))
    return r


def receipt_is_valid(receipt: Dict[str, Any], witness_public_hex: str, author_public_hex: str) -> bool:
    try:
        unsigned = {k: v for k, v in receipt.items() if k != "sig"}
        return (
            receipt.get("witness") == key_id_from_public_hex(witness_public_hex)
            and isinstance(receipt.get("seen_time"), int)
            and head_is_valid(receipt["head"], author_public_hex)
            and verify_signature(witness_public_hex, canonical_bytes(unsigned), receipt.get("sig", ""))
        )
    except Exception:  # noqa: BLE001 - a malformed receipt is simply not valid
        return False


def _root_of(entries: List[Entry], size: int) -> str:
    return merkle.root([merkle.leaf_hash(e.leaf_bytes()) for e in entries[:size]]).hex()


def time_windows(
    entries: List[Entry],
    author_public_hex: str,
    receipts: List[Dict[str, Any]],
    witness_keys: Dict[str, str],
    peer_keys: Dict[str, str],
) -> Tuple[List[Tuple[Optional[int], Optional[int]]], List[Finding]]:
    """Return (not_before, not_after) for every entry, and findings.

    `witness_keys` and `peer_keys` map key id -> public key hex of stations the auditor accepts.
    Receipts and anchors from unknown keys, or that do not verify, are ignored and reported.
    """
    n = len(entries)
    findings: List[Finding] = []
    lower: List[Optional[int]] = [None] * n
    upper: List[Optional[int]] = [None] * n

    current: Optional[int] = None
    for i, e in enumerate(entries):
        if e.type == "ANCHOR":
            head = e.body.get("peer_head", {})
            pub = peer_keys.get(e.body.get("peer", ""))
            if pub is None:
                findings.append(Finding("ANCHOR_UNKNOWN_PEER", "anchor names a peer whose key the auditor does not hold", i))
            elif not head_is_valid(head, pub):
                findings.append(Finding("ANCHOR_BAD_HEAD", "the embedded peer head does not verify", i))
            else:
                t = head["claimed_time"]
                current = t if current is None else max(current, t)
        lower[i] = current

    for r in receipts:
        pub = witness_keys.get(r.get("witness", ""))
        if pub is None or not receipt_is_valid(r, pub, author_public_hex):
            findings.append(Finding("RECEIPT_IGNORED", "a receipt is from an unknown witness or does not verify"))
            continue
        size = r["head"]["size"]
        if size > n or _root_of(entries, size) != r["head"]["root"]:
            findings.append(Finding("RECEIPT_NOT_THIS_LOG", "a valid receipt covers a different history (see fork proofs)"))
            continue
        for i in range(size):
            upper[i] = r["seen_time"] if upper[i] is None else min(upper[i], r["seen_time"])

    for i, e in enumerate(entries):
        lo, hi = lower[i], upper[i]
        if lo is not None and hi is not None and lo > hi:
            findings.append(Finding("WINDOW_INCONSISTENT", f"lower bound {lo} is after upper bound {hi}: a peer or witness clock is wrong or dishonest", i))
        if lo is not None and e.claimed_time < lo:
            findings.append(Finding("CLAIMED_TIME_TOO_EARLY", f"claims {e.claimed_time} but was made after a peer head dated {lo} (backdating)", i))
        if hi is not None and e.claimed_time > hi:
            findings.append(Finding("CLAIMED_TIME_TOO_LATE", f"claims {e.claimed_time} but a witness saw it by {hi}", i))
        if i and e.claimed_time < entries[i - 1].claimed_time:
            findings.append(Finding("CLAIMED_TIME_NOT_MONOTONIC", "claims an earlier time than the entry before it", i))
    return list(zip(lower, upper)), findings
