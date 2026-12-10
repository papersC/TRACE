"""Provenance layer: canonical JSON, pseudonyms, double-hashed leaves and sorted-pair Merkle trees.

The tree follows the sorted-pair / double-hashed-leaf convention used by widely deployed
on-chain verifiers (e.g. OpenZeppelin MerkleProof), so proofs verify with the
ProvenanceAnchor.verifyInclusion function.
"""
from __future__ import annotations

import json
from typing import Iterable, Sequence

from eth_utils import keccak

WEEK = 7 * 24 * 3600


def canon(record: dict) -> bytes:
    """Canonical serialisation: sorted keys, no insignificant whitespace, UTF-8."""
    return json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def pseudonym(salt: bytes, identity: str) -> str:
    """p(u) = keccak256(salt || u), hex encoded."""
    return "0x" + keccak(salt + identity.encode()).hex()


def leaf(record: dict) -> bytes:
    """l(r) = keccak256(keccak256(canon(r)))."""
    return keccak(keccak(canon(record)))


def hash_pair(a: bytes, b: bytes) -> bytes:
    return keccak(a + b) if a <= b else keccak(b + a)


def epoch_of(ts: int, delta: int = WEEK) -> int:
    return ts // delta


class MerkleTree:
    """Sorted-leaf, sorted-pair Merkle tree. An odd node is promoted to the next level."""

    def __init__(self, leaves: Iterable[bytes]):
        self.leaves = sorted(leaves)
        if not self.leaves:
            raise ValueError("empty tree")
        self.levels = [self.leaves]
        cur = self.leaves
        while len(cur) > 1:
            nxt = [hash_pair(cur[i], cur[i + 1]) for i in range(0, len(cur) - 1, 2)]
            if len(cur) % 2:
                nxt.append(cur[-1])
            self.levels.append(nxt)
            cur = nxt
        self._index = {lf: i for i, lf in enumerate(self.leaves)}

    @property
    def root(self) -> bytes:
        return self.levels[-1][0]

    def proof(self, lf: bytes) -> list[bytes]:
        if lf not in self._index:
            raise KeyError("leaf not in tree")
        idx = self._index[lf]
        out = []
        for level in self.levels[:-1]:
            sib = idx ^ 1
            if sib < len(level):
                out.append(level[sib])
            idx //= 2
        return out


def verify(root: bytes, lf: bytes, proof: Sequence[bytes]) -> bool:
    h = lf
    for p in proof:
        h = hash_pair(h, p)
    return h == root
