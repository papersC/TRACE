// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import "./TraceRegistry.sol";

/// @title ProvenanceAnchor - epoch Merkle roots, artefact version lineage and inclusion proofs
contract ProvenanceAnchor {
    TraceRegistry public immutable registry;

    struct Batch {
        bytes32 root;
        uint64 count;
        uint64 timestamp;
    }
    mapping(bytes32 => Batch[]) private batches;
    mapping(bytes32 => mapping(bytes32 => bool)) public versionExists;
    mapping(bytes32 => mapping(bytes32 => bytes32)) public parentOf;
    mapping(bytes32 => mapping(bytes32 => bool)) public eventAnchored;

    event BatchAnchored(bytes32 indexed id, uint256 indexed batch, bytes32 root, uint64 count, string manifestCID);
    event VersionAnchored(bytes32 indexed id, bytes32 indexed artefactHash, bytes32 parentHash, address by);
    event EventAnchored(bytes32 indexed id, bytes32 eventHash);

    error NotAgent();
    error NotAuthorised();
    error UnknownProject();
    error Orphan();
    error Duplicate();

    constructor(TraceRegistry r) {
        registry = r;
    }

    modifier onlyAgent() {
        if (!registry.agents(msg.sender)) revert NotAgent();
        _;
    }

    function anchorBatch(bytes32 id, bytes32 root, uint64 count, string calldata manifestCID)
        external onlyAgent returns (uint256 idx)
    {
        if (!registry.projectExists(id)) revert UnknownProject();
        idx = batches[id].length;
        batches[id].push(Batch(root, count, uint64(block.timestamp)));
        // the manifest CID is carried in the event log only (no storage cost)
        emit BatchAnchored(id, idx, root, count, manifestCID);
    }

    function anchorVersion(bytes32 id, bytes32 artefactHash, bytes32 parentHash) external {
        if (!registry.isMember(id, msg.sender) && !registry.agents(msg.sender)) revert NotAuthorised();
        if (versionExists[id][artefactHash]) revert Duplicate();
        if (parentHash != bytes32(0) && !versionExists[id][parentHash]) revert Orphan();
        versionExists[id][artefactHash] = true;
        parentOf[id][artefactHash] = parentHash;
        emit VersionAnchored(id, artefactHash, parentHash, msg.sender);
    }

    /// @notice per-event anchoring; used only as the comparison baseline
    function anchorEvent(bytes32 id, bytes32 eventHash) external onlyAgent {
        if (eventAnchored[id][eventHash]) revert Duplicate();
        eventAnchored[id][eventHash] = true;
        emit EventAnchored(id, eventHash);
    }

    function batchCount(bytes32 id) external view returns (uint256) {
        return batches[id].length;
    }

    function getBatch(bytes32 id, uint256 i) external view returns (bytes32, uint64, uint64) {
        Batch storage b = batches[id][i];
        return (b.root, b.count, b.timestamp);
    }

    function verifyInclusion(bytes32 id, uint256 batch, bytes32 leaf, bytes32[] calldata proof)
        external view returns (bool)
    {
        bytes32 h = leaf;
        for (uint256 i = 0; i < proof.length; i++) {
            bytes32 p = proof[i];
            h = h <= p ? keccak256(abi.encodePacked(h, p)) : keccak256(abi.encodePacked(p, h));
        }
        return h == batches[id][batch].root;
    }
}
