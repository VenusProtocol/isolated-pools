// SPDX-License-Identifier: BSD-3-Clause
pragma solidity 0.8.25;

import { Shortfall } from "../../../contracts/Shortfall/Shortfall.sol";

/// @notice Shortfall with the clock read directly, for the Certora specs. Adds no logic.
contract ShortfallHarness is Shortfall {
    constructor(
        bool timeBased_,
        uint256 blocksPerYear_,
        uint256 nextBidderBlockOrTimestampLimit_,
        uint256 waitForFirstBidder_
    ) Shortfall(timeBased_, blocksPerYear_, nextBidderBlockOrTimestampLimit_, waitForFirstBidder_) {}

    /// @dev `TimeManagerV8` reads the clock through an immutable function pointer set in the constructor. The Prover
    ///      does not run the constructor, so a call through it fails. This returns what the constructor picks.
    function getBlockNumberOrTimestamp() public view override returns (uint256) {
        return isTimeBased ? block.timestamp : block.number;
    }
}
