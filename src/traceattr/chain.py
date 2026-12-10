"""Solidity compilation, in-process EVM deployment (py-evm via eth-tester / web3.py) and gas measurement."""
from __future__ import annotations

import time
from pathlib import Path

import solcx
from eth_utils import keccak
from web3 import EthereumTesterProvider, Web3

SOLC_VERSION = "0.8.24"
CONTRACT_DIR = Path(__file__).resolve().parents[2] / "contracts"
NAMES = ("TraceRegistry", "ProvenanceAnchor", "CreditAttestation", "AIDisclosure")


def compile_contracts(contract_dir: Path = CONTRACT_DIR) -> dict:
    solcx.install_solc(SOLC_VERSION)
    sources = {f"{n}.sol": {"content": (contract_dir / f"{n}.sol").read_text()} for n in NAMES}
    out = solcx.compile_standard({
        "language": "Solidity", "sources": sources,
        "settings": {"optimizer": {"enabled": True, "runs": 200}, "evmVersion": "cancun",
                     "outputSelection": {"*": {"*": ["abi", "evm.bytecode.object"]}}},
    }, solc_version=SOLC_VERSION, base_path=str(contract_dir), allow_paths=[str(contract_dir)])
    return {n: {"abi": out["contracts"][f"{n}.sol"][n]["abi"],
                "bin": out["contracts"][f"{n}.sol"][n]["evm"]["bytecode"]["object"]} for n in NAMES}


def pid(name: str) -> bytes:
    return keccak(text=name)


class Chain:
    """A fresh in-process EVM with the four TRACE contracts deployed by the institution account."""

    def __init__(self, artefacts: dict | None = None):
        self.art = artefacts or compile_contracts()
        self.w3 = Web3(EthereumTesterProvider())
        self.tester = self.w3.provider.ethereum_tester
        acc = self.w3.eth.accounts
        self.institution, self.agent, self.outsider = acc[0], acc[1], acc[2]
        self.deploy_gas = {}
        self.reg = self._deploy("TraceRegistry")
        self.anchor = self._deploy("ProvenanceAnchor", self.reg.address)
        self.credit = self._deploy("CreditAttestation", self.reg.address)
        self.disc = self._deploy("AIDisclosure", self.reg.address)
        self.set_agent_gas = self.tx(self.reg.functions.setAgent(self.agent, True), self.institution)["gasUsed"]
        self._keys = 0

    def _deploy(self, name, *args):
        c = self.w3.eth.contract(abi=self.art[name]["abi"], bytecode=self.art[name]["bin"])
        h = c.constructor(*args).transact({"from": self.institution})
        r = self.w3.eth.wait_for_transaction_receipt(h)
        self.deploy_gas[name] = r["gasUsed"]
        return self.w3.eth.contract(address=r["contractAddress"], abi=self.art[name]["abi"])

    def tx(self, fn, sender, timed: bool = False):
        t0 = time.perf_counter()
        h = fn.transact({"from": sender, "gas": 5_000_000})
        r = self.w3.eth.wait_for_transaction_receipt(h)
        if timed:
            r = dict(r)
            r["elapsed"] = time.perf_counter() - t0
        if r["status"] != 1:
            raise RuntimeError("transaction failed")
        return r

    def reverts(self, fn, sender) -> bool:
        """True if the call is rejected (raises at submission or is mined with status 0)."""
        try:
            h = fn.transact({"from": sender, "gas": 5_000_000})
        except Exception:
            return True
        return self.w3.eth.wait_for_transaction_receipt(h)["status"] == 0

    def new_accounts(self, k: int) -> list[str]:
        """Funded signing accounts with deterministic test-only keys."""
        out = []
        for _ in range(k):
            self._keys += 1
            key = "0x" + keccak(text=f"trace-test-key-{self._keys}").hex()
            addr = self.tester.add_account(key)
            self.w3.eth.send_transaction({"from": self.institution, "to": addr, "value": 10**18})
            out.append(Web3.to_checksum_address(addr))
        return out

    def create_project(self, name: str, supervisor: str, members: list[str]):
        return self.tx(self.reg.functions.createProject(pid(name), supervisor, members), self.institution)
