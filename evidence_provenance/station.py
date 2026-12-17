"""One evidence station: key, signed log and a content-addressed evidence store."""

import json
import shutil
import time
from pathlib import Path
from typing import Any, Dict, Optional

import numpy
import PIL

from .crypto import KeyPair, sha256_file
from .log import Entry, Log


def tool_info() -> Dict[str, str]:
    """Library versions recorded with every derivation so it can be re-applied."""
    return {"pillow": PIL.__version__, "numpy": numpy.__version__}


def file_name(path) -> str:
    """The file's own name (no folders, so no private paths leak), control characters removed, at most 120 characters.

    Informational only: a file can be renamed freely, so the name is never used to identify or verify an item.
    """
    return "".join(c for c in Path(path).name if c.isprintable())[:120]


class Station:
    def __init__(self, path):
        self.path = Path(path)
        meta = json.loads((self.path / "station.json").read_text())
        self.name: str = meta["name"]
        self.keypair = KeyPair.load(self.path / "key.pem")
        self.evidence = self.path / "evidence"
        self.log = Log()
        log_file = self.path / "log.jsonl"
        if log_file.exists():
            for line in log_file.read_text().splitlines():
                if line.strip():
                    self.log.entries.append(Entry.from_dict(json.loads(line)))

    @classmethod
    def init(cls, path, name: str) -> "Station":
        p = Path(path)
        p.mkdir(parents=True, exist_ok=False)
        (p / "evidence").mkdir()
        kp = KeyPair.generate()
        kp.save(p / "key.pem")
        meta = {"name": name, "key_id": kp.key_id, "public_key": kp.public_hex}
        (p / "station.json").write_text(json.dumps(meta, indent=2))
        (p / "log.jsonl").write_text("")
        station = cls(p)
        station._write_head(int(time.time()))
        return station

    # ---- internal helpers -------------------------------------------------
    def _store(self, file_path) -> str:
        """Copy a file into the content-addressed store; return its SHA-256."""
        h = sha256_file(file_path)
        dest = self.evidence / h
        if not dest.exists():
            shutil.copyfile(file_path, dest)
        return h

    def _write_head(self, now: int) -> None:
        head = self.log.signed_head(self.keypair, now)
        (self.path / "head.json").write_text(json.dumps(head, indent=2))

    def _append(self, type_: str, body: Dict[str, Any], now: Optional[int]) -> Entry:
        now = int(time.time()) if now is None else now
        entry = self.log.append(self.keypair, type_, body, now)
        with open(self.path / "log.jsonl", "a") as f:
            f.write(json.dumps(entry.to_dict(), sort_keys=True) + "\n")
        self._write_head(now)
        return entry

    # ---- public API -------------------------------------------------------
    def collect(
        self, file_path, collector: str, method: str, notes: str = "", now: Optional[int] = None, include_gps: bool = False
    ) -> Entry:
        """Record the acquisition of an original item, with the file's own metadata (metadata.py)."""
        from .metadata import read_metadata

        h = self._store(file_path)
        body = {
            "item": h,
            "size": Path(file_path).stat().st_size,
            "collector": collector,
            "method": method,
            "notes": notes,
            "name": file_name(file_path),
            "metadata": read_metadata(file_path, include_gps),
        }
        return self._append("COLLECT", body, now)

    def declare_derivative(
        self,
        parent_hash: str,
        child_path,
        transform: str,
        params: Dict[str, Any],
        now: Optional[int] = None,
    ) -> Entry:
        """Record that `child_path` was derived from `parent_hash` by a declared transform.

        The station does not check the claim here; the verifier does.
        """
        child_hash = self._store(child_path)
        body = {
            "child": child_hash,
            "parents": [parent_hash],
            "transform": transform,
            "params": params,
            "tool": tool_info(),
            "child_name": file_name(child_path),
            "child_metadata": self._metadata(child_path),
        }
        return self._append("DERIVE", body, now)

    @staticmethod
    def _metadata(path) -> Dict[str, Any]:
        from .metadata import read_metadata

        return read_metadata(path)

    def open_case(self, case_id: str, title: str = "", members=(), note: str = "", now: Optional[int] = None) -> Entry:
        """Open a case (a named collection of items in this log), optionally with first members."""
        from .cases import case_body

        return self._append("CASE", case_body(case_id, "open", title, members, note), now)

    def add_to_case(self, case_id: str, members, note: str = "", now: Optional[int] = None) -> Entry:
        from .cases import case_body

        return self._append("CASE", case_body(case_id, "add", "", members, note), now)

    def close_case(self, case_id: str, note: str = "", now: Optional[int] = None) -> Entry:
        from .cases import case_body

        return self._append("CASE", case_body(case_id, "close", "", (), note), now)

    def declare_derivative_with_probe(
        self,
        parent_hash: str,
        child_path,
        transform: str,
        params: Dict[str, Any],
        challenge: Optional[Dict[str, Any]] = None,
        run_tool=None,
        now: Optional[int] = None,
    ) -> Entry:
        """Like `declare_derivative`, plus a calibration probe whose seed the station cannot pick (probe.py).

        `challenge`: a witness receipt challenge for the current head (probe.receipt_challenge). Without one
        the station issues its own from its log state, which binds the seed but does not make it unpredictable.
        `run_tool(probe_array, out_path)` must write the probe after the SAME tool and settings as the
        evidence; by default the declared transform is applied with this package.
        """
        import tempfile

        from PIL import Image

        from . import probe as pr
        from .transforms import render_to_file

        if challenge is None:
            challenge = pr.head_challenge(self.log.entries)
        size, root = pr.challenge_position(challenge)
        if size != len(self.log.entries) or root != self.log.root_hex():
            raise ValueError("the challenge is not for the current state of this log")
        with Image.open(self.evidence / parent_hash) as im:
            width, height = im.size
        seed = pr.challenge_seed(challenge, parent_hash, transform, params)
        arr = pr.make_probe(seed, height, width)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "probe_response"
            if run_tool is None:
                render_to_file(Image.fromarray(arr), transform, params, out)
            else:
                run_tool(arr, out)
            response_hash = self._store(out)
        child_hash = self._store(child_path)
        body = {
            "child": child_hash,
            "parents": [parent_hash],
            "transform": transform,
            "params": params,
            "tool": tool_info(),
            "child_name": file_name(child_path),
            "child_metadata": self._metadata(child_path),
            "probe": pr.probe_body(challenge, response_hash, height, width),
        }
        return self._append("DERIVE", body, now)

    def anchor(self, peer_head: Dict[str, Any], now: Optional[int] = None) -> Entry:
        """Embed another station's signed head: later entries are provably newer than that head."""
        from .timewin import anchor_body

        return self._append("ANCHOR", anchor_body(peer_head), now)

    def transfer(self, item_hash: str, to_key_id: str, reason: str = "", now: Optional[int] = None) -> Entry:
        """Record that custody of an item is handed to another station."""
        from .custody import transfer_body

        return self._append("TRANSFER", transfer_body(item_hash, to_key_id, reason), now)

    def receive(self, file_path, from_key_id: str, transfer_hash: str, now: Optional[int] = None) -> Entry:
        """Record an item received from another station, citing the sender's TRANSFER entry."""
        from .custody import receive_body

        h = self._store(file_path)
        return self._append("RECEIVE", receive_body(h, Path(file_path).stat().st_size, from_key_id, transfer_hash), now)

    def revoke(self, reason: str = "", now: Optional[int] = None) -> Entry:
        """Last entry of this key: anything logged after it is invalid."""
        return self._append("KEY_REVOKE", {"reason": reason}, now)

    def export_bundle(self, dest) -> Path:
        """Copy everything an auditor needs (never the private key)."""
        d = Path(dest)
        d.mkdir(parents=True, exist_ok=False)
        for name in ("station.json", "log.jsonl", "head.json"):
            shutil.copyfile(self.path / name, d / name)
        shutil.copytree(self.evidence, d / "evidence")
        return d
