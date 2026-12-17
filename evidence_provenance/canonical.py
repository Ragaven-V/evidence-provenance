"""Canonical JSON encoding used for hashing and signing.

Sorted keys, no whitespace, UTF-8. Floats are rejected on purpose: every record
field is an integer, string, boolean, list or object, so the encoding is
identical across platforms (a simplified form of RFC 8785).
"""

import json
from typing import Any


def _reject_floats(obj: Any) -> None:
    if isinstance(obj, float):
        raise TypeError("floats are not allowed in signed records; use integers or strings")
    if isinstance(obj, dict):
        for k, v in obj.items():
            if not isinstance(k, str):
                raise TypeError("object keys must be strings")
            _reject_floats(v)
    elif isinstance(obj, (list, tuple)):
        for v in obj:
            _reject_floats(v)


def canonical_bytes(obj: Any) -> bytes:
    _reject_floats(obj)
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")
