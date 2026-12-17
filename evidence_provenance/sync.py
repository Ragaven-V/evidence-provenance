"""Station sync: witnessed heads and fork proofs.

Idea (credited: Certificate Transparency gossip, RFC 6962 / RFC 9162; fork
consistency, Mazieres and Shasha 2002; timeline entanglement, Maniatis and
Baker 2002). A station (the witness) keeps the signed tree heads it has seen
from another station (the author). Later it checks any newer head or log of
that author against what it witnessed:

  same size, different root            -> EQUIVOCATION (two signed heads prove it)
  larger size, old tree is not a prefix -> REWRITE (old head + new head + entries prove it)

A fork proof is self-contained: anyone holding the author's public key can
check it without trusting the witness. The author cannot rewrite its log
after another station has witnessed a head, unless that witness colludes.

Limits: a head nobody witnessed can still be rewritten; time windows are a
later step; the witness must obtain the author's public key honestly.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import merkle
from .canonical import canonical_bytes
from .crypto import key_id_from_public_hex, verify_signature
from .log import Entry, Finding


def head_is_valid(head: Dict[str, Any], public_hex: str) -> bool:
    """A head is valid if it is well formed, names this key and its signature verifies."""
    try:
        unsigned = {k: v for k, v in head.items() if k != "sig"}
        return (
            isinstance(head.get("size"), int)
            and head["size"] >= 0
            and isinstance(head.get("root"), str)
            and head.get("author") == key_id_from_public_hex(public_hex)
            and verify_signature(public_hex, canonical_bytes(unsigned), head.get("sig", ""))
        )
    except Exception:  # noqa: BLE001 - a malformed head is simply not valid
        return False


def _root_of(entries: List[Entry], size: int) -> str:
    return merkle.root([merkle.leaf_hash(e.leaf_bytes()) for e in entries[:size]]).hex()


@dataclass
class ForkProof:
    """Evidence that one station signed two histories that cannot both be true."""

    kind: str  # "EQUIVOCATION" or "REWRITE"
    head_a: Dict[str, Any]  # the earlier (witnessed) head
    head_b: Dict[str, Any]  # the conflicting head
    entries: Optional[List[Dict[str, Any]]] = None  # REWRITE only: the log behind head_b

    def to_dict(self) -> Dict[str, Any]:
        return {"kind": self.kind, "head_a": self.head_a, "head_b": self.head_b, "entries": self.entries}

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "ForkProof":
        return cls(d["kind"], d["head_a"], d["head_b"], d.get("entries"))


def verify_fork_proof(proof: ForkProof, public_hex: str) -> bool:
    """True only if the proof really shows misbehaviour by the holder of this key."""
    a, b = proof.head_a, proof.head_b
    if not (head_is_valid(a, public_hex) and head_is_valid(b, public_hex)):
        return False
    if proof.kind == "EQUIVOCATION":
        return a["size"] == b["size"] and a["root"] != b["root"]
    if proof.kind == "REWRITE":
        if proof.entries is None or not 0 < a["size"] <= b["size"] or len(proof.entries) != b["size"]:
            return False
        entries = [Entry.from_dict(e) for e in proof.entries]
        # head_b really covers these entries, yet their first a.size entries are not what head_a signed
        return _root_of(entries, b["size"]) == b["root"] and _root_of(entries, a["size"]) != a["root"]
    return False


def check_consistency(
    witnessed: Dict[str, Any], new_head: Dict[str, Any], proof: List[bytes], public_hex: str
) -> List[Finding]:
    """Light check with a Merkle consistency proof, when the full log is not at hand."""
    if not head_is_valid(witnessed, public_hex) or not head_is_valid(new_head, public_hex):
        return [Finding("BAD_HEAD_SIGNATURE", "a head is malformed or its signature does not verify")]
    m, n = witnessed["size"], new_head["size"]
    if n < m:
        return [Finding("HEAD_ROLLBACK", f"new head covers {n} entries, fewer than the witnessed {m}")]
    if m == n:
        return [] if witnessed["root"] == new_head["root"] else [
            Finding("FORK_EQUIVOCATION", "two signed heads of the same size have different roots")]
    if m == 0:
        return []  # an empty log is a prefix of every log
    ok = merkle.verify_consistency(m, n, bytes.fromhex(witnessed["root"]), bytes.fromhex(new_head["root"]), proof)
    return [] if ok else [Finding("CONSISTENCY_PROOF_FAILED", "the witnessed log is not shown to be a prefix of the new log")]


def audit_against_witnessed(
    witnessed: Dict[str, Any], new_head: Dict[str, Any], entries: List[Entry], public_hex: str
) -> "tuple[List[Finding], Optional[ForkProof]]":
    """Compare an author's current head and log with a head witnessed earlier.

    Returns the findings and, when the author is caught, a self-contained fork proof.
    """
    if not head_is_valid(witnessed, public_hex):
        return [Finding("BAD_WITNESSED_HEAD", "the stored witnessed head is not valid for this key")], None
    if not head_is_valid(new_head, public_hex):
        return [Finding("BAD_HEAD_SIGNATURE", "the new head is malformed or its signature does not verify")], None
    m, n = witnessed["size"], new_head["size"]
    if n < m:
        # Not provable from two heads alone: a station may honestly present an old head.
        return [Finding("HEAD_ROLLBACK", f"new head covers {n} entries, fewer than the witnessed {m}")], None
    if m == n:
        if witnessed["root"] == new_head["root"]:
            return [], None
        proof = ForkProof("EQUIVOCATION", witnessed, new_head)
        return [Finding("FORK_EQUIVOCATION", "two signed heads of the same size have different roots")], proof
    if len(entries) != n or _root_of(entries, n) != new_head["root"]:
        return [Finding("HEAD_ROOT_MISMATCH", "the supplied entries do not match the new head")], None
    if m == 0 or _root_of(entries, m) == witnessed["root"]:
        return [], None
    proof = ForkProof("REWRITE", witnessed, new_head, [e.to_dict() for e in entries])
    return [Finding("FORK_REWRITE", f"the first {m} entries differ from the log witnessed earlier")], proof


class WitnessStore:
    """Heads of other stations that this station has seen, one JSONL file per author."""

    def __init__(self, path):
        self.path = Path(path)
        self.path.mkdir(parents=True, exist_ok=True)

    def _file(self, author: str) -> Path:
        return self.path / f"{author}.jsonl"

    def heads(self, author: str) -> List[Dict[str, Any]]:
        f = self._file(author)
        return [json.loads(x) for x in f.read_text().splitlines() if x.strip()] if f.exists() else []

    def latest(self, author: str) -> Optional[Dict[str, Any]]:
        hs = self.heads(author)
        return max(hs, key=lambda h: h["size"]) if hs else None

    def witness(self, head: Dict[str, Any], public_hex: str) -> List[Finding]:
        """Record a head after checking it against every head already witnessed.

        Only equal-size conflicts can be decided from heads alone; use
        `audit_against_witnessed` with the log for the rest.
        """
        if not head_is_valid(head, public_hex):
            return [Finding("BAD_HEAD_SIGNATURE", "head is malformed or its signature does not verify")]
        findings = []
        for old in self.heads(head["author"]):
            if old["size"] == head["size"] and old["root"] != head["root"]:
                findings.append(Finding("FORK_EQUIVOCATION", "two signed heads of the same size have different roots"))
        if head not in self.heads(head["author"]):
            with open(self._file(head["author"]), "a") as f:
                f.write(json.dumps(head, sort_keys=True) + "\n")
        return findings


def load_bundle(bundle) -> "tuple[str, Dict[str, Any], List[Entry]]":
    """Read the author's public key, signed head and entries from an exported bundle."""
    b = Path(bundle)
    public_hex = json.loads((b / "station.json").read_text())["public_key"]
    head = json.loads((b / "head.json").read_text())
    entries = [Entry.from_dict(json.loads(x)) for x in (b / "log.jsonl").read_text().splitlines() if x.strip()]
    return public_hex, head, entries


def audit_bundle(store: WitnessStore, bundle) -> "tuple[List[Finding], Optional[ForkProof]]":
    """Check a bundle against every head this witness holds for its author."""
    public_hex, head, entries = load_bundle(bundle)
    olds = store.heads(key_id_from_public_hex(public_hex))
    if not olds:
        return [Finding("NOT_WITNESSED", "no earlier head of this station was witnessed; nothing to compare")], None
    findings: List[Finding] = []
    for old in sorted(olds, key=lambda h: h["size"]):
        f, proof = audit_against_witnessed(old, head, entries, public_hex)
        if proof is not None:
            return f, proof
        findings += [x for x in f if x.code not in {y.code for y in findings}]
    return findings, None
