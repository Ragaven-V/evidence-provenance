"""Signed, hash-chained, Merkle-rooted per-station log.

Each entry is signed by the station key and carries the hash of the previous
entry (hash chain). The Merkle tree is built over the full signed entries, and
the station signs a tree head (size, root) that auditors can compare later.
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from . import merkle
from .canonical import canonical_bytes
from .crypto import KeyPair, key_id_from_public_hex, sha256_hex, verify_signature

GENESIS_PREV = "0" * 64
ENTRY_TYPES = ("COLLECT", "DERIVE", "ANCHOR", "TRANSFER", "RECEIVE", "KEY_REVOKE", "CASE")  # ANCHOR: timewin.py; TRANSFER, RECEIVE, KEY_REVOKE: custody.py; CASE: cases.py


@dataclass
class Entry:
    author: str
    seq: int
    type: str
    body: Dict[str, Any]
    prev_hash: str
    claimed_time: int  # untrusted: a claim by the station, not a proof of time
    sig: str = ""

    def unsigned(self) -> Dict[str, Any]:
        return {
            "author": self.author,
            "seq": self.seq,
            "type": self.type,
            "body": self.body,
            "prev_hash": self.prev_hash,
            "claimed_time": self.claimed_time,
        }

    def signing_bytes(self) -> bytes:
        return canonical_bytes(self.unsigned())

    def entry_hash(self) -> str:
        return sha256_hex(self.signing_bytes())

    def to_dict(self) -> Dict[str, Any]:
        d = self.unsigned()
        d["sig"] = self.sig
        return d

    def leaf_bytes(self) -> bytes:
        return canonical_bytes(self.to_dict())

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "Entry":
        return cls(
            author=d["author"],
            seq=d["seq"],
            type=d["type"],
            body=d["body"],
            prev_hash=d["prev_hash"],
            claimed_time=d["claimed_time"],
            sig=d.get("sig", ""),
        )


@dataclass
class Finding:
    """An integrity problem found in a log (not a content or lineage flag)."""

    code: str
    message: str
    seq: Optional[int] = None

    def to_dict(self) -> Dict[str, Any]:
        return {"code": self.code, "message": self.message, "seq": self.seq}


class Log:
    def __init__(self, entries: Optional[List[Entry]] = None):
        self.entries: List[Entry] = list(entries or [])

    def append(self, keypair: KeyPair, type_: str, body: Dict[str, Any], claimed_time: int) -> Entry:
        if type_ not in ENTRY_TYPES:
            raise ValueError(f"unknown entry type {type_!r}")
        prev = self.entries[-1].entry_hash() if self.entries else GENESIS_PREV
        entry = Entry(
            author=keypair.key_id,
            seq=len(self.entries),
            type=type_,
            body=body,
            prev_hash=prev,
            claimed_time=claimed_time,
        )
        entry.sig = keypair.sign(entry.signing_bytes())
        self.entries.append(entry)
        return entry

    def leaf_hashes(self) -> List[bytes]:
        return [merkle.leaf_hash(e.leaf_bytes()) for e in self.entries]

    def root_hex(self) -> str:
        return merkle.root(self.leaf_hashes()).hex()

    def signed_head(self, keypair: KeyPair, claimed_time: int) -> Dict[str, Any]:
        head = {
            "author": keypair.key_id,
            "size": len(self.entries),
            "root": self.root_hex(),
            "claimed_time": claimed_time,
        }
        head["sig"] = keypair.sign(canonical_bytes(head))
        return head

    def inclusion_proof(self, index: int) -> List[bytes]:
        return merkle.inclusion_proof(index, self.leaf_hashes())

    def consistency_proof(self, old_size: int) -> List[bytes]:
        return merkle.consistency_proof(old_size, self.leaf_hashes())


def verify_entries(entries: List[Entry], public_hex: str) -> List[Finding]:
    """Check sequence numbers, the hash chain, authorship and signatures."""
    findings: List[Finding] = []
    author = key_id_from_public_hex(public_hex)
    prev = GENESIS_PREV
    for i, e in enumerate(entries):
        if e.author != author:
            findings.append(Finding("UNKNOWN_AUTHOR", "entry not authored by this station key", i))
        if e.seq != i:
            findings.append(Finding("BAD_SEQ", f"expected sequence {i}, found {e.seq}", i))
        if e.prev_hash != prev:
            findings.append(
                Finding("BAD_PREV_HASH", "hash chain broken: an earlier entry was changed, removed or reordered", i)
            )
        if not verify_signature(public_hex, e.signing_bytes(), e.sig):
            findings.append(Finding("BAD_SIGNATURE", "signature does not verify", i))
        prev = e.entry_hash()
    return findings


def verify_head(entries: List[Entry], head: Optional[Dict[str, Any]], public_hex: str) -> List[Finding]:
    """Check a signed tree head against the entries it claims to cover."""
    if head is None:
        return [Finding("NO_HEAD", "no signed tree head supplied")]
    findings: List[Finding] = []
    unsigned = {k: v for k, v in head.items() if k != "sig"}
    if not verify_signature(public_hex, canonical_bytes(unsigned), head.get("sig", "")):
        findings.append(Finding("BAD_HEAD_SIGNATURE", "tree head signature does not verify"))
    size = head.get("size")
    if size != len(entries):
        findings.append(
            Finding("HEAD_SIZE_MISMATCH", f"head covers {size} entries but the log has {len(entries)}")
        )
    covered = entries[: size if isinstance(size, int) and 0 <= size <= len(entries) else len(entries)]
    root_hex = merkle.root([merkle.leaf_hash(e.leaf_bytes()) for e in covered]).hex()
    if root_hex != head.get("root"):
        findings.append(
            Finding("HEAD_ROOT_MISMATCH", "Merkle root of the entries differs from the signed head")
        )
    return findings
