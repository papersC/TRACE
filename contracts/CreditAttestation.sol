// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;

import "./TraceRegistry.sol";

/// @title CreditAttestation - CRediT role claims (14-bit mask) with multi-party endorsement
contract CreditAttestation {
    TraceRegistry public immutable registry;
    uint16 public constant ALL_ROLES = (uint16(1) << 14) - 1;

    struct Claim {
        uint16 roles;
        uint8 endorsements;
        bool finalised;
        bool disputed;
        uint32 round;
        bytes32 evidenceRoot;
    }
    mapping(bytes32 => mapping(bytes32 => mapping(address => Claim))) public claims;
    // project => output => contributor => round => endorser => endorsed
    mapping(bytes32 => mapping(bytes32 => mapping(address => mapping(uint32 => mapping(address => bool))))) private endorsed;

    event RolesClaimed(bytes32 indexed id, bytes32 indexed outputHash, address indexed contributor, uint16 roles, bytes32 evidenceRoot);
    event RolesEndorsed(bytes32 indexed id, bytes32 indexed outputHash, address indexed contributor, address endorser);
    event RolesFinalised(bytes32 indexed id, bytes32 indexed outputHash, address indexed contributor, uint16 roles);
    event RolesDisputed(bytes32 indexed id, bytes32 indexed outputHash, address indexed contributor, address by, bytes32 reasonHash);

    error NotMember();
    error BadRoles();
    error NoClaim();
    error SelfEndorse();
    error AlreadyEndorsed();
    error Frozen();
    error AlreadyClaimed();

    constructor(TraceRegistry r) {
        registry = r;
    }

    function claimRoles(bytes32 id, bytes32 outputHash, uint16 roles, bytes32 evidenceRoot) external {
        if (!registry.isMember(id, msg.sender)) revert NotMember();
        if (roles == 0 || roles > ALL_ROLES) revert BadRoles();
        Claim storage c = claims[id][outputHash][msg.sender];
        if (c.roles != 0 && !c.disputed) revert AlreadyClaimed();
        uint32 round = c.roles == 0 ? 0 : c.round + 1;   // a disputed claim is superseded by a fresh claim
        claims[id][outputHash][msg.sender] = Claim(roles, 0, false, false, round, evidenceRoot);
        emit RolesClaimed(id, outputHash, msg.sender, roles, evidenceRoot);
    }

    function endorse(bytes32 id, bytes32 outputHash, address contributor) external {
        if (!registry.isMember(id, msg.sender)) revert NotMember();
        if (msg.sender == contributor) revert SelfEndorse();
        Claim storage c = claims[id][outputHash][contributor];
        if (c.roles == 0) revert NoClaim();
        if (c.disputed || c.finalised) revert Frozen();
        if (endorsed[id][outputHash][contributor][c.round][msg.sender]) revert AlreadyEndorsed();
        endorsed[id][outputHash][contributor][c.round][msg.sender] = true;
        c.endorsements += 1;
        emit RolesEndorsed(id, outputHash, contributor, msg.sender);
        if (c.endorsements + 1 == registry.memberCount(id)) {
            c.finalised = true;
            emit RolesFinalised(id, outputHash, contributor, c.roles);
        }
    }

    function dispute(bytes32 id, bytes32 outputHash, address contributor, bytes32 reasonHash) external {
        if (!registry.isMember(id, msg.sender) && registry.supervisorOf(id) != msg.sender) revert NotMember();
        Claim storage c = claims[id][outputHash][contributor];
        if (c.roles == 0) revert NoClaim();
        if (c.finalised) revert Frozen();
        c.disputed = true;
        emit RolesDisputed(id, outputHash, contributor, msg.sender, reasonHash);
    }
}
