// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import "./TraceRegistry.sol";

/// @title AIDisclosure - student-authored GenAI-use labels linked to artefacts
/// usage bits: 0 ideation, 1 language editing, 2 code generation, 3 data analysis,
///             4 drafting, 5 figure generation, 6 translation, 7 other
contract AIDisclosure {
    TraceRegistry public immutable registry;
    mapping(bytes32 => mapping(bytes32 => uint8)) public usageOf;

    event AIUseDisclosed(bytes32 indexed id, bytes32 indexed artefactHash, address indexed member,
                         bytes32 toolId, uint8 usage, bytes32 promptLogHash);

    error NotMember();
    error BadUsage();

    constructor(TraceRegistry r) {
        registry = r;
    }

    function disclose(bytes32 id, bytes32 artefactHash, bytes32 toolId, uint8 usage, bytes32 promptLogHash) external {
        if (!registry.isMember(id, msg.sender)) revert NotMember();
        if (usage == 0) revert BadUsage();
        usageOf[id][artefactHash] |= usage;
        emit AIUseDisclosed(id, artefactHash, msg.sender, toolId, usage, promptLogHash);
    }
}
