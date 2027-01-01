// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.25;

import { Address } from "@openzeppelin/contracts/utils/Address.sol";

import { MockToken } from "./MockToken.sol";

/**
 * @title MockCallbackToken
 * @author Venus
 * @notice Token that makes an external call in the middle of a transfer, the way an ERC-777 receiver hook does
 */
contract MockCallbackToken is MockToken {
    address public callbackTarget;
    bytes public callbackData;

    constructor(string memory name_, string memory symbol_, uint8 decimals_) MockToken(name_, symbol_, decimals_) {}

    /**
     * @notice Schedule a call to be made during the next balance change, mints included
     * @param target The contract to call
     * @param data The calldata to send to the target
     */
    function setCallback(address target, bytes calldata data) external {
        callbackTarget = target;
        callbackData = data;
    }

    /// @dev The callback is cleared before the call, so a nested transfer does not trigger it again.
    function _afterTokenTransfer(address, address, uint256) internal override {
        address target = callbackTarget;
        if (target == address(0)) {
            return;
        }
        delete callbackTarget;
        Address.functionCall(target, callbackData);
    }
}
