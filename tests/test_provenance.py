import numpy as np
import pytest

from traceattr import provenance as pv


@pytest.mark.parametrize("n", [1, 2, 3, 5, 8, 13, 64, 100])
def test_every_leaf_has_valid_proof(n):
    recs = [dict(type="commit", seq=i, actor="0xab", lines=i * 3) for i in range(n)]
    tree = pv.MerkleTree(pv.leaf(r) for r in recs)
    for r in recs:
        lf = pv.leaf(r)
        assert pv.verify(tree.root, lf, tree.proof(lf))


def test_tampered_record_fails():
    recs = [dict(type="commit", seq=i, lines=10) for i in range(20)]
    tree = pv.MerkleTree(pv.leaf(r) for r in recs)
    bad = dict(recs[4], lines=11)
    assert pv.leaf(bad) not in tree._index
    other = pv.MerkleTree(pv.leaf(r) for r in recs[:4] + [bad] + recs[5:])
    assert other.root != tree.root
    assert not pv.verify(tree.root, pv.leaf(bad), other.proof(pv.leaf(bad)))


def test_canonical_form_is_order_independent():
    assert pv.canon({"b": 1, "a": [1, 2]}) == pv.canon({"a": [1, 2], "b": 1}) == b'{"a":[1,2],"b":1}'


def test_pseudonym_depends_on_salt():
    assert pv.pseudonym(b"s1", "u1") != pv.pseudonym(b"s2", "u1")
    assert pv.pseudonym(b"s1", "u1") == pv.pseudonym(b"s1", "u1")


def test_proof_length_is_ceil_log2():
    for n in (2, 7, 16, 1000):
        tree = pv.MerkleTree(pv.keccak(i.to_bytes(4, "big")) for i in range(n))
        assert len(tree.proof(tree.leaves[0])) <= int(np.ceil(np.log2(n)))
