"""Custody transfer between stations and key revocation.

TRANSFER / RECEIVE. When station A hands an item to station B, A logs TRANSFER (item, receiver) and B
logs RECEIVE (item, sender, hash of A's TRANSFER entry). `check_transfers` reads both logs and reports
hand-overs that do not match up. This is the chain-of-custody record across stations.

KEY_REVOKE. A station can end its own log with a KEY_REVOKE entry; anything after it is invalid. If the
key is stolen the station cannot be trusted to do that, so a registry key (distributed out of band, see
docs/PLAN.md) can sign a revocation "entries of key K from position N on are not valid".

Limits: a revocation only protects entries that others can pin down as older than N; a thief who holds
the key can rewrite the whole log unless a head was witnessed (see sync.py). Key rotation (a successor
key) is not built. Credit: certificate revocation (RFC 5280) and chain-of-custody practice.
"""

from typing import Any, Dict, List, Optional

from .canonical import canonical_bytes
from .crypto import KeyPair, key_id_from_public_hex, verify_signature
from .log import Entry, Finding


def transfer_body(item: str, to_key_id: str, reason: str = "") -> Dict[str, Any]:
    return {"item": item, "to": to_key_id, "reason": reason}


def receive_body(item: str, size: int, from_key_id: str, transfer_hash: str) -> Dict[str, Any]:
    return {"item": item, "size": size, "from": from_key_id, "transfer_hash": transfer_hash}


def check_transfers(sender: List[Entry], receiver: List[Entry], sender_id: str, receiver_id: str) -> List[Finding]:
    """Match the sender's TRANSFER entries to the receiver's RECEIVE entries.

    `seq` in a finding refers to the log named in its message (sender or receiver).
    """
    findings: List[Finding] = []
    held, handed, transfers = set(), set(), {}
    for e in sender:
        if e.type in ("COLLECT", "RECEIVE"):
            held.add(e.body.get("item"))
        elif e.type == "DERIVE":
            if any(p in handed for p in e.body.get("parents", [])):
                findings.append(Finding("USE_AFTER_TRANSFER", "sender derived from an item after handing it over", e.seq))
            held.add(e.body.get("child"))
        elif e.type == "TRANSFER" and e.body.get("to") == receiver_id:
            item = e.body.get("item")
            if item not in held:
                findings.append(Finding("TRANSFER_UNKNOWN_ITEM", "sender transfers an item it does not hold at that point", e.seq))
            transfers[e.entry_hash()] = e
            held.discard(item)
            handed.add(item)
    acknowledged = set()
    for e in receiver:
        if e.type == "RECEIVE" and e.body.get("from") == sender_id:
            t = transfers.get(e.body.get("transfer_hash"))
            if t is None:
                findings.append(Finding("RECEIVE_WITHOUT_TRANSFER", "receiver cites a transfer that is not in the sender's log", e.seq))
            elif t.body.get("item") != e.body.get("item"):
                findings.append(Finding("TRANSFER_ITEM_MISMATCH", "received item differs from the item the sender transferred", e.seq))
            else:
                acknowledged.add(e.body["transfer_hash"])
    for h, t in transfers.items():
        if h not in acknowledged:
            findings.append(Finding("TRANSFER_NOT_ACKNOWLEDGED", "sender logged a transfer the receiver never acknowledged (or the wrong item arrived)", t.seq))
    return findings


def make_revocation(registry: KeyPair, key_id: str, first_invalid_seq: int, time: int, reason: str = "") -> Dict[str, Any]:
    r = {"registry": registry.key_id, "revoked": key_id, "first_invalid_seq": int(first_invalid_seq), "time": int(time), "reason": reason}
    r["sig"] = registry.sign(canonical_bytes(r))
    return r


def revocation_is_valid(rev: Dict[str, Any], registry_public_hex: str) -> bool:
    try:
        unsigned = {k: v for k, v in rev.items() if k != "sig"}
        return (
            rev.get("registry") == key_id_from_public_hex(registry_public_hex)
            and isinstance(rev.get("first_invalid_seq"), int) and rev["first_invalid_seq"] >= 0
            and verify_signature(registry_public_hex, canonical_bytes(unsigned), rev.get("sig", ""))
        )
    except Exception:  # noqa: BLE001 - a malformed revocation is simply not valid
        return False


def check_revocation(
    entries: List[Entry], public_hex: str, revocation: Optional[Dict[str, Any]] = None, registry_public_hex: Optional[str] = None
) -> List[Finding]:
    """Entries after the station's own KEY_REVOKE, or from a registry revocation's position on, are invalid."""
    findings: List[Finding] = []
    cut: Optional[int] = None
    for e in entries:
        if e.type == "KEY_REVOKE":
            cut = e.seq + 1
            break
    if revocation is not None:
        if registry_public_hex is None or not revocation_is_valid(revocation, registry_public_hex):
            findings.append(Finding("REVOCATION_IGNORED", "revocation is malformed or not signed by the accepted registry key"))
        elif revocation.get("revoked") != key_id_from_public_hex(public_hex):
            findings.append(Finding("REVOCATION_IGNORED", "revocation names a different key"))
        else:
            n = revocation["first_invalid_seq"]
            cut = n if cut is None else min(cut, n)
    if cut is not None:
        for e in entries[cut:]:
            findings.append(Finding("ENTRY_AFTER_REVOCATION", "entry was signed with a revoked key", e.seq))
    return findings
