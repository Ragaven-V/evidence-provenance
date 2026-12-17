"""Command line: init, collect, derive, export, verify, witness, audit-peer, check-proof, anchor, receipt, time-check, case-open, case-add, case-close, serve, fetch, push-head, audit-remote."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .station import Station
from .timewin import make_receipt, time_windows
from .sync import ForkProof, WitnessStore, audit_bundle, load_bundle, verify_fork_proof
from .verifier import render_html, render_text, verify_bundle


def _parse_params(pairs: List[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for p in pairs:
        if "=" not in p:
            raise SystemExit(f"parameter {p!r} must look like key=value")
        k, v = p.split("=", 1)
        out[k] = int(v) if v.lstrip("-").isdigit() else v
    return out


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="evidence_provenance")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="create a station with a new Ed25519 key")
    p.add_argument("path")
    p.add_argument("--name", required=True)

    p = sub.add_parser("collect", help="record the acquisition of an original item")
    p.add_argument("station")
    p.add_argument("file")
    p.add_argument("--collector", required=True)
    p.add_argument("--method", required=True)
    p.add_argument("--notes", default="")
    p.add_argument("--gps", action="store_true", help="also copy GPS coordinates from the file into the log (off by default: a signed log is hard to redact)")

    p = sub.add_parser("case-open", help="open a case: a named collection of items in this station's log")
    p.add_argument("station")
    p.add_argument("case")
    p.add_argument("--title", default="")
    p.add_argument("--note", default="")
    p.add_argument("--item", dest="items", action="append", default=[], help="SHA-256 of an item to put in the case straight away (repeat for more)")

    p = sub.add_parser("case-add", help="add recorded items to an open case")
    p.add_argument("station")
    p.add_argument("case")
    p.add_argument("--item", dest="items", action="append", required=True, help="SHA-256 of an item to add (repeat for more)")
    p.add_argument("--note", default="")

    p = sub.add_parser("case-close", help="close a case; nothing can be added afterwards")
    p.add_argument("station")
    p.add_argument("case")
    p.add_argument("--note", default="")

    p = sub.add_parser("derive", help="declare a file as derived from a recorded item")
    p.add_argument("station")
    p.add_argument("file")
    p.add_argument("--parent", required=True, help="SHA-256 of the parent item")
    p.add_argument("--transform", required=True)
    p.add_argument("--param", action="append", default=[], help="key=value, repeatable")

    p = sub.add_parser("export", help="write an auditor bundle (no private key)")
    p.add_argument("station")
    p.add_argument("dest")

    p = sub.add_parser("verify", help="verify a bundle; exit 0 clean, 1 flags, 2 integrity failure")
    p.add_argument("bundle")
    p.add_argument("--json", dest="json_out")
    p.add_argument("--html", dest="html_out")
    p.add_argument("--no-images", action="store_true", help="leave the pictures out of the HTML report")
    p.add_argument("--calibrated", action="store_true", help="use the calibrated per-block test instead of the simple rule")
    p.add_argument("--t3", type=float, help="threshold of the calibrated test (default 5.0)")

    p = sub.add_parser("witness", help="record another station's signed head from its bundle")
    p.add_argument("store", help="folder where this station keeps witnessed heads")
    p.add_argument("bundle")

    p = sub.add_parser("audit-peer", help="check a bundle against heads witnessed earlier; exit 0 consistent, 2 problem, 3 fork proven")
    p.add_argument("store")
    p.add_argument("bundle")
    p.add_argument("--proof", dest="proof_out", help="write the fork proof (JSON) here if one is found")

    p = sub.add_parser("check-proof", help="verify a fork proof with the station's public key (from a bundle)")
    p.add_argument("proof")
    p.add_argument("bundle", help="any bundle of the accused station (only its public key is used)")

    p = sub.add_parser("anchor", help="embed another station's signed head in this station's log (lower time bound)")
    p.add_argument("station")
    p.add_argument("peer_bundle")

    p = sub.add_parser("receipt", help="as a witness, sign 'I saw this head now' for another station's bundle")
    p.add_argument("witness_station")
    p.add_argument("bundle")
    p.add_argument("--out", required=True)
    p.add_argument("--time", type=int, help="seen time (default: now)")

    p = sub.add_parser("time-check", help="bound entry times with anchors and receipts; exit 0 consistent, 4 a claimed time is outside its window")
    p.add_argument("bundle")
    p.add_argument("--receipt", action="append", default=[], help="receipt JSON file, repeatable")
    p.add_argument("--trust", action="append", default=[], help="station.json of an accepted peer or witness, repeatable")

    p = sub.add_parser("serve", help="serve a station's public bundle and/or act as a witness over HTTP (no encryption, no client login: see net.py)")
    p.add_argument("--station", help="station folder whose public bundle is offered (the private key is never served)")
    p.add_argument("--witness-store", help="folder where heads posted by other stations are recorded (makes this a witness)")
    p.add_argument("--witness-station", help="station folder whose key signs time receipts for posted heads")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8750)

    p = sub.add_parser("fetch", help="copy another station's public bundle over HTTP into a new folder, then verify it with `verify`")
    p.add_argument("url")
    p.add_argument("dest")

    p = sub.add_parser("push-head", help="send this station's signed head to a remote witness; exit 0 recorded, 3 fork proven, 2 refused")
    p.add_argument("station")
    p.add_argument("url")
    p.add_argument("--receipt", dest="receipt_out", help="write the witness's signed time receipt here")

    p = sub.add_parser("audit-remote", help="check a bundle against the heads a remote witness holds; exit 0 consistent, 2 problem, 3 fork proven")
    p.add_argument("url")
    p.add_argument("bundle")
    p.add_argument("--proof", dest="proof_out")

    a = ap.parse_args(argv)

    if a.cmd == "init":
        s = Station.init(a.path, a.name)
        print(f"station {a.name} created, key id {s.keypair.key_id}")
        return 0
    if a.cmd == "collect":
        e = Station(a.station).collect(a.file, a.collector, a.method, a.notes, include_gps=a.gps)
        print(f"entry {e.seq} COLLECT item {e.body['item']}")
        return 0
    if a.cmd == "serve":
        from .net import make_server

        if not (a.station or a.witness_store):
            raise SystemExit("serve needs --station, --witness-store or both")
        key = Station(a.witness_station).keypair if a.witness_station else None
        srv = make_server(a.host, a.port, station_dir=a.station, witness_dir=a.witness_store, witness_key=key)
        print(f"serving on http://{srv.server_address[0]}:{srv.server_address[1]}  (Ctrl+C to stop)", flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    if a.cmd == "fetch":
        from .net import NetError, fetch_bundle

        try:
            d = fetch_bundle(a.url, a.dest)
        except (NetError, FileExistsError) as exc:
            print(f"fetch failed: {exc}")
            return 2
        print(f"bundle copied to {d}; now run: verify {d}")
        return 0
    if a.cmd == "push-head":
        from .net import NetError, push_head

        st = Station(a.station)
        try:
            code, ans = push_head(a.url, json.loads((st.path / "head.json").read_text()), st.keypair.public_hex)
        except NetError as exc:
            print(f"push failed: {exc}")
            return 2
        if code == 200:
            print(f"witnessed: head of size {ans['size']} recorded" + ("; signed receipt received" if "receipt" in ans else ""))
            if a.receipt_out and "receipt" in ans:
                Path(a.receipt_out).write_text(json.dumps(ans["receipt"], indent=2))
            return 0
        for f in ans.get("findings", []):
            print(f"  - {f['code']}: {f['message']}")
        print(f"refused ({code}): {ans.get('error')}")
        return 3 if code == 409 else 2
    if a.cmd == "audit-remote":
        import tempfile

        from .crypto import key_id_from_public_hex
        from .net import NetError, witnessed_heads

        public_hex, _, _ = load_bundle(a.bundle)
        try:
            heads = witnessed_heads(a.url, key_id_from_public_hex(public_hex), public_hex)
        except NetError as exc:
            print(f"audit failed: {exc}")
            return 2
        with tempfile.TemporaryDirectory() as tmp:
            store = WitnessStore(tmp)
            for h in heads:
                store.witness(h, public_hex)
            findings, proof = audit_bundle(store, a.bundle)
        if not findings:
            print(f"CONSISTENT: this log extends all {len(heads)} heads the remote witness holds")
            return 0
        for f in findings:
            print(f"  - {f.code}: {f.message}")
        if proof is None:
            return 2
        print(f"FORK PROVEN ({proof.kind}): the station signed two histories that cannot both be true")
        if a.proof_out:
            Path(a.proof_out).write_text(json.dumps(proof.to_dict(), indent=2))
            print(f"fork proof written to {a.proof_out}")
        return 3
    if a.cmd == "case-open":
        e = Station(a.station).open_case(a.case, a.title, a.items, a.note)
        print(f"entry {e.seq} CASE {a.case} opened with {len(a.items)} items")
        return 0
    if a.cmd == "case-add":
        e = Station(a.station).add_to_case(a.case, a.items, a.note)
        print(f"entry {e.seq} CASE {a.case}: {len(a.items)} items added")
        return 0
    if a.cmd == "case-close":
        e = Station(a.station).close_case(a.case, a.note)
        print(f"entry {e.seq} CASE {a.case} closed")
        return 0
    if a.cmd == "derive":
        e = Station(a.station).declare_derivative(a.parent, a.file, a.transform, _parse_params(a.param))
        print(f"entry {e.seq} DERIVE child {e.body['child']}")
        return 0
    if a.cmd == "export":
        d = Station(a.station).export_bundle(a.dest)
        print(f"bundle written to {d}")
        return 0
    if a.cmd == "verify":
        from .detect import Thresholds

        th = Thresholds(calibrated=a.calibrated) if a.t3 is None else Thresholds(calibrated=a.calibrated, t3=a.t3)
        r = verify_bundle(a.bundle, th)
        print(render_text(r))
        if a.json_out:
            Path(a.json_out).write_text(json.dumps(r.to_dict(), indent=2))
        if a.html_out:
            Path(a.html_out).write_text(render_html(r, images=not a.no_images), encoding="utf-8")
        return r.exit_code()
    if a.cmd == "witness":
        public_hex, head, _ = load_bundle(a.bundle)
        findings = WitnessStore(a.store).witness(head, public_hex)
        for f in findings:
            print(f"  - {f.code}: {f.message}")
        if not findings:
            print(f"witnessed head of {head['author']}: size {head['size']}, root {head['root'][:16]}...")
        return 3 if any(f.code.startswith("FORK") for f in findings) else (2 if findings else 0)
    if a.cmd == "audit-peer":
        findings, proof = audit_bundle(WitnessStore(a.store), a.bundle)
        if not findings:
            print("CONSISTENT: this log extends every head witnessed earlier")
            return 0
        for f in findings:
            print(f"  - {f.code}: {f.message}")
        if proof is None:
            return 2
        print(f"FORK PROVEN ({proof.kind}): the station signed two histories that cannot both be true")
        if a.proof_out:
            Path(a.proof_out).write_text(json.dumps(proof.to_dict(), indent=2))
            print(f"fork proof written to {a.proof_out}")
        return 3
    if a.cmd == "check-proof":
        public_hex, _, _ = load_bundle(a.bundle)
        ok = verify_fork_proof(ForkProof.from_dict(json.loads(Path(a.proof).read_text())), public_hex)
        print("VALID fork proof: this key signed conflicting histories" if ok else "NOT a valid fork proof for this key")
        return 0 if ok else 2
    if a.cmd == "anchor":
        _, head, _ = load_bundle(a.peer_bundle)
        e = Station(a.station).anchor(head)
        print(f"entry {e.seq} ANCHOR peer {head['author']} head size {head['size']}")
        return 0
    if a.cmd == "receipt":
        import time as _time

        _, head, _ = load_bundle(a.bundle)
        r = make_receipt(Station(a.witness_station).keypair, head, a.time if a.time is not None else int(_time.time()))
        Path(a.out).write_text(json.dumps(r, indent=2))
        print(f"receipt for head size {head['size']} written to {a.out}")
        return 0
    if a.cmd == "time-check":
        public_hex, _, entries = load_bundle(a.bundle)
        keys = {}
        for t in a.trust:
            meta = json.loads(Path(t).read_text())
            keys[meta["key_id"]] = meta["public_key"]
        receipts = [json.loads(Path(r).read_text()) for r in a.receipt]
        windows, findings = time_windows(entries, public_hex, receipts, keys, keys)
        for e, (lo, hi) in zip(entries, windows):
            print(f"  #{e.seq} {e.type:<7} claims {e.claimed_time}   not before {lo if lo is not None else '-'}   not after {hi if hi is not None else '-'}")
        for f in findings:
            print(f"  - {f.code}" + (f" at entry {f.seq}" if f.seq is not None else "") + f": {f.message}")
        bad = any(f.code.startswith("CLAIMED_TIME") or f.code == "WINDOW_INCONSISTENT" for f in findings)
        print("TIME CHECK: " + ("a claimed time is outside its window" if bad else "consistent with the anchors and receipts supplied"))
        return 4 if bad else 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
