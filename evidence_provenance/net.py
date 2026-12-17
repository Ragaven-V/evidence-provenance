"""Network exchange between stations: a small HTTP server and client built on the standard library.

What it moves: a station's PUBLIC bundle (station.json, head.json, log.jsonl and the evidence files, never the
private key), signed heads that a witness records, and the witness's signed time receipts.

    server    GET  /station.json  /head.json  /log.jsonl  /evidence-list  /evidence/<sha256>     (a station)
              POST /witness       a station posts its signed head; the witness records it, refuses a second history
                                  of the same size, and (if it has a key) returns a signed time receipt
              GET  /heads/<key_id>  the heads this witness holds for one author
    client    fetch_bundle(url, dest)           copy a bundle and check every evidence file against its name
              push_head(url, head, public_hex)  ask a witness to record a head
              witnessed_heads(url, key_id)      read a witness's heads, keep only those whose signature verifies

Trust, stated plainly:
  * Nothing here is secret and nothing needs trusting on the wire: every signature, hash chain, head and
    evidence hash is checked by the receiver. A man in the middle can stop an exchange or hide newer entries,
    but cannot make a changed log verify. Fetching does not prove the log is the one the author signed earlier;
    only heads witnessed earlier by someone else can show that (sync.py).
  * No transport encryption and no client authentication. Anyone who can reach a server can read the bundle and
    post a head. Run it on a trusted network or behind a TLS proxy. Posted heads are checked for a valid
    signature, and the author's key is pinned on first use, so a stranger cannot overwrite a station's record,
    but can fill the witness's disk (post size and key count are limited, not the number of heads).
  * Standard-library HTTP server: suited to a handful of stations, not to load. Bundles are served as separate
    files, so a log read while the station is appending may be momentarily inconsistent; the receiver's
    verification will say so, and fetching again fixes it.
"""

import json
import re
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .crypto import KeyPair, key_id_from_public_hex, sha256_file
from .sync import WitnessStore, head_is_valid
from .timewin import make_receipt

HASH = re.compile(r"^[0-9a-f]{64}$")
KEY_ID = re.compile(r"^[0-9a-f]{16}$")
MAX_POST = 64 * 1024
MAX_FILE = 256 * 1024 * 1024
MAX_LOG = 64 * 1024 * 1024
MAX_PINNED_KEYS = 1000
BUNDLE_FILES = ("station.json", "head.json", "log.jsonl")


class NetError(Exception):
    """A transfer failed or a received file is not what its name says."""


# ---- server -------------------------------------------------------------------------------------
class Node:
    """What a server offers: a station's public bundle, a witness store, or both."""

    def __init__(self, station_dir=None, witness_dir=None, witness_key: Optional[KeyPair] = None):
        self.station = Path(station_dir) if station_dir else None
        self.store = WitnessStore(witness_dir) if witness_dir else None
        self.witness_key = witness_key
        self._keys_file = Path(witness_dir) / "pinned_keys.json" if witness_dir else None
        self._lock = threading.Lock()

    def pinned(self) -> Dict[str, str]:
        return json.loads(self._keys_file.read_text()) if self._keys_file and self._keys_file.exists() else {}

    def witness(self, payload: Dict[str, Any], now: int) -> Tuple[int, Dict[str, Any]]:
        if self.store is None:
            return 404, {"error": "this server is not a witness"}
        try:
            head, public_hex = payload["head"], str(payload["public_key"])
            key_id = key_id_from_public_hex(public_hex)
            if head["author"] != key_id:
                return 400, {"error": "the head is not by the key that was sent with it"}
        except (KeyError, TypeError, ValueError):
            return 400, {"error": "expected {\"head\": ..., \"public_key\": ...}"}
        with self._lock:
            keys = self.pinned()
            if key_id not in keys and len(keys) >= MAX_PINNED_KEYS:
                return 507, {"error": "too many stations are pinned on this witness"}
            findings = self.store.witness(head, public_hex)
            if any(f.code == "BAD_HEAD_SIGNATURE" for f in findings):
                return 400, {"error": "BAD_HEAD_SIGNATURE", "findings": [f.to_dict() for f in findings]}
            if key_id not in keys:                                   # pin on first use
                keys[key_id] = public_hex
                self._keys_file.write_text(json.dumps(keys, indent=1))
        if findings:
            return 409, {"error": "FORK", "findings": [f.to_dict() for f in findings]}
        out: Dict[str, Any] = {"witnessed": True, "size": head["size"]}
        if self.witness_key is not None:
            out["receipt"] = make_receipt(self.witness_key, head, now)
        return 200, out


def _handler(node: Node):
    class Handler(BaseHTTPRequestHandler):
        server_version = "evidence-provenance"

        def log_message(self, *a):                                        # quiet by default
            pass

        def _send(self, code: int, body: bytes, ctype: str = "application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj: Any):
            self._send(code, json.dumps(obj, sort_keys=True).encode())

        def do_GET(self):
            path = self.path.split("?", 1)[0]
            if path.startswith("/heads/"):
                key_id = path[len("/heads/"):]
                if node.store is None or not KEY_ID.match(key_id):
                    return self._json(404, {"error": "not found"})
                return self._json(200, node.store.heads(key_id))
            if node.station is None:
                return self._json(404, {"error": "this server holds no station"})
            if path[1:] in BUNDLE_FILES:
                return self._file(node.station / path[1:])
            if path == "/evidence-list":
                d = node.station / "evidence"
                return self._json(200, sorted(p.name for p in d.iterdir() if HASH.match(p.name)) if d.exists() else [])
            if path.startswith("/evidence/"):
                name = path[len("/evidence/"):]
                if not HASH.match(name):
                    return self._json(404, {"error": "not found"})
                return self._file(node.station / "evidence" / name)
            return self._json(404, {"error": "not found"})

        def _file(self, p: Path):
            try:
                data = p.read_bytes()
            except OSError:
                return self._json(404, {"error": "not found"})
            self._send(200, data, "application/octet-stream")

        def do_POST(self):
            if self.path != "/witness":
                return self._json(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length", "-1"))
            except ValueError:
                n = -1
            if n < 0 or n > MAX_POST:
                return self._json(413, {"error": f"body must be 0 to {MAX_POST} bytes"})
            try:
                payload = json.loads(self.rfile.read(n))
            except ValueError:
                return self._json(400, {"error": "not JSON"})
            code, obj = node.witness(payload, int(time.time()))
            self._json(code, obj)

    return Handler


def make_server(host: str = "127.0.0.1", port: int = 0, **kw) -> ThreadingHTTPServer:
    """A ready server (not yet running). `port=0` picks a free port; the bound port is `server.server_address[1]`."""
    return ThreadingHTTPServer((host, port), _handler(Node(**kw)))


def serve_in_thread(**kw) -> Tuple[ThreadingHTTPServer, str]:
    srv = make_server(**kw)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://{srv.server_address[0]}:{srv.server_address[1]}"


# ---- client -------------------------------------------------------------------------------------
def _get(url: str, limit: int, timeout: float) -> bytes:
    try:
        with urllib.request.urlopen(url, timeout=timeout) as r:
            data = r.read(limit + 1)
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise NetError(f"could not read {url}: {exc}") from exc
    if len(data) > limit:
        raise NetError(f"{url} is larger than the {limit} byte limit")
    return data


def fetch_bundle(url: str, dest, timeout: float = 15.0) -> Path:
    """Copy a station's public bundle into a new folder. Every evidence file is checked against its name.

    This checks the transfer, not the evidence: run `verify` on the result.
    """
    base = url.rstrip("/")
    d = Path(dest)
    d.mkdir(parents=True, exist_ok=False)
    (d / "evidence").mkdir()
    for name in BUNDLE_FILES:
        (d / name).write_bytes(_get(f"{base}/{name}", MAX_LOG, timeout))
    names = json.loads(_get(f"{base}/evidence-list", MAX_POST * 64, timeout))
    for name in names:
        if not isinstance(name, str) or not HASH.match(name):
            raise NetError(f"the server listed an invalid evidence name {str(name)[:20]!r}")
        p = d / "evidence" / name
        p.write_bytes(_get(f"{base}/evidence/{name}", MAX_FILE, timeout))
        if sha256_file(p) != name:
            raise NetError(f"evidence file {name[:12]}... does not match its hash: the server sent something else")
    return d


def push_head(url: str, head: Dict[str, Any], public_hex: str, timeout: float = 15.0) -> Tuple[int, Dict[str, Any]]:
    """Ask a witness to record a signed head. Returns (HTTP status, answer): 200 recorded, 409 fork, 400 bad head."""
    req = urllib.request.Request(
        url.rstrip("/") + "/witness", data=json.dumps({"head": head, "public_key": public_hex}).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as exc:
        try:
            return exc.code, json.loads(exc.read())
        except ValueError:
            return exc.code, {"error": "unreadable answer"}
    except (urllib.error.URLError, OSError) as exc:
        raise NetError(f"could not reach {url}: {exc}") from exc


def witnessed_heads(url: str, key_id: str, public_hex: str, timeout: float = 15.0) -> List[Dict[str, Any]]:
    """The heads a witness holds for one author. Only heads whose signature verifies under `public_hex` are kept."""
    if not KEY_ID.match(key_id):
        raise NetError("not a key id")
    heads = json.loads(_get(f"{url.rstrip('/')}/heads/{key_id}", MAX_LOG, timeout))
    return [h for h in heads if head_is_valid(h, public_hex)]
