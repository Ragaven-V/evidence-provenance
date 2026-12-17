"""Cases: named collections of items in a station's log.

A CASE entry opens a case, adds items to it, or closes it. Because the entries are in the signed log,
the membership of a case and the order in which it grew are as tamper-evident as the items themselves.
A case has a manifest hash (over its id and sorted members) so that it can be cited as one unit.

Limits: a case lives in one station's log; members must be items already recorded in that log;
nothing is ever removed from a case (the log is append-only), it can only be closed.
"""

from typing import Any, Dict, Iterable, List, Tuple

from .canonical import canonical_bytes
from .crypto import sha256_hex
from .log import Entry, Finding

OPS = ("open", "add", "close")


def case_body(case_id: str, op: str, title: str = "", members: Iterable[str] = (), note: str = "") -> Dict[str, Any]:
    if op not in OPS:
        raise ValueError(f"unknown case operation {op!r}")
    return {"case": str(case_id), "op": op, "title": title, "members": list(members), "note": note}


def manifest(case_id: str, members: Iterable[str]) -> str:
    return sha256_hex(canonical_bytes({"case": case_id, "members": sorted(set(members))}))


def check_cases(entries: List[Entry]) -> Tuple[Dict[str, Dict[str, Any]], List[Finding]]:
    """Rebuild every case from the log and report what does not hold together.

    CASE_NOT_OPEN       an item is added to, or a close is recorded for, a case that is not open
    CASE_ALREADY_OPEN   a case id is opened twice
    CASE_UNKNOWN_ITEM   a member is not an item recorded earlier in this log
    CASE_MALFORMED      the entry cannot be read
    Each member is listed with its role (original, derived, received), its parent, and whether that parent
    is in the same case. `parents_outside` lists derivatives whose original is not in the case.
    """
    items: Dict[str, Dict[str, Any]] = {}          # item hash -> {"role", "parent", "seq"}
    cases: Dict[str, Dict[str, Any]] = {}
    findings: List[Finding] = []
    for e in entries:
        if e.type == "COLLECT" and isinstance(e.body.get("item"), str):
            items.setdefault(e.body["item"], {"role": "original", "parent": None, "seq": e.seq})
        elif e.type == "RECEIVE" and isinstance(e.body.get("item"), str):
            items.setdefault(e.body["item"], {"role": "received", "parent": None, "seq": e.seq})
        elif e.type == "DERIVE" and isinstance(e.body.get("child"), str):
            items.setdefault(e.body["child"], {"role": "derived", "parent": (e.body.get("parents") or [None])[0], "seq": e.seq})
        elif e.type == "CASE":
            try:
                cid, op, members = str(e.body["case"]), e.body["op"], list(e.body.get("members", []))
            except (KeyError, TypeError):
                findings.append(Finding("CASE_MALFORMED", "a CASE entry cannot be read", e.seq)); continue
            c = cases.get(cid)
            if op == "open":
                if c is not None:
                    findings.append(Finding("CASE_ALREADY_OPEN", f"case {cid!r} is opened a second time", e.seq)); continue
                c = cases[cid] = {"title": e.body.get("title", ""), "opened": e.seq, "closed": None, "members": [], "notes": []}
            elif op in ("add", "close"):
                if c is None or c["closed"] is not None:
                    findings.append(Finding("CASE_NOT_OPEN", f"case {cid!r} is not open at this point of the log", e.seq)); continue
                if op == "close":
                    c["closed"] = e.seq
            else:
                findings.append(Finding("CASE_MALFORMED", f"unknown case operation {op!r}", e.seq)); continue
            if e.body.get("note"):
                c["notes"].append(e.body["note"])
            have = {m["item"] for m in c["members"]}
            for m in members:
                if m not in items:
                    findings.append(Finding("CASE_UNKNOWN_ITEM", f"case {cid!r}: {str(m)[:12]} is not an item recorded earlier in this log", e.seq))
                elif m not in have:
                    c["members"].append({"item": m, "added": e.seq, **{k: items[m][k] for k in ("role", "parent")}})
                    have.add(m)
    for cid, c in cases.items():
        have = {m["item"] for m in c["members"]}
        for m in c["members"]:
            m["parent_in_case"] = m["parent"] in have if m["parent"] else None
        c["parents_outside"] = [m["item"] for m in c["members"] if m["parent_in_case"] is False]
        c["manifest"] = manifest(cid, have)
    return cases, findings
