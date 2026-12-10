import pytest

from traceattr import experiments as ex, provenance as pv
from traceattr.chain import Chain, compile_contracts, pid


@pytest.fixture(scope="module")
def art():
    return compile_contracts()


def test_access_control(art):
    res = ex.access_control_tests(Chain(art))
    assert len(res) == 11
    assert all(r["passed"] for r in res), [r for r in res if not r["passed"]]


def test_onchain_verifier_matches_python(art):
    c = Chain(art)
    m = c.new_accounts(3)
    c.create_project("t", c.outsider, m)
    leaves = [pv.keccak(text=str(i)) for i in range(37)]
    tree = pv.MerkleTree(leaves)
    c.tx(c.anchor.functions.anchorBatch(pid("t"), tree.root, 37, "cid"), c.agent)
    for lf in leaves[:10]:
        assert c.anchor.functions.verifyInclusion(pid("t"), 0, lf, tree.proof(lf)).call()
    assert not c.anchor.functions.verifyInclusion(pid("t"), 0, pv.keccak(text="x"), tree.proof(leaves[0])).call()


def test_endorsement_finalises(art):
    c = Chain(art)
    m = c.new_accounts(3)
    c.create_project("t", c.outsider, m)
    h, r = pv.keccak(text="o"), pv.keccak(text="r")
    c.tx(c.credit.functions.claimRoles(pid("t"), h, 5, r), m[0])
    c.tx(c.credit.functions.endorse(pid("t"), h, m[0]), m[1])
    assert not c.credit.functions.claims(pid("t"), h, m[0]).call()[2]
    c.tx(c.credit.functions.endorse(pid("t"), h, m[0]), m[2])
    assert c.credit.functions.claims(pid("t"), h, m[0]).call()[2]
