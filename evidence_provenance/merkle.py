"""Merkle tree with inclusion and consistency proofs (RFC 6962 / RFC 9162 style).

Leaf hash = SHA-256(0x00 || data); node hash = SHA-256(0x01 || left || right).
The different prefixes stop a leaf from being passed off as an inner node.
All functions take lists of *leaf hashes* (bytes) except `leaf_hash` itself.
"""

from typing import List

from .crypto import sha256_bytes


def leaf_hash(data: bytes) -> bytes:
    return sha256_bytes(b"\x00" + data)


def node_hash(left: bytes, right: bytes) -> bytes:
    return sha256_bytes(b"\x01" + left + right)


def _split(n: int) -> int:
    """Largest power of two strictly smaller than n (n >= 2)."""
    k = 1
    while k * 2 < n:
        k *= 2
    return k


def _is_pow2(x: int) -> bool:
    return x > 0 and (x & (x - 1)) == 0


def root(hashes: List[bytes]) -> bytes:
    n = len(hashes)
    if n == 0:
        return sha256_bytes(b"")
    if n == 1:
        return hashes[0]
    k = _split(n)
    return node_hash(root(hashes[:k]), root(hashes[k:]))


def inclusion_proof(index: int, hashes: List[bytes]) -> List[bytes]:
    n = len(hashes)
    if not 0 <= index < n:
        raise IndexError("leaf index out of range")
    if n == 1:
        return []
    k = _split(n)
    if index < k:
        return inclusion_proof(index, hashes[:k]) + [root(hashes[k:])]
    return inclusion_proof(index - k, hashes[k:]) + [root(hashes[:k])]


def verify_inclusion(
    leaf: bytes, index: int, tree_size: int, proof: List[bytes], expected_root: bytes
) -> bool:
    if index < 0 or index >= tree_size:
        return False
    fn, sn = index, tree_size - 1
    r = leaf
    for p in proof:
        if sn == 0:
            return False
        if fn & 1 or fn == sn:
            r = node_hash(p, r)
            if not fn & 1:
                while not fn & 1 and fn != 0:
                    fn >>= 1
                    sn >>= 1
        else:
            r = node_hash(r, p)
        fn >>= 1
        sn >>= 1
    return sn == 0 and r == expected_root


def _subproof(m: int, hashes: List[bytes], complete: bool) -> List[bytes]:
    n = len(hashes)
    if m == n:
        return [] if complete else [root(hashes)]
    k = _split(n)
    if m <= k:
        return _subproof(m, hashes[:k], complete) + [root(hashes[k:])]
    return _subproof(m - k, hashes[k:], False) + [root(hashes[:k])]


def consistency_proof(m: int, hashes: List[bytes]) -> List[bytes]:
    """Proof that the tree of the first m leaves is a prefix of the full tree."""
    n = len(hashes)
    if not 1 <= m <= n:
        raise ValueError("need 1 <= m <= n")
    return _subproof(m, hashes, True)


def verify_consistency(
    m: int, n: int, root_m: bytes, root_n: bytes, proof: List[bytes]
) -> bool:
    if m < 1 or n < m:
        return False
    if m == n:
        return root_m == root_n and len(proof) == 0
    path = list(proof)
    if _is_pow2(m):
        path = [root_m] + path
    if not path:
        return False
    fn, sn = m - 1, n - 1
    while fn & 1:
        fn >>= 1
        sn >>= 1
    fr = sr = path[0]
    for c in path[1:]:
        if sn == 0:
            return False
        if fn & 1 or fn == sn:
            fr = node_hash(c, fr)
            sr = node_hash(c, sr)
            if not fn & 1:
                while not fn & 1 and fn != 0:
                    fn >>= 1
                    sn >>= 1
        else:
            sr = node_hash(sr, c)
        fn >>= 1
        sn >>= 1
    return fr == root_m and sr == root_n and sn == 0
