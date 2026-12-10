// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

/// @title TraceRegistry - projects, members, supervisors and authorised agent signers
contract TraceRegistry {
    address public immutable institution;
    mapping(address => bool) public agents;

    struct Project {
        address supervisor;
        uint8 memberCount;
        bool exists;
    }
    mapping(bytes32 => Project) private projects;
    mapping(bytes32 => mapping(address => bool)) public isMember;

    event AgentSet(address indexed agent, bool enabled);
    event ProjectCreated(bytes32 indexed id, address indexed supervisor, uint256 members);

    error NotInstitution();
    error ProjectExists();
    error BadMembers();

    constructor() {
        institution = msg.sender;
    }

    modifier onlyInstitution() {
        if (msg.sender != institution) revert NotInstitution();
        _;
    }

    function setAgent(address agent, bool enabled) external onlyInstitution {
        agents[agent] = enabled;
        emit AgentSet(agent, enabled);
    }

    function createProject(bytes32 id, address supervisor, address[] calldata members) external onlyInstitution {
        if (projects[id].exists) revert ProjectExists();
        if (members.length < 2 || members.length > 32) revert BadMembers();
        for (uint256 i = 0; i < members.length; i++) {
            if (isMember[id][members[i]]) revert BadMembers();
            isMember[id][members[i]] = true;
        }
        projects[id] = Project(supervisor, uint8(members.length), true);
        emit ProjectCreated(id, supervisor, members.length);
    }

    function projectExists(bytes32 id) external view returns (bool) {
        return projects[id].exists;
    }

    function supervisorOf(bytes32 id) external view returns (address) {
        return projects[id].supervisor;
    }

    function memberCount(bytes32 id) external view returns (uint256) {
        return projects[id].memberCount;
    }
}
