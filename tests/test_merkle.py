import itertools

import pytest

from evidence_provenance import merkle
from evidence_provenance.crypto import sha256_bytes

# Leaves and roots from the Certificate Transparency reference tests (RFC 6962 tree).
CT_LEAVES = [
    b"",
    b"\x00",
    b"\x10",
    b"\x20\x21",
    b"\x30\x31",
    b"\x40\x41\x42\x43",
    b"\x50\x51\x52\x53\x54\x55\x56\x57",
    bytes(range(0x60, 0x70)),
]
CT_ROOTS = [
    "6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d",
    "fac54203e7cc696cf0dfcb42c92a1d9dbaf70ad9e621f4bd8d98662f00e3c125",
    "aeb6bcfe274b70a14fb067a5e5578264db0fa9b51af5e0ba159158f329e06e77",
    "d37ee418976dd95753c1c73862b9398fa2a2cf9b4ff0fdfe8b30cd95209614b7",
    "4e3bbb1f7b478dcfe71fb631631519a3bca12c9aefca1612bfce4c13a86264d4",
    "76e67dadbcdf1e10e1b74ddc608abd2f98dfb16fbce75277b5232a127f2087ef",
    "ddb89be403809e325750d3d263cd78929c2942b7942a34b77e122c9594a74c8c",
    "5dc9da79a70659a9ad559cb701ded9a2ab9d823aad2f4960cfe370eff4604328",
]


def hashes(n):
    return [merkle.leaf_hash(b"entry-%d" % i) for i in range(n)]


def test_empty_root_is_hash_of_empty_string():
    assert merkle.root([]) == sha256_bytes(b"")


@pytest.mark.parametrize("n", range(1, 9))
def test_ct_reference_roots(n):
    leaves = [merkle.leaf_hash(x) for x in CT_LEAVES[:n]]
    assert merkle.root(leaves).hex() == CT_ROOTS[n - 1]


def test_inclusion_proofs_all_sizes():
    for n in range(1, 41):
        hs = hashes(n)
        r = merkle.root(hs)
        for i in range(n):
            proof = merkle.inclusion_proof(i, hs)
            assert merkle.verify_inclusion(hs[i], i, n, proof, r), (n, i)


def test_inclusion_rejects_wrong_leaf_index_or_root():
    hs = hashes(13)
    r = merkle.root(hs)
    proof = merkle.inclusion_proof(5, hs)
    assert not merkle.verify_inclusion(hs[6], 5, 13, proof, r)
    assert not merkle.verify_inclusion(hs[5], 6, 13, proof, r)
    assert not merkle.verify_inclusion(hs[5], 5, 13, proof, merkle.root(hashes(12)))
    # A size that changes the path shape must fail. (A size that leaves the path shape
    # unchanged, such as 14 for index 5, verifies against the same root by design:
    # the size and root are protected together by the signed tree head.)
    assert not merkle.verify_inclusion(hs[5], 5, 100, proof, r)
    assert not merkle.verify_inclusion(hs[5], 5, 13, proof[:-1], r)


def test_consistency_proofs_all_pairs():
    for n in range(1, 34):
        hs = hashes(n)
        rn = merkle.root(hs)
        for m in range(1, n + 1):
            rm = merkle.root(hs[:m])
            proof = merkle.consistency_proof(m, hs)
            assert merkle.verify_consistency(m, n, rm, rn, proof), (m, n)


def test_consistency_rejects_rewritten_history():
    hs = hashes(20)
    rn = merkle.root(hs)
    old = hashes(9)
    forged_old_root = merkle.root(
        [merkle.leaf_hash(b"rewritten")] + old[1:]
    )
    proof = merkle.consistency_proof(9, hs)
    assert merkle.verify_consistency(9, 20, merkle.root(old), rn, proof)
    assert not merkle.verify_consistency(9, 20, forged_old_root, rn, proof)
    assert not merkle.verify_consistency(9, 20, merkle.root(old), merkle.root(hashes(21)), proof)


def test_consistency_edge_cases():
    hs = hashes(6)
    r = merkle.root(hs)
    assert merkle.verify_consistency(6, 6, r, r, [])
    assert not merkle.verify_consistency(6, 6, r, merkle.root(hashes(5)), [])
    assert not merkle.verify_consistency(0, 6, r, r, [])
    assert not merkle.verify_consistency(7, 6, r, r, [])
